"""Daily Live Research Vocabulary Streaming Pipeline for ZhangLingo.

Harvests fresh cutting-edge technical terms and rare C1/C2/GRE academic
vocabulary directly from live daily papers (arXiv API + APS Physical Review
Applied RSS), verifies definitions & quantitative corpus rarity via
Wikipedia REST + Datamuse + Free Dictionary API, fetches authoritative
Chinese scholarly glosses via Wikipedia zh-cn langlinks + Youdao Dictionary,
and translates paper examples locally via ZhangLingo's offline CTranslate2 worker.
"""

from __future__ import annotations

from network import FetchPool
from concurrent.futures import as_completed
import datetime as dt
import html
import json
import logging
from pathlib import Path
import re
import threading
import time

from network import stopping, read_limited
from safe_io import load_json, commit_json
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SEED_PATH = DATA / "research_vocab.json"
STREAM_PATH = DATA / "vocab_stream.json"
SH = dt.timezone(dt.timedelta(hours=8))
UA = "ZhangLingo/2.0 (AcademicVocabStream; +http://127.0.0.1:17386)"
_STREAM_LOCK = threading.Lock()
_ARXIV_LOCK = threading.Lock()
_next_arxiv = 0.0

ARXIV_QUERIES = (
    (
        "semi",
        "cat:cond-mat.mes-hall AND (all:transistor OR all:GaN OR all:AlN OR all:ferroelectric OR all:epitaxy OR all:wafer OR all:heterostructure)",
    ),
    (
        "thermal",
        "(cat:cond-mat.mtrl-sci OR cat:physics.app-ph) AND (all:phonon OR all:thermal+conductivity OR all:thermoreflectance OR all:interfacial+thermal OR all:thermoelectric OR all:superlattice)",
    ),
    (
        "eda",
        "(cat:cs.AR OR cat:eess.SY) AND (all:VLSI OR all:chiplet OR all:interconnect OR all:CMOS OR all:photonics OR all:accelerator OR all:routing OR all:timing)",
    ),
    (
        "ai",
        "(cat:cs.LG OR cat:physics.comp-ph) AND (all:neural+operator OR all:surrogate OR all:interatomic+potential OR all:equivariant OR all:quantization OR all:Bayesian+optimization)",
    ),
)
APS_RSS = "https://feeds.aps.org/rss/recent/prapplied.xml"

DOMAIN_CUES = {
    "thermal": re.compile(
        r"phonon|thermal|heat|kapitza|thermoreflect|thermoelectr|acoustic|brillouin|boltzmann|caloric|cryogen|convect|radiat|conduction",
        re.I,
    ),
    "semi": re.compile(
        r"transistor|mosfet|finfet|gaa|cfet|gan|aln|sic|epitax|wafer|bandgap|carrier|mobility|schottky|ferroelectr|dielectric|spintron|heterostruct|semiconductor|tunneling|bonding|etch|lithograph",
        re.I,
    ),
    "eda": re.compile(
        r"vlsi|eda|chiplet|routing|timing|interconnect|cmos|circuit|photonic|clock|power delivery|netlist|layout|sign-off|accelerator|fpga|sram|dram",
        re.I,
    ),
    "ai": re.compile(
        r"neural|surrogate|learning|bayesian|quantiz|transformer|graph|operator|gradient|optimization|diffusion|inference|generative|attention|interatomic",
        re.I,
    ),
}

SKIP_ACRONYMS = {
    "AI",
    "ML",
    "DL",
    "RL",
    "LLM",
    "CPU",
    "GPU",
    "RAM",
    "ROM",
    "LED",
    "USB",
    "GUI",
    "API",
    "URL",
    "RF",
    "DC",
    "AC",
    "2D",
    "3D",
    "1D",
    "UV",
    "IR",
    "IOT",
    "OS",
    "UI",
    "IO",
    "SNR",
    "MSE",
    "RMSE",
    "MAE",
    "PDF",
    "RGB",
    "FFT",
    "RT",
    "NN",
}

STOPWORDS = {
    "abstract",
    "introduction",
    "conclusion",
    "section",
    "figure",
    "table",
    "equation",
    "method",
    "methods",
    "result",
    "results",
    "system",
    "systems",
    "model",
    "models",
    "paper",
    "study",
    "studies",
    "work",
    "works",
    "approach",
    "approaches",
    "analysis",
    "however",
    "therefore",
    "moreover",
    "furthermore",
    "although",
    "whereas",
    "because",
    "between",
    "through",
    "without",
    "within",
    "during",
    "before",
    "after",
    "across",
    "different",
    "similar",
    "various",
    "several",
    "multiple",
    "single",
    "double",
    "first",
    "second",
    "third",
    "using",
    "based",
    "shown",
    "shows",
    "showing",
    "found",
    "given",
    "present",
    "presents",
    "presented",
    "propose",
    "proposed",
    "demonstrate",
    "demonstrated",
    "achieve",
    "achieved",
    "achieves",
    "improve",
    "improved",
    "improves",
    "increase",
    "increased",
    "decrease",
    "decreased",
    "reduce",
    "reduced",
    "provide",
    "provides",
    "provided",
    "obtain",
    "obtained",
    "compare",
    "compared",
    "evaluate",
    "evaluated",
    "measure",
    "measured",
    "observe",
    "observed",
    "investigate",
    "investigated",
    "consider",
    "considered",
    "require",
    "required",
    "include",
    "included",
    "including",
    "perform",
    "performed",
    "develop",
    "developed",
    "design",
    "designed",
    "enable",
    "enabled",
    "enables",
    "allow",
    "allows",
    "allowed",
    "affect",
    "affected",
    "effect",
    "effects",
    "device",
    "devices",
    "material",
    "materials",
    "surface",
    "surfaces",
    "layer",
    "layers",
    "structure",
    "structures",
    "property",
    "properties",
    "temperature",
    "energy",
    "process",
    "performance",
    "efficiency",
    "current",
    "voltage",
    "frequency",
    "field",
    "state",
    "states",
    "range",
    "value",
    "values",
    "number",
    "level",
    "levels",
    "order",
    "scale",
    "ratio",
    "factor",
    "region",
    "regions",
    "phase",
    "space",
    "point",
    "points",
    "change",
    "changes",
    "large",
    "small",
    "high",
    "low",
    "higher",
    "lower",
    "better",
    "strong",
    "weak",
    "simple",
    "complex",
    "common",
    "standard",
    "general",
    "specific",
    "particular",
    "typical",
    "recent",
    "existing",
    "previous",
    "novel",
    "potential",
    "possible",
    "important",
    "significant",
    "effective",
    "efficient",
    "accurate",
    "direct",
    "directly",
    "highly",
    "mainly",
    "mostly",
    "strongly",
    "weakly",
    "largely",
    "closely",
    "nearly",
    "almost",
    "especially",
    "specifically",
    "typically",
    "generally",
    "usually",
    "commonly",
    "recently",
    "finally",
    "respectively",
    "significantly",
    "substantially",
    "dramatically",
    "effectively",
    "efficiently",
    "accurately",
    "experimental",
    "theoretical",
    "numerical",
    "computational",
    "physical",
    "optical",
    "electrical",
    "mechanical",
    "magnetic",
    "chemical",
    "structural",
    "spatial",
    "temporal",
    "dynamic",
    "static",
    "local",
    "global",
    "linear",
    "nonlinear",
    "conventional",
    "traditional",
    "practical",
    "critical",
    "fundamental",
    "essential",
    "optimal",
    "maximum",
    "minimum",
    "average",
    "relative",
    "overall",
    "additional",
    "further",
    "numerous",
    "consistent",
    "corresponding",
    "associated",
    "resulting",
    "underlying",
    "following",
    "remaining",
    "emerging",
    "promising",
    "challenging",
    "limiting",
    "leading",
    "growing",
    "increasing",
    "decreasing",
    "varying",
    "arxiv",
    "springer",
    "elsevier",
    "nature",
    "science",
    "ieee",
    "copyright",
    "author",
    "authors",
    "university",
    "department",
    "institute",
    "laboratory",
    "center",
    "china",
    "united",
    "silicon",
    "copper",
    "carbon",
    "oxygen",
    "hydrogen",
    "nitrogen",
    "diamond",
    "graphene",
    "nanometer",
    "micrometer",
    "millimeter",
    "seconds",
    "minute",
    "minutes",
    "kelvin",
    "application",
    "applications",
    "simulation",
    "simulations",
    "experiment",
    "experiments",
    "measurement",
    "measurements",
    "calculation",
    "calculations",
    "framework",
    "architecture",
    "algorithm",
    "algorithms",
    "network",
    "networks",
    "training",
    "dataset",
    "datasets",
    "feature",
    "features",
    "parameter",
    "parameters",
    "function",
    "functions",
    "matrix",
    "vector",
    "tensor",
    "problem",
    "problems",
    "solution",
    "solutions",
    "behavior",
    "mechanism",
    "mechanisms",
    "interaction",
    "interactions",
    "distribution",
    "dependence",
    "contribution",
    "variation",
    "transition",
    "formation",
    "generation",
    "transport",
    "transfer",
    "scattering",
    "coupling",
    "control",
    "response",
    "stability",
    "reliability",
    "sensitivity",
    "resolution",
    "capacity",
    "density",
    "velocity",
    "thickness",
    "strength",
    "conductance",
    "conductivity",
    "resistance",
    "resistivity",
    "capacitance",
    "inductance",
    "impedance",
    "interface",
    "interfaces",
    "substrate",
    "channel",
    "electrode",
    "junction",
    "barrier",
    "quantum",
    "electron",
    "electrons",
    "photon",
    "photons",
    "phonon",
    "phonons",
    "crystal",
    "lattice",
    "defect",
    "defects",
    "strain",
    "stress",
}

_ACRONYM_RE = re.compile(
    r"\b([A-Za-z][A-Za-z0-9\-]{2,22}(?:[\s\-]+[A-Za-z][A-Za-z0-9\-]{1,22}){1,4})\s*\(([A-Z][A-Za-z0-9\-]{1,7})\)"
)
_WORD_RE = re.compile(r"\b([a-z]{6,20})\b")
_BAD_DEF = re.compile(
    r"\b(archaic|obsolete|slang|dialect|surname|given name|plural of|past tense of|present participle of|alternative spelling of|alternative form of|british english|non-oxford|misspelling of|dated)\b",
    re.I,
)

POS_ZH = {
    "v": "v. · 顶刊动词",
    "adj": "adj. · 顶刊形容词",
    "adv": "adv. · 学术副词",
    "n": "n. · 学术名词",
}
DOM_POS_ZH = {
    "semi": "n. · 半导体前沿",
    "thermal": "n. · 热物理前沿",
    "eda": "n. · EDA/电路前沿",
    "ai": "n. · 科学计算AI",
    "academic": "学术进阶",
}


def today_cst() -> str:
    return dt.datetime.now(SH).date().isoformat()


def _now_iso() -> str:
    return dt.datetime.now(SH).replace(microsecond=0).isoformat()


def _http_get(url: str, timeout: float = 8.0) -> bytes:
    req = urllib.request.Request(
        url, headers={"User-Agent": UA, "Accept": "application/json, application/xml, text/xml, */*"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return read_limited(r, limit=3_000_000, seconds=12)


def _valid_store(value):
    from vocab import _valid_terms

    return isinstance(value, dict) and _valid_terms(value.get("items"))


def load_stream_store() -> dict:
    return load_json(
        STREAM_PATH,
        {"lastStreamDate": "", "lastStreamAt": "", "streamCycle": 0, "lastAdded": 0, "sources": [], "items": []},
        _valid_store,
        backup=STREAM_PATH.with_suffix(".bak.json"),
    )


def _save_stream_store(store: dict):
    if not stopping.is_set():
        commit_json(STREAM_PATH, store, _valid_store, backup=STREAM_PATH.with_suffix(".bak.json"))


def _existing_terms_lower() -> set[str]:
    terms: set[str] = set()
    for rows in (
        (json.loads(SEED_PATH.read_text("utf-8")) if SEED_PATH.exists() else []),
        load_stream_store().get("items", []),
    ):
        for r in rows:
            t = str(r.get("term", "")).strip().lower()
            if t:
                terms.add(t)
                base = re.sub(r"\s*\([^)]+\)\s*", "", t).strip()
                if base:
                    terms.add(base)
    return terms


def _clean_text(s: str) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    return " ".join(s.split()).strip()


def _clean_aps_html(raw_desc: str) -> str:
    # Strip the APS <p>Author(s): ...</p> paragraph completely before stripping remaining tags
    no_auth = re.sub(r"<p[^>]*>\s*Author\(s\):.*?</p>", " ", raw_desc or "", flags=re.I | re.S)
    txt = _clean_text(no_auth)
    txt = re.sub(
        r"^Author\(s\):.*?(?=(?:In this|We |Here|The |A |An |Recent|Achieving|Understanding|Developing|High-|Low-|Non|Polar|Widely|Bulk|Atomic|Thermal|Quantum))",
        "",
        txt,
        flags=re.I,
    )
    return txt.strip()


def _fetch_arxiv(domain: str, query: str, start: int = 0, max_results: int = 16) -> list[dict]:
    url = (
        "https://export.arxiv.org/api/query?"
        f"search_query={urllib.parse.quote(query, safe=':+()')}"
        f"&sortBy=submittedDate&sortOrder=descending&start={start}&max_results={max_results}"
    )
    # arXiv legacy APIs allow one connection and one request every three seconds.
    global _next_arxiv
    with _ARXIV_LOCK:
        if stopping.wait(max(0.0, _next_arxiv - time.monotonic())):
            raise InterruptedError("Service is stopping")
        _next_arxiv = time.monotonic() + 3.1
        raw = _http_get(url, timeout=9.0)
    root = ET.fromstring(raw)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    papers = []
    for entry in root.findall("a:entry", ns):
        title = _clean_text(entry.findtext("a:title", "", ns))
        summary = _clean_text(entry.findtext("a:summary", "", ns))
        link = _clean_text(entry.findtext("a:id", "", ns))
        pub = _clean_text(entry.findtext("a:published", "", ns))[:10]
        if title and summary:
            papers.append(
                {
                    "domain": domain,
                    "title": title,
                    "abstract": summary,
                    "url": link,
                    "source": f"arXiv · {domain.upper()}",
                    "published": pub,
                }
            )
    return papers


def _fetch_aps_rss(limit: int = 28) -> list[dict]:
    raw = _http_get(APS_RSS, timeout=9.0)
    root = ET.fromstring(raw)
    papers = []
    for item in root.iter():
        if item.tag.endswith("item"):
            title = ""
            desc = ""
            link = ""
            for ch in item:
                tag = ch.tag.split("}")[-1].lower()
                if tag == "title" and ch.text:
                    title = _clean_text(ch.text)
                elif tag == "description" and ch.text:
                    desc = _clean_aps_html(ch.text)
                elif tag == "link" and ch.text:
                    link = _clean_text(ch.text)
            if not title or len(desc) < 60 or desc.lower().startswith("author(s):"):
                continue
            blob = f"{title} {desc}"
            dom = (
                "thermal"
                if DOMAIN_CUES["thermal"].search(blob)
                else (
                    "semi"
                    if DOMAIN_CUES["semi"].search(blob)
                    else (
                        "eda"
                        if DOMAIN_CUES["eda"].search(blob)
                        else ("ai" if DOMAIN_CUES["ai"].search(blob) else "semi")
                    )
                )
            )
            papers.append(
                {
                    "domain": dom,
                    "title": title,
                    "abstract": desc,
                    "url": link,
                    "source": "APS Phys. Rev. Applied",
                    "published": "",
                }
            )
            if len(papers) >= limit:
                break
    return papers


_MATH = re.compile(r"\$[^$]{1,48}\$|\\\([^)]{1,48}\\\)")
_SENTENCE_BREAK = re.compile(r"(?<!\bFig\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bet al\.)(?<=[.!?])\s+(?=[A-Z])")


def _clean_inline_math(match):
    expr = match.group(0).strip("$")
    if expr.startswith(r"\("):
        expr = expr[2:-2]
    # Strip harmless formatting only. Reject equations rather than invent a paraphrase.
    expr = re.sub(r"\\(?:mathrm|text|operatorname)\{([A-Za-z0-9 ]+)\}", r"\1", expr)
    expr = re.sub(r"(?<=[A-Za-z])_\{?(\d+)\}?", r"\1", expr)
    expr = expr.replace(r"\mu", "μ").replace(r"\%", "%")
    return expr if re.fullmatch(r"[A-Za-z0-9μ%.,+ −-]+", expr) else match.group(0)


def _pick_clean_sentence(abstract: str, needle: str) -> str:
    """Choose an intact, readable sentence with an exact term and no formula fragments."""
    if not needle.strip():
        return ""
    pattern = re.compile(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", re.I)
    candidates = []
    for text in _SENTENCE_BREAK.split(abstract):
        s = _MATH.sub(_clean_inline_math, " ".join(text.split()))
        if not (45 <= len(s) <= 245 and s[-1] in ".!?" and 7 <= len(s.split()) <= 40):
            continue
        if not s[0].isupper() or not pattern.search(s):
            continue
        if any(token in s for token in ("$", "\\", "{", "}", "_", "^", "…", "...", "http", "Author(s):", "<unk>")):
            continue
        if s.count("(") != s.count(")") or re.search(r"\[\d+(?:[,-]\s*\d+)*\]", s):
            continue
        if re.match(r"^[A-Z][a-z]+,\s+and\s+[A-Z]", s):
            continue
        score = abs(len(s) - 122) + s.count(",") * 5 + s.count("(") * 4
        candidates.append((score, s))
    return min(candidates)[1] if candidates else ""


def _acronym_matches_phrase(phrase: str, abbr: str) -> str | None:
    """Trim leading prepositions/articles and verify initials match `abbr`."""
    raw_words = [w for w in re.split(r"[\s\-]+", phrase.strip()) if w]
    abbr_clean = re.sub(r"[^A-Za-z0-9]", "", abbr).upper()
    if abbr_clean in SKIP_ACRONYMS or len(abbr_clean) < 2 or len(abbr_clean) > 6 or len(raw_words) < 2:
        return None
    for start in range(len(raw_words)):
        sub = raw_words[start:]
        if len(sub) < 2 or len(sub) > 6:
            continue
        if sub[0].lower() in (
            "the",
            "a",
            "an",
            "of",
            "in",
            "on",
            "for",
            "with",
            "using",
            "and",
            "to",
            "by",
            "from",
            "our",
            "this",
            "these",
            "via",
            "into",
            "between",
        ):
            continue
        initials = "".join(w[0].upper() for w in sub if w[0].isalnum())
        initials_no_stop = "".join(
            w[0].upper()
            for w in sub
            if w.lower() not in ("of", "and", "in", "on", "for", "the", "to", "by", "with") and w[0].isalnum()
        )
        if initials == abbr_clean or initials_no_stop == abbr_clean:
            pat = r"[\s\-]+".join(re.escape(w) for w in sub)
            m = re.search(pat + r"$", phrase.strip(), flags=re.I)
            clean_phrase = m.group(0) if m else " ".join(sub)
            if 8 <= len(clean_phrase) <= 52 and not re.search(
                r"\b(figure|table|section|equation|university|institute|department|national|artificial intelligence|machine learning|deep learning|neural network)\b",
                clean_phrase,
                re.I,
            ):
                return clean_phrase
    return None


def _wiki_lookup(phrase: str) -> dict | None:
    """Fetch crisp standard Wikipedia summary and ensure returned article genuinely matches `phrase`."""
    slug = urllib.parse.quote(phrase.strip().replace(" ", "_"), safe="")
    url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}"
    try:
        data = json.loads(_http_get(url, timeout=5.5).decode("utf-8"))
        if data.get("type") != "standard":
            return None
        w_title = str(data.get("title", "")).strip()
        # Reject mismatched broad redirects (e.g. DDPG -> Reinforcement learning)
        p_tokens = {t for t in re.findall(r"[a-z]{4,}", phrase.lower())}
        t_tokens = {t for t in re.findall(r"[a-z]{4,}", w_title.lower())}
        if p_tokens and t_tokens and len(p_tokens & t_tokens) == 0:
            return None
        if len(p_tokens) >= 3 and len(p_tokens & t_tokens) < 2:
            return None

        extract = _clean_text(data.get("extract", ""))
        if len(extract) < 40:
            return None
        sents = re.split(r"(?<=[.!?])\s+", extract)
        meaning = sents[0]
        if len(meaning) < 90 and len(sents) > 1 and len(meaning) + len(sents[1]) <= 235:
            meaning = f"{meaning} {sents[1]}"
        if len(meaning) > 240:
            meaning = meaning[:236].rsplit(" ", 1)[0] + "…"
        return {
            "title": w_title,
            "meaning": meaning,
            "wikiUrl": data.get("content_urls", {}).get("desktop", {}).get("page", ""),
        }
    except Exception:
        return None


def _wiki_zh_titles(en_titles: list[str]) -> dict[str, str]:
    """Batch-fetch authoritative Simplified Chinese scientific titles via Wikipedia zh langlinks."""
    out: dict[str, str] = {}
    clean_titles = [t for t in dict.fromkeys(en_titles) if t]
    if not clean_titles:
        return out
    try:
        url = (
            "https://en.wikipedia.org/w/api.php?action=query&prop=langlinks&lllang=zh&redirects=1&format=json&titles="
            + urllib.parse.quote("|".join(clean_titles[:30]))
        )
        data = json.loads(_http_get(url, timeout=6.5).decode("utf-8"))
        pages = data.get("query", {}).get("pages", {})
        for p in pages.values():
            en_t = p.get("title", "")
            lls = p.get("langlinks") or []
            if en_t and lls and lls[0].get("*"):
                zh_t = str(lls[0]["*"]).split(" (")[0].split("（")[0].strip()
                if zh_t:
                    out[en_t.lower()] = zh_t
    except Exception:
        pass
    return out


def _youdao_zh_gloss(term: str) -> str:
    """Fetch authentic Chinese dictionary gloss from Youdao Suggest API (exact headword match)."""
    q = term.strip()
    if not q:
        return ""
    url = "https://dict.youdao.com/suggest?num=3&ver=3.0&doctype=json&cache=false&le=en&q=" + urllib.parse.quote(q)
    try:
        data = json.loads(_http_get(url, timeout=4.5).decode("utf-8"))
        entries = data.get("data", {}).get("entries") or []
        for ent in entries:
            if str(ent.get("entry", "")).strip().lower() == q.lower():
                exp = str(ent.get("explain", "")).strip()
                # Strip leading POS markers and long encyclopedic colons for a crisp Chinese pill
                exp = re.sub(r"^(?:adj|adv|vt|vi|v|n|prep|conj)\.\s*", "", exp, flags=re.I)
                exp = re.sub(r"<[^>]+>", "", exp)
                exp = re.split(r"[:：]", exp)[0].strip()
                parts = [p.strip() for p in re.split(r"[;；]", exp) if p.strip()]
                if parts:
                    gloss = parts[0]
                    if len(gloss) < 8 and len(parts) > 1 and len(gloss) + len(parts[1]) <= 22:
                        gloss = f"{gloss}；{parts[1]}"
                    return gloss[:28]
    except Exception:
        pass
    return ""


def _datamuse_lookup(word: str) -> dict | None:
    """Verify real academic headword, POS, definition, and exact corpus frequency per million."""
    url = f"https://api.datamuse.com/words?sp={urllib.parse.quote(word)}&md=dfp&max=1"
    try:
        rows = json.loads(_http_get(url, timeout=5.5).decode("utf-8"))
        if not rows or rows[0].get("word", "").lower() != word.lower():
            return None
        row = rows[0]
        tags = row.get("tags") or []
        defs = row.get("defs") or []
        if not defs:
            return None

        freq = None
        for tg in tags:
            if tg.startswith("f:"):
                try:
                    freq = float(tg[2:])
                except ValueError:
                    pass
        if freq is None or freq > 12.0 or freq < 0.008:
            return None

        chosen_pos = ""
        chosen_def = ""
        for raw_d in defs:
            parts = raw_d.split("\t", 1)
            if len(parts) != 2:
                continue
            p_tag, d_txt = parts[0].strip(), parts[1].strip()
            if p_tag not in ("v", "adj", "adv", "n"):
                continue
            if _BAD_DEF.search(d_txt) or len(d_txt) < 18:
                continue
            d_clean = re.sub(r"^\([^)]{1,36}\)\s*", "", d_txt).strip()
            if len(d_clean) < 16:
                continue
            if d_clean[0].islower():
                d_clean = d_clean[0].upper() + d_clean[1:]
            if not d_clean.endswith("."):
                d_clean += "."
            chosen_pos = p_tag
            chosen_def = d_clean[:220]
            if p_tag in ("v", "adj"):
                break
        if not chosen_def:
            return None

        if freq <= 0.65:
            level = 3
        elif freq <= 3.5:
            level = 2
        else:
            level = 1

        return {"word": word, "pos": chosen_pos, "meaning": chosen_def, "freq": round(freq, 3), "level": level}
    except Exception:
        return None


def _dict_ipa(word: str) -> str:
    try:
        rows = json.loads(
            _http_get(
                f"https://api.dictionaryapi.dev/api/v2/entries/en/{urllib.parse.quote(word)}", timeout=4.0
            ).decode("utf-8")
        )
        if isinstance(rows, list) and rows:
            ph = rows[0].get("phonetic") or ""
            if not ph:
                for p in rows[0].get("phonetics") or []:
                    if p.get("text"):
                        ph = p["text"]
                        break
            return ph[:36]
    except Exception:
        pass
    return ""


def _score_tech_level(term: str, meaning: str) -> int:
    blob = f"{term} {meaning}".lower()
    if any(
        k in blob
        for k in (
            "phonon",
            "polariton",
            "spintron",
            "ferroelectr",
            "brillouin",
            "thermoreflect",
            "equivariant",
            "variational",
            "interferometr",
            "magnetoresist",
            "piezoelectr",
            "metasurface",
            "superlattice",
            "anharmonic",
            "ballistic",
            "hydrodynamic",
            "skyrmion",
            "topological",
            "quantum",
            "exciton",
            "magnon",
            "plasmon",
            "non-equilibrium",
            "caloric",
            "bolometer",
            "neuromorphic",
            "photonic",
            "spectroscop",
            "tomograph",
            "decoherence",
            "superconduct",
            "dichalcogenide",
        )
    ):
        return 3
    if len(term.split()) >= 3 or "(" in term:
        return 2
    return 1


def stream_new_vocab(target_count: int = 18, min_level: int = 1, domains: list[str] | None = None) -> dict:
    """Pull fresh papers from arXiv + APS, extract verified tech & C1/C2 terms,
    attach Wikipedia ZH / Youdao authoritative Chinese glosses + local example
    translations, and append to data/vocab_stream.json.
    """
    if not _STREAM_LOCK.acquire(blocking=False):
        store = load_stream_store()
        return {"ok": False, "busy": True, "added": 0, "totalStreamed": len(store["items"])}

    try:
        store = load_stream_store()
        cycle = int(store.get("streamCycle") or 0)
        day = today_cst()
        # Daily harvest always starts at the newest results. Page only on a manual repeat.
        day_offset = (cycle % 5) * 14 if store.get("lastStreamDate") == day else 0
        existing = _existing_terms_lower()
        allowed_domains = set(domains) if domains else {"semi", "thermal", "eda", "ai", "academic"}

        # 1. Harvest fresh real papers concurrently
        papers: list[dict] = []
        active_sources: list[str] = []
        with FetchPool(max_workers=5) as ex:
            futs = {}
            for dom, q in ARXIV_QUERIES:
                if dom in allowed_domains or "academic" in allowed_domains:
                    futs[ex.submit(_fetch_arxiv, dom, q, day_offset, 14)] = f"arXiv {dom.upper()}"
            futs[ex.submit(_fetch_aps_rss, 28)] = "APS Phys. Rev. Applied"
            for fut, sname in futs.items():
                try:
                    rows = fut.result()
                    if rows:
                        papers.extend(rows)
                        active_sources.append(sname)
                except Exception:
                    logging.warning("Vocab stream source failed: %s", sname)

        if not papers:
            return {
                "ok": False,
                "error": "No paper feeds reachable",
                "added": 0,
                "totalStreamed": len(store["items"]),
            }

        # 2. Extract Channel A (Acronym-defined tech terms) & Channel B (Rare academic single words)
        tech_cands: dict[str, dict] = {}
        word_cands: dict[str, dict] = {}

        for p in papers:
            if stopping.is_set():
                raise InterruptedError("Service is stopping")
            abstract = p["abstract"]
            dom = p["domain"]
            if dom in allowed_domains:
                for m in _ACRONYM_RE.finditer(abstract):
                    phrase_raw, abbr = m.group(1), m.group(2)
                    clean_p = _acronym_matches_phrase(phrase_raw, abbr)
                    if not clean_p:
                        continue
                    low_p = clean_p.lower()
                    full_term = f"{clean_p} ({abbr})"
                    if low_p in existing or full_term.lower() in existing or low_p in tech_cands:
                        continue
                    ex_sent = _pick_clean_sentence(abstract, abbr) or _pick_clean_sentence(abstract, clean_p)
                    if not ex_sent:
                        continue
                    tech_cands[low_p] = {
                        "phrase": clean_p,
                        "term": full_term,
                        "domain": dom,
                        "example": ex_sent,
                        "source": p["source"],
                        "sourceUrl": p["url"],
                        "sourceTitle": p["title"][:500],
                    }

            if "academic" in allowed_domains or dom in allowed_domains:
                for m in _WORD_RE.finditer(abstract):
                    w = m.group(1)
                    if w in STOPWORDS or w in existing or w in word_cands:
                        continue
                    if w.endswith(("ings", "edly", "ness")) and len(w) > 10:
                        continue
                    ex_sent = _pick_clean_sentence(abstract, w)
                    if not ex_sent:
                        continue
                    word_cands[w] = {
                        "word": w,
                        "paperDomain": dom,
                        "example": ex_sent,
                        "source": p["source"],
                        "sourceUrl": p["url"],
                        "sourceTitle": p["title"][:500],
                    }

        # 3. Verify Channel A against Wikipedia REST in parallel
        tech_verified: list[dict] = []
        tech_quota = max(4, int(target_count * 0.42))
        with FetchPool(max_workers=3) as ex:
            futs = {ex.submit(_wiki_lookup, c["phrase"]): c for c in list(tech_cands.values())[:30]}
            for fut in as_completed(futs):
                c = futs[fut]
                wiki = fut.result()
                if not wiki:
                    continue
                lvl = _score_tech_level(c["term"], wiki["meaning"])
                if lvl < min_level:
                    continue
                tech_verified.append(
                    {
                        "term": c["term"],
                        "wikiTitle": wiki["title"],
                        "basePhrase": c["phrase"],
                        "domain": c["domain"],
                        "level": lvl,
                        "pos": DOM_POS_ZH.get(c["domain"], "n. · 科研前沿"),
                        "meaning": wiki["meaning"],
                        "example": c["example"],
                        "tip": f"paper: {c['source']} · {c['sourceTitle'][:68]}",
                        "streamed": True,
                        "addedDate": day,
                        "source": c["source"],
                        "sourceUrl": c["sourceUrl"],
                        "sourceTitle": c["sourceTitle"],
                    }
                )
                if len(tech_verified) >= tech_quota:
                    break

        # 4. Verify Channel B against Datamuse corpus frequency + definitions in parallel
        acad_verified: list[dict] = []
        acad_quota = max(6, target_count - len(tech_verified))
        # Balanced mix: medium-length high-impact academic verbs/adjs (7-12 chars) + deeper scientific words
        all_wc = list(word_cands.values())
        mid_wc = [c for c in all_wc if 7 <= len(c["word"]) <= 12][:40]
        long_wc = [c for c in all_wc if len(c["word"]) > 12][:22]
        probe_wc = mid_wc + long_wc
        with FetchPool(max_workers=5) as ex:
            futs = {ex.submit(_datamuse_lookup, c["word"]): c for c in probe_wc}
            for fut in as_completed(futs):
                c = futs[fut]
                dm = fut.result()
                if not dm or dm["level"] < min_level:
                    continue
                is_domain_noun = dm["pos"] == "n" and DOMAIN_CUES.get(c["paperDomain"], re.compile("$^")).search(
                    c["word"] + " " + dm["meaning"]
                )
                dom = c["paperDomain"] if (is_domain_noun and c["paperDomain"] in allowed_domains) else "academic"
                if dom not in allowed_domains:
                    continue
                acad_verified.append(
                    {
                        "term": dm["word"],
                        "basePhrase": dm["word"],
                        "domain": dom,
                        "level": dm["level"],
                        "pos": POS_ZH.get(dm["pos"], "学术进阶"),
                        "meaning": dm["meaning"],
                        "example": c["example"],
                        "freq": dm["freq"],
                        "tip": f"corpus freq: {dm['freq']}/M · {c['source']}",
                        "streamed": True,
                        "addedDate": day,
                        "source": c["source"],
                        "sourceUrl": c["sourceUrl"],
                        "sourceTitle": c["sourceTitle"],
                    }
                )

        # Prioritize academic verbs & adjectives first, then highest tier
        acad_verified.sort(
            key=lambda x: (0 if x["pos"].startswith(("v.", "adj.", "adv.")) else 1, -x["level"], x.get("freq", 9.0))
        )
        chosen = (tech_verified[:tech_quota] + acad_verified[:acad_quota])[:target_count]

        if chosen:
            # 5. Authoritative Chinese glosses: Wikipedia zh langlinks -> Youdao Dictionary -> offline NMT fallback
            wiki_titles = [it["wikiTitle"] for it in chosen if it.get("wikiTitle")]
            wiki_zh_map = _wiki_zh_titles(wiki_titles)

            youdao_map: dict[str, str] = {}
            with FetchPool(max_workers=5) as ex:
                y_futs = {}
                ipa_futs = {}
                for it in chosen:
                    wt = (it.get("wikiTitle") or "").lower()
                    if not wiki_zh_map.get(wt):
                        y_futs[ex.submit(_youdao_zh_gloss, it["basePhrase"])] = it["term"]
                    if " " not in it["term"] and "(" not in it["term"]:
                        ipa_futs[ex.submit(_dict_ipa, it["term"])] = it
                for fut in as_completed(y_futs):
                    val = fut.result()
                    if val:
                        youdao_map[y_futs[fut]] = val
                for fut in as_completed(ipa_futs):
                    ipa = fut.result()
                    if ipa:
                        it = ipa_futs[fut]
                        it["pos"] = f"{it['pos']} · {ipa}"

            # Local offline EN->ZH for paper examples & any gloss missed by Wikipedia/Youdao
            import translator

            fallback_terms = []
            fallback_idx = []
            for idx, it in enumerate(chosen):
                wt = (it.get("wikiTitle") or "").lower()
                zh_g = wiki_zh_map.get(wt) or youdao_map.get(it["term"]) or ""
                if zh_g:
                    it["zh"] = zh_g
                else:
                    fallback_idx.append(idx)
                    fallback_terms.append(it["basePhrase"])

            ex_texts = [it["example"] for it in chosen]
            tr_out = translator.translate_batch(fallback_terms + ex_texts, "en_zh")
            fn = len(fallback_terms)
            for k, idx in enumerate(fallback_idx):
                g = (tr_out[k] or "").replace("<unk>", "").strip("。.，, ")
                chosen[idx]["zh"] = g if translator.has_chinese(g) else ""
            for idx, it in enumerate(chosen):
                translated = (tr_out[fn + idx] or "").strip()
                it["exampleZh"] = translated if translator.has_chinese(translated) else ""
                it.pop("wikiTitle", None)
                it.pop("basePhrase", None)

            seen_now = {r["term"].lower() for r in store["items"]}
            added_items = []
            for it in chosen:
                if it["term"].lower() not in seen_now:
                    seen_now.add(it["term"].lower())
                    store["items"].append(it)
                    added_items.append(it)

            store["lastStreamDate"] = day
            store["lastStreamAt"] = _now_iso()
            store["streamCycle"] = cycle + 1
            store["lastAdded"] = len(added_items)
            store["sources"] = sorted(set(active_sources))
            _save_stream_store(store)
            logging.info(
                "Vocab stream added %s new terms (total streamed=%s)", len(added_items), len(store["items"])
            )
            return {
                "ok": True,
                "added": len(added_items),
                "totalStreamed": len(store["items"]),
                "sources": store["sources"],
                "sample": [(x["term"], x["domain"], f"L{x['level']}", x["zh"]) for x in added_items[:10]],
            }

        store["lastStreamDate"] = day
        store["lastStreamAt"] = _now_iso()
        store["streamCycle"] = cycle + 1
        store["lastAdded"] = 0
        store["sources"] = sorted(set(active_sources))
        _save_stream_store(store)
        return {"ok": True, "added": 0, "totalStreamed": len(store["items"]), "sources": store["sources"]}
    finally:
        _STREAM_LOCK.release()
