"""News ingestion, local editions and fast, cache-only snapshots."""

from __future__ import annotations

import datetime as dt
import hashlib
from html import unescape
import json
import logging
from pathlib import Path
import threading
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from network import FetchPool, stopping
from safe_io import atomic_json, atomic_text, read_text, retry_locked
import translator

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
INBOX = DATA / "inbox"
CACHE = DATA / "news.json"
LOCAL_BRIEFS = DATA / "local_briefs"
INTERVAL = 1800
SH = dt.timezone(dt.timedelta(hours=8))
LOCK = threading.Lock()
import_lock = threading.Lock()
_warm_lock = threading.Lock()
_warming = False
_warm_again = False
_next_warm = 0.0


def NOW():
    return dt.datetime.now(dt.timezone.utc)


def read(path, fallback):
    try:
        return json.loads(read_text(path))
    except FileNotFoundError:
        return fallback
    except (ValueError, OSError):
        logging.warning("Could not read %s", path.name)
        return fallback


def date(s):
    try:
        d = dt.datetime.fromisoformat(s)
        if d.tzinfo is not None:
            return d.astimezone(dt.timezone.utc)
    except (TypeError, ValueError, OverflowError):
        pass
    return dt.datetime.min.replace(tzinfo=dt.timezone.utc)


def fresh(item, max_hours=24):
    age = (NOW() - date(item.get("published"))).total_seconds()
    return -60 <= age < max_hours * 3600


def _supported(item):
    # Older caches may contain headlines that a country-specific feed labelled
    # English even though the source published only in a different script.
    return item.get("platform") != "trends" or translator.supported_trend_title(item.get("title", ""))


def islink(s):
    if not isinstance(s, str) or len(s) > 8192 or not s.startswith(("http://", "https://")):
        return False
    try:
        url = urlsplit(s)
        return bool(url.hostname and not url.username and not url.password)
    except ValueError:
        return False


def story_key(url):
    """Keep search parameters that identify posts. Strip only known trackers and fragments."""
    parts = urlsplit(unescape(url))
    args = sorted(
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith(("utm_", "spm", "fbclid", "gclid", "cmpid", "traffic_source"))
    )
    return urlunsplit(("", parts.netloc.lower(), parts.path.rstrip("/"), urlencode(args), ""))


def text(s, length=300):
    return " ".join(str(s or "").split())[:length]


def _localized(source: dict, dest: dict, fields: dict):
    """Keep supplied translations intact, with the same bounds as the original fields."""
    if source.get("lang") in ("zh", "en"):
        dest["lang"] = source["lang"]
    for key, limit in fields.items():
        for suffix in ("Zh", "En"):
            value = source.get(key + suffix)
            if isinstance(value, str) and value.strip():
                dest[key + suffix] = text(value, limit)


def clean_edition(doc):
    if not isinstance(doc, dict) or not all(k in doc for k in ("date", "asOf", "title", "overview", "stories")):
        raise ValueError("Incomplete edition")
    for key in ("stories", "words", "quiz"):
        if not isinstance(doc.get(key, []), list) or not all(isinstance(r, dict) for r in doc.get(key, [])):
            raise ValueError("Expected an array of objects")
    if not all(isinstance(doc[key], str) for key in ("date", "asOf", "title", "overview")):
        raise ValueError("Invalid edition fields")
    day = dt.date.fromisoformat(doc["date"])
    if day.isoformat() != doc["date"] or day > NOW().astimezone(SH).date():
        raise ValueError("Invalid publication day")
    if date(doc["asOf"]).year < 2020 or date(doc["asOf"]) > NOW() + dt.timedelta(minutes=5):
        raise ValueError("Invalid timestamp")
    edition = {
        "date": day.isoformat(),
        "asOf": doc["asOf"],
        "title": text(doc["title"], 160),
        "overview": text(doc["overview"], 3500),
        "stories": [],
        "words": [],
        "quiz": [],
    }
    _localized(doc, edition, {"title": 160, "overview": 3500})
    if "lang" not in edition:
        edition["lang"] = "zh" if translator.has_chinese(edition["title"]) else "en"
    seen = set()
    for item in doc["stories"][:100]:
        if not islink(item.get("url")) or not all(
            isinstance(item.get(k), str) and item[k].strip() for k in ("title", "source")
        ):
            continue
        row = {
            k: text(item.get(k), 1800 if k == "summary" else 350)
            for k in ("title", "summary", "location", "category", "source")
        }
        key = story_key(item["url"])
        if key in seen:
            continue
        seen.add(key)
        _localized(item, row, {"title": 350, "summary": 1800})
        row.setdefault("lang", "zh" if translator.has_chinese(row["title"]) else "en")
        platform = item.get("platform")
        if isinstance(platform, str) and 1 <= len(platform) <= 32 and platform.isascii() and platform.isalpha():
            row["platform"] = platform
        if item.get("sourceType") in ("social", "authoritative"):
            row["sourceType"] = item["sourceType"]
        row.update(
            url=item["url"],
            id="brief-" + hashlib.sha256(item["url"].encode()).hexdigest()[:16],
            published=item.get("published") if isinstance(item.get("published"), str) else None,
            level=item.get("level", "watch"),
            edition=True,
        )
        if row["level"] not in ("critical", "major", "watch"):
            row["level"] = "watch"
        if row["category"] not in (
            "Politics",
            "Conflict",
            "Society",
            "Health",
            "Technology",
            "Business",
            "Nature",
            "World",
        ):
            row["category"] = "World"
        for key, lim in [("lat", 90), ("lon", 180)]:
            v = item.get(key)
            row[key] = v if type(v) in (int, float) and abs(v) <= lim else None
        sources = item.get("sources")
        row["sources"] = [
            {"name": text(r.get("name"), 100) or urlsplit(r["url"]).hostname, "url": r["url"]}
            for r in (sources[:5] if isinstance(sources, list) else [])
            if isinstance(r, dict) and islink(r.get("url"))
        ]
        edition["stories"].append(row)
    for field, fields in [("words", ("term", "meaning", "example")), ("quiz", ("question", "answer"))]:
        for item in doc.get(field, [])[:60]:
            if all(isinstance(item.get(k), str) and item[k].strip() for k in fields):
                row = {k: text(item[k], 600) for k in fields}
                _localized(item, row, {k: 600 for k in fields if k != "term"})
                if field == "words" and isinstance(item.get("zh"), str):
                    row["zh"] = text(item["zh"], 200)
                row.setdefault("lang", "zh" if translator.has_chinese(row[fields[-1]]) else "en")
                edition[field].append(row)
    if not edition["stories"] or not edition["title"]:
        raise ValueError("Missing referenced stories")
    return edition


def import_edition(incoming):
    edition = clean_edition(incoming)
    with import_lock:
        path = DATA / ("brief-" + edition["date"] + ".json")
        try:
            previous = read_text(path)
        except FileNotFoundError:
            previous = ""
        if previous:
            # Preserve the previous edition before a same-date replacement. Avoid
            # rotating a malformed document over its last readable backup.
            old = json.loads(previous)
            if not isinstance(old, dict) or not isinstance(old.get("stories"), list):
                raise ValueError("Invalid saved edition")

            def questions(doc):
                return [(q.get("question"), q.get("answer")) for q in doc.get("quiz", [])]

            if questions(edition) != questions(old):
                encoded = json.dumps(questions(edition), ensure_ascii=False).encode()
                edition["quizKey"] = hashlib.sha256(encoded).hexdigest()[:12]
            elif old.get("quizKey"):
                edition["quizKey"] = old["quizKey"]
            if edition == old:
                return
            atomic_text(DATA / "backups" / (path.stem + ".previous.json"), previous)
        atomic_json(path, edition)


def check_inbox():
    changed = False
    for pattern in ("brief-????-??-??.json", "dispatch-????-??-??.json"):
        for path in INBOX.glob(pattern):
            try:
                if path.stat().st_size > 1_000_000:
                    continue
                import_edition(read(path, {}))
                retry_locked(path.replace, path.with_suffix(".imported"))
                changed = True
            except (OSError, ValueError, TypeError, KeyError):
                logging.warning("Cannot import %s", path.name)
    return changed


def archive():
    # An edited or imported issue always takes priority over the local digest.
    issues = {p.stem: p for p in LOCAL_BRIEFS.glob("????-??-??.json")}
    issues.update({p.stem[6:]: p for p in DATA.glob("brief-????-??-??.json")})
    return [
        edition
        for day in sorted(issues, reverse=True)[:14]
        if (edition := read(issues[day], None))
        and isinstance(edition, dict)
        and isinstance(edition.get("stories"), list)
    ]


def ensure_digest():
    """After 10:00 CST create an attributed reading list if there is no imported edition."""
    now = NOW().astimezone(SH)
    day = now.date().isoformat()
    path = LOCAL_BRIEFS / f"{day}.json"
    if now.hour < 10 or path.exists() or (DATA / f"brief-{day}.json").exists():
        return False
    cached = read(CACHE, {})
    pool = [
        r
        for r in cached.get("items", []) + cached.get("china", [])
        if fresh(r) and islink(r.get("url")) and r.get("title") and _supported(r)
    ]
    ranked = sorted(pool, key=lambda r: (r.get("level") == "critical", _hot_score(r, now)), reverse=True)
    picks, sources, titles = [], set(), set()
    for domestic in [None, True, False, True, False, True, False, None]:

        def eligible(row, domestic=domestic):
            cn = row.get("region") == "china" or bool(row.get("domesticSource"))
            return (
                (domestic is None or cn == domestic)
                and row.get("source") not in sources
                and row["title"] not in titles
            )

        selected = next((r for r in ranked if eligible(r)), None)
        if selected:
            sources.add(selected["source"])
            titles.add(selected["title"])
            picks.append({**selected, "edition": True})
    if len(picks) < 3:
        return False
    count = len(picks)
    local = {
        "date": day,
        "asOf": now.isoformat(timespec="seconds"),
        "title": "Today’s headlines",
        "titleZh": "今日热点速读",
        "overview": f"{count} stories selected from the last 24 hours. Open the source for the full context.",
        "overviewZh": f"从过去 24 小时的热点中选取 {count} 条，点击来源可查看原文。",
        "stories": picks,
        "generated": True,
        "words": [],
        "quiz": [],
    }
    with import_lock:
        atomic_json(path, local)
        for stale in sorted(LOCAL_BRIEFS.glob("????-??-??.json"))[:-14]:
            stale.unlink(missing_ok=True)
    return True


def warm_translations(publish, *, force=False):
    """Share cold starts. A new scan or brief during inference needs one more pass."""
    global _warming, _warm_again
    with _warm_lock:
        if stopping.is_set() or (not force and time.monotonic() < _next_warm):
            return
        if _warming:
            _warm_again |= force
            return
        _warming = True

    def run():
        global _next_warm, _warming, _warm_again
        while True:
            try:
                cached = read(CACHE, {})
                items = [r for r in cached.get("items", []) if _supported(r)]
                translator.enrich_snapshot(items, cached.get("china", []), archive())
            except Exception:
                logging.exception("Offline translation failed")
            with _warm_lock:
                again = _warm_again and not stopping.is_set()
                _warm_again = False
                if not again:
                    _next_warm = time.monotonic() + 120
                    _warming = False
            publish("news")
            if not again:
                return

    try:
        threading.Thread(target=run, name="news-translations", daemon=True).start()
    except RuntimeError:
        with _warm_lock:
            _warming = _warm_again = False
        raise


def _hot_score(item, now):
    level_pts = {"critical": 40, "major": 22, "watch": 12}.get(item.get("level"), 12)
    age_hours = max(0.0, (now - date(item.get("published"))).total_seconds() / 3600.0)
    recency_pts = max(0.0, 24.0 - age_hours) * 1.15
    social_pts = 22 if item.get("sourceType") == "social" else 0
    china_pts = 10 if item.get("region") == "china" else (5 if item.get("domesticSource") else 0)
    rank = item.get("hotRank")
    rank_pts = max(0, 14 - int(rank)) if isinstance(rank, int) and 1 <= rank <= 13 else 0
    edition_pts = 6 if item.get("edition") else 0
    return int(min(100, max(1, round(level_pts + recency_pts + social_pts + china_pts + rank_pts + edition_pts))))


def scan_interval(state):
    """Retry a connection-wide interruption sooner, then ease back to the regular cadence."""
    health = state.get("health") or []
    if health and sum(bool(s.get("ok")) for s in health) * 2 < len(health):
        streak = max(1, min(4, int(state.get("failedRounds") or 1)))
        return min(INTERVAL, 300 * 2 ** (streak - 1))
    return INTERVAL


def scan(publish, on_breaking):
    if not LOCK.acquire(blocking=False):
        return
    try:
        publish("scan", True)
        import china
        import feeds
        import social

        old = read(CACHE, {})
        with FetchPool(3) as pool:
            f_en = pool.submit(feeds.collect)
            f_cn = pool.submit(china.collect_china)
            f_soc = pool.submit(social.collect_social)

            en_auth, h_en = [], []
            cn_all, h_cn = [], []
            soc_en, soc_zh, h_soc = [], [], []
            try:
                en_auth, h_en = f_en.result()
            except Exception:
                logging.exception("Feed group en_auth failed")
            try:
                cn_all, h_cn = f_cn.result()
            except Exception:
                logging.exception("Feed group china failed")
            try:
                soc_en, soc_zh, h_soc = f_soc.result()
            except Exception:
                logging.exception("Feed group social failed")

        out = {"health": h_soc + h_cn + h_en}
        for key, fresh_batch in (("items", soc_en + en_auth), ("china", soc_zh + cn_all)):
            unique = {}
            for item in fresh_batch + old.get(key, []):
                if fresh(item) and islink(item.get("url", "")) and _supported(item):
                    unique.setdefault(item["id"], item)
            vals = list(unique.values())
            if key == "items":
                # Deduplicate authoritative wire duplicates while preserving distinct social platforms
                soc_vals = [x for x in vals if x.get("sourceType") == "social"]
                auth_vals = feeds.deduplicate([x for x in vals if x.get("sourceType") != "social"])
                vals = soc_vals + auth_vals
            out[key] = sorted(vals, key=lambda s: date(s["published"]), reverse=True)[:320]
        out["checked"] = NOW().isoformat()
        out["success"] = out["checked"] if any(h.get("ok") for h in out["health"]) else old.get("success")
        if scan_interval(out) < INTERVAL:
            out["failedRounds"] = min(4, int(old.get("failedRounds") or 0) + 1)
        last_seen = {
            r["name"]: r.get("lastSuccess") or (old.get("checked") if r.get("ok") else None)
            for r in old.get("health", [])
            if r.get("name")
        }
        for report in out["health"]:
            report["lastSuccess"] = out["checked"] if report.get("ok") else last_seen.get(report.get("name"))
        previous = {e["id"] for key in ("items", "china") for e in old.get(key, [])}
        new = [
            e
            for e in out["items"] + out["china"]
            if e["level"] == "critical" and e["id"] not in previous and fresh(e, 2)
        ]
        out["lastAlert"] = old.get("lastAlert")
        if stopping.is_set():
            return
        # A click on the first alert must already resolve the story on disk.
        atomic_json(CACHE, out)
        if new and previous:
            result = on_breaking(new)
            if result is not None:
                out["lastAlert"] = {"ok": result, "at": NOW().isoformat()}
                atomic_json(CACHE, out)
        ensure_digest()
        publish("news")
        warm_translations(publish, force=True)
        logging.info(
            "Scan %s global/social EN, %s China/social ZH (%s feeds)",
            len(out["items"]),
            len(out["china"]),
            len(out["health"]),
        )
    except Exception:
        logging.exception("Scan failed")
    finally:
        LOCK.release()
        publish("scan", False)


def snapshot():
    now = NOW()
    state = read(CACHE, {})
    raw_items = [
        dict(it) for it in state.get("items", []) if fresh(it) and islink(it.get("url")) and _supported(it)
    ]
    for item in raw_items:
        if item["url"].startswith("https://t.me/"):
            item.update(
                platform="telegram", source="Insider Paper" if "insiderpaper" in item["url"] else "Clash Report"
            )
        elif item.get("source") == "Lemmy Tech":
            item["platform"] = "lemmy"
        elif "news.google.com/" in item["url"]:
            item["coverage"] = True
            item.setdefault("via", "Google News")
    seen_cn_urls = set()
    raw_china = []
    for it in state.pop("china", []):
        if not fresh(it):
            continue
        if not islink(it.get("url")):
            continue
        u = story_key(it["url"])
        if u in seen_cn_urls:
            continue
        seen_cn_urls.add(u)
        raw_china.append(dict(it))

    editions = archive()
    # Sharing the original feed ID in the snapshot keeps a bookmark consistent
    # across Explore and Brief, without rewriting archived issues or saved IDs.
    indices = {
        "zh": {story_key(i["url"]): i for i in raw_china},
        "en": {story_key(i["url"]): i for i in raw_items},
    }
    for ed in editions[:2]:
        if ed.get("generated"):
            continue
        for item in ed["stories"]:
            if not fresh(item):
                continue
            bucket = raw_china if item.get("lang") == "zh" else raw_items
            target = story_key(item["url"])
            index = indices["zh" if item.get("lang") == "zh" else "en"]
            matched = index.get(target)
            is_cn = "china" in (item.get("location", "") + " " + item.get("title", "")).lower() or item.get(
                "source"
            ) in ("China News Service", "China Daily", "Xinhua China", "CGTN China")
            if matched:
                item["relatedId"] = matched["id"]
                if matched.get("platform"):
                    item.setdefault("platform", matched["platform"])
                matched.update(sources=item.get("sources", []), edition=True)
                if item.get("summary"):
                    matched["summary"] = item["summary"]
                    for key in ("summaryZh", "summaryEn"):
                        matched.pop(key, None)
                        if item.get(key):
                            matched[key] = item[key]
                if item["title"] == matched["title"]:
                    for key in ("titleZh", "titleEn"):
                        if item.get(key):
                            matched[key] = item[key]
                if is_cn:
                    matched["region"] = "china"
                if matched.get("lat") is None and item.get("lat") is not None:
                    matched.update(lat=item["lat"], lon=item["lon"], location=item["location"])
            else:
                story = dict(item)
                story.setdefault("lang", "en")
                story.setdefault("region", "china" if is_cn else "global")
                bucket.append(story)
                index[target] = story

    for it in raw_items:
        it.setdefault("lang", "en")
        it.setdefault("sourceType", "authoritative")
        it.setdefault("platform", "usgs" if it.get("source") == "USGS" else "official")
        if "region" not in it:
            loc = (it.get("location") or "") + " " + (it.get("title") or "") + " " + (it.get("source") or "")
            it["region"] = (
                "china"
                if any(
                    k in loc.lower()
                    for k in (
                        "china",
                        "beijing",
                        "shanghai",
                        "sichuan",
                        "anhui",
                        "hong kong",
                        "taiwan",
                        "shenzhen",
                        "guangdong",
                        "xinhua",
                        "cgtn",
                        "scmp",
                    )
                )
                else "global"
            )
        it["hotScore"] = _hot_score(it, now)
    for it in raw_china:
        it.setdefault("lang", "zh")
        it.setdefault("region", "china")
        it.setdefault("category", "Society")
        it.setdefault("level", "major")
        it.setdefault("location", "China")
        it.setdefault("domesticSource", True)
        if "sourceType" not in it:
            it["sourceType"] = (
                "social"
                if it.get("source")
                in ("Baidu Hot", "Toutiao Hot", "Douyin", "Weibo", "Zhihu", "Bilibili", "Kuaishou", "Tieba")
                else "authoritative"
            )
        if "platform" not in it:
            it["platform"] = (
                "baidu"
                if it.get("source") == "Baidu Hot"
                else ("toutiao" if it.get("source") == "Toutiao Hot" else "official")
            )
        it["hotScore"] = _hot_score(it, now)

    all_merged = raw_items + raw_china
    social_count = sum(1 for x in all_merged if x.get("sourceType") == "social")
    auth_count = len(all_merged) - social_count
    state["items"] = raw_items
    state["chinaItems"] = raw_china
    state["chinaCount"] = len(raw_china)
    state["socialCount"] = social_count
    state["authCount"] = auth_count
    pending = translator.enrich_snapshot(raw_items, raw_china, editions, cache_only=True)
    state.update(
        editions=editions,
        scanning=LOCK.locked(),
        translationsPending=pending,
        now=now.isoformat(),
        interval=scan_interval(state),
    )
    return state
