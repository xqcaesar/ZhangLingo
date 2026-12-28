"""Local Edge test server. Start via edge.cjs. Never launch the tray or open a user's store."""

from __future__ import annotations

import datetime as dt
import json
import logging
from pathlib import Path
import shutil
import sys
import tempfile
import threading

BASE = Path(__file__).resolve().parents[1]


def seed_news(news, now):
    # Handwritten bilingual examples. Links use reserved example.org addresses only.
    reports = [
        (
            "Tokyo, Japan",
            35.68,
            139.69,
            "Tokyo opens its riverside observatory for a night under the stars",
            "东京河畔天文台开放夜间观星",
            "Astronomy clubs are sharing telescopes along the river. Visitors can also learn how a detector measures the flux of light.",
            "天文社团在河边架起望远镜，参观者还可以了解探测器如何测量光通量。",
            "Technology",
            "official",
            "City Desk",
        ),
        (
            "Shanghai, China",
            31.23,
            121.47,
            "A student map links the city’s quiet reading rooms",
            "大学生绘制城市安静阅读空间地图",
            "The map includes opening hours, accessible entrances and transit stops.",
            "地图标明了开放时间、无障碍入口和附近车站。",
            "Society",
            "zhihu",
            "Zhihu",
        ),
        (
            "Sydney, Australia",
            -33.87,
            151.2,
            "A field guide to the night sky in the southern hemisphere",
            "南半球夜空观测指南",
            "The new guide helps beginners identify the Southern Cross on a clear evening.",
            "这份新指南帮助初学者在晴朗的夜晚辨认南十字座。",
            "Nature",
            "bluesky",
            "Bluesky",
        ),
        (
            "Chengdu, China",
            30.66,
            104.06,
            "Volunteers record the first winter birds in city wetlands",
            "志愿者记录城市湿地的首批越冬候鸟",
            "Volunteers have started mapping winter habitats along the river.",
            "志愿者开始记录沿河的候鸟越冬栖息地。",
            "Nature",
            "weibo",
            "Weibo",
        ),
        (
            "Helsinki, Finland",
            60.17,
            24.94,
            "What makes a public library feel like home?",
            "一座公共图书馆，怎样让人感到宾至如归？",
            "The design team explains its approach to natural light, sound and shared spaces.",
            "设计团队分享了处理自然光、声音与公共空间的经验。",
            "Society",
            "hn",
            "Hacker News",
        ),
        (
            "Beijing, China",
            39.9,
            116.4,
            "Researchers test a new method for cooling small chips",
            "研究团队测试微型芯片散热新方法",
            "The team measured heat flux across thin films.",
            "研究人员测量了穿过薄膜的热通量。",
            "Technology",
            "bilibili",
            "Bilibili",
        ),
        (
            "Nairobi, Kenya",
            -1.29,
            36.82,
            "A community garden brings fresh produce to local schools",
            "社区花园为附近学校提供新鲜蔬菜",
            "Students grow vegetables in the school garden.",
            "学生们在校内花园种植蔬菜。",
            "Society",
            "reddit",
            "Reddit",
        ),
        (
            "Hangzhou, China",
            30.27,
            120.15,
            "A new walking trail weaves between tea fields",
            "茶园间新添一条步行小径",
            "A short footpath connects the lake to nearby villages.",
            "新步道把湖边和附近的村庄连接起来。",
            "Nature",
            "toutiao",
            "Toutiao Hot",
        ),
        (
            "London, United Kingdom",
            51.51,
            -0.12,
            "An open collection of historic maps goes online",
            "历史地图开放馆藏上线",
            "Readers can compare streets across several centuries.",
            "读者可以对比几个世纪以来的街区变迁。",
            "Society",
            "official",
            "City Desk",
        ),
        (
            "San Francisco, United States",
            37.77,
            -122.42,
            "A tiny computer models the ocean in real time",
            "微型计算机实时模拟海洋",
            "The project is built on open data.",
            "项目以开放数据为基础。",
            "Technology",
            "mastodon",
            "Mastodon",
        ),
    ]
    rows = []
    for i, (location, lat, lon, en, zh, body, detail, category, platform, source) in enumerate(reports):
        domestic = location.endswith(", China")
        rows.append(
            {
                "id": f"story-{i}",
                "published": (now - dt.timedelta(minutes=6 + i * 7)).isoformat(),
                "region": "china" if domestic else "global",
                "lang": "zh" if domestic else "en",
                "sourceType": "social" if platform != "official" else "authoritative",
                "url": f"https://example.org/story/{i}",
                "source": source,
                "platform": platform,
                "category": category,
                "title": zh if domestic else en,
                "titleEn": en,
                "titleZh": zh,
                "summary": detail if domestic else body,
                "summaryEn": body,
                "summaryZh": detail,
                "level": "critical" if i == 0 else "major" if i < 5 else "watch",
                "location": location,
                "lat": lat,
                "lon": lon,
            }
        )
    checked = (now - dt.timedelta(minutes=5)).isoformat()
    news.atomic_json(
        news.CACHE,
        {
            "checked": checked,
            "success": checked,
            "items": [r for r in rows if r["lang"] == "en"],
            "china": [r for r in rows if r["lang"] == "zh"],
            "health": [
                {"name": row["source"], "url": row["url"], "ok": True, "count": 1, "sourceType": row["sourceType"]}
                for row in rows
            ],
        },
    )
    news.import_edition(
        {
            "date": now.date().isoformat(),
            "asOf": checked,
            "title": "A night under the stars in Tokyo",
            "titleZh": "在东京的星空下",
            "stories": [rows[0], rows[1], rows[5], rows[6]],
            "overview": "In Tokyo, astronomy clubs are sharing telescopes along the river. In Shanghai, students have mapped quiet rooms for reading. We also visit a lab that measures heat flux in thin films.",
            "overviewZh": "东京的天文社团在河边架起望远镜，上海的学生绘制出一张城市阅读地图。我们还将走进一间测量薄膜热通量的实验室。",
            "words": [
                {
                    "term": "flux",
                    "zh": "通量",
                    "meaning": "Flow through a surface.",
                    "meaningZh": "通过某一表面的流量。",
                    "example": "The sensor measures heat flux.",
                    "exampleZh": "传感器测量热通量。",
                }
            ],
            "quiz": [
                {
                    "question": "What did the students map?",
                    "questionZh": "学生绘制了什么地图？",
                    "answer": "Quiet reading rooms.",
                    "answerZh": "安静的阅读空间。",
                }
            ],
        }
    )


def seed_vocab(vocab):
    terms = [
        ("semi", "epitaxial growth", "外延生长"),
        ("thermal", "heat flux", "热通量"),
        ("eda", "logic synthesis", "逻辑综合"),
        ("ai", "regularization", "正则化"),
        ("academic", "converge", "收敛"),
    ]
    seed = [
        {
            "term": f"{term} {level}-{index}",
            "zh": zh,
            "domain": domain,
            "level": level,
            "meaning": "A technical expression used in research.",
            "example": f"We studied {term}.",
            "exampleZh": f"我们研究了{zh}。",
        }
        for domain, term, zh in terms
        for level in (1, 2, 3)
        for index in (1, 2)
    ]
    if "--sample-seed" in sys.argv:
        # Explicit opt-in to the distributed read-only dictionary for design previews.
        seed = json.loads((BASE / "data" / "research_vocab.json").read_text("utf-8-sig"))
    vocab.LEXICON_PATH.write_text(json.dumps(seed), encoding="utf-8")
    vocab.STREAM_PATH.write_text(
        json.dumps(
            {
                "items": [
                    {
                        "term": "thin-film thermometry",
                        "domain": "thermal",
                        "zh": "薄膜测温",
                        "level": 3,
                        "meaning": "Temperature measurement using a thin-film sensor.",
                        "example": "We applied thin-film thermometry to the device.",
                        "exampleZh": "我们采用薄膜测温法测量了器件温度。",
                        "streamed": True,
                        "addedDate": vocab.today_cst(),
                        "source": "Lab notes",
                        "sourceUrl": "https://example.org/paper",
                        "sourceTitle": "Temperature measurements in small devices",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    words = vocab.get_vocab_state()
    for word in words["daily"][:2]:
        vocab.toggle_mastered(word["term"], True)


def seed_tasks(tasks, today):
    samples = [
        (0, "整理器件测试数据", "todo", "提取转移曲线，复核亚阈值摆幅"),
        (0, "课题组论文讨论", "event", "理科楼 218 · 带上图表"),
        (1, "热传导课程", "event", "201 会议室"),
        (2, "提交实验记录", "todo", ""),
        (4, "整理本周文献", "todo", "Zotero"),
        (9, "器件建模报告", "goal", "完成建模与结果复核"),
        (38, "第一轮流片分析", "goal", ""),
        (None, "梳理综述阅读提纲", "goal", ""),
        (None, "预约显微镜", "todo", ""),
        (-1, "检查实验日志", "todo", ""),
        (0, "打印报告", "todo", ""),
    ]
    for i, (offset, title, kind, notes) in enumerate(samples):
        due = (
            (today + dt.timedelta(days=offset)).isoformat() + ("T16:00" if i % 2 else "T11:30")
            if offset is not None
            else ""
        )
        tasks.create_task(
            dict(
                title=title,
                kind=kind,
                dueAt=due,
                notes=notes,
                progress=17 + i * 4,
                repeat="weekly" if i == 1 else "none",
            )
        )
    last = next(t for t in tasks.list_tasks()["tasks"] if t["title"] == "打印报告")
    tasks.update_task(last["id"], {"done": True})


def seed_time(tracker):
    today = dt.date.fromisoformat(tracker.today_str)
    totals = [25462, 30564, 26800, 17882, 32400, 23898, 21884, 26980, 31501, 36612, 26836, 14761, 9212, 25234]
    for j in range(31):
        day = (today - dt.timedelta(days=j)).isoformat()
        tracker.history[day] = {"active_sec": totals[j % 14], "idle_sec": 1200 + j * 32}
    tracker.today_active = 25462
    tracker.today_idle = 2104
    tracker.session_active = 2221
    tracker.fg_friendly = "VS Code"
    for exe, name, sec in [
        ("Code", "VS Code", 8671),
        ("msedge", "Microsoft Edge", 5310),
        ("Zotero", "Zotero", 3180),
        ("WeChat", "微信", 2470),
        ("PotPlayer", "PotPlayer", 2116),
        ("Origin", "Origin", 1940),
        ("explorer", "文件资源管理器", 1775),
    ]:
        tracker.apps[exe] = dict(exe_name=exe + ".exe", friendly_name=name, exe_path="", active_sec=sec)
    for h, sec in enumerate(
        [
            1200,
            210,
            0,
            0,
            0,
            0,
            0,
            360,
            1840,
            2700,
            3172,
            2100,
            540,
            900,
            1800,
            2760,
            3420,
            2270,
            825,
            0,
            1000,
            820,
            700,
            0,
        ]
    ):
        tracker.hourly[h] = {"sec": sec, "apps": {"VS Code": sec} if sec else {}}


class FakeTray:
    auto = True

    def is_autostart_enabled(self):
        return self.auto

    def set_autostart(self, value):
        self.auto = value
        return True

    def request_window_icons(self):
        pass

    def request_quit(self):
        pass


def serve(root, check=None):
    for src in BASE.glob("*.py"):
        shutil.copyfile(src, root / src.name)
    shutil.copyfile(BASE / "zhanglingo.ico", root / "zhanglingo.ico")
    (root / "data").mkdir()
    sys.path.insert(0, str(root))
    import server
    import tasks
    import screentime
    import vocab
    import translator

    for module in (server, tasks, screentime, vocab, translator, server.news):
        if Path(module.__file__).resolve().parent != root:
            raise RuntimeError("Tests require a disposable application root")
    server.STATIC = BASE / "static"
    server.news.warm_translations = lambda *args, **kwargs: None
    server.scan = lambda: None
    translator._run_worker = lambda *a: None
    server.notices._push = lambda *args, **kwargs: True
    vocab.stream_and_refresh = lambda *a: dict(vocab.get_vocab_state(), streamResult=dict(ok=True, added=0))
    server.tray = FakeTray()
    server.tracker = screentime.ScreenTimeTracker()
    seed_time(server.tracker)
    now = server.news.NOW().astimezone(server.news.SH)
    seed_news(server.news, now)
    seed_vocab(vocab)
    seed_tasks(tasks, now.date())
    http = server.http_server = server.AppServer(("127.0.0.1", 0), server.Handler)
    server.PORT = http.server_port
    server.ORIGIN = f"http://127.0.0.1:{server.PORT}"
    if server.PORT == 17386:
        raise RuntimeError("Refusing production port")
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    try:
        if check:
            check(server)
        else:
            print(server.ORIGIN, flush=True)
            sys.stdin.readline()
    finally:
        server.STOP_EVENT.set()
        server.EVENTS.close()
        http.shutdown()
        http.server_close()
        thread.join(2)
        logging.shutdown()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="zhanglingo-ui-") as folder:
        serve(Path(folder).resolve())
