<div align="center">
  <img src="static/art/png/icon-192.png" width="96" height="96" alt="ZhangLingo Logo">
  <h1>ZhangLingo</h1>
  <p><strong>Windows 本地工作台 · 双语阅读、科研英语、日程与轻时统计</strong></p>
  <p>v16.1 · 明亮、夜间与跟随系统</p>
  <p><a href="https://github.com/xqcaesar/ZhangLingo/releases/latest"><strong>⬇ 下载 Windows 便携版</strong></a> · 解压即用</p>
  <p>
    <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?style=flat-square&logo=windows" alt="Windows">
    <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python">
    <img src="https://img.shields.io/badge/Cloud%20LLM%20API-Not%20Required-58CC02?style=flat-square" alt="Zero Cloud LLM Cost">
    <img src="https://img.shields.io/badge/Frontend-Zero%20Build%20ES%20Modules-FF9600?style=flat-square" alt="Zero Build Frontend">
  </p>
</div>

---

**ZhangLingo** 在 Windows 托盘常驻。窗口里可以查看全球热榜、精读双语简报、练习科研词汇、管理日程和查看屏幕使用时间。关掉窗口后继续计时和提醒，点「彻底退出」会保存进度并停止本机服务。

任务、词本进度和轻时记录保存在本机 `data/`，收藏和阅读偏好保存在当前浏览器配置中。界面插画、字体和地球纹理随程序提供。新闻和论文更新需要联网，无需付费的云端大模型密钥。

**调节外观**　点击右上角的齿轮，或在报道、简报和收藏里点击 **Aa**。默认明亮，可选夜间或跟随系统。三个字号即时预览。新弹出的桌面提醒使用所选配色。

全部截图使用[隔离环境中的虚构示例](tests/ui_fixture.py)。[美术资源、字体与生成提示词](docs/artwork.md) · [验证记录](docs/validation-v16.md) · [维护指南](docs/maintenance.md)

## 界面预览

### 全球热榜与交互式地球

拖动旋转地球，滚轮缩放，点击标记查看当地报道。在「热门」「国内」「海外」中切换，或按 `/` 搜索标题、地点和平台。按 `J` 和 `K` 逐条浏览，`Esc` 返回列表。支持英文、双语和中文。

![明亮模式下的地球和热榜](docs/screenshots/map.png)

<details>
<summary>查看夜间星空、地球与热榜</summary>

![夜间探索](docs/screenshots/map-night.png)

</details>

### 每日双语简报

每日整理可追溯来源的阅读清单，支持导入自定义 JSON 简报。目录标出当前文章，窄窗口可展开目录。切换字号和语言时保留阅读位置。正文提供朗读、词义提示和阅读自测。

| 日间港城 | 夜间灯塔 |
| --- | --- |
| ![明亮简报](docs/screenshots/brief.png) | ![夜间简报](docs/screenshots/brief-night.png) |

<details>
<summary>查看窄屏阅读和字号预览</summary>

<img src="docs/screenshots/compact-reader.png" alt="窄屏精读" width="300">
<img src="docs/screenshots/reading-settings.png" alt="阅读设置" width="300">

</details>

### 科研词本与 3D 闪卡

250 个基础词分为三档，覆盖半导体器件、热物理与传热、EDA 与电路、人工智能和学术英语。可从 arXiv 和 APS 的新论文补充专业词汇，调整难度，展开例句并跟读。点击「熟记」或在闪卡中按 `K`，保存成功后单词会沿斜线碎散。普通词卡留下划线，点「已熟记」可撤销。勾选「隐藏熟词」后，后面的卡片会补位。闪卡会自动进入下一张。

**调节动效**　右上角齿轮 → 界面动效。关闭后熟记、任务完成、收藏与答题都会立即显示结果。系统开启「减少动态效果」时也会跳过过渡。

![科研词本](docs/screenshots/words.png)

| 先看单词，按空格翻面 | 对照释义，按 K 标记熟记 |
| --- | --- |
| ![闪卡正面](docs/screenshots/flash-front.png) | ![闪卡背面](docs/screenshots/flash.png) |

### 清单与日程

按 `N` 输入「周二下午3点 组会 会议室201」，核对解析结果后保存。月历支持方向键选日，`Page Up` 和 `Page Down` 翻月。待办和课会可分阶段提醒，长期目标按剩余时间回访。误删后可撤销，回收站保留 7 天。

![清单与日程](docs/screenshots/tasks.png)

<details>
<summary>查看 Windows 桌面提醒的夜间配色</summary>

![四类桌面提醒示例](docs/screenshots/reminders-night.png)

</details>

### 轻时

查看应用分类、24 小时分布、7 或 14 天趋势和近 31 天记录。悬停或聚焦图形查看具体用时，点日期切换到当日排行。支持调整分类、设置休息提醒和导出 CSV。

| 分类与趋势 | 夜间分时表盘 |
| --- | --- |
| ![轻时概览](docs/screenshots/time.png) | ![分时表盘](docs/screenshots/hourly-night.png) |

### 收藏夹

热榜和简报共享收藏状态。可以搜索地点、来源与标题，按收藏或发布时间排序，直接朗读或回到原文。

![收藏夹](docs/screenshots/saved.png)

---

## 下载使用（Windows 10 / 11，x64）

**[下载 Windows 便携版 · v16.1](https://github.com/xqcaesar/ZhangLingo/releases/download/v16.1/ZhangLingo-v16.1-windows-x64.zip)**　[查看最新发布和校验值](https://github.com/xqcaesar/ZhangLingo/releases/latest)

1. 下载约 28 MiB 的 ZIP，完整解压到自己的文档目录等可写位置。
2. 双击 **`ZhangLingo.exe`**。保留旁边的 `app` 和 `runtime` 文件夹。便携版已带运行环境，无需另装 Python。
3. 打开「科研词本」试试闪卡。空格翻面，`K` 标记熟记，`Esc` 返回。新闻与论文初次加载需要网络。

关掉窗口后，轻时仍会在本机记录应用使用时长并提供提醒。要停止运行，在系统托盘菜单中点「彻底退出」。便携版的任务、学习和使用记录保存在 `app/data/`。分享给朋友时请发送下载链接，避免把自己使用过的文件夹传出去。

便携版未做商业代码签名，也不带离线机器翻译模型和推理组件。需要自行配置翻译功能或开发环境时，请使用下方的源码版。已有旧版的用户请先彻底退出并备份自己的数据。

## 从源码运行（Windows 10 / 11）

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
├── desktop_icons.py        # 按 Windows 显示缩放匹配托盘和应用窗口图标
├── desktop_popup.py        # 原生 HiDPI 双主题提醒卡片（UpdateLayeredWindow）
├── popup_style.py          # 桌面卡片配色和 Windows 应用主题解析
├── windows_session.py      # 锁屏 / 键鼠空闲检测
├── safe_io.py              # 原子落盘、fsync、占锁重试与备份工具
├── news.py / network.py    # 并发采集调度、退避缓存与每日简报归档
├── social.py / china.py / feeds.py  # 国内外社交热榜、快讯与权威信源
├── vocab.py / vocab_stream.py       # 科研词本动态难度引擎与 arXiv/APS 论文流式采词
├── tasks.py                # 待办/课会/长期目标 CRUD、自适应提醒与 7 天回收站
├── screentime.py           # 轻时屏幕时间监控、应用图标缓存与 CSV 导出
├── translator.py           # 独立短命子进程离线翻译器与缓存
├── data/                   # 基础词库和地点表随仓库提供，运行期数据忽略提交
├── static/                 # 零构建前端（ES Modules、CSS、3D 地球、矢量插画与字体）
├── docs/                   # 维护指南与虚拟演示截图
└── tests/                  # Python 单元测试、Node 逻辑测试与隔离 Edge 端到端测试
```

---

## 构建 Windows 便携版

在带有 .NET Framework 4.x 编译器、Git 和 Python 3.14 的 Windows x64 上，从已提交的 Git 仓库根目录执行。

```powershell
python packaging/portable.py --output "$env:TEMP\ZhangLingo-release"
```

脚本从当前提交提取程序、静态资源和两份公开词表，使用 [Python 官方嵌入包](https://www.python.org/downloads/release/python-31411/)、[pywin32](https://pypi.org/project/pywin32/312/) 和 [Pillow](https://pypi.org/project/pillow/12.0.0/) 构建。下载项会核对 SHA-256。可使用 `--cache` 指向已下载的依赖归档。第三方许可保留在便携包的 `runtime` 和 `app/static` 中。

## 测试与维护

在项目根目录运行以下命令。涉及写入的测试使用临时数据。Edge 测试使用独立的本机随机端口。

```powershell
# Python 测试（66 项）
python -m unittest discover -s tests

# 前端逻辑测试（30 项）
node --test tests/*.test.mjs

# 完整浏览器 UI / 无障碍 / 布局检查（需在 tests/ 安装开发依赖）
npm.cmd ci --prefix tests --ignore-scripts --no-audit --no-fund
npm.cmd --prefix tests run lint
npm.cmd --prefix tests run layouts
node tests/edge.cjs --layouts --dark --large --sample-seed
node tests/edge.cjs --interactions --sample-seed
node tests/edge.cjs --memory --sample-seed
node tests/edge.cjs --motion --sample-seed
node tests/edge.cjs --startup
# 可选，在独立的临时 Edge 应用窗口中验证图标
python -I -X utf8 tests/edge_icons.py
```

更多架构边界、接口规范、数据恢复与演示截图重新生成方式见 [维护指南 (`docs/maintenance.md`)](docs/maintenance.md)。
