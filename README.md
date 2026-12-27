<div align="center">
  <img src="static/art/png/icon-192.png" width="96" height="96" alt="ZhangLingo Logo">
  <h1>ZhangLingo</h1>
  <p><strong>多邻国风 Windows 本地效率与全球资讯工作台 · 零云端 API 费用 · 超低内存常驻</strong></p>
  <p>
    Live 3D Global Social Pulse · Bilingual Daily Brief · Streaming Research Vocabulary · Adaptive Task Reminders · Screen-Time Monitor
  </p>
  <p>
    <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?style=flat-square&logo=windows" alt="Windows">
    <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python">
    <img src="https://img.shields.io/badge/Cloud%20LLM%20API-Not%20Required-58CC02?style=flat-square" alt="Zero Cloud LLM Cost">
    <img src="https://img.shields.io/badge/Frontend-Zero%20Build%20ES%20Modules-FF9600?style=flat-square" alt="Zero Build Frontend">
  </p>
</div>

---

**ZhangLingo** 是一款运行在 Windows 系统托盘的轻量级本地应用（常驻内存约 20–30 MB），将全球实时社交热点与 3D 地球、双语每日简报、每日流式论文科研词本、日程/长期任务智能提醒以及轻时屏幕使用时间监控集成在同一个简洁桌面窗口中。

所有数据默认仅保存在本机 `data/` 目录，**无需任何云端大模型 API Key 或付费订阅**；关闭窗口后缩回托盘继续低内存计时与提醒，点击「彻底退出」即时落盘并完全释放端口。

> **演示说明**：下方全部界面截图均由内置隔离测试夹具（[`tests/ui_fixture.py`](tests/ui_fixture.py)）生成的**虚拟演示数据**渲染，不含任何真实个人数据。

---

## 界面预览（Demo Showcase）

### 1. 全球热榜与交互式 3D 地球（`#map`）
支持 `EN` / `双语` / `中文` 一键切换，默认聚合国内外热门社交平台与重大突发置顶追踪，支持 60fps 拖拽缩放、点击地理热点阅读、全文检索与键盘浏览（`J` / `K` 移动、`/` 搜索、`Esc` 返回）。

![Explore 3D Globe](docs/screenshots/map.png)

### 2. 每日双语简报（`#brief`）
每日自动按公开来源整理可溯源的双语精读清单（亦支持手动导入自定义 JSON 简报），内置目录跳转、浏览器语音导读、划词查义与阅读自测。

![Daily Brief](docs/screenshots/brief.png)

### 3. 流式科研词本与 3D 闪卡（`#words`）
内置 250 词三档基础科研词库（覆盖半导体器件、热物理与传热、EDA/电路、AI 计算及高阶学术写作），并支持从 arXiv 与 APS *Physical Review Applied* 最新论文流式采词；支持动态难度配置、一键划掉熟词自动升难补词，以及带快捷键（`Space` 翻面、`K` 熟记、`←`/`→` 切换）的 3D 闪卡。

| 词表与动态难度 | 3D 闪卡练习 |
| :---: | :---: |
| ![Research Wordbook](docs/screenshots/words.png) | ![3D Flashcards](docs/screenshots/flash.png) |

### 4. 清单、日程与长期目标智能回访（`#tasks`）
支持自然语言快捷录入（按 `N` 输入如「周二下午3点 组会 会议室201」即时预览解析结果）、月历视图、待办/课会多阶段临期提醒、长期目标按剩余时间自适应低频回访、误删二次确认 + 7 天回收站恢复，以及 Windows 原生 HiDPI 多邻国风桌面浮层弹窗（离开/锁屏期间自动暂停倒计时）。

![Tasks and Schedule](docs/screenshots/tasks.png)

### 5. 轻时屏幕使用时间监控（`#time`）
每秒低开销采样前台应用与空闲/锁屏状态，提供分类环形图、24 小时分布表盘、带小时纵坐标与前 7 日均值线的 7/14 天趋势柱图、31 天活跃热力图、应用一键重分类、护眼定时休息提醒与 CSV 导出。

![Screen Time Monitor](docs/screenshots/time.png)

---

## 核心特性

- **六页一色一角色**：探索（猫头鹰）、简报（记者狐狸）、词本（学者猫）、清单（教练熊）、轻时（冰川企鹅）、收藏（小熊猫），告别单调同质界面。
- **完全离线可控的隐私设计**：仅监听 `127.0.0.1:17386`，不上传个人日程、学习进度或屏幕使用记录；关键数据写入均经原子临时文件 + `os.fsync` + 占锁重试 + 滚动 `.bak.json` 与每日快照保护。
- **短生命周期子进程翻译**：如需离线中英互译，翻译引擎（CTranslate2 + SentencePiece）仅在需要翻译新词条时拉起短命子进程，跑完即退出交还内存，主服务常驻零 ML 内存负担。
- **零构建前端**：原生 ES Modules + 模块化 CSS + 本地化字体与矢量图标，无需打包步骤即可直接运行或二次修改。

---

## 快速开始（Windows 10 / 11）

### 1. 克隆仓库并安装依赖

```powershell
git clone https://github.com/xqcaesar/ZhangLingo.git
cd ZhangLingo
python -m pip install -r requirements.txt
```

> 本项目已在 Python 3.14 + `pywin32==312` + `Pillow==12.0.0` + Windows Microsoft Edge 环境下验证通过。

### 2. 启动桌面应用

```powershell
# 启动后台托盘服务并打开 Edge 无框应用窗口
pythonw open.pyw

# 仅在系统托盘启动后台监控（适合开机自启）
pythonw open.pyw --monitor
```

启动后默认访问地址为 `http://127.0.0.1:17386/`，支持通过 `#map` / `#brief` / `#words` / `#tasks` / `#time` / `#saved` 直达任意页面，按 `?` 可随时查看全部快捷键。

### 3. 可选：启用本地离线中英互译模型

仓库不包含大体积二进制模型权重。如果不放置模型，应用仍可正常抓取新闻、词流、记录轻时与日程；若希望启用离线中英互译，可将 CTranslate2 格式的 Opus-MT 模型分别放入：
- `data/models/en_zh/`
- `data/models/zh_en/`

---

## 项目结构

```text
ZhangLingo/
├── open.pyw                # Windows 启动入口（拉起托盘服务 + Edge --app 窗口）
├── server.py               # 本机 127.0.0.1:17386 HTTP 服务与定时调度
├── events.py / notices.py  # SSE 实时事件流与提醒动作分发
├── tray.py                 # Windows 系统托盘、快捷方式与开机自启
├── desktop_popup.py        # 原生 HiDPI 多邻国风桌面浮层卡片（UpdateLayeredWindow）
├── windows_session.py      # 锁屏 / 键鼠空闲检测
├── safe_io.py              # 原子落盘、fsync、占锁重试与备份工具
├── news.py / network.py    # 并发采集调度、退避缓存与每日简报归档
├── social.py / china.py / feeds.py  # 国内外社交热榜、快讯与权威信源
├── vocab.py / vocab_stream.py       # 科研词本动态难度引擎与 arXiv/APS 论文流式采词
├── tasks.py                # 待办/课会/长期目标 CRUD、自适应提醒与 7 天回收站
├── screentime.py           # 轻时屏幕时间监控、应用图标缓存与 CSV 导出
├── translator.py           # 独立短命子进程离线翻译器与缓存
├── data/                   # 内置 places.json 与 research_vocab.json；运行期个人数据均被 .gitignore 忽略
├── static/                 # 零构建前端（ES Modules、CSS、3D 地球、矢量插画与字体）
├── docs/                   # 维护指南与虚拟演示截图
└── tests/                  # Python 单元测试、Node 逻辑测试与隔离 Edge 端到端测试
```

---

## 测试与维护

所有自动化测试均在临时目录和随机端口运行，**绝不触碰正式 `data/` 目录**：

```powershell
# 后端单元测试（52 项）
python -m unittest discover -s tests

# 前端纯逻辑测试（25 项）
node --test tests/*.test.mjs

# 完整浏览器 UI / 无障碍 / 布局检查（需在 tests/ 安装开发依赖）
npm.cmd ci --prefix tests --ignore-scripts --no-audit --no-fund
npm.cmd --prefix tests run lint
npm.cmd --prefix tests run layouts
```

更多架构边界、接口规范、数据恢复与演示截图重新生成方式见 [维护指南 (`docs/maintenance.md`)](docs/maintenance.md)。
