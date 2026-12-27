"""Streaming & Dynamically-Configured Research Vocabulary Engine for ZhangLingo.

Combines:
1. Hand-curated foundation lexicon (data/research_vocab.json, 250 3-tier terms)
2. Continuously growing daily live paper stream (data/vocab_stream.json from arXiv + APS)
3. Full Dynamic Difficulty Configuration:
   - auto (smart per-domain & overall escalation as you strike off familiar words)
   - balanced / hard (L2-L3) / extreme (L3 frontier) / custom (user L1/L2/L3 weights)
   - configurable dailySize (6–24), enabledDomains, preferFresh paper terms,
     and automatic daily streaming toggle + batch size + minimum harvest tier.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from functools import wraps
import logging
from pathlib import Path
import random
import threading

from safe_io import InvalidStore, commit_json, load_json

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
LEXICON_PATH = DATA / "research_vocab.json"
STREAM_PATH = DATA / "vocab_stream.json"
PROGRESS_PATH = DATA / "vocab_progress.json"
SH = dt.timezone(dt.timedelta(hours=8))

DOMAINS = (
    ("semi", "Semiconductor", "半导体工艺/器件"),
    ("thermal", "Thermophysics", "热物理/传热"),
    ("eda", "EDA & Circuit", "EDA/电路设计"),
    ("ai", "AI & Computing", "AI/计算方法"),
    ("academic", "Academic CET-6+", "科研写作/六级+"),
)
ALL_DOMAIN_KEYS = [d[0] for d in DOMAINS]
BASE_DOMAIN_RATIO = {"semi": 0.18, "thermal": 0.20, "eda": 0.16, "ai": 0.16, "academic": 0.30}

RANK_META = {
    1: ("L1 · 核心热身", "L1 · Core Warmup", {1: 0.35, 2: 0.45, 3: 0.20}),
    2: ("L2 · 硕博进阶", "L2 · PhD Research", {1: 0.15, 2: 0.50, 3: 0.35}),
    3: ("L3 · 顶刊攻坚", "L3 · Top-Journal", {1: 0.0, 2: 0.35, 3: 0.65}),
    4: ("L4 · 深水前沿", "L4 · Frontier C2", {1: 0.0, 2: 0.15, 3: 0.85}),
}

DEFAULT_CONFIG = {
    "dailySize": 12,
    "difficultyMode": "auto",  # auto | balanced | hard | extreme | custom
    "customWeights": {"1": 10, "2": 45, "3": 45},
    "enabledDomains": list(ALL_DOMAIN_KEYS),
    "autoStream": True,
    "streamBatchSize": 18,
    "streamMinLevel": 2,
    "preferFresh": True,
}

_AUTO_STREAM_LOCK = threading.Lock()
_PROGRESS_LOCK = threading.RLock()


def _transaction(fn):
    """Serialize the whole local read/modify/write, never network harvesting."""

    @wraps(fn)
    def run(*args, **kwargs):
        with _PROGRESS_LOCK:
            return fn(*args, **kwargs)

    return run


def _valid_terms(items):
    return isinstance(items, list) and all(
        isinstance(row, dict)
        and isinstance(row.get("term"), str)
        and row["term"].strip()
        and row.get("domain") in ALL_DOMAIN_KEYS
        and row.get("level") in (1, 2, 3)
        for row in items
    )


def _now_iso() -> str:
    return dt.datetime.now(SH).replace(microsecond=0).isoformat()


def today_cst() -> str:
    return dt.datetime.now(SH).date().isoformat()


def _load_stream_meta() -> tuple[list[dict], dict]:
    store = load_json(
        STREAM_PATH,
        {"items": []},
        lambda d: isinstance(d, dict) and _valid_terms(d.get("items")),
        backup=STREAM_PATH.with_suffix(".bak.json"),
    )
    items = store["items"]
    return items, {
        "lastStreamDate": store.get("lastStreamDate") or "",
        "lastStreamAt": store.get("lastStreamAt") or "",
        "streamCycle": int(store.get("streamCycle") or 0),
        "lastAdded": int(store.get("lastAdded") or 0),
        "sources": list(store.get("sources") or []),
        "totalStreamed": len(items),
    }


def _load_lexicon() -> tuple[list[dict], dict]:
    """Load merged foundation + live-streamed lexicon (newest streamed items preserved)."""
    seed = load_json(LEXICON_PATH, None, _valid_terms)
    if not seed:
        raise InvalidStore("Research vocabulary unavailable")

    streamed, stream_meta = _load_stream_meta()
    merged: list[dict] = []
    seen: set[str] = set()

    for source, is_streamed in ((seed, False), (streamed, True)):
        for entry in source:
            key = entry["term"].strip().casefold()
            if key not in seen:
                seen.add(key)
                merged.append({**entry, "streamed": is_streamed})

    stream_meta["totalStreamed"] = sum(1 for x in merged if x.get("streamed"))
    stream_meta["todayStreamed"] = sum(1 for x in merged if x.get("streamed") and x.get("addedDate") == today_cst())
    return merged, stream_meta


def _normalize_config(raw_cfg: dict | None, legacy_mode: str = "auto") -> dict:
    cfg = dict(DEFAULT_CONFIG)
    cfg["customWeights"] = dict(DEFAULT_CONFIG["customWeights"])
    cfg["enabledDomains"] = list(DEFAULT_CONFIG["enabledDomains"])

    if legacy_mode in ("auto", "balanced", "hard", "extreme", "custom"):
        cfg["difficultyMode"] = legacy_mode
    if isinstance(raw_cfg, dict):
        if "dailySize" in raw_cfg:
            try:
                sz = int(raw_cfg["dailySize"])
                cfg["dailySize"] = max(6, min(24, sz))
            except (TypeError, ValueError):
                pass
        if raw_cfg.get("difficultyMode") in ("auto", "balanced", "hard", "extreme", "custom"):
            cfg["difficultyMode"] = raw_cfg["difficultyMode"]
        if isinstance(raw_cfg.get("customWeights"), dict):
            cw = raw_cfg["customWeights"]
            parsed = {}
            for k in ("1", "2", "3"):
                try:
                    parsed[k] = max(0, min(100, int(cw.get(k, cfg["customWeights"][k]))))
                except (TypeError, ValueError):
                    parsed[k] = cfg["customWeights"][k]
            if sum(parsed.values()) <= 0:
                parsed = {"1": 10, "2": 45, "3": 45}
            cfg["customWeights"] = parsed
        if isinstance(raw_cfg.get("enabledDomains"), list):
            valid = [d for d in raw_cfg["enabledDomains"] if d in ALL_DOMAIN_KEYS]
            if valid:
                cfg["enabledDomains"] = list(dict.fromkeys(valid))
        if "autoStream" in raw_cfg:
            cfg["autoStream"] = bool(raw_cfg["autoStream"])
        if "preferFresh" in raw_cfg:
            cfg["preferFresh"] = bool(raw_cfg["preferFresh"])
        if "streamBatchSize" in raw_cfg:
            try:
                cfg["streamBatchSize"] = max(8, min(36, int(raw_cfg["streamBatchSize"])))
            except (TypeError, ValueError):
                pass
        if "streamMinLevel" in raw_cfg:
            try:
                cfg["streamMinLevel"] = max(1, min(3, int(raw_cfg["streamMinLevel"])))
            except (TypeError, ValueError):
                pass
    return cfg


def _valid_progress(data):
    return (
        isinstance(data, dict)
        and isinstance(data.get("mastered"), list)
        and isinstance(data.get("masteredLog", {}), dict)
        and isinstance(data.get("dailyTerms", []), list)
        and all(isinstance(t, str) for t in data["mastered"] + data.get("dailyTerms", []))
    )


def load_progress() -> dict:
    base = {
        "mastered": [],
        "masteredLog": {},
        "difficultyMode": "auto",
        "config": dict(DEFAULT_CONFIG),
        "batchOffset": 0,
        "batchDate": "",
        "dailyTerms": [],
        "refillNonce": 0,
    }
    loaded = load_json(PROGRESS_PATH, {}, _valid_progress, backup=PROGRESS_PATH.with_suffix(".bak.json"))
    base.update(loaded)
    base["config"] = _normalize_config(loaded.get("config"), str(base.get("difficultyMode", "auto")))
    base["difficultyMode"] = base["config"]["difficultyMode"]
    return base


def save_progress(prog: dict):
    commit_json(PROGRESS_PATH, prog, _valid_progress, backup=PROGRESS_PATH.with_suffix(".bak.json"))


def _domain_quotas(cfg: dict) -> dict[str, int]:
    total = int(cfg.get("dailySize", 12))
    enabled = cfg.get("enabledDomains") or list(ALL_DOMAIN_KEYS)
    r_sum = sum(BASE_DOMAIN_RATIO.get(d, 0.2) for d in enabled) or 1.0
    quotas = {}
    used = 0
    for d in enabled:
        q = max(1, int(round(total * BASE_DOMAIN_RATIO.get(d, 0.2) / r_sum)))
        quotas[d] = q
        used += q
    # Adjust rounding delta cleanly
    order = sorted(enabled, key=lambda d: -BASE_DOMAIN_RATIO.get(d, 0.2))
    idx = 0
    while used < total:
        quotas[order[idx % len(order)]] += 1
        used += 1
        idx += 1
    idx = len(order) - 1
    while used > total:
        d = order[idx % len(order)]
        if quotas[d] > 1:
            quotas[d] -= 1
            used -= 1
        idx -= 1
        if idx < -len(order) * 3:
            break
    return quotas


def _compute_profile(lexicon: list[dict], prog: dict) -> dict:
    mastered_set = set(prog.get("mastered") or [])
    cfg = prog["config"]
    mode = cfg["difficultyMode"]
    day = today_cst()
    log = prog.get("masteredLog") or {}

    by_level = {1: {"total": 0, "mastered": 0}, 2: {"total": 0, "mastered": 0}, 3: {"total": 0, "mastered": 0}}
    by_domain: dict[str, dict] = {}
    for k, en, zh in DOMAINS:
        by_domain[k] = {
            "key": k,
            "en": en,
            "zh": zh,
            "total": 0,
            "mastered": 0,
            "t1Total": 0,
            "t1Mastered": 0,
            "t2Total": 0,
            "t2Mastered": 0,
            "t3Total": 0,
            "t3Mastered": 0,
        }

    total_m = 0
    for w in lexicon:
        lvl = int(w.get("level") or 2)
        dom = w.get("domain")
        is_m = w["term"] in mastered_set
        by_level[lvl]["total"] += 1
        if is_m:
            by_level[lvl]["mastered"] += 1
            total_m += 1
        if dom in by_domain:
            bd = by_domain[dom]
            bd["total"] += 1
            bd[f"t{lvl}Total"] += 1
            if is_m:
                bd["mastered"] += 1
                bd[f"t{lvl}Mastered"] += 1

    t1_rate = by_level[1]["mastered"] / max(1, by_level[1]["total"])
    t2_rate = by_level[2]["mastered"] / max(1, by_level[2]["total"])

    if mode == "hard":
        rank = 3
        label_zh = "顶刊攻坚 (L2–L3)"
        label_en = "Hardcore (L2–L3)"
        base_weights = {1: 0.0, 2: 0.25, 3: 0.75}
        next_zh = "已锁定高难配置：完全跳过基础词，优先输出 L2/L3 科研与论文词"
        next_en = "Hardcore config active: skipping L1, serving 75% L3 + 25% L2"
    elif mode == "extreme":
        rank = 4
        label_zh = "前沿术语 (仅 L3)"
        label_en = "Frontier · L3 only"
        base_weights = {1: 0.0, 2: 0.0, 3: 1.0}
        next_zh = "只选 L3 前沿术语和高阶学术词"
        next_en = "Extreme frontier mode: prioritizing L3 top-journal & C2 terms"
    elif mode == "balanced":
        rank = 2
        label_zh = "均衡精读 (2:5:3)"
        label_en = "Balanced (20/50/30)"
        base_weights = {1: 0.20, 2: 0.50, 3: 0.30}
        next_zh = "固定均衡配比：L1 20% · L2 50% · L3 30%"
        next_en = "Fixed balanced mix: 20% L1 · 50% L2 · 30% L3"
    elif mode == "custom":
        cw = cfg["customWeights"]
        s = float(cw["1"] + cw["2"] + cw["3"]) or 100.0
        base_weights = {1: cw["1"] / s, 2: cw["2"] / s, 3: cw["3"] / s}
        p1, p2, p3 = round(base_weights[1] * 100), round(base_weights[2] * 100), round(base_weights[3] * 100)
        rank = 4 if p3 >= 70 else (3 if p1 <= 5 else (2 if p2 >= 40 else 1))
        label_zh = f"自定义权重 ({p1}/{p2}/{p3})"
        label_en = f"Custom ({p1}/{p2}/{p3})"
        next_zh = f"当前按自定义难度配比推送：L1 {p1}% · L2 {p2}% · L3 {p3}%"
        next_en = f"Custom tier mix active: L1 {p1}% · L2 {p2}% · L3 {p3}%"
    else:
        if total_m >= 65 or t2_rate >= 0.45:
            rank = 4
            next_zh = "已自动进入最高推送档位，优先输出顶刊前沿与 C2 稀缺词"
            next_en = "Top adaptive tier unlocked — serving frontier & C2 terms"
        elif total_m >= 30 or t1_rate >= 0.45:
            rank = 3
            need = max(1, 65 - total_m)
            next_zh = f"已自动跳过 L1 基础词；再划掉 {need} 词升级至 L4 深水前沿"
            next_en = f"L1 skipped · strike {need} more to unlock L4 Frontier"
        elif total_m >= 10 or t1_rate >= 0.20:
            rank = 2
            need = max(1, 30 - total_m)
            next_zh = f"已自动抬高 L2/L3 比例；再划掉 {need} 词升级至 L3 顶刊攻坚"
            next_en = f"Higher L2/L3 mix active · strike {need} more for L3 Top-Journal"
        else:
            rank = 1
            need = max(1, 10 - total_m)
            next_zh = f"划掉你已熟记的词，再划掉 {need} 词将自动升级至 L2 硕博进阶"
            next_en = f"Strike off familiar terms · {need} more to escalate to L2 PhD"
        label_zh, label_en, base_weights = RANK_META[rank]

    domain_weights: dict[str, dict[int, float]] = {}
    for k, bd in by_domain.items():
        w = dict(base_weights)
        d_t1_rate = bd["t1Mastered"] / max(1, bd["t1Total"])
        d_t2_rate = bd["t2Mastered"] / max(1, bd["t2Total"])
        if mode == "auto":
            if bd["t1Mastered"] >= 3 or d_t1_rate >= 0.35:
                w[3] += w[1] * 0.7
                w[2] += w[1] * 0.3
                w[1] = 0.0
            if bd["t2Mastered"] >= 4 or d_t2_rate >= 0.35:
                shift = w[2] * 0.55
                w[2] -= shift
                w[3] += shift
        s = sum(w.values()) or 1.0
        domain_weights[k] = {lvl: round(val / s, 3) for lvl, val in w.items()}
        bd["focusTier"] = 3 if domain_weights[k][3] >= 0.55 else (2 if domain_weights[k][1] <= 0.15 else 1)

    today_cleared = sum(
        1
        for term, meta in log.items()
        if term in mastered_set and isinstance(meta, dict) and meta.get("day") == day
    )
    unmastered_total = max(0, len(lexicon) - total_m)

    return {
        "rank": rank,
        "mode": mode,
        "labelZh": label_zh,
        "labelEn": label_en,
        "nextHintZh": next_zh,
        "nextHintEn": next_en,
        "weights": base_weights,
        "domainWeights": domain_weights,
        "byLevel": {str(k): v for k, v in by_level.items()},
        "byDomain": by_domain,
        "todayCleared": today_cleared,
        "unmasteredTotal": unmastered_total,
    }


def _weighted_pick_from_pool(
    pool: list[dict],
    count: int,
    weights: dict[int, float],
    seed_key: str,
    exclude: set[str],
    prefer_fresh: bool = True,
) -> list[dict]:
    """Pick `count` unmastered items following adaptive level weights, prioritizing fresh streamed terms."""
    rng = random.Random(int(hashlib.sha256(seed_key.encode()).hexdigest()[:12], 16))
    buckets: dict[int, list[dict]] = {1: [], 2: [], 3: []}
    for w in pool:
        if w["term"] not in exclude:
            buckets[int(w.get("level") or 2)].append(w)

    for lvl, b in buckets.items():
        if prefer_fresh:
            recent = (dt.date.fromisoformat(today_cst()) - dt.timedelta(days=6)).isoformat()
            fresh = [x for x in b if (x.get("addedDate") or "") >= recent]
            older = [x for x in b if (x.get("addedDate") or "") < recent]
            rng.shuffle(fresh)
            rng.shuffle(older)
            # Keep fresh streamed terms near the top (pop() pulls from tail!)
            fresh.sort(key=lambda x: x.get("addedDate") or "")
            buckets[lvl] = older + fresh
        else:
            rng.shuffle(b)

    picked: list[dict] = []
    for _ in range(count):
        avail = [lvl for lvl in (3, 2, 1) if buckets[lvl] and weights.get(lvl, 0) > 0]
        if not avail:
            break
        w_sum = sum(weights.get(lvl, 0.0) for lvl in avail)
        if w_sum > 0:
            r = rng.random() * w_sum
            chosen_lvl = avail[0]
            acc = 0.0
            for lvl in avail:
                acc += weights.get(lvl, 0.0)
                if r <= acc:
                    chosen_lvl = lvl
                    break
        else:
            chosen_lvl = avail[0]
        picked.append(buckets[chosen_lvl].pop())
    return picked


def _build_adaptive_pack(
    lexicon: list[dict],
    profile: dict,
    cfg: dict,
    mastered_set: set[str],
    day: str,
    offset: int,
    nonce: int = 0,
    avoid: set[str] | None = None,
) -> list[str]:
    quotas = _domain_quotas(cfg)
    target_total = sum(quotas.values())
    prefer_fresh = bool(cfg.get("preferFresh", True))
    by_domain: dict[str, list[dict]] = {d[0]: [] for d in DOMAINS}
    for row in lexicon:
        dom = row.get("domain")
        if dom in by_domain:
            by_domain[dom].append(row)

    exclude = set(mastered_set) | (set(avoid) if avoid else set())
    selected: list[dict] = []
    for dom, quota in quotas.items():
        dw = profile["domainWeights"].get(dom, profile["weights"])
        picks = _weighted_pick_from_pool(
            by_domain.get(dom, []),
            quota,
            dw,
            f"{day}:{dom}:off{offset}:n{nonce}:v3",
            exclude,
            prefer_fresh=prefer_fresh,
        )
        for item in picks:
            exclude.add(item["term"])
            selected.append(item)

    if len(selected) < target_total:
        enabled_pool = [w for w in lexicon if w.get("domain") in quotas]
        need = target_total - len(selected)
        extra = _weighted_pick_from_pool(
            enabled_pool,
            need,
            profile["weights"],
            f"{day}:fill:off{offset}:n{nonce}",
            exclude,
            prefer_fresh=prefer_fresh,
        )
        for item in extra:
            exclude.add(item["term"])
            selected.append(item)

    if len(selected) < target_total and avoid:
        enabled_pool = [w for w in lexicon if w.get("domain") in quotas]
        need = target_total - len(selected)
        extra = _weighted_pick_from_pool(
            enabled_pool,
            need,
            profile["weights"],
            f"{day}:relax:off{offset}:n{nonce}",
            set(mastered_set) | {x["term"] for x in selected},
            prefer_fresh=prefer_fresh,
        )
        selected.extend(extra)

    # A short pack is honest when a domain is exhausted. Do not silently re-add
    # mastered items, disabled fields or levels the user explicitly set to zero.
    return [x["term"] for x in selected]


def _resolve_daily(lexicon: list[dict], prog: dict, profile: dict) -> tuple[list[dict], bool]:
    day = today_cst()
    cfg = prog["config"]
    eligible = {
        w["term"]
        for w in lexicon
        if w["domain"] in cfg["enabledDomains"]
        and (cfg["difficultyMode"] == "auto" or profile["weights"].get(w["level"], 0) > 0)
    }
    changed = False
    by_term = {w["term"]: w for w in lexicon}
    mastered_set = set(prog.get("mastered") or [])

    if prog.get("batchDate") != day:
        prog["batchDate"] = day
        prog["batchOffset"] = 0
        prog["refillNonce"] = 0
        prog["dailyTerms"] = _build_adaptive_pack(
            lexicon, profile, cfg, mastered_set, day, 0, 0, avoid=set(prog["dailyTerms"])
        )
        changed = True
    else:
        valid_terms = list(dict.fromkeys(t for t in prog["dailyTerms"] if t in eligible))
        if valid_terms != prog["dailyTerms"] or (not valid_terms and eligible - mastered_set):
            prog["dailyTerms"] = _build_adaptive_pack(
                lexicon,
                profile,
                cfg,
                mastered_set,
                day,
                int(prog.get("batchOffset") or 0),
                int(prog.get("refillNonce") or 0),
            )
            changed = True

    resolved = [by_term[t] for t in prog["dailyTerms"] if t in by_term]
    return resolved, changed


def _format_response(lexicon: list[dict], stream_meta: dict, prog: dict, extra: dict | None = None) -> dict:
    profile = _compute_profile(lexicon, prog)
    daily, changed = _resolve_daily(lexicon, prog, profile)
    if changed:
        save_progress(prog)
    mastered = list(dict.fromkeys(prog.get("mastered") or []))
    mastered_set = set(mastered)
    daily_cleared = sum(1 for w in daily if w["term"] in mastered_set)
    avg_lvl = round(sum(w.get("level", 2) for w in daily) / max(1, len(daily)), 2)

    out = {
        "date": prog.get("batchDate") or today_cst(),
        "batchIndex": int(prog.get("batchOffset") or 0) + 1,
        "daily": daily,
        "all": lexicon,
        "mastered": mastered,
        "domains": [{"key": k, "en": en, "zh": zh} for k, en, zh in DOMAINS],
        "totalCount": len(lexicon),
        "seedCount": sum(1 for w in lexicon if not w.get("streamed")),
        "streamedCount": stream_meta.get("totalStreamed", 0),
        "masteredCount": sum(1 for w in lexicon if w["term"] in mastered_set),
        "dailyCleared": daily_cleared,
        "todayCleared": profile["todayCleared"],
        "difficultyMode": prog["config"]["difficultyMode"],
        "config": prog["config"],
        "stream": stream_meta,
        "avgDailyLevel": avg_lvl,
        "profile": {
            "rank": profile["rank"],
            "mode": profile["mode"],
            "labelZh": profile["labelZh"],
            "labelEn": profile["labelEn"],
            "nextHintZh": profile["nextHintZh"],
            "nextHintEn": profile["nextHintEn"],
            "byLevel": profile["byLevel"],
            "byDomain": profile["byDomain"],
            "weights": {str(k): round(v * 100) for k, v in profile["weights"].items()},
        },
    }
    if extra:
        out.update(extra)
    return out


@_transaction
def get_vocab_state() -> dict:
    lexicon, stream_meta = _load_lexicon()
    prog = load_progress()
    return _format_response(lexicon, stream_meta, prog)


@_transaction
def toggle_mastered(term: str, value: bool | None = None) -> dict:
    lexicon, stream_meta = _load_lexicon()
    by_term = {w["term"]: w for w in lexicon}
    prog = load_progress()
    if term not in by_term and term not in prog["mastered"]:
        raise ValueError("Unknown research term")
    before_rank = _compute_profile(lexicon, prog)["rank"]

    cur = set(prog.get("mastered") or [])
    log = dict(prog.get("masteredLog") or {})
    target = (term not in cur) if value is None else bool(value)

    if target == (term in cur):
        return _format_response(lexicon, stream_meta, prog, {"rankUp": False})
    if target:
        cur.add(term)
        item = by_term.get(term)
        log[term] = {
            "at": _now_iso(),
            "day": today_cst(),
            "domain": item["domain"] if item else "",
            "level": int(item.get("level", 2)) if item else 2,
        }
    else:
        cur.discard(term)
        log.pop(term, None)

    prog["mastered"] = sorted(cur)
    prog["masteredLog"] = log
    save_progress(prog)

    after_rank = _compute_profile(lexicon, prog)["rank"]
    return _format_response(lexicon, stream_meta, prog, {"rankUp": after_rank > before_rank})


@_transaction
def refill_cleared() -> dict:
    lexicon, stream_meta = _load_lexicon()
    by_domain: dict[str, list[dict]] = {d[0]: [] for d in DOMAINS}
    for row in lexicon:
        if row.get("domain") in by_domain:
            by_domain[row["domain"]].append(row)

    prog = load_progress()
    cfg = prog["config"]
    profile = _compute_profile(lexicon, prog)
    daily, _ = _resolve_daily(lexicon, prog, profile)

    mastered_set = set(prog.get("mastered") or [])
    nonce = int(prog.get("refillNonce") or 0) + 1
    prog["refillNonce"] = nonce
    day = prog.get("batchDate") or today_cst()
    offset = int(prog.get("batchOffset") or 0)

    keep_terms = {w["term"] for w in daily if w["term"] not in mastered_set}
    exclude = set(mastered_set) | keep_terms | {w["term"] for w in daily}

    new_daily_terms: list[str] = []
    replaced = 0
    for idx, w in enumerate(daily):
        if w["term"] not in mastered_set:
            new_daily_terms.append(w["term"])
            continue
        dom = w.get("domain", "academic")
        dw = profile["domainWeights"].get(dom, profile["weights"])
        struck_lvl = int(w.get("level") or 1)
        boosted = dict(dw)
        if struck_lvl == 1:
            boosted[3] = boosted.get(3, 0.3) + boosted.get(1, 0.2) * 0.5
            boosted[2] = boosted.get(2, 0.4) + boosted.get(1, 0.2) * 0.5
            boosted[1] = 0.0
        elif struck_lvl >= 2:
            boosted[3] = boosted.get(3, 0.5) + 0.35
            boosted[1] = 0.0

        if cfg["difficultyMode"] in ("custom", "extreme"):
            boosted = {level: weight for level, weight in boosted.items() if dw[level]}
            if not sum(boosted.values()):
                boosted = dw
        picks = _weighted_pick_from_pool(
            by_domain.get(dom, []),
            1,
            boosted,
            f"{day}:refill:{dom}:{offset}:{nonce}:{idx}",
            exclude,
            prefer_fresh=bool(cfg.get("preferFresh", True)),
        )
        if not picks:
            picks = _weighted_pick_from_pool(
                [w for w in lexicon if w.get("domain") in cfg["enabledDomains"]],
                1,
                boosted,
                f"{day}:refill_any:{offset}:{nonce}:{idx}",
                exclude,
                prefer_fresh=bool(cfg.get("preferFresh", True)),
            )
        if picks:
            new_term = picks[0]["term"]
            exclude.add(new_term)
            new_daily_terms.append(new_term)
            replaced += 1
        else:
            new_daily_terms.append(w["term"])

    prog["dailyTerms"] = new_daily_terms
    save_progress(prog)
    return _format_response(lexicon, stream_meta, prog, {"replacedCount": replaced})


@_transaction
def next_batch() -> dict:
    lexicon, stream_meta = _load_lexicon()
    prog = load_progress()
    cfg = prog["config"]
    day = today_cst()
    prev_terms = set(prog.get("dailyTerms") or [])
    if prog.get("batchDate") != day:
        prog["batchDate"] = day
        prog["batchOffset"] = 0
        prog["refillNonce"] = 0
    else:
        prog["batchOffset"] = int(prog.get("batchOffset") or 0) + 1
    profile = _compute_profile(lexicon, prog)
    mastered_set = set(prog.get("mastered") or [])
    prog["dailyTerms"] = _build_adaptive_pack(
        lexicon,
        profile,
        cfg,
        mastered_set,
        day,
        int(prog["batchOffset"]),
        int(prog.get("refillNonce") or 0),
        avoid=prev_terms,
    )
    save_progress(prog)
    return _format_response(lexicon, stream_meta, prog)


def _validate_config_patch(patch: dict) -> None:
    """Validate explicit API input strictly. Loading older saved settings remains forgiving."""
    if not isinstance(patch, dict) or set(patch) - DEFAULT_CONFIG.keys():
        raise ValueError("Unknown word settings")
    if patch.get("difficultyMode", "auto") not in ("auto", "balanced", "hard", "extreme", "custom"):
        raise ValueError("Invalid difficulty")
    domains = patch.get("enabledDomains", list(ALL_DOMAIN_KEYS))
    if not isinstance(domains, list) or not domains or any(d not in ALL_DOMAIN_KEYS for d in domains):
        raise ValueError("Invalid subjects")
    for key, low, high in (("dailySize", 6, 24), ("streamBatchSize", 8, 36), ("streamMinLevel", 1, 3)):
        if key in patch and (type(patch[key]) is not int or not low <= patch[key] <= high):
            raise ValueError(f"Invalid {key}")
    for key in ("autoStream", "preferFresh"):
        if key in patch and not isinstance(patch[key], bool):
            raise ValueError(f"Invalid {key}")
    if "customWeights" in patch:
        weights = patch["customWeights"]
        if (
            not isinstance(weights, dict)
            or set(weights) != {"1", "2", "3"}
            or not all(type(w) is int and 0 <= w <= 100 for w in weights.values())
            or not any(weights.values())
        ):
            raise ValueError("Invalid level weights")


@_transaction
def update_config(patch: dict) -> dict:
    """Keep the active study set stable when only the paper fetch policy changes."""
    _validate_config_patch(patch)
    lexicon, stream_meta = _load_lexicon()
    prog = load_progress()
    old = prog["config"]
    cfg = _normalize_config({**old, **patch})
    if old == cfg:
        return _format_response(lexicon, stream_meta, prog)
    prog["config"] = cfg
    prog["difficultyMode"] = cfg["difficultyMode"]
    pack_keys = {"difficultyMode", "dailySize", "enabledDomains", "preferFresh"}
    if cfg["difficultyMode"] == "custom":
        pack_keys.add("customWeights")
    if any(cfg[key] != old[key] for key in pack_keys) and prog.get("batchDate") == today_cst():
        prog["refillNonce"] = int(prog.get("refillNonce") or 0) + 1
        prog["dailyTerms"] = _build_adaptive_pack(
            lexicon,
            _compute_profile(lexicon, prog),
            cfg,
            set(prog.get("mastered") or []),
            prog["batchDate"],
            int(prog.get("batchOffset") or 0),
            prog["refillNonce"],
        )
    save_progress(prog)
    return _format_response(lexicon, stream_meta, prog)


def _minimum_level(cfg: dict) -> int:
    floor = {"hard": 2, "extreme": 3}.get(cfg["difficultyMode"], 1)
    return max(floor, cfg["streamMinLevel"])


def set_mode(mode: str) -> dict:
    return update_config({"difficultyMode": mode})


def stream_and_refresh(count: int | None = None) -> dict:
    """Trigger live arXiv/APS streaming harvest, then refresh Today's Pack to weave in newly arrived terms."""
    import vocab_stream

    prog = load_progress()
    cfg = prog["config"]
    target = int(count) if count else int(cfg.get("streamBatchSize", 18))
    min_lvl = _minimum_level(cfg)

    res = vocab_stream.stream_new_vocab(
        target_count=max(8, min(36, target)),
        min_level=min_lvl,
        domains=cfg.get("enabledDomains"),
    )

    return _apply_stream(res)


@_transaction
def _apply_stream(res):
    # Another UI action may have changed progress while the network was busy.
    lexicon, stream_meta = _load_lexicon()
    prog = load_progress()
    if res.get("added", 0) > 0:
        day = today_cst()
        prog["batchDate"] = day
        prog["refillNonce"] = int(prog.get("refillNonce") or 0) + 1
        profile = _compute_profile(lexicon, prog)
        mastered_set = set(prog.get("mastered") or [])
        prog["dailyTerms"] = _build_adaptive_pack(
            lexicon,
            profile,
            prog["config"],
            mastered_set,
            day,
            int(prog.get("batchOffset") or 0),
            int(prog["refillNonce"]),
        )
        save_progress(prog)
    return _format_response(lexicon, stream_meta, prog, {"streamResult": res})


def maybe_auto_stream():
    """Called periodically by server background loop: pulls fresh daily paper terms once per Beijing day."""
    if not _AUTO_STREAM_LOCK.acquire(blocking=False):
        return
    try:
        prog = load_progress()
        cfg = prog["config"]
        if not cfg.get("autoStream", True):
            return
        _, stream_meta = _load_lexicon()
        if stream_meta.get("lastStreamDate") == today_cst() and stream_meta.get("totalStreamed", 0) > 0:
            return
        import vocab_stream

        min_lvl = _minimum_level(cfg)
        return vocab_stream.stream_new_vocab(
            target_count=int(cfg.get("streamBatchSize", 18)),
            min_level=min_lvl,
            domains=cfg.get("enabledDomains"),
        )
    except Exception:
        logging.exception("Background daily vocab stream failed")
    finally:
        _AUTO_STREAM_LOCK.release()
