"""Public English news and USGS observations. Standard library only."""

from __future__ import annotations

from network import FetchPool, backoff, read_limited, error_label
from concurrent.futures import wait
from datetime import UTC, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from hashlib import blake2s
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET


# The China Daily and Xinhua legacy RSS endpoints are retired or stale. Their
# public, time-stamped section indexes supply just headline, link and local time.
SOURCES = {
    "BBC News": "https://feeds.bbci.co.uk/news/world/rss.xml",
    "The Guardian": "https://www.theguardian.com/world/rss",
    "Al Jazeera": "https://www.aljazeera.com/xml/rss/all.xml",
    "NPR": "https://feeds.npr.org/1004/rss.xml",
    "DW": "https://rss.dw.com/rdf/rss-en-world",
    "France 24": "https://www.france24.com/en/rss",
    "CBC News": "https://www.cbc.ca/webfeed/rss/rss-world",
    "The New York Times": "https://rss.nytimes.com/services/xml/rss/nyt/World.xml",
    "UN News": "https://news.un.org/feed/subscribe/en/news/all/rss.xml",
    "Africanews": "https://www.africanews.com/feed/rss",
    "The Hindu": "https://www.thehindu.com/news/international/feeder/default.rss",
    "The Japan Times": "https://www.japantimes.co.jp/feed/",
    "ABC News Australia": "https://www.abc.net.au/news/feed/51120/rss.xml",
    "CNA": "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml&category=6511",
    "Mexico News Daily": "https://mexiconewsdaily.com/feed/",
    "China Daily": "https://www.chinadaily.com.cn/china/59b8d010a3108c54ed7dfc23",
    "Xinhua World": "https://english.news.cn/world/index.htm",
    "Xinhua China": "https://english.news.cn/china/index.htm",
    "CGTN World": "https://www.cgtn.com/subscribe/rss/section/world.xml",
    "CGTN China": "https://www.cgtn.com/subscribe/rss/section/china.xml",
    "CGTN Tech": "https://www.cgtn.com/subscribe/rss/section/tech-sci.xml",
    "CGTN Business": "https://www.cgtn.com/subscribe/rss/section/business.xml",
    "SCMP China": "https://www.scmp.com/rss/4/feed",
    "SCMP World": "https://www.scmp.com/rss/5/feed",
    "SCMP Tech": "https://www.scmp.com/rss/36/feed",
    "SCMP Economy": "https://www.scmp.com/rss/92/feed",
    "Sixth Tone": "https://www.sixthtone.com/rss",
    "USGS": "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson",
}
CHINA_ENGLISH_SOURCES = {
    "China Daily",
    "Xinhua China",
    "CGTN China",
    "CGTN Tech",
    "CGTN Business",
    "SCMP China",
    "SCMP Tech",
    "SCMP Economy",
    "Sixth Tone",
}
CHINA_KEYWORDS = re.compile(
    r"\b(?:China|Chinese|Beijing|Shanghai|Shenzhen|Guangzhou|Hong Kong|Taiwan|Taipei|"
    r"Sichuan|Anhui|Tongling|Hangzhou|Wuhan|Chengdu|Chongqing|Xinjiang|Tibet|Yunnan|"
    r"Guangdong|Jiangsu|Zhejiang|Fujian|Hainan|South China Sea|Taiwan Strait|Huawei|BYD|Alibaba|Tencent|ByteDance|DeepSeek)\b",
    re.I,
)
MAX_BYTES = 2_000_000
MAX_AGE = timedelta(hours=24)
BEIJING_TIME = timezone(timedelta(hours=8))


def _read(url):
    req = Request(
        url, headers={"User-Agent": "ZhangLingo/2.0 (personal RSS reader)", "Accept-Encoding": "identity"}
    )
    with urlopen(req, timeout=7) as response:
        return read_limited(response, MAX_BYTES, 9)


def _published(raw):
    try:
        try:
            stamp = datetime.fromisoformat(raw)
        except ValueError:
            try:
                stamp = parsedate_to_datetime(raw)
            except (TypeError, ValueError):
                # Handle formats like "Dec 25, 2026" (Sixth Tone)
                stamp = datetime.strptime(raw.strip(), "%b %d, %Y").replace(tzinfo=BEIJING_TIME)
        if stamp.tzinfo:
            return stamp.astimezone(UTC)
    except (ValueError, TypeError, OverflowError):
        pass  # Never substitute the time of a fetch for missing publication time.
    return None


def _clean(text):
    text = re.sub(r"<[^>]{1,4096}>", " ", text or "").replace("\u2060", "")
    return " ".join(unescape(unescape(text)).replace("\u200b", "").replace("\u200c", "").split())


def _excerpt(text, title):
    text = _clean(re.split(r"</p>|<br\s*/?>", text, maxsplit=1, flags=re.I)[0])
    text = re.sub(r"(?i)\s*(continue reading|read more)\s*[.…]*$", "", text)
    if text.rstrip(". ") == title.rstrip(". "):
        return ""
    sentence = re.split(r"(?<!\b[A-Z]\.)(?<!\bMr\.)(?<!\bMs\.)(?<=[.!?]) +(?=[A-Z])", text, maxsplit=1)[0]
    if len(sentence.split()) <= 24 and len(sentence) <= 210:
        return sentence
    prefix = " ".join(sentence.split()[:24])
    if len(prefix) > 210:
        prefix = prefix[:210].rsplit(" ", 1)[0]
    return prefix.rstrip(" ,;:–—.-") + "…"


def _url(raw, base):
    address = urlsplit(urljoin(base, raw.strip()))
    domain = urlsplit(base).hostname.removeprefix("www.").removeprefix("rss.").removeprefix("feeds.")
    host = address.hostname or ""
    if domain == "bbci.co.uk" and host in {"www.bbc.co.uk", "www.bbc.com"}:
        domain = host
    if (
        address.scheme not in ("http", "https")
        or not address.path
        or address.username is not None
        or address.port is not None
        or not (host == domain or host.endswith("." + domain))
    ):
        return ""
    # These feeds use path-based article links. Strip only known tracking keys.
    query = "&".join(
        part
        for part in address.query.split("&")
        if not part.lower().startswith(("utm_", "at_", "cmp=", "maca=", "traffic_source="))
    )
    return urlunsplit(("https", host, address.path, query, ""))


class _Index(HTMLParser):
    """Collect an anchor followed by its timestamp on the same list row."""

    def __init__(self, xinhua):
        super().__init__()
        self.xinhua = xinhua
        self.entries = []
        self.anchor = self.when = None
        self.link = self.headline = ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a":
            self.anchor, self.link = [], attrs.get("href") or ""
        elif tag == "span" and self.xinhua and attrs.get("class") == "time" or tag == "h5" and not self.xinhua:
            self.when = []

    def handle_data(self, data):
        if self.anchor is not None:
            self.anchor.append(data)
        if self.when is not None:
            self.when.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.anchor is not None:
            self.headline = "".join(self.anchor)
            self.anchor = None
        elif tag in ("span", "h5") and self.when is not None:
            raw = "".join(self.when).strip()
            if self.headline and re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d(?::\d\d)?", raw):
                local = datetime.fromisoformat(raw).replace(tzinfo=BEIJING_TIME)
                self.entries.append((self.headline, "", self.link, local.astimezone(UTC)))
            self.when = None
            self.headline = ""
        elif tag == "div":
            self.headline = ""


def _entries(name, data):
    if name == "China Daily" or name.startswith("Xinhua"):
        parser = _Index(name.startswith("Xinhua"))
        parser.feed(data.decode("utf-8"))
        parser.close()
        yield from parser.entries
        return
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ValueError("Unexpected XML declaration")
    for node in ET.fromstring(data).iterfind(".//{*}item"):
        raw = node.findtext("{*}pubDate") or node.findtext("{*}date") or ""
        yield (
            node.findtext("{*}title") or "",
            node.findtext("{*}description") or "",
            node.findtext("{*}link") or "",
            _published(raw.strip()),
        )


# Public-domain Natural Earth map label points (110m countries and a subset
# of 50m populated places, https://www.naturalearthdata.com/). These indicate
# a place explicitly named in the headline, never a precise incident address.
try:
    _POINTS = json.loads((Path(__file__).parent / "data/places.json").read_text(encoding="utf-8"))
except (OSError, ValueError):
    _POINTS = {}
_POINTS.update(
    {
        "Anhui, China": [31.86, 117.28],
        "Tongling, China": [30.95, 117.81],
        "Sichuan, China": [30.65, 104.07],
        "Yunnan, China": [25.05, 102.72],
        "Guangdong, China": [23.13, 113.26],
        "Shenzhen, China": [22.54, 114.06],
        "Guangzhou, China": [23.13, 113.26],
        "Hangzhou, China": [30.27, 120.15],
        "Jiangsu, China": [32.06, 118.80],
        "Zhejiang, China": [30.27, 120.15],
        "Fujian, China": [26.08, 119.30],
        "Shandong, China": [36.67, 117.02],
        "Hainan, China": [19.57, 109.95],
        "Xinjiang, China": [43.79, 87.63],
        "Tibet, China": [29.65, 91.11],
        "Hong Kong, China": [22.32, 114.17],
        "Taiwan, China": [23.70, 121.00],
        "South China Sea": [15.00, 115.00],
        "Taiwan Strait": [24.20, 119.50],
    }
)
_LABELS = {name.split(",")[0]: name for name in _POINTS}
_LABELS.update(
    {
        "US": "United States",
        "U.S.": "United States",
        "UK": "United Kingdom",
        "U.K.": "United Kingdom",
        "UAE": "United Arab Emirates",
        "Britain": "United Kingdom",
        "Türkiye": "Turkey",
        "DRC": "DR Congo",
        "Democratic Republic of the Congo": "DR Congo",
        "Gaza": "Gaza",
        "Strait of Hormuz": "Strait of Hormuz",
        "Hormuz": "Strait of Hormuz",
        "Kashmir": "Kashmir",
        "West Bank": "West Bank",
        "Red Sea": "Red Sea",
        "Saudi capital": "Riyadh, Saudi Arabia",
        "Anhui": "Anhui, China",
        "Sichuan": "Sichuan, China",
        "Guangdong": "Guangdong, China",
        "Yunnan": "Yunnan, China",
        "Hong Kong": "Hong Kong, China",
        "Taiwan": "Taiwan, China",
        "Chinese": "China",
        "South China Sea": "South China Sea",
        "Taiwan Strait": "Taiwan Strait",
        "Indian": "India",
        "Ukrainian": "Ukraine",
        "Iraqi": "Iraq",
        "Chadian": "Chad",
        "Finnish": "Finland",
        "Sudanese": "Sudan",
        "South Sudanese": "South Sudan",
    }
)
for ambiguous in ("Jordan", "Georgia", "Turkey", "Washington"):
    _LABELS.pop(ambiguous, None)
_PLACES = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(_LABELS, key=len, reverse=True))) + r")(?!\w)")
_PREP = re.compile(
    r"(?:\b(?:in|across|throughout|hits?|strikes?|attacks?|targets?|outside|toward|on|against|at)\s+)"
    r"(?:(?:north|east|west|south)(?:ern)?|the|NE|SW|NW|SE)?\s*$",
    re.I,
)


def _location(title):
    title = re.sub(r"Indian[- ](?:controlled )?Kashmir", "Kashmir", title)
    matches = [
        m for m in _PLACES.finditer(title) if not (m[0] == "Indian" and title[m.end() :].startswith(" Ocean"))
    ]
    directed = [m for m in matches if _PREP.search(title[: m.start()])]
    exact = [m for m in directed if title[: m.start()].endswith(("in ", "across ", "outside "))]
    if matches and not directed and re.search(r"\b(?:accuses|busts|reports|puts)\b|^[^:]+:", title):
        if matches[0].start() == 0:
            directed = matches[:1]
    labels = list(dict.fromkeys(_LABELS[m[0]] for m in exact or directed or matches))
    if len(labels) > 1 and len({label.split(", ")[-1] for label in labels}) == 1:
        labels = [max(labels, key=lambda label: label.count(","))]
    if len(labels) != 1 or re.search(r"\b(?:near|off the coast of)\b", title, re.I) and not directed:
        return "Global", None, None
    name = labels[0]
    lat, lon = _POINTS.get(name, (None, None))
    return name, lat, lon


def _words(expression):
    return re.compile(r"\b(?:" + expression + r")\b", re.I)


# Require a concrete incident or decision in the headline. A topical keyword
# in an article summary by itself is insufficient to trigger an alert.
_SKIP = _words(
    r"opinion|commentary|analysis|explainer|explained|fact check|interview|podcast|in pictures|in photos|"
    r"yearender|review|highlights|roundup|feature|newsletter|what to know|(?:a|one) year after|years? on|"
    r"rebuilding|anniversary|war live|and other .{0,20}news|in memoriam|looking back|"
    r"influencer|celebrity|unveils?|football|soccer|cricket|basketball|rugby|tennis|f1|league|"
    r"championship|match|world cup|athlete|boxing day sale|hollywood|fashion|resort|lifestyle"
)
_EVENTS = [
    (
        "Health",
        _words(
            r"outbreak|epidemic|pandemic|public health emergency|[a-z-]+ cases (?:surge|spike|confirmed)|"
            r"health alert|vaccine recall|ebola|cholera|bird flu|mpox|MERS|hantavirus"
        ),
    ),
    (
        "Nature",
        _words(
            r"earthquake|quake|aftershock|tsunami|typhoon|tornado(?:es)?|hurricane|cyclone|"
            r"eruption|landslides?|avalanche|wildfires?|bushfires?|forest fires?|floods?|flash flooding|"
            r"torrential rains?|extreme weather|blizzard|heatwave|storm|snowstorm|heavy snow(?:fall)?|"
            r"severe weather|lightning strike|mudslide"
        ),
    ),
    (
        "Technology",
        _words(
            r"cyber[- ]?(?:attacks?|incident)|cybersecurity incident|data breach|ransomware|hack compromises|"
            r"massive outage|major (?:\w+ ){0,3}outage|internet blackout|data leak|"
            r"(?:launches?|sends?) .{0,25}(?:satellites?|rocket|spacecraft|probe)|"
            r"(?:AI|chip|semiconductor|EV) (?:rivalry|ban|curbs?|restrictions?|breakthrough|record|war)|"
            r"(?:shuts? down|blocks?|bans?|banned|suspends?) .{0,25}(?:app|AI|chips|platform)"
        ),
    ),
    (
        "Conflict",
        _words(
            r"air[- ]?strikes?|drone (?:attack|strike)s?|bomb(?:ing|ings|s|ed|ardment)|"
            r"missiles?|airspace (?:violation|breach)|shot down|invasion|hostages?|"
            r"cease[- ]?fire|truce|military offensive|assassinat(?:ion|es?|ed)|shelling|"
            r"clash(?:es)?|cross[- ]border attacks?|militia threat|shootout|gunmen|militia warns|"
            r"armed group|(?:army|RSF|rebels?) attacked|(?:hits?|hitting) mines|"
            r"declaration of war|ambush(?:ed)?|raid kills|(?:attacks?|strikes?) (?:kill|on|in|across)|"
            r"(?:army|militants?|soldiers?|militias?|fighters?|troops?|rebels?) .{0,38}(?:kill|dead|wound)\w*|"
            r"(?:killed?|kills|dead|wounded) .{0,30}(?:soldiers?|fighters?|militants?|troops?)"
        ),
    ),
    (
        "Politics",
        _words(
            r"resigns?|ousts?|impeach(?:es|ed|ment)|coup|overthrows?|martial law|"
            r"declares? (?:victory|emergency)|wins? .{0,20}election|election results?|"
            r"(?:annuls?|cancels?|postpones?) .{0,20}(?:election|vote)|"
            r"expels? .{0,20}diplomats?|severs? ties|protest(?:s|ers)?|unrest|riots?|"
            r"(?:court|parliament|senate) (?:strikes down|blocks|passes|overturns|bans)|"
            r"(?:bans?|shuts? down|closes?) .{0,30}(?:network|bureau|broadcaster)|"
            r"network banned|border closure|declares? state of emergency"
        ),
    ),
    (
        "Business",
        _words(
            r"(?:imposes?|lifts?|slashes?|raises?|doubles?) .{0,20}(?:sanctions|tariffs)|"
            r"(?:Fed|central bank) (?:hikes|cuts|raises|lowers) .{0,12}rates?|"
            r"files? for bankruptcy|bank run|bank collapse|trading halt|halts? trading|"
            r"(?:stocks|shares|oil|gold|markets) (?:plummet|crash|plunge)\w*|"
            r"(?:announces?|imposes?|lifts?|introduces?) .{0,20}(?:export ban|export controls)"
        ),
    ),
    (
        "Society",
        _words(
            r"kills?|killed|dead|death toll|(?:\d+|dozens|hundreds) (?:die|deaths?|missing|hurt|injured|trapped)|"
            r"evacuate|evacuations?|blasts?|explosions?|ablaze|inferno|catches fire|on fire|"
            r"mass shooting|opens? fire|shooting spree|stampede|derails?|derailment|"
            r"(?:bus|plane|aircraft|train|helicopter|jet|ferry|ship|bridge|building) (?:crash(?:es)?|sinks?|collapses?)|"
            r"kidnaps?|abduct(?:s|ed)|state of emergency|mass arrests?|arrests? \d{2,}|"
            r"widespread outages?|blackout|airport (?:closes|shut)|stranded"
        ),
    ),
    (
        "World",
        _words(
            r"highest alert|declares? .{0,12}emergency|rescue operation|embassy threat|"
            r"emergency landing|issues? (?:a )?threat|block(?:s|ed)? .{0,20}airport|"
            r"closes? .{0,20}(?:airspace|border)|security lockdown|emergency session"
        ),
    ),
]
_CRITICAL = _words(
    r"(?:[2-9]\d|\d{3,}|dozens|hundreds|thousands) (?:people |soldiers |civilians )?(?:killed|dead|die|deaths)|"
    r"(?:kill(?:s|ed)?|death toll (?:hits|tops|reaches|rises to)) (?:at least |more than |over )?(?:[2-9]\d|\d{3,}|dozens|hundreds)|"
    r"tsunami warning|state of emergency|mass shooting|martial law|nuclear emergency"
)
_MAJOR = _words(
    r"dead|kills?|killed|deaths?|blast|injured|wounded|evacuat\w*|resigns?|emergency|"
    r"truce|cease[- ]?fire|invasion|bankruptcy|nationwide|outbreak|missiles?|airstrikes?|"
    r"explosion|earthquake|typhoon|hurricane|cyclone|massive|major|highest alert|hostages?"
)


_CHINA_EXTRA = [
    (
        "Technology",
        _words(
            r"AI|chip|chips|semiconductor|robot|robots|quantum|satellite|rocket|space|EV|electric vehicle|battery|superconduct|Huawei|BYD|DeepSeek|ByteDance|Alibaba|Tencent|5G|6G|drone|autonomous"
        ),
    ),
    (
        "Business",
        _words(
            r"economy|economic|exports?|imports?|trade|tariff|stimulus|central bank|PBOC|yuan|property|real estate|stock|market|investment|factory|manufacturing|GDP|aviation|railway|high[- ]speed rail"
        ),
    ),
    (
        "Politics",
        _words(
            r"ministry|diplomat|talks|summit|treaty|agreement|policy|law|regulation|reform|parliament|NPC|State Council|measures|sanction|security|defense|defence|military|navy|coast guard"
        ),
    ),
    (
        "Society",
        _words(
            r"rescue|safety|inspection|court|verdict|sentenced|arrested|investigation|probe|railway|airport|bridge|tunnel|energy|power grid|weather|cold wave|snow|rain|alert|warning"
        ),
    ),
]


def _classify(title, url, source=""):
    if (
        len(title) < 15
        or len(title) > 240
        or "?" in title
        or _SKIP.search(title)
        or re.search(r"^(?:how|why|what|inside|watch|live|op-ed|as |in depth)\b", title, re.I)
        or re.search(
            r"/(?:opinion|commentisfree|sports?|live|video|features|culture|arts|entertainment|travel)/", url
        )
    ):
        return None
    if re.search(r"\b(?:calls?|plans?) .{0,35}protest\b", title, re.I):
        return None
    for category, pattern in _EVENTS:
        if pattern.search(title):
            text = re.sub(r"(?<=\d),(?=\d)", "", title)
            level = "critical" if _CRITICAL.search(text) else "major" if _MAJOR.search(text) else "watch"
            return category, level
    if source in CHINA_ENGLISH_SOURCES:
        for category, pattern in _CHINA_EXTRA:
            if pattern.search(title):
                text = re.sub(r"(?<=\d),(?=\d)", "", title)
                level = "major" if _MAJOR.search(text) else "watch"
                return category, level
    return None


def _record(name, stamp, title, summary, url, category, level, location):
    place, lat, lon = location
    is_china = (
        name in CHINA_ENGLISH_SOURCES
        or place.endswith("China")
        or place in ("South China Sea", "Taiwan Strait")
        or bool(CHINA_KEYWORDS.search(title))
    )
    if is_china and lat is None:
        place, lat, lon = "China", 35.0, 105.0
    return dict(
        id=blake2s(url.encode(), digest_size=8).hexdigest(),
        title=title,
        summary=summary,
        url=url,
        source=name,
        platform="usgs" if name == "USGS" else "official",
        sourceType="authoritative",
        published=stamp.isoformat(timespec="seconds").replace("+00:00", "Z"),
        category=category,
        level=level,
        location=place,
        lat=lat,
        lon=lon,
        lang="en",
        region="china" if is_china else "global",
    )


def _quakes(data, now):
    out = []
    for feature in json.loads(data)["features"]:
        try:
            props = feature["properties"]
            mag = float(props["mag"])
            stamp = datetime.fromtimestamp(props["time"] / 1000, UTC)
            if props["type"] != "earthquake" or mag < 5 or not now - MAX_AGE < stamp <= now:
                continue
            lon, lat, depth = feature["geometry"]["coordinates"][:3]
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                continue
            url = _url(props["url"], SOURCES["USGS"])
            if not url:
                continue
            level = "critical" if mag >= 7 else "major" if mag >= 6 else "watch"
            out.append(
                _record(
                    "USGS",
                    stamp,
                    _clean(props["title"]),
                    f"USGS recorded a magnitude {mag:g} earthquake at a depth of {depth:g} km.",
                    url,
                    "Nature",
                    level,
                    (_clean(props["place"]) or "Global", lat, lon),
                )
            )
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    return out


def _fetch(name, base, now):
    data = _read(base)
    if name == "USGS":
        return _quakes(data, now)
    rows, dated = [], 0
    for title, description, raw_link, stamp in _entries(name, data):
        if stamp is None:
            continue
        dated += 1
        if not now - MAX_AGE < stamp <= now or not raw_link:
            continue
        try:
            url = _url(raw_link, base)
        except ValueError:
            continue
        if not url:
            continue
        title = _clean(title)
        verdict = _classify(title, url, name)
        if verdict:
            rows.append(_record(name, stamp, title, _excerpt(description, title), url, *verdict, _location(title)))
    if not dated:
        raise ValueError("No dated entries")
    return rows


# Cross-outlet clustering uses headline terms only. Never infer extra facts
# from another publisher's summary. Separate USGS events retain separate IDs.
_FAMILY = {
    "strike": "shot hit hits attack attacks strikes missiles missile airstrike shelling hammers",
    "death": "killed kills killing kill dead deaths died",
    "truce": "ceasefire truce",
    "close": "closes shuts closure banned shuttered",
    "protest": "protests protest unrest rally protesters",
    "soldier": "soldiers troops",
    "blast": "explosions explosion blast blasts",
    "fire": "fires blaze ablaze fire",
    "stampede": "stampede crush",
    "russia": "russian russia",
    "ukraine": "ukrainian ukraine kyiv",
    "china": "china anhui",
    "resume": "resumes restarts",
    "snow": "snowfall snow",
    "tanker": "tankers tanker",
    "landslide": "landslides landslide",
    "chad": "chad chadian",
    "israel": "israel israeli",
    "iraq": "iraq iraqi baghdad",
    "pakistan": "pakistan islamabad",
    "finland": "finnish finland",
}
_NORMAL = {word: group for group, values in _FAMILY.items() for word in values.split()}
_STOP = set(
    "after against ahead amid and are around before between both during from for has have his "
    "into its near new not off one over people says say said the their they two with will that "
    "was were least officials police more than some state first this out report reports".split()
)


def _signature(title):
    text = re.sub("cease[- ]fire", "ceasefire", title.lower())
    return {_NORMAL.get(t, t) for t in re.findall(r"[a-z]{3,}|\d+", text) if t not in _STOP}


def _duplicate(a, b):
    overlap = a & b
    shared = len(overlap)
    if a == b:
        return True
    # A second incident at the same site can share most of the headline.
    if "stampede" in overlap and (
        any(k.isdigit() for k in a) and any(k.isdigit() for k in b) and not any(k.isdigit() for k in overlap)
    ):
        return False
    if "airspace" in (a ^ b) and "violation" not in overlap:
        return False
    if "truce" in overlap and ("ukraine" in overlap or "gaza" in overlap):
        return True
    if "truce" in a | b and {"strike", "resume"} <= a | b and overlap & {"ukraine", "gaza"}:
        return True
    if "embassy" in overlap and overlap & {"iraq", "israel", "pakistan", "russia", "china"}:
        return True
    if "fire" in overlap and "death" in overlap and any(k.isdigit() for k in overlap) and shared >= 4:
        return True
    if shared >= 3 and "close" in overlap:
        return True
    if (
        shared >= 2
        and overlap & {"landslide", "avalanche", "ebola", "tanker", "stampede", "typhoon"}
        and (
            overlap
            - {
                "landslide",
                "avalanche",
                "ebola",
                "tanker",
                "stampede",
                "typhoon",
                "death",
                "attack",
                "strike",
                "oil",
                "fire",
                "outbreak",
            }
        )
    ):
        return True
    if shared >= 3 and (shared >= 0.66 * min(len(a), len(b)) or shared >= 0.46 * len(a | b)):
        return True
    focus = overlap - {"death", "strike", "fire", "truce", "protest", "soldier", "blast"}
    return (
        len(focus) >= 2
        and shared >= 4
        or shared >= 3
        and bool(overlap & {"truce", "airspace", "stampede", "ebola", "bureau", "tanker", "tankers"})
    )


def deduplicate(items):
    """Keep the most recently published report in each likely event cluster."""
    out, seen, groups = [], set(), []
    for item in sorted(items, key=lambda i: i["published"], reverse=True):
        if item["id"] in seen:
            continue
        seen.add(item["id"])
        if item["source"] != "USGS":
            signature = _signature(item["title"])
            if any(_duplicate(signature, prior) for prior in groups):
                continue
            groups.append(signature)
        out.append(item)
    return out


def collect():
    """Return recent unique stories and per-feed status, counting eligible rows before merging."""
    now = datetime.now(UTC)
    pool = FetchPool(max_workers=16, thread_name_prefix="news-feed")
    jobs = {name: pool.submit(backoff.call, name, _fetch, name, url, now) for name, url in SOURCES.items()}
    done, _ = wait(jobs.values(), timeout=12)
    pool.shutdown(wait=False, cancel_futures=True)
    items, health = [], []
    for name, job in jobs.items():
        status = {"name": name, "url": SOURCES[name], "ok": False, "count": 0}
        try:
            if job not in done:
                raise TimeoutError()
            batch = job.result()
            status.update(ok=True, count=len(batch))
            items.extend(batch)
        except Exception as exc:
            status["error"] = error_label(exc)
        health.append(status)
    return deduplicate(items), health
