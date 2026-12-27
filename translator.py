"""Ultra-lean offline EN<->ZH translator for ZhangLingo.
Reads persistent JSON cache in ~1ms with ZERO ML libraries imported in server.py.
Whenever uncached strings appear (e.g. after a 30-min news scan), runs a short-lived
worker subprocess (`python translator.py --worker`) that loads CTranslate2, translates,
and immediately exits so the OS reclaims 100% of native C++ memory.
"""

from __future__ import annotations

import ctypes
from hashlib import sha1
import json
import logging
from pathlib import Path
import re
import subprocess
import sys
import threading

from safe_io import atomic_json, read_text

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
MODELS = DATA / "models"
CACHE_PATH = DATA / "translations.json"

_LOCK = threading.Lock()
_WORKER_LOCK = threading.Lock()
_PROCESS_LOCK = threading.Lock()
_active = None
_stopping = threading.Event()
_CACHE: dict[str, str | None] | None = None
_DIRTY = False

_ZH_CHAR = re.compile(r"[\u3400-\u9fff]")
_EN_WORD = re.compile(r"[A-Za-z]{2,}")


def has_chinese(text: str) -> bool:
    return bool(_ZH_CHAR.search(text or ""))


def supported_trend_title(text: str) -> bool:
    """The English model cannot read local-script Google Trends headlines."""
    if not _EN_WORD.search(text):
        return False
    # Curly punctuation, accents and numbers are fine. Non-Latin writing
    # systems in a local headline are not translatable by this model pair.
    return not any(ch.isalpha() and ord(ch) >= 0x370 for ch in text)


def trim_working_set():
    """Ask Windows to trim unused pages from this process's working set."""
    try:
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.SetProcessWorkingSetSize.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t]
        h = k32.GetCurrentProcess()
        k32.SetProcessWorkingSetSize(h, ctypes.c_size_t(-1), ctypes.c_size_t(-1))
    except Exception:
        pass


def _load_cache() -> dict[str, str]:
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    try:
        _CACHE = json.loads(read_text(CACHE_PATH))
        if not isinstance(_CACHE, dict):
            _CACHE = {}
    except (OSError, ValueError):
        _CACHE = {}
    return _CACHE


def _save_cache():
    global _DIRTY
    if not _DIRTY or _CACHE is None:
        return
    try:
        if len(_CACHE) > 5000:
            keys = list(_CACHE.keys())[-4500:]
            trimmed = {k: _CACHE[k] for k in keys}
            _CACHE.clear()
            _CACHE.update(trimmed)
        atomic_json(CACHE_PATH, _CACHE)
        _DIRTY = False
    except OSError:
        logging.exception("Could not save translation cache")


def _clean_output(text: str, direction: str, original: str = "") -> str:
    text = (text or "").replace("\u2581", " ")
    text = " ".join(text.split()).strip()
    if not text:
        return ""
    if direction == "en_zh":
        text = re.sub(r"([\u3400-\u9fff])\s+([\u3400-\u9fff])", r"\1\2", text)
        text = re.sub(r"([\u3400-\u9fff])\s+([，。！？；：、）】》”’])", r"\1\2", text)
        text = re.sub(r"([（【《“‘])\s+([\u3400-\u9fff])", r"\1\2", text)
        text = re.sub(r"(\d)\s+(\d{3}\b)", r"\1,\2", text)
        text = text.replace(" ,", "，").replace(" .", "。").replace(" ?", "？").replace(" !", "！")
        text = re.sub(r"([\u3400-\u9fff]),\s*", r"\1，", text)
        text = re.sub(r"([\u3400-\u9fff])\.(?=$|\s)", r"\1。", text)
        for bad, good in (
            ("人群粉碎", "人群踩踏"),
            ("地形绝缘器", "拓扑绝缘体"),
            ("地形绝缘体", "拓扑绝缘体"),
            ("地形表面状态", "拓扑表面态"),
            ("抗费尔罗磁铁", "反铁磁体"),
            ("抗费尔罗磁", "反铁磁"),
            ("二电超电极", "介电超晶格"),
            ("充电杂质", "带电杂质"),
        ):
            text = text.replace(bad, good)
        if "exciton" in original.lower():
            text = text.replace("跨层排泄物", "层间激子").replace("排泄物", "激子")
    else:
        text = re.sub(r"\s+([.,!?;:])", r"\1", text)
        text = re.sub(r"([(\[“‘\"])\s+", r"\1", text)
        text = re.sub(r"\s+([)\]}”’])", r"\1", text)
        text = text.replace("Asmack", "ASML").replace("ASMAK", "ASML")
        text = re.sub(r"\bvibrating\s+hot\s+list\b", "Douyin Hot List", text, flags=re.I)
        if text and text[0].islower():
            text = text[0].upper() + text[1:]
    return text


def _split_sentences(text: str, direction: str) -> list[str]:
    text = " ".join((text or "").split()).strip()
    if len(text) <= 180:
        return [text] if text else []
    if direction == "en_zh":
        parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"“])", text)
    else:
        parts = re.split(r"(?<=[。！？；])\s*", text)
    out = []
    limit = 380 if direction == "en_zh" else 155
    for part in parts:
        part = part.strip()
        while len(part) > limit:
            # Prefer clause boundaries for long prose without sentence punctuation.
            clause = max(part.rfind(c, 0, limit) for c in ",;，；、")
            split = clause if clause >= limit // 2 else part.rfind(" ", 0, limit)
            pos = split + 1 if split >= limit // 3 else limit
            out.append(part[:pos].strip())
            part = part[pos:].strip()
        if part:
            out.append(part)
    return out or [text]


def _key(direction: str, text: str) -> str:
    return direction + ":" + sha1(text.encode("utf-8")).hexdigest()[:16]


def _run_worker(direction: str, sentences_list: list[list[str]]) -> list[str] | None:
    """Spawn a short-lived python worker to run CTranslate2 and exit cleanly."""
    py = Path(sys.executable)
    if py.name.lower() == "pythonw.exe":
        cand = py.with_name("python.exe")
        if cand.exists():
            py = cand
    payload = json.dumps({"direction": direction, "batches": sentences_list}, ensure_ascii=False).encode("utf-8")
    global _active
    try:
        with _PROCESS_LOCK:
            if _stopping.is_set():
                return None
            proc = _active = subprocess.Popen(
                [str(py), str(Path(__file__).resolve()), "--worker"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        try:
            stdout, stderr = proc.communicate(payload, timeout=110)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise
        finally:
            with _PROCESS_LOCK:
                _active = None
        if _stopping.is_set():
            return None
        if proc.returncode:
            logging.warning("Translation failed (%s): %s", proc.returncode, stderr.decode(errors="replace")[:300])
            return None
        res = json.loads(stdout.decode("utf-8"))
        if isinstance(res, list) and len(res) == len(sentences_list):
            return res
    except Exception:
        logging.exception("Translator subprocess failed for %s", direction)
    return None


def stop():
    """Release only the translation child created by this process."""
    _stopping.set()
    with _PROCESS_LOCK:
        proc = _active
    if proc and proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            logging.warning("Translation worker did not exit promptly")


_BROKEN_END = re.compile(r"[,，、；;:：]\s*$")
_CASUALTY = re.compile(r"\b(?:kill(?:s|ed|ing)?|deaths?|died|dead)\b", re.IGNORECASE)
_CASUALTY_ZH = re.compile(r"[死亡杀难命殒丧毙害]")
_ARTIFACT = re.compile(
    r"\{\\(?:fn|pos|an)\w|(?:字幕|校对|翻译)[:：]\s*[a-z]+|<unk>|(?:[=#_]\s*){4,}|(.{4,24})\1{2,}", re.IGNORECASE
)


def _usable(source: str, text: str, direction: str) -> bool:
    """Screen for conspicuous model failures. This does not verify semantic accuracy."""
    if not isinstance(text, str) or not text or _BROKEN_END.search(text) or _ARTIFACT.search(text):
        return False
    if direction == "en_zh":
        if not has_chinese(text) and len(_EN_WORD.findall(source)) >= 3:
            return False
        if _CASUALTY.search(source) and not _CASUALTY_ZH.search(text):
            return False
    elif has_chinese(text):
        return False
    return True


def _lookup(texts, direction):
    cache = _load_cache()
    result, missing = [], {}
    for text in texts:
        if (
            not text
            or (direction == "zh_en" and not has_chinese(text))
            or (direction == "en_zh" and has_chinese(text) and not _EN_WORD.search(text))
        ):
            result.append(text)
            continue
        key = _key(direction, text)
        translated = cache.get(key, "")
        # A negative cache entry means the worker ran but could not produce a
        # usable translation. Avoid starting a new model process on every GET.
        if translated is None:
            result.append("")
        elif _usable(text, translated, direction):
            result.append(translated)
        else:
            result.append("")
            missing[key] = text
    return result, missing


def translate_batch(texts: list[str], direction: str, *, cache_only=False) -> list[str]:
    """Cache-only readers never queue behind model inference. De-duplicate identical misses."""
    global _DIRTY
    cleaned = [" ".join((t or "").split()) for t in texts]
    with _LOCK:
        result, missing = _lookup(cleaned, direction)
    if not missing or cache_only:
        return result
    with _WORKER_LOCK:
        with _LOCK:
            result, missing = _lookup(cleaned, direction)
        if not missing:
            return result
        translated = _run_worker(direction, [_split_sentences(t, direction) for t in missing.values()])
        with _LOCK:
            cache = _load_cache()
            if translated:
                for key, text in zip(missing, translated):
                    if text:
                        cache[key] = text if _usable(missing[key], text, direction) else None
                        _DIRTY = True
            _save_cache()
            result, _ = _lookup(cleaned, direction)
    return [text or source for text, source in zip(result, cleaned)]


def enrich_snapshot(en_items: list[dict], zh_items: list[dict], editions: list[dict], *, cache_only=False):
    """Attach localized fields without modifying source text. Return pending translation count."""
    pending = 0
    requests = {"en_zh": [], "zh_en": []}

    def include(row, keys, lang="en"):
        for name in keys:
            original = row.get(name) or ""
            src, dst = ("Zh", "En") if lang == "zh" else ("En", "Zh")
            row.setdefault(name + src, original)
            if not original or row.get(name + dst):
                continue
            if lang == "zh" and not has_chinese(original) and supported_trend_title(original):
                # A product or publication name in a Chinese feed can already be English.
                row[name + dst] = original
                continue
            requests["zh_en" if lang == "zh" else "en_zh"].append((row, name + dst, original))

    for row in en_items:
        include(row, ("title", "summary"), row.get("lang", "en"))
    for row in zh_items:
        include(row, ("title", "summary"), row.get("lang", "zh"))
    for edition in editions:
        include(edition, ("title", "overview"), edition.get("lang", "en"))
        for row in edition.get("stories", []):
            include(row, ("title", "summary"), row.get("lang", "en"))
        for row in edition.get("words", []):
            include(row, ("meaning", "example"), row.get("lang", "en"))
        for row in edition.get("quiz", []):
            include(row, ("question", "answer"), row.get("lang", "en"))

    for direction, jobs in requests.items():
        results = translate_batch([text for _, _, text in jobs], direction, cache_only=cache_only)
        for (row, key, original), result in zip(jobs, results):
            if result and result != original:
                row[key] = result
            elif original and not result:
                with _LOCK:
                    cached = _load_cache().get(_key(direction, " ".join(original.split())), "")
                if cached is not None:
                    pending += 1
    return pending


def _worker_main():
    req = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    direction = req["direction"]
    batches = req["batches"]
    model_dir = MODELS / direction
    ct2_dir = model_dir / "model"
    sp_file = model_dir / "sentencepiece.model"
    if not ct2_dir.exists() or not sp_file.exists():
        sys.stdout.buffer.write(json.dumps(["" for _ in batches]).encode("utf-8"))
        return
    import ctranslate2
    import sentencepiece as spm

    sp = spm.SentencePieceProcessor(model_file=str(sp_file))
    tr = ctranslate2.Translator(str(ct2_dir), device="cpu", inter_threads=1, intra_threads=4)

    flat_tokens = []
    originals = []
    spans = []
    for sents in batches:
        start = len(flat_tokens)
        for s in sents:
            originals.append(s)
            flat_tokens.append(sp.encode(s, out_type=str))
        spans.append((start, len(flat_tokens)))

    # OPUS punctuation is tokenized as ASCII. The model sometimes terminates
    # a headline immediately after a comma, omitting the main news event.
    options = dict(beam_size=4, max_decoding_length=220, repetition_penalty=1.15, no_repeat_ngram_size=5)
    if direction == "en_zh":
        options.update(num_hypotheses=3, length_penalty=1.2)
    vocabulary = ct2_dir / "shared_vocabulary.json"
    if vocabulary.is_file():
        tokens = set(json.loads(vocabulary.read_text(encoding="utf-8")))
        if "</s>" in tokens:
            options["suppress_sequences"] = [[z, "</s>"] for z in (",", ":", ";", "▁,") if z in tokens]
    decoded_flat = []
    for pos in range(0, len(flat_tokens), 48):
        chunk = flat_tokens[pos : pos + 48]
        outs = tr.translate_batch(chunk, **options)
        for src, result in zip(originals[pos : pos + len(chunk)], outs):
            candidates = [_clean_output("".join(toks), direction, src) for toks in result.hypotheses]
            best = next((s for s in candidates if _usable(src, s, direction)), None)
            # Never silently omit a failed sentence from an otherwise fluent paragraph.
            decoded_flat.append(best or "<unk>")

    joiner = "" if direction == "en_zh" else " "
    out = [
        _clean_output(joiner.join(decoded_flat[a:b]), direction, " ".join(sents))
        for (a, b), sents in zip(spans, batches)
    ]
    sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    if "--worker" in sys.argv:
        _worker_main()
