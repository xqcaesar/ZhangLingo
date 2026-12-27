"""Public Chinese-language breaking news and domestic hotspot collector. Standard library only."""

from __future__ import annotations

from network import FetchPool, backoff, read_limited, error_label
from concurrent.futures import wait
from datetime import UTC, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
import json
import re
from threading import Lock
from time import monotonic
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree


_CST = timezone(timedelta(hours=8))
_DAY = timedelta(days=1)
_LIMIT = 2 * 1024 * 1024
_TIMEOUT = 6
_DEADLINE = 12

_CNS = "China News Service"
_CCTV = "CCTV News"
_PAPER = "The Paper"
_BAIDU = "Baidu Hot"
_TOUTIAO = "Toutiao Hot"
_SINA = "Sina 7x24"

_SECTIONS = (
    (_CNS, "Politics", "https://www.chinanews.com.cn/rss/china.xml"),
    (_CCTV, "China", "https://news.cctv.com/china/"),
    (_PAPER, "On the Scene", "https://www.thepaper.cn/list_25428"),
    (_CNS, "Society", "https://www.chinanews.com.cn/rss/society.xml"),
    (_CCTV, "World", "https://news.cctv.com/world/"),
    (_PAPER, "World", "https://www.thepaper.cn/list_25429"),
    (_CNS, "World", "https://www.chinanews.com.cn/rss/world.xml"),
    (_CCTV, "Society", "https://news.cctv.com/society/"),
    (_PAPER, "Defense", "https://www.thepaper.cn/list_25430"),
    (_CNS, "Headlines", "https://www.chinanews.com.cn/rss/importnews.xml"),
    (_PAPER, "Diplomacy", "https://www.thepaper.cn/list_122905"),
    (_CNS, "Business", "https://www.chinanews.com.cn/rss/finance.xml"),
    (_BAIDU, "Realtime", "https://top.baidu.com/api/board?platform=wise&tab=realtime"),
    (_TOUTIAO, "Hot Board", "https://www.toutiao.com/hot-event/hot-board/?origin=toutiao_pc"),
    (_SINA, "Flash", "https://feed.mix.sina.com.cn/api/roll/get?pageid=153&lid=2509&k=&num=25&page=1"),
)

_HOSTS = {
    _CNS: {"www.chinanews.com.cn", "www.chinanews.com"},
    _CCTV: {"news.cctv.com", "military.cctv.com", "jingji.cctv.com", "people.cctv.com"},
    _PAPER: {"www.thepaper.cn"},
    _BAIDU: {"top.baidu.com", "m.baidu.com", "www.baidu.com"},
    _TOUTIAO: {"www.toutiao.com", "m.toutiao.com"},
    _SINA: {
        "feed.mix.sina.com.cn",
        "finance.sina.com.cn",
        "news.sina.com.cn",
        "tech.sina.com.cn",
        "mil.news.sina.com.cn",
    },
}
_LOCKS = {name: Lock() for name in _HOSTS}


_SKIP = re.compile(
    r"评论|述评|时评|热评|网评|锐评|社评|访谈|专访|观察|特稿|盘点|回顾|回眸|纪念|专栏|海报|图解|解读"
    r"|怎么看|为什么|为何|如何|何种|哪些|怎么|你知道|[？?]|揭秘|聚焦|启幕|开幕式|推介|研讨会"
    r"|文旅|博览会|广告|推广|博主|消费提示|安全提示|志愿者|兵韬志略|环球热点|国际3分钟|年度|年终"
    r"|明星|综艺|恋情|结婚|离婚|官宣|穿搭|美食|春晚|票房|影评|演唱会|热播|剧透|日历|生肖|星座|网红|网红树"
    r"|三兴三旺|美好愿望|谱写新篇章|砥砺前行"
    r"|“预警”|蓝色预警|(?:^|\D)[0-3]\.\d级地震\s*震源深度"
)

_EVENT = re.compile(
    # Disasters, transport, mass casualty and health alerts
    r"级地震|余震|地震预警|海啸|山火|火灾|大火|爆炸|喷爆|洪水|暴雨|强降雨|台风|飓风|龙卷风"
    r"|滑坡|山洪|泥石流|坍塌|垮塌|雪崩|风暴|火山喷发|预警|应急响应|紧急状态|紧急疏散|紧急转移|寒潮|暴雪"
    r"|失联|遇难|伤亡|受伤|死亡|人死|人伤|\d+死|罹难|被困|获救|中毒|泄漏|事故|相撞|撞击|沉没"
    r"|坠机|坠毁|迫降|脱轨|翻覆|倾覆|停飞|停航(?!巡查)|航班取消|航班实施管制|停电|断网|疫情|暴发|新增确诊"
    # Military and international security
    r"|袭击|空袭|突袭|打击目标|击落|击沉|击退|炮击|开火|交火|交战|轰炸|导弹|拦截|侵入|侵犯.{0,5}领空"
    r"|军事行动|武装冲突|军演|实弹演练|联合演习|军舰|核潜艇|核试验|核设施|核武器|军事部署|发射|军机|加油机"
    r"|撤军|增兵|征兵|征召|停火|停战|休战|解围|人质|劫持|绑架|撤侨|撤离|封锁|遭入侵|网络攻击"
    # Politics, diplomacy, economy, tech, public safety
    r"|政变|大选|当选|胜选|败选|辞职|辞去|下台|罢免|免去|弹劾|组阁|解散议会|抗议|罢工|示威|骚乱"
    r"|制裁|反制|断交|复交|驱逐|召回大使|召见|签署|协议生效|达成协议|总统令|紧急法令|通过法案|新规|硬举措"
    r"|加征关税|关税|出口管制|降息|加息|降准|破产|熔断|暴跌|暂停交易|枪击|持刀|刺杀|遇刺|逮捕|刑拘|抓获"
    r"|立案调查|涉嫌严重违纪|接受审查调查|被查|宣判|判处|判决|被捕|警方通报|官方通报|紧急召回|召回"
    r"|AI|芯片|半导体|抵制|封禁|断供|授权|航天|卫星|火箭|空间站|大模型|超导|核聚变|假冒|造假|抽检|食品安全"
)

_CAT_RULES = (
    ("Health", re.compile(r"疫情|暴发|确诊|流感|病毒|传染病|医院|疫苗|中毒|食品安全|假冒|造假|卤牛|抽检")),
    (
        "Nature",
        re.compile(
            r"地震|余震|海啸|山火|洪水|暴雨|强降雨|台风|飓风|龙卷风|滑坡|山洪|泥石流|雪崩|风暴|火山|寒潮|暴雪|预警|气象"
        ),
    ),
    (
        "Technology",
        re.compile(
            r"AI|人工智能|芯片|半导体|卫星|火箭|航天|发射|空间站|网络攻击|断网|超导|大模型|Anthropic|OpenAI|算力|无人机|机器人|科技"
        ),
    ),
    (
        "Conflict",
        re.compile(
            r"袭击|空袭|突袭|击落|击沉|炮击|交火|轰炸|导弹|拦截|领空|军事|武装冲突|军演|军舰|核潜艇|核武|军机|加油机|征兵|停火|人质|胡塞|俄乌|以军|加沙"
        ),
    ),
    (
        "Politics",
        re.compile(
            r"大选|当选|辞职|罢免|弹劾|抗议|示威|骚乱|制裁|反制|外交|大使|总统令|法案|政策|硬举措|被查|立案调查|严重违纪|审查调查|国防|驻日美军"
        ),
    ),
    (
        "Business",
        re.compile(
            r"关税|出口管制|降息|加息|降准|破产|熔断|股市|暴跌|交易|民营经济|央行|美联储|基金|字节|铜矿|油价|黄金|金融|经济"
        ),
    ),
    (
        "Society",
        re.compile(
            r"火灾|大火|爆炸|喷爆|坍塌|事故|相撞|沉没|坠机|脱轨|失联|遇难|伤亡|死亡|获救|被困|通报|抓获|刑拘|逮捕|宣判|涉诈|召回|停电|停飞"
        ),
    ),
)

_CRITICAL = re.compile(
    r"(?:[2-9]\d|\d{3,})人?(?:死亡|遇难|死)|海啸预警|紧急状态|核泄漏|大规模袭击|[7-9]\.\d级地震|特大"
)
_MAJOR = re.compile(
    r"死亡|遇难|伤亡|爆炸|喷爆|地震|空袭|导弹|停火|制裁|关税|征兵|击落|应急响应|火灾|洪水|暴雨|抓获\d{2,}|抵制|核潜艇|军机"
)

# Chinese place lookup -> (English label, lat, lon, is_china)
_ZH_PLACES = (
    ("北京", "Beijing, China", 39.93, 116.39, True),
    ("上海", "Shanghai, China", 31.23, 121.47, True),
    ("广州", "Guangzhou, China", 23.13, 113.26, True),
    ("深圳", "Shenzhen, China", 22.54, 114.06, True),
    ("杭州", "Hangzhou, China", 30.27, 120.15, True),
    ("南京", "Nanjing, China", 32.06, 118.80, True),
    ("苏州", "Suzhou, China", 31.30, 120.58, True),
    ("成都", "Chengdu, China", 30.67, 104.07, True),
    ("重庆", "Chongqing, China", 29.57, 106.59, True),
    ("武汉", "Wuhan, China", 30.59, 114.30, True),
    ("西安", "Xi'an, China", 34.34, 108.94, True),
    ("天津", "Tianjin, China", 39.13, 117.20, True),
    ("长沙", "Changsha, China", 28.20, 112.97, True),
    ("郑州", "Zhengzhou, China", 34.75, 113.62, True),
    ("青岛", "Qingdao, China", 36.07, 120.38, True),
    ("济南", "Jinan, China", 36.65, 117.12, True),
    ("合肥", "Hefei, China", 31.82, 117.23, True),
    ("铜陵", "Tongling, China", 30.95, 117.81, True),
    ("泸县", "Lu County, Sichuan, China", 29.08, 105.44, True),
    ("泸州", "Luzhou, Sichuan, China", 28.87, 105.44, True),
    ("富源", "Fuyuan, Yunnan, China", 25.67, 104.25, True),
    ("昆明", "Kunming, China", 25.04, 102.71, True),
    ("银川", "Yinchuan, China", 38.49, 106.23, True),
    ("哈尔滨", "Harbin, China", 45.80, 126.53, True),
    ("沈阳", "Shenyang, China", 41.80, 123.43, True),
    ("大连", "Dalian, China", 38.91, 121.61, True),
    ("长春", "Changchun, China", 43.87, 125.34, True),
    ("福州", "Fuzhou, China", 26.07, 119.30, True),
    ("厦门", "Xiamen, China", 24.48, 118.09, True),
    ("南昌", "Nanchang, China", 28.68, 115.86, True),
    ("太原", "Taiyuan, China", 37.87, 112.55, True),
    ("石家庄", "Shijiazhuang, China", 38.04, 114.51, True),
    ("贵阳", "Guiyang, China", 26.65, 106.63, True),
    ("南宁", "Nanning, China", 22.82, 108.37, True),
    ("海口", "Haikou, China", 20.04, 110.20, True),
    ("三亚", "Sanya, China", 18.25, 109.51, True),
    ("兰州", "Lanzhou, China", 36.06, 103.83, True),
    ("西宁", "Xining, China", 36.62, 101.78, True),
    ("乌鲁木齐", "Urumqi, China", 43.83, 87.62, True),
    ("拉萨", "Lhasa, China", 29.65, 91.11, True),
    ("香港", "Hong Kong, China", 22.32, 114.17, True),
    ("澳门", "Macao, China", 22.20, 113.54, True),
    ("台湾", "Taiwan, China", 23.70, 121.00, True),
    ("台北", "Taipei, China", 25.03, 121.57, True),
    ("南海", "South China Sea", 15.00, 115.00, True),
    ("东海", "East China Sea", 29.50, 125.50, True),
    ("安徽", "Anhui, China", 31.86, 117.28, True),
    ("四川", "Sichuan, China", 30.65, 104.07, True),
    ("云南", "Yunnan, China", 25.05, 102.72, True),
    ("广东", "Guangdong, China", 23.13, 113.26, True),
    ("江苏", "Jiangsu, China", 32.06, 118.80, True),
    ("浙江", "Zhejiang, China", 30.27, 120.15, True),
    ("山东", "Shandong, China", 36.67, 117.02, True),
    ("河南", "Henan, China", 34.76, 113.65, True),
    ("河北", "Hebei, China", 38.04, 114.51, True),
    ("湖北", "Hubei, China", 30.58, 114.29, True),
    ("湖南", "Hunan, China", 28.20, 112.98, True),
    ("福建", "Fujian, China", 26.08, 119.30, True),
    ("陕西", "Shaanxi, China", 34.26, 108.95, True),
    ("山西", "Shanxi, China", 37.87, 112.56, True),
    ("辽宁", "Liaoning, China", 41.80, 123.43, True),
    ("吉林", "Jilin, China", 43.89, 125.32, True),
    ("黑龙江", "Heilongjiang, China", 45.75, 126.64, True),
    ("新疆", "Xinjiang, China", 43.79, 87.63, True),
    ("西藏", "Tibet, China", 29.65, 91.11, True),
    ("青海", "Qinghai, China", 36.62, 101.77, True),
    ("甘肃", "Gansu, China", 36.06, 103.82, True),
    ("贵州", "Guizhou, China", 26.58, 106.71, True),
    ("广西", "Guangxi, China", 22.82, 108.32, True),
    ("海南", "Hainan, China", 19.57, 109.95, True),
    ("江西", "Jiangxi, China", 28.68, 115.90, True),
    ("宁夏", "Ningxia, China", 38.47, 106.27, True),
    ("内蒙古", "Inner Mongolia, China", 40.82, 111.67, True),
    ("中国", "China", 35.00, 105.00, True),
    ("我国", "China", 35.00, 105.00, True),
    ("中方", "Beijing, China", 39.93, 116.39, True),
    ("民营经济", "Beijing, China", 39.93, 116.39, True),
    ("酒泉", "Jiuquan, China", 40.96, 100.29, True),
    ("文昌", "Wenchang, China", 19.61, 110.95, True),
    ("西昌", "Xichang, China", 28.25, 102.03, True),
    # World hotspots reported in Chinese media
    ("日本", "Tokyo, Japan", 35.68, 139.69, False),
    ("韩国", "Seoul, South Korea", 37.57, 126.98, False),
    ("俄罗斯", "Moscow, Russia", 55.75, 37.61, False),
    ("普京", "Moscow, Russia", 55.75, 37.61, False),
    ("乌克兰", "Kyiv, Ukraine", 50.45, 30.52, False),
    ("基辅", "Kyiv, Ukraine", 50.45, 30.52, False),
    ("美国", "Washington, United States", 38.90, -77.04, False),
    ("美军", "Washington, United States", 38.90, -77.04, False),
    ("佛罗里达", "Florida, United States", 27.99, -81.76, False),
    ("佛州", "Florida, United States", 27.99, -81.76, False),
    ("古巴", "Havana, Cuba", 23.11, -82.37, False),
    ("缅甸", "Myanmar", 19.75, 96.10, False),
    ("妙瓦底", "Myawaddy, Myanmar", 16.69, 98.51, False),
    ("泰国", "Bangkok, Thailand", 13.75, 100.51, False),
    ("印度", "New Delhi, India", 28.61, 77.21, False),
    ("以色列", "Israel", 31.77, 35.21, False),
    ("加沙", "Gaza", 31.50, 34.47, False),
    ("也门", "Sanaa, Yemen", 15.37, 44.19, False),
    ("胡塞", "Sanaa, Yemen", 15.37, 44.19, False),
    ("沙特", "Riyadh, Saudi Arabia", 24.64, 46.77, False),
    ("伊朗", "Tehran, Iran", 35.69, 51.39, False),
    ("苏丹", "Khartoum, Sudan", 15.50, 32.56, False),
    ("埃塞俄比亚", "Addis Ababa, Ethiopia", 9.04, 38.70, False),
    ("芬兰", "Helsinki, Finland", 60.17, 24.94, False),
    ("巴拉圭", "Asunción, Paraguay", -25.29, -57.64, False),
    ("厄瓜多尔", "Quito, Ecuador", -0.18, -78.47, False),
    ("巴西", "Brasília, Brazil", -15.78, -47.92, False),
    ("秘鲁", "Lima, Peru", -12.05, -77.04, False),
    ("智利", "Santiago, Chile", -33.45, -70.67, False),
)

_DOMESTIC_HINTS = re.compile(
    r"中国|我国|国内|央视|新华社|外交部|国防部|发改委|工信部|商务部|证监会|央行|警方通报|官方通报|超市|省|市|县|区"
)


def _classify_zh(title: str, section_name: str):
    cat = "Society"
    for name, pat in _CAT_RULES:
        if pat.search(title):
            cat = name
            break
    else:
        if section_name in ("Politics", "Diplomacy"):
            cat = "Politics"
        elif section_name == "Defense":
            cat = "Conflict"
        elif section_name == "Business":
            cat = "Business"
        elif section_name == "World":
            cat = "World"
    level = "critical" if _CRITICAL.search(title) else "major" if _MAJOR.search(title) else "watch"
    return cat, level


def _locate_zh(title: str, section_name: str, source: str):
    best = None
    best_pos = 10**9
    for token, label, lat, lon, is_cn in _ZH_PLACES:
        pos = title.find(token)
        if 0 <= pos < best_pos or (pos == best_pos and best is not None and len(token) > len(best[0])):
            best = (token, label, lat, lon, is_cn)
            best_pos = pos
    if best is not None:
        _, label, lat, lon, is_cn = best
        return label, lat, lon, is_cn
    if (
        section_name in ("China", "Politics", "Society", "On the Scene")
        or source in (_BAIDU, _TOUTIAO)
        or _DOMESTIC_HINTS.search(title)
    ):
        return "China", 35.0, 105.0, True
    return "Global", None, None, False


class _PaperCards(HTMLParser):
    """Pair a visible article heading only with its own card's <time>."""

    def __init__(self):
        super().__init__()
        self.rows = []
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "div":
            if self.depth:
                self.depth += 1
            elif "cardcontent__" in (attrs.get("class") or ""):
                self.depth = 1
                self.title = self.link = self.stamp = ""
                self.heading = False
        if not self.depth:
            return
        if tag == "a" and re.fullmatch(r"/newsDetail_forward_\d+", attrs.get("href") or ""):
            self.link = attrs["href"]
        if tag == "h2":
            self.heading = True
        if tag == "time":
            self.stamp = attrs.get("datetime")

    def handle_data(self, data):
        if self.depth and self.heading:
            self.title += data

    def handle_endtag(self, tag):
        if self.depth and tag == "h2":
            self.heading = False
        if self.depth and tag == "div":
            self.depth -= 1
            if not self.depth and self.title and self.link and self.stamp:
                self.rows.append((self.title, self.link, self.stamp, "", None))


def _rows(source, data, now):
    if source == _PAPER:
        page = _PaperCards()
        page.feed(data)
        page.close()
        yield from page.rows
    elif source == _CCTV:
        wrapper = re.fullmatch(r"\s*\w+\s*\((.*)\);?\s*", data, re.S)
        if wrapper:
            for row in json.loads(wrapper[1])["data"]["list"]:
                yield row.get("title"), row.get("url"), row.get("focus_date"), row.get("brief") or "", None
    elif source == _BAIDU:
        doc = json.loads(data)
        cards = doc.get("data", {}).get("cards", [])
        if cards:
            content = cards[0].get("content", [])
            entries = content[0].get("content", []) if content else []
            for rank, row in enumerate(entries[:35], start=1):
                if row.get("isTop"):
                    continue
                word = (row.get("word") or "").strip()
                url = (row.get("url") or "").strip()
                desc = (row.get("desc") or "").strip()
                if word and url:
                    # A live chart supplies observation time, not a publication timestamp.
                    stamp = now.isoformat()
                    yield word, url, stamp, desc, rank
    elif source == _TOUTIAO:
        doc = json.loads(data)
        for rank, row in enumerate(doc.get("data", [])[:35], start=1):
            title = (row.get("Title") or "").strip()
            url = (row.get("Url") or "").strip()
            hot_val = row.get("HotValue")
            desc = (
                f"今日头条热榜第 {rank} 位 · 热度 {int(hot_val):,}"
                if str(hot_val or "").isdigit()
                else f"今日头条热榜第 {rank} 位"
            )
            if title and url:
                stamp = now.isoformat()
                yield title, url, stamp, desc, rank
    elif source == _SINA:
        doc = json.loads(data)
        for row in doc.get("result", {}).get("data", []):
            title = (row.get("title") or "").strip()
            url = (row.get("url") or "").strip()
            ctime = row.get("ctime")
            intro = (row.get("intro") or "").strip()
            if title and url and str(ctime or "").isdigit():
                stamp = datetime.fromtimestamp(int(ctime), UTC).isoformat()
                yield title, url, stamp, intro, None
    elif "<!DOCTYPE" not in data:
        for item in ElementTree.fromstring(data).iterfind("./channel/item"):
            yield (
                item.findtext("title"),
                item.findtext("link"),
                item.findtext("pubDate"),
                item.findtext("description") or "",
                None,
            )


def _time(source, stamp):
    if source == _CNS:
        dt = parsedate_to_datetime(stamp)
    else:
        dt = datetime.fromisoformat(stamp)
        if source == _CCTV and dt.tzinfo is None:
            dt = dt.replace(tzinfo=_CST)
    if not dt.tzinfo:
        raise ValueError("Missing time zone")
    return dt.astimezone(UTC)


def _fetch(address, source=""):
    ua = (
        "ZhangLingo/2.0 (personal news reader)"
        if source == _PAPER
        else "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    )
    req = Request(address, headers={"User-Agent": ua})
    with urlopen(req, timeout=_TIMEOUT) as response:
        if urlsplit(response.url).netloc != urlsplit(address).netloc:
            raise ValueError("Unexpected redirect")
        raw = read_limited(response, _LIMIT)
    return raw.decode("utf-8-sig", errors="replace")


def _channel(source, section_name, address, now):
    if source == _CCTV:
        channel = urlsplit(address).path.strip("/")
        address = f"https://news.cctv.com/2019/07/gaiban/cmsdatainterface/page/{channel}_1.jsonp"
    items = []
    dated = 0
    for title, link, stamp, summary, hot_rank in _rows(source, _fetch(address, source), now):
        if not all(isinstance(value, str) and value.strip() for value in (title, link, stamp)):
            continue
        try:
            published = _time(source, stamp.strip())
            target = urlsplit(urljoin(address, link.strip()))
        except (TypeError, ValueError, OverflowError):
            continue
        if target.scheme not in ("http", "https") or target.netloc not in _HOSTS[source] or not target.path:
            continue
        dated += 1
        if not now - _DAY <= published <= now + timedelta(minutes=2):
            continue
        title = " ".join(unescape(unescape(title)).split())
        is_hotboard = source in (_BAIDU, _TOUTIAO)
        if len(title) < 6 or len(title) > 180 or _SKIP.search(title):
            continue
        if not is_hotboard and not _EVENT.search(title):
            continue
        if is_hotboard and (hot_rank or 99) > 12 and not _EVENT.search(title):
            continue
        keep_query = source == _BAIDU
        url = target._replace(scheme="https", query=target.query if keep_query else "", fragment="").geturl()
        category, level = _classify_zh(title, section_name)
        if hot_rank is not None and hot_rank <= 6 and level == "watch":
            level = "major"
        location, lat, lon, is_china = _locate_zh(title, section_name, source)
        clean_summary = " ".join(unescape(unescape(re.sub(r"<[^>]{1,2000}>", " ", summary or ""))).split())[:240]
        if not clean_summary:
            clean_summary = f"来自 {source} 的实时热点快讯。"
        plat = "baidu" if source == _BAIDU else "toutiao" if source == _TOUTIAO else "official"
        row = {
            "id": "cn-" + sha256(url.encode()).hexdigest()[:14],
            "title": title,
            "summary": clean_summary,
            "url": url,
            "source": source,
            "platform": plat,
            "sourceType": "social" if is_hotboard else "authoritative",
            "published": published.isoformat(timespec="seconds").replace("+00:00", "Z"),
            "category": category,
            "level": level,
            "location": location,
            "lat": lat,
            "lon": lon,
            "lang": "zh",
            "region": "china" if is_china else "global",
            "domesticSource": True,
        }
        if hot_rank is not None:
            row["hotRank"] = hot_rank
            row["observed"] = True
        items.append(row)
    if not dated:
        raise ValueError("No dated entries")
    return items


def _read(source, section_name, address, now, deadline):
    with _LOCKS[source]:
        if monotonic() >= deadline:
            raise TimeoutError
        return backoff.call(address, _channel, source, section_name, address, now, group=source)


def collect_china():
    """Return recent categorized domestic breaking items and per-section health."""
    now = datetime.now(UTC)
    deadline = monotonic() + _DEADLINE
    pool = FetchPool(max_workers=8, thread_name_prefix="china")
    tasks = [pool.submit(_read, source, name, address, now, deadline) for source, name, address in _SECTIONS]
    done, _ = wait(tasks, timeout=_DEADLINE)
    pool.shutdown(wait=False, cancel_futures=True)
    items, health = [], []
    seen_urls, seen_titles = set(), set()
    for (source, name, address), task in zip(_SECTIONS, tasks):
        report = {"name": f"{source} / {name}", "url": address, "ok": False, "count": 0}
        report["sourceType"] = "social" if source in (_BAIDU, _TOUTIAO) else "authoritative"
        health.append(report)
        try:
            if task not in done:
                raise TimeoutError
            entries = task.result()
        except Exception as exc:
            report["error"] = error_label(exc)
        else:
            report["ok"] = True
            for entry in entries:
                key = re.sub(r"\W+", "", entry["title"]).replace("我国", "中国")[:24]
                if entry["url"] not in seen_urls and key not in seen_titles:
                    items.append(entry)
                    seen_urls.add(entry["url"])
                    seen_titles.add(key)
                    report["count"] += 1
    items.sort(key=lambda row: (row.get("hotRank") or 999, -datetime.fromisoformat(row["published"]).timestamp()))
    return items, health
