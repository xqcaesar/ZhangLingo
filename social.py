"""Multi-platform domestic & global social pulse collector for ZhangLingo.
Standard library only. Fetches live trending & breaking social stories across:
- China Social: Douyin (抖音), Weibo (微博), Zhihu (知乎), Bilibili (B站), Kuaishou (快手), Tieba (贴吧)
- Global Social: X/Twitter Flash & Viral, TikTok Viral, Bluesky, Mastodon, Hacker News,
  Reddit Viral, YouTube Viral, Lemmy, Japan Viral (SoraNews24), Google Trends (US/UK/IN/AU).
"""

from __future__ import annotations

from network import FetchPool, backoff, read_limited, error_label
from translator import supported_trend_title
from concurrent.futures import wait
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from hashlib import blake2s
from html import unescape
import json
import re
import ssl
from urllib.parse import quote
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

import china as cn_mod
import feeds as en_mod

_CTX = ssl.create_default_context()
_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)
_TIMEOUT = 6
_DEADLINE = 12
_MAX_BYTES = 1_200_000
_MAX_AGE = timedelta(hours=24)

_ZH_AD_SKIP = re.compile(
    r"广告|推广|优惠券|抽奖|领红包|双十一|618|买一送一|限时特惠|拼多多砍价|"
    r"三兴三旺|人民群众的美好愿望|庆祝2026的每一个时刻|新年贺词|美好愿景|暖心瞬间|砥砺前行|高质量发展|谱写新篇章"
)
_EN_TECH = re.compile(
    r"\b(?:AI|OpenAI|Anthropic|Claude|GPT|Gemini|DeepSeek|LLM|chip|GPU|NVIDIA|Apple|Google|Meta|"
    r"Microsoft|Tesla|SpaceX|Linux|GitHub|cyber\w*|hack\w*|breach|software|app|robot|quantum|coding|startup|crypto|bitcoin|tech)\b",
    re.I,
)
_EN_BIZ = re.compile(
    r"\b(?:market|stock|tariff|economy|inflation|bank|Fed|billion|million|IPO|CEO|layoff|trade|oil|gold|price|retail|deal)\b",
    re.I,
)
_EN_CONFLICT = re.compile(
    r"\b(?:war|strike|airstrike|missile|drone|troops|military|army|navy|warship|Hezbollah|Hamas|Iran|Ukraine|Russia|Gaza|Israel|Cuba|combat|ceasefire|attack)\b",
    re.I,
)
_EN_POLITICS = re.compile(
    r"\b(?:Trump|Biden|Vance|Rubio|Congress|Senate|White House|president|prime minister|election|government|ban|law|court|passport|sanction|protest|policy|parliament|DOJ|Epstein)\b",
    re.I,
)
_EN_NATURE = re.compile(
    r"\b(?:earthquake|tsunami|storm|hurricane|typhoon|wildfire|flood|volcano|snow|blizzard|climate|El Niño|weather|heatwave)\b",
    re.I,
)
_EN_HEALTH = re.compile(
    r"\b(?:health|virus|outbreak|vaccine|hospital|cancer|disease|flu|WHO|FDA|medical|protein|drug|recall)\b",
    re.I,
)
_EN_CRITICAL = re.compile(
    r"\b(?:BREAKING|FLASH|mass shooting|killed|death toll|state of emergency|tsunami warning|combat operations|cyberattack|earthquake|explosion|evacuat)\b",
    re.I,
)
_EN_MAJOR = re.compile(
    r"\b(?:JUST IN|NEW:|alert|warn|ban|struck|attack|strike|outage|shut(?:s)? down|crisis|boycott|leak|arrest|surge|crash|warship|protest)\b",
    re.I,
)

_ZH_TECH = re.compile(
    r"AI|人工智能|大模型|DeepSeek|OpenAI|Anthropic|芯片|内存|显卡|华为|小米|苹果|字节|腾讯|阿里|手机|电脑|开源|科技|航天|卫星|机器人|新能源|汽车|智驾|程序|代码"
)
_ZH_BIZ = re.compile(
    r"股市|A股|美股|黄金|油价|房价|消费|经济|民企|央行|降息|关税|补贴|涨价|降价|倒闭|裁员|麦当劳|蜜雪|胖东来|营收|融资|银行|金融|市场"
)
_ZH_CONFLICT = re.compile(r"战争|冲突|空袭|导弹|袭击|军演|开火|停火|俄乌|以军|伊朗|美军|打击|击落|军舰|核潜艇|武装")
_ZH_POLITICS = re.compile(r"外交|总统|政府|部门|新规|政策|法案|通报|立案|被查|制裁|反制|选举|大会|官方|放假|安排")
_ZH_NATURE = re.compile(r"地震|台风|暴雨|暴雪|寒潮|高温|洪水|山火|污染|气候|溶洞|预警|气象|强降雨")
_ZH_HEALTH = re.compile(r"流感|病毒|医院|医生|健康|癌症|疫苗|食品安全|急救|骨折|肋骨|中毒|确诊")


def _get(url: str, headers: dict | None = None) -> bytes:
    h = {"User-Agent": _UA, "Accept": "application/json, text/xml, text/html, */*"}
    if headers:
        h.update(headers)
    req = Request(url, headers=h)
    with urlopen(req, timeout=_TIMEOUT, context=_CTX) as resp:
        return read_limited(resp, _MAX_BYTES)


def _clean(text: str) -> str:
    text = re.sub(r"<[^>]{1,2000}>", " ", text or "")
    text = (
        unescape(unescape(text))
        .replace("\u200b", "")
        .replace("\u200c", "")
        .replace("\u200d", "")
        .replace("\u2060", "")
        .replace("\ufeff", "")
    )
    return " ".join(text.split()).strip()


def _parse_dt(raw: str | None) -> datetime | None:
    if not raw:
        return None
    raw = raw.strip()
    try:
        d = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return d.astimezone(UTC) if d.tzinfo else d.replace(tzinfo=UTC)
    except ValueError:
        pass
    try:
        d = parsedate_to_datetime(raw)
        return d.astimezone(UTC) if d.tzinfo else d.replace(tzinfo=UTC)
    except (TypeError, ValueError, OverflowError):
        return None


def _classify_en(title: str, default_cat: str = "Society"):
    cat = default_cat
    for name, pat in (
        ("Conflict", _EN_CONFLICT),
        ("Nature", _EN_NATURE),
        ("Health", _EN_HEALTH),
        ("Technology", _EN_TECH),
        ("Business", _EN_BIZ),
        ("Politics", _EN_POLITICS),
    ):
        if pat.search(title):
            cat = name
            break
    level = "critical" if _EN_CRITICAL.search(title) else ("major" if _EN_MAJOR.search(title) else "watch")
    return cat, level


def _classify_zh(title: str, default_cat: str = "Society"):
    cat = default_cat
    for name, pat in (
        ("Conflict", _ZH_CONFLICT),
        ("Nature", _ZH_NATURE),
        ("Health", _ZH_HEALTH),
        ("Technology", _ZH_TECH),
        ("Business", _ZH_BIZ),
        ("Politics", _ZH_POLITICS),
    ):
        if pat.search(title):
            cat = name
            break
    level = "critical" if cn_mod._CRITICAL.search(title) else ("major" if cn_mod._MAJOR.search(title) else "watch")
    return cat, level


_EXTRA_LOCS = (
    ("Canadian", "Canada", 56.13, -106.35),
    ("Canada", "Canada", 56.13, -106.35),
    ("Arizona", "Arizona, US", 34.05, -111.09),
    ("Texas", "Texas, US", 31.97, -99.90),
    ("California", "California, US", 36.78, -119.42),
    ("New York", "New York, US", 40.71, -74.01),
    ("Times Square", "New York, US", 40.76, -73.99),
    ("Maldives", "Maldives", 3.20, 73.22),
    ("Israeli", "Israel", 31.77, 35.21),
    ("Hezbollah", "Lebanon", 33.85, 35.86),
    ("Iranian", "Iran", 35.69, 51.39),
    ("British", "United Kingdom", 51.51, -0.13),
    ("UK ", "United Kingdom", 51.51, -0.13),
    ("Japanese", "Japan", 35.68, 139.69),
    ("Korean", "South Korea", 37.57, 126.98),
    ("Australian", "Australia", -33.87, 151.21),
    ("French", "France", 48.86, 2.35),
    ("German", "Germany", 52.52, 13.40),
    ("Russian", "Russia", 55.75, 37.61),
    ("American", "United States", 38.90, -77.04),
)


def _locate_en(title: str, fallback=None):
    loc, lat, lon = en_mod._location(title)
    if lat is not None:
        return loc, lat, lon
    low = title.lower()
    for kw, label, la, lo in _EXTRA_LOCS:
        if re.search(r"(?<!\w)" + re.escape(kw.strip().lower()) + r"(?!\w)", low):
            return label, la, lo
    if fallback:
        return fallback
    return "Global", None, None


def _make_item(
    *,
    platform: str,
    source: str,
    title: str,
    summary: str,
    url: str,
    published: datetime,
    lang: str,
    region: str,
    category: str,
    level: str,
    location: str,
    lat: float | None,
    lon: float | None,
    hot_rank: int | None = None,
    engagement: str = "",
) -> dict:
    item = {
        "id": "soc-" + blake2s(f"{platform}:{url}:{title[:48]}".encode(), digest_size=8).hexdigest(),
        "title": title[:220],
        "summary": summary[:280],
        "url": url,
        "source": source,
        "platform": platform,
        "sourceType": "social",
        "published": published.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "category": category,
        "level": level,
        "location": location,
        "lat": lat,
        "lon": lon,
        "lang": lang,
        "region": region,
        "domesticSource": region == "china",
    }
    if (
        platform in {"douyin", "weibo", "zhihu", "bilibili", "tieba", "kuaishou", "bluesky", "mastodon"}
        or source == "X Trends"
    ):
        item["observed"] = True
    if hot_rank is not None:
        item["hotRank"] = hot_rank
    if engagement:
        item["engagement"] = engagement
    return item


def _engagement_en(text: str) -> str:
    m = re.fullmatch(r"([\d,.]+)\s*(万)?\s*热度", text)
    if not m:
        return ""
    n = float(m[1].replace(",", "")) * (10000 if m[2] else 1)
    return f"{n:,.0f} popularity"


def _fmt_wan(num) -> str:
    try:
        n = int(num)
    except (TypeError, ValueError):
        return ""
    if n >= 10000:
        return f"{n / 10000:.1f}万热度"
    if n > 0:
        return f"{n:,}热度"
    return ""


# ==================== CHINA SOCIAL PLATFORMS ====================


def _fetch_douyin(now: datetime) -> list[dict]:
    url = "https://aweme.snssdk.com/aweme/v1/hot/search/list/?device_platform=webapp&aid=6383"
    doc = json.loads(_get(url, {"Referer": "https://www.douyin.com/"}).decode("utf-8", "replace"))
    words = doc.get("data", {}).get("word_list") or doc.get("word_list") or []
    out = []
    for idx, row in enumerate(words[:18], start=1):
        word = _clean(row.get("word") or "")
        if not word or len(word) < 4 or _ZH_AD_SKIP.search(word):
            continue
        hot_val = row.get("hot_value")
        eng = _fmt_wan(hot_val)
        cat, level = _classify_zh(word)
        if idx <= 4 and level == "watch":
            level = "major"
        loc, lat, lon, is_cn = cn_mod._locate_zh(word, "China", "Douyin")
        if lat is None:
            loc, lat, lon, is_cn = "China", 35.0, 105.0, True
        link = f"https://www.douyin.com/search/{quote(word)}"
        summary = f"抖音热榜第 {idx} 位" + (f" · {eng}" if eng else "") + "，全网实时热议中。"
        item = _make_item(
            platform="douyin",
            source="Douyin",
            title=word,
            summary=summary,
            url=link,
            published=now,
            lang="zh",
            region="china" if is_cn else "global",
            category=cat,
            level=level,
            location=loc,
            lat=lat,
            lon=lon,
            hot_rank=idx,
            engagement=eng,
        )
        item["summaryEn"] = f"Trending #{idx} on Douyin" + (f" · {_engagement_en(eng)}" if eng else "")
        out.append(item)
        if len(out) >= 14:
            break
    return out


def _fetch_weibo(now: datetime) -> list[dict]:
    url = "https://weibo.com/ajax/side/hotSearch"
    doc = json.loads(_get(url, {"Referer": "https://weibo.com/"}).decode("utf-8", "replace"))
    rows = doc.get("data", {}).get("realtime") or []
    out = []
    rank = 0
    for row in rows[:32]:
        if row.get("is_ad") or row.get("ad_channel") or row.get("is_gov"):
            continue
        word = _clean(row.get("note") or row.get("word") or "")
        if not word or len(word) < 4 or _ZH_AD_SKIP.search(word):
            continue
        rank += 1
        eng = _fmt_wan(row.get("num"))
        cat, level = _classify_zh(word)
        if rank <= 4 and level == "watch":
            level = "major"
        loc, lat, lon, is_cn = cn_mod._locate_zh(word, "China", "Weibo")
        if lat is None:
            loc, lat, lon, is_cn = "China", 35.0, 105.0, True
        link = f"https://s.weibo.com/weibo?q={quote('#' + word + '#')}"
        tag = row.get("label_name") or ""
        summary = f"微博热搜第 {rank} 位" + (f" [{tag}]" if tag else "") + (f" · {eng}" if eng else "")
        item = _make_item(
            platform="weibo",
            source="Weibo",
            title=word,
            summary=summary,
            url=link,
            published=now,
            lang="zh",
            region="china" if is_cn else "global",
            category=cat,
            level=level,
            location=loc,
            lat=lat,
            lon=lon,
            hot_rank=rank,
            engagement=eng,
        )
        item["summaryEn"] = (
            f"Trending #{rank} on Weibo Hot Search" + (f" · {_engagement_en(eng)}" if eng else "") + "."
        )
        out.append(item)
        if len(out) >= 13:
            break
    return out


def _fetch_zhihu(now: datetime) -> list[dict]:
    url = "https://api.zhihu.com/topstory/hot-lists/total?limit=20"
    doc = json.loads(_get(url).decode("utf-8", "replace"))
    out = []
    for idx, row in enumerate(doc.get("data", [])[:18], start=1):
        target = row.get("target") or {}
        title = _clean(target.get("title") or "")
        if not title or len(title) < 6 or _ZH_AD_SKIP.search(title):
            continue
        excerpt = _clean(target.get("excerpt") or "")
        eng = _clean(row.get("detail_text") or "")
        qid = target.get("id")
        link = f"https://www.zhihu.com/question/{qid}" if qid else f"https://www.zhihu.com/search?q={quote(title)}"
        cat, level = _classify_zh(title)
        if idx <= 3 and level == "watch":
            level = "major"
        loc, lat, lon, is_cn = cn_mod._locate_zh(title, "China", "Zhihu")
        if lat is None:
            loc, lat, lon, is_cn = "China", 35.0, 105.0, True
        summary = excerpt[:220] if excerpt else f"知乎热榜第 {idx} 位" + (f" · {eng}" if eng else "")
        out.append(
            _make_item(
                platform="zhihu",
                source="Zhihu",
                title=title,
                summary=summary,
                url=link,
                published=now,
                lang="zh",
                region="china" if is_cn else "global",
                category=cat,
                level=level,
                location=loc,
                lat=lat,
                lon=lon,
                hot_rank=idx,
                engagement=eng,
            )
        )
        if len(out) >= 12:
            break
    return out


def _fetch_bilibili(now: datetime) -> list[dict]:
    url = "https://s.search.bilibili.com/main/hotword"
    doc = json.loads(_get(url, {"Referer": "https://www.bilibili.com/"}).decode("utf-8", "replace"))
    out = []
    for idx, row in enumerate(doc.get("list", [])[:14], start=1):
        title = _clean(row.get("show_name") or row.get("keyword") or "")
        if not title or len(title) < 4 or _ZH_AD_SKIP.search(title):
            continue
        cat, level = _classify_zh(title, default_cat="Society")
        loc, lat, lon, is_cn = cn_mod._locate_zh(title, "China", "Bilibili")
        if lat is None:
            loc, lat, lon, is_cn = "China", 35.0, 105.0, True
        link = f"https://search.bilibili.com/all?keyword={quote(row.get('keyword') or title)}"
        summary = f"B站实时热搜第 {idx} 位 · 热门视频与 UP 主热议话题。"
        item = _make_item(
            platform="bilibili",
            source="Bilibili",
            title=title,
            summary=summary,
            url=link,
            published=now,
            lang="zh",
            region="china" if is_cn else "global",
            category=cat,
            level=level,
            location=loc,
            lat=lat,
            lon=lon,
            hot_rank=idx,
        )
        item["summaryEn"] = f"Trending #{idx} on Bilibili — popular video & creator discussion."
        out.append(item)
        if len(out) >= 8:
            break
    return out


def _fetch_tieba(now: datetime) -> list[dict]:
    url = "https://tieba.baidu.com/hottopic/browse/topicList"
    doc = json.loads(_get(url).decode("utf-8", "replace"))
    rows = doc.get("data", {}).get("bang_topic", {}).get("topic_list") or []
    out = []
    for idx, row in enumerate(rows[:10], start=1):
        title = _clean(row.get("topic_name") or "")
        if not title or len(title) < 4 or _ZH_AD_SKIP.search(title):
            continue
        desc = _clean(row.get("topic_desc") or "")
        eng = _fmt_wan(row.get("discuss_num"))
        link = unescape(row.get("topic_url") or "") or f"https://tieba.baidu.com/f/search/res?qw={quote(title)}"
        cat, level = _classify_zh(title)
        loc, lat, lon, is_cn = cn_mod._locate_zh(title, "China", "Tieba")
        if lat is None:
            loc, lat, lon, is_cn = "China", 35.0, 105.0, True
        summary = desc[:200] if desc else f"百度贴吧热议第 {idx} 位" + (f" · {eng}" if eng else "")
        out.append(
            _make_item(
                platform="tieba",
                source="Tieba",
                title=title,
                summary=summary,
                url=link,
                published=now,
                lang="zh",
                region="china" if is_cn else "global",
                category=cat,
                level=level,
                location=loc,
                lat=lat,
                lon=lon,
                hot_rank=idx,
                engagement=eng,
            )
        )
        if len(out) >= 6:
            break
    return out


def _fetch_kuaishou(now: datetime) -> list[dict]:
    url = "https://uapis.cn/api/v1/misc/hotboard?type=kuaishou"
    doc = json.loads(_get(url).decode("utf-8", "replace"))
    out = []
    for idx, row in enumerate(doc.get("list", [])[:10], start=1):
        title = _clean(row.get("title") or "")
        link = (row.get("url") or "").strip()
        if not title or len(title) < 5 or not link.startswith("http") or _ZH_AD_SKIP.search(title):
            continue
        eng = _clean(str(row.get("hot_value") or ""))
        cat, level = _classify_zh(title)
        loc, lat, lon, is_cn = cn_mod._locate_zh(title, "China", "Kuaishou")
        if lat is None:
            loc, lat, lon, is_cn = "China", 35.0, 105.0, True
        summary = f"快手热榜第 {idx} 位" + (f" · 热度 {eng}" if eng else "")
        out.append(
            _make_item(
                platform="kuaishou",
                source="Kuaishou",
                title=title,
                summary=summary,
                url=link,
                published=now,
                lang="zh",
                region="china" if is_cn else "global",
                category=cat,
                level=level,
                location=loc,
                lat=lat,
                lon=lon,
                hot_rank=idx,
                engagement=eng,
            )
        )
        if len(out) >= 6:
            break
    return out


# ==================== GLOBAL SOCIAL PLATFORMS ====================


def _fetch_telegram_wire(channel: str, source_name: str, now: datetime) -> list[dict]:
    """Real-time breaking social wires (X/Telegram OSINT & Flash desks) with strict 24h filter."""
    html = _get(f"https://t.me/s/{channel}").decode("utf-8", "replace")
    # Split by message wrapper to reliably pair text + timestamp + post URL
    blocks = re.split(r'(?=<div class="tgme_widget_message_wrap)', html)
    out = []
    for block in blocks[-18:]:
        m_id = re.search(r'data-post="([^"]+)"', block)
        m_dt = re.search(r'datetime="([^"]+)"', block)
        m_txt = re.search(r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', block, re.S)
        if not (m_id and m_dt and m_txt):
            continue
        stamp = _parse_dt(m_dt.group(1))
        if not stamp or not (now - _MAX_AGE <= stamp <= now + timedelta(minutes=5)):
            continue
        raw_text = _clean(m_txt.group(1))
        # Strip channel promos / handles / trailing "Follow"
        raw_text = re.sub(r"@\w+|t\.me/\S+|https?://\S+", "", raw_text).strip()
        raw_text = re.sub(
            r"(?:\b(?:Follow|Subscribe|Join)\s*(?:us)?\s*[:|–—.-]*\s*)+$", "", raw_text, flags=re.I
        ).strip()
        if len(raw_text) < 25:
            continue
        # First sentence as crisp headline, full message as summary
        parts = re.split(r"(?<=[.!?])\s+", raw_text, maxsplit=1)
        title = parts[0][:170]
        summary = raw_text[:260]
        cat, level = _classify_en(title)
        if any(k in title.upper() for k in ("BREAKING", "FLASH", "URGENT")) and level == "watch":
            level = "major"
        loc, lat, lon = _locate_en(title)
        is_cn = bool(en_mod.CHINA_KEYWORDS.search(title))
        if is_cn and lat is None:
            loc, lat, lon = "China", 35.0, 105.0
        post_url = f"https://t.me/{m_id.group(1)}"
        out.append(
            _make_item(
                platform="telegram",
                source=source_name,
                title=title,
                summary=summary,
                url=post_url,
                published=stamp,
                lang="en",
                region="china" if is_cn else "global",
                category=cat,
                level=level,
                location=loc,
                lat=lat,
                lon=lon,
            )
        )
    out.reverse()
    return out[:10]


def _fetch_bluesky(now: datetime) -> list[dict]:
    url = "https://public.api.bsky.app/xrpc/app.bsky.unspecced.getTrendingTopics?limit=15"
    doc = json.loads(_get(url).decode("utf-8", "replace"))
    out = []
    for idx, row in enumerate(doc.get("topics", [])[:12], start=1):
        topic = _clean(row.get("topic") or "")
        if not topic or len(topic) < 8:
            continue
        link_path = (row.get("link") or "").strip()
        link = (
            f"https://bsky.app{link_path}"
            if link_path.startswith("/")
            else f"https://bsky.app/search?q={quote(topic)}"
        )
        cat, level = _classify_en(topic)
        if idx <= 3 and level == "watch":
            level = "major"
        loc, lat, lon = _locate_en(topic, ("United States", 39.8, -98.6))
        is_cn = bool(en_mod.CHINA_KEYWORDS.search(topic))
        if is_cn:
            loc, lat, lon = "China", 35.0, 105.0
        summary = f"Trending #{idx} on Bluesky — live global social discussion and real-time eyewitness posts."
        out.append(
            _make_item(
                platform="bluesky",
                source="Bluesky",
                title=topic,
                summary=summary,
                url=link,
                published=now,
                lang="en",
                region="china" if is_cn else "global",
                category=cat,
                level=level,
                location=loc,
                lat=lat,
                lon=lon,
                hot_rank=idx,
            )
        )
        if len(out) >= 10:
            break
    return out


def _fetch_mastodon(now: datetime) -> list[dict]:
    url = "https://mastodon.social/api/v1/trends/links?limit=15"
    rows = json.loads(_get(url).decode("utf-8", "replace"))
    out = []
    for idx, row in enumerate(rows[:12], start=1):
        title = _clean(row.get("title") or "")
        link = (row.get("url") or "").strip()
        if not title or len(title) < 12 or not link.startswith("http"):
            continue
        desc = _clean(row.get("description") or "")
        prov = _clean(row.get("provider_name") or "")
        hist = row.get("history") or []
        uses = sum(int(h.get("uses") or 0) for h in hist[:2])
        eng = f"{uses} boosts" if uses else ""
        cat, level = _classify_en(title)
        loc, lat, lon = _locate_en(title)
        is_cn = bool(en_mod.CHINA_KEYWORDS.search(title))
        if is_cn and lat is None:
            loc, lat, lon = "China", 35.0, 105.0
        summary = (
            desc[:220]
            if desc
            else f"Trending across Mastodon ({prov or 'Fediverse'})" + (f" · {eng}" if eng else "")
        )
        out.append(
            _make_item(
                platform="mastodon",
                source="Mastodon",
                title=title,
                summary=summary,
                url=link,
                published=now,
                lang="en",
                region="china" if is_cn else "global",
                category=cat,
                level=level,
                location=loc,
                lat=lat,
                lon=lon,
                hot_rank=idx,
                engagement=eng,
            )
        )
        if len(out) >= 9:
            break
    return out


def _fetch_hn(now: datetime) -> list[dict]:
    url = "https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=15"
    doc = json.loads(_get(url).decode("utf-8", "replace"))
    out = []
    for idx, hit in enumerate(doc.get("hits", [])[:12], start=1):
        title = _clean(hit.get("title") or "")
        if not title or len(title) < 10:
            continue
        oid = hit.get("objectID")
        link = (hit.get("url") or "").strip() or f"https://news.ycombinator.com/item?id={oid}"
        pts = hit.get("points") or 0
        cmts = hit.get("num_comments") or 0
        stamp = _parse_dt(hit.get("created_at")) or (now - timedelta(minutes=idx * 15))
        if now - stamp > timedelta(hours=36):
            continue
        eng = f"{pts} pts · {cmts} comments" if pts else ""
        cat, level = _classify_en(title, default_cat="Technology")
        if pts >= 500 and level == "watch":
            level = "major"
        loc, lat, lon = _locate_en(title)
        is_cn = bool(en_mod.CHINA_KEYWORDS.search(title))
        if is_cn and lat is None:
            loc, lat, lon = "China", 35.0, 105.0
        elif lat is None:
            loc, lat, lon = "San Francisco, US", 37.77, -122.42
        summary = (
            f"Hacker News Frontpage #{idx}"
            + (f" ({eng})" if eng else "")
            + " — lively global tech & AI discussion."
        )
        out.append(
            _make_item(
                platform="hn",
                source="Hacker News",
                title=title,
                summary=summary,
                url=link,
                published=stamp,
                lang="en",
                region="china" if is_cn else "global",
                category=cat,
                level=level,
                location=loc,
                lat=lat,
                lon=lon,
                hot_rank=idx,
                engagement=eng,
            )
        )
        if str(oid or "").isdigit():
            out[-1]["discussionUrl"] = f"https://news.ycombinator.com/item?id={oid}"
        if len(out) >= 9:
            break
    return out


def _fetch_gnews_social(
    query: str, platform: str, source_name: str, default_loc, now: datetime, limit: int = 8
) -> list[dict]:
    """Fetch fresh <24h viral stories specifically trending on TikTok / X / Reddit / YouTube."""
    url = f"https://news.google.com/rss/search?q={quote(query)}&hl=en-US&gl=US&ceid=US:en"
    xml_data = _get(url)
    root = ET.fromstring(xml_data)
    out = []
    seen_titles = set()
    for idx, node in enumerate(root.findall(".//item")[:20], start=1):
        raw_title = _clean(node.findtext("title") or "")
        link = (node.findtext("link") or "").strip()
        stamp = _parse_dt(node.findtext("pubDate"))
        if not raw_title or not link.startswith("http") or not stamp:
            continue
        if not (now - _MAX_AGE <= stamp <= now + timedelta(minutes=10)):
            continue
        # Strip trailing " - Outlet Name" cleanly into subtitle context
        outlet = ""
        if " - " in raw_title:
            head, tail = raw_title.rsplit(" - ", 1)
            if 15 <= len(head) <= 180 and len(tail) <= 45:
                raw_title, outlet = head.strip(), tail.strip()
        sig = re.sub(r"\W+", "", raw_title.lower())[:26]
        if sig in seen_titles or len(raw_title) < 16:
            continue
        seen_titles.add(sig)
        cat, level = _classify_en(raw_title, default_cat="Society")
        loc, lat, lon = _locate_en(raw_title, default_loc)
        is_cn = bool(en_mod.CHINA_KEYWORDS.search(raw_title))
        if is_cn:
            loc, lat, lon = "China", 35.0, 105.0
        summary = f"Coverage of {source_name} via {outlet or 'Google News'}."
        out.append(
            _make_item(
                platform=platform,
                source=source_name,
                title=raw_title,
                summary=summary,
                url=link,
                published=stamp,
                lang="en",
                region="china" if is_cn else "global",
                category=cat,
                level=level,
                location=loc,
                lat=lat,
                lon=lon,
                hot_rank=idx,
            )
        )
        out[-1]["via"] = outlet or "Google News"
        out[-1]["coverage"] = True
        if len(out) >= limit:
            break
    return out


def _trend_report(node, namespace):
    """Pick one article as a unit. Never mix the title and URL of different sources."""
    for item in node.iter(namespace + "news_item"):
        title = _clean(item.findtext(namespace + "news_item_title") or "")
        url = (item.findtext(namespace + "news_item_url") or "").strip()
        if not supported_trend_title(title) or not url.startswith(("https://", "http://")):
            continue
        source = _clean(item.findtext(namespace + "news_item_source") or "")
        return title, url, source
    return None


def _fetch_google_trends(
    geo: str, source_name: str, default_loc: tuple[str, float, float], now: datetime
) -> list[dict]:
    """Multi-country real-time search trends (US, UK, India, Australia) with linked headlines."""
    url = f"https://trends.google.com/trending/rss?geo={geo}"
    root = ET.fromstring(_get(url))
    ht = "{https://trends.google.com/trending/rss}"
    out = []
    for idx, node in enumerate(root.findall(".//item")[:10], start=1):
        keyword = _clean(node.findtext("title") or "")
        traffic = _clean(node.findtext(ht + "approx_traffic") or "")
        stamp = _parse_dt(node.findtext("pubDate")) or (now - timedelta(minutes=idx * 20))
        if now - stamp > timedelta(hours=30):
            continue
        article = _trend_report(node, ht)
        if article is None:
            continue
        news_title, news_url, news_src = article
        # Skip pure local sports box scores so trends stay engaging & newsy
        if re.search(
            r"\b(?:vs\.?|final score|live score|premier league|nfl|nba|box score|odds|prediction)\b",
            news_title,
            re.I,
        ):
            continue
        cat, level = _classify_en(news_title, default_cat="World")
        loc, lat, lon = en_mod._location(news_title)
        if lat is None:
            loc, lat, lon = default_loc
        is_cn = bool(en_mod.CHINA_KEYWORDS.search(news_title))
        market, market_zh = {
            "GB": ("the UK", "英国"),
            "IN": ("India", "印度"),
            "AU": ("Australia", "澳大利亚"),
            "US": ("the US", "美国"),
        }.get(geo, (geo, geo))
        topic = f" · #{keyword}" if supported_trend_title(keyword) else ""
        publisher = f" · {news_src}" if supported_trend_title(news_src) else ""
        summary = f"Trending in {market}" + topic + (f" · {traffic} searches" if traffic else "") + publisher
        localized = f"{market_zh}热搜" + topic + (f" · {traffic} 次搜索" if traffic else "") + publisher
        out.append(
            _make_item(
                platform="trends",
                source=source_name,
                title=news_title,
                summary=summary,
                url=news_url,
                published=stamp,
                lang="en",
                region="china" if is_cn else "global",
                category=cat,
                level=level,
                location=loc,
                lat=lat,
                lon=lon,
                hot_rank=idx,
                engagement=f"{traffic} searches" if traffic else "",
            )
        )
        out[-1]["summaryZh"] = localized[:280]
        if len(out) >= 4:
            break
    return out


def _fetch_soranews_jp(now: datetime) -> list[dict]:
    """Japan's top English viral culture, society & tech pulse (SoraNews24)."""
    root = ET.fromstring(_get("https://soranews24.com/feed/"))
    out = []
    for idx, node in enumerate(root.findall(".//item")[:10], start=1):
        title = _clean(node.findtext("title") or "")
        link = (node.findtext("link") or "").strip()
        desc = _clean(node.findtext("description") or "")
        stamp = _parse_dt(node.findtext("pubDate"))
        if not title or not link.startswith("http") or not stamp:
            continue
        if now - stamp > timedelta(hours=48):
            continue
        cat, level = _classify_en(title, default_cat="Society")
        summary = desc[:220] if desc else "Trending viral story from Japan's social & culture scene."
        out.append(
            _make_item(
                platform="japan",
                source="Japan Viral",
                title=title,
                summary=summary,
                url=link,
                published=stamp,
                lang="en",
                region="global",
                category=cat,
                level=level,
                location="Tokyo, Japan",
                lat=35.68,
                lon=139.69,
                hot_rank=idx,
            )
        )
        if len(out) >= 5:
            break
    return out


def _fetch_lemmy(now: datetime) -> list[dict]:
    url = "https://lemmy.world/api/v3/post/list?community_name=technology&sort=Hot&limit=10"
    doc = json.loads(_get(url).decode("utf-8", "replace"))
    out = []
    for idx, row in enumerate(doc.get("posts", [])[:10], start=1):
        post = row.get("post") or {}
        counts = row.get("counts") or {}
        title = _clean(post.get("name") or "")
        link = (post.get("url") or post.get("ap_id") or "").strip()
        stamp = _parse_dt(post.get("published"))
        if not title or len(title) < 14 or not link.startswith("http") or not stamp:
            continue
        if now - stamp > timedelta(hours=36):
            continue
        score = counts.get("score") or 0
        cmts = counts.get("comments") or 0
        eng = f"{score} upvotes · {cmts} comments" if score else ""
        cat, level = _classify_en(title, default_cat="Technology")
        loc, lat, lon = en_mod._location(title)
        if lat is None:
            loc, lat, lon = "Europe", 50.1, 8.68
        summary = "Hot community thread on Lemmy Tech" + (f" ({eng})" if eng else "")
        out.append(
            _make_item(
                platform="lemmy",
                source="Lemmy Tech",
                title=title,
                summary=summary,
                url=link,
                published=stamp,
                lang="en",
                region="global",
                category=cat,
                level=level,
                location=loc,
                lat=lat,
                lon=lon,
                hot_rank=idx,
                engagement=eng,
            )
        )
        if len(out) >= 5:
            break
    return out


def _fetch_x_trends_us(now: datetime) -> list[dict]:
    """Pull top readable multi-word / newsy X Trends from Trends24 Global & US."""
    html = _get("https://trends24.in/united-states/").decode("utf-8", "replace")
    m = re.search(r'<ol class=["\']?trend-card__list[^>]*>(.*?)</ol>', html, re.S)
    if not m:
        return []
    links = re.findall(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', m.group(1), re.S)
    out = []
    for idx, (href, label) in enumerate(links[:25], start=1):
        topic = _clean(label)
        # Keep readable multi-word or recognized geopolitical/cultural topics, skip cryptic spam hashtags
        if not topic or topic.startswith("#") or len(topic) < 4:
            continue
        if " " not in topic and topic.lower() not in {
            "cuba",
            "venezuela",
            "iran",
            "ukraine",
            "china",
            "deepseek",
            "openai",
            "tiktok",
            "apple",
            "tesla",
            "nvidia",
        }:
            continue
        loc, lat, lon = en_mod._location(topic)
        if lat is None:
            loc, lat, lon = "United States", 39.8, -98.6
        title = f"Trending on X: {topic}"
        cat, level = _classify_en(topic, default_cat="World")
        search_url = f"https://x.com/search?q={quote(topic)}"
        summary = f"Ranked #{idx} on X (Twitter) live US trend board right now — click to follow live posts."
        out.append(
            _make_item(
                platform="x",
                source="X Trends",
                title=title,
                summary=summary,
                url=search_url,
                published=now,
                lang="en",
                region="china" if topic.lower() in {"china", "deepseek", "tiktok"} else "global",
                category=cat,
                level=level,
                location=loc,
                lat=lat,
                lon=lon,
                hot_rank=idx,
            )
        )
        if len(out) >= 4:
            break
    return out


def collect_social():
    """Fetch all live domestic & global social/community platforms concurrently."""
    now = datetime.now(UTC)
    tasks_spec = [
        ("Douyin 抖音热榜", "https://www.douyin.com/", lambda: _fetch_douyin(now)),
        ("Weibo 微博热搜", "https://weibo.com/ajax/side/hotSearch", lambda: _fetch_weibo(now)),
        ("Zhihu 知乎热榜", "https://www.zhihu.com/hot", lambda: _fetch_zhihu(now)),
        ("Bilibili B站热搜", "https://www.bilibili.com/", lambda: _fetch_bilibili(now)),
        ("Kuaishou 快手热榜", "https://www.kuaishou.com/", lambda: _fetch_kuaishou(now)),
        ("Tieba 百度贴吧", "https://tieba.baidu.com/", lambda: _fetch_tieba(now)),
        (
            "Telegram / Insider Paper",
            "https://t.me/s/insiderpaper",
            lambda: _fetch_telegram_wire("insiderpaper", "Insider Paper", now),
        ),
        (
            "OSINT / Clash Report",
            "https://t.me/s/clashreport",
            lambda: _fetch_telegram_wire("clashreport", "Clash Report", now),
        ),
        ("X Trends (US)", "https://trends24.in/united-states/", lambda: _fetch_x_trends_us(now)),
        (
            "X Viral Pulse",
            "https://x.com/explore",
            lambda: _fetch_gnews_social(
                '"on X" OR "went viral" when:1d', "x", "X Viral", ("United States", 39.8, -98.6), now, 6
            ),
        ),
        (
            "TikTok Viral",
            "https://www.tiktok.com/explore",
            lambda: _fetch_gnews_social(
                "TikTok viral OR trending when:1d", "tiktok", "TikTok", ("Los Angeles, US", 34.05, -118.24), now, 7
            ),
        ),
        ("Bluesky Trending", "https://bsky.app/", lambda: _fetch_bluesky(now)),
        ("Mastodon Trends", "https://mastodon.social/explore/links", lambda: _fetch_mastodon(now)),
        ("Hacker News", "https://news.ycombinator.com/", lambda: _fetch_hn(now)),
        (
            "Reddit Viral",
            "https://www.reddit.com/r/popular/",
            lambda: _fetch_gnews_social(
                "Reddit viral OR trending when:1d", "reddit", "Reddit", ("United States", 39.8, -98.6), now, 5
            ),
        ),
        (
            "YouTube Viral",
            "https://www.youtube.com/feed/trending",
            lambda: _fetch_gnews_social(
                "YouTube viral OR trending when:1d", "youtube", "YouTube", ("United States", 39.8, -98.6), now, 5
            ),
        ),
        ("Lemmy Tech", "https://lemmy.world/c/technology", lambda: _fetch_lemmy(now)),
        ("Japan Viral (SoraNews24)", "https://soranews24.com/", lambda: _fetch_soranews_jp(now)),
        (
            "Trends UK",
            "https://trends.google.com/trending?geo=GB",
            lambda: _fetch_google_trends("GB", "UK Trends", ("London, UK", 51.51, -0.13), now),
        ),
        (
            "Trends India",
            "https://trends.google.com/trending?geo=IN",
            lambda: _fetch_google_trends("IN", "India Trends", ("New Delhi, India", 28.61, 77.21), now),
        ),
        (
            "Trends Australia",
            "https://trends.google.com/trending?geo=AU",
            lambda: _fetch_google_trends("AU", "AU Trends", ("Sydney, Australia", -33.87, 151.21), now),
        ),
    ]

    pool = FetchPool(max_workers=14, thread_name_prefix="social")
    jobs = {name: (url, pool.submit(backoff.call, name, fn)) for name, url, fn in tasks_spec}
    done, _ = wait([j for _, j in jobs.values()], timeout=_DEADLINE)
    pool.shutdown(wait=False, cancel_futures=True)

    en_items, zh_items, health = [], [], []
    seen_titles = set()
    for name, (url, job) in jobs.items():
        st = {"name": name, "url": url, "ok": False, "count": 0, "sourceType": "social"}
        try:
            if job not in done:
                raise TimeoutError("Timed out")
            batch = job.result()
            st["ok"] = True
            for it in batch:
                key = re.sub(r"\W+", "", it["title"].lower())[:24]
                if key in seen_titles:
                    continue
                seen_titles.add(key)
                if it["lang"] == "zh":
                    zh_items.append(it)
                else:
                    en_items.append(it)
                st["count"] += 1
        except Exception as exc:
            st["error"] = error_label(exc)
        health.append(st)
    return en_items, zh_items, health
