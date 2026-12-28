# 维护指南 · v16.1

服务状态应显示 `version=16` 和 `build="16.1"`。首次接手请先查当前实例，再看[本版的验证记录](validation-v16.md)和[界面资源说明](artwork.md)。

## 先确认正在运行的实例

正式入口为 `open.pyw`，写入由 `server.py` 负责。任务和采词使用北京时间，轻时按 Windows 本地日期切日。服务地址固定为 `http://127.0.0.1:17386`。保留原桌面快捷方式、注册表启动值、浏览器配置和模型路径。

```powershell
$origin = 'http://127.0.0.1:17386'
$health = Invoke-RestMethod -Uri "$origin/api/status" -TimeoutSec 3
$health | Select-Object service,version,build,pid,tray,tracker,ramMB
Get-CimInstance Win32_Process -Filter "ProcessId=$($health.pid)" | Select-Object ExecutablePath,CommandLine
```

`ramMB` 是主进程瞬时工作集，不含 Edge 和短时翻译子进程。联网扫描、加载图标和绘制弹窗时会波动。若端口被其他应用占用，先确认来源。启动服务时的异常写入 `data/service.log`。请勿把真实任务、浏览器存储、使用历史、日志或本地笔记里的个人信息发到公共仓库。

## 模块边界

| 入口 | 责任 |
| --- | --- |
| `static/index.html`、`static/app.js` | 加载原生 ES 模块。路由切换时终止上页的事件监听，停止语音，隐藏或恢复地球。 |
| `static/desk.css`、`static/css/`、`static/art/` | 全局色板、控件、导航、页面布局与六套主题背景。更新静态入口时同步调整版本查询参数。 |
| `static/js/state.js`、`i18n.js`、`ui.js`、`sync.js` | 偏好、三种显示模式、转义、焦点、模态框、实时事件和版本化请求。浏览器存储兼容旧 `dispatch.*`。 |
| `motion.js`、`static/css/motion.css` | 按钮、切页、熟记、任务完成和进度反馈。动效开关复用 `state.js` 的 `motion()`。 |
| `appearance.js`、`readingTools.js`、`readingPosition.js` | 首屏外观、字号选项、跨窗口更新。重排时用文章标识和段内位置恢复阅读进度。 |
| `mapView.js`、`feed.js`、`static/globe.js`、`geo.js`、`surface.js`、`mapLabels.js` | 热门、国内和海外，紧急消息置顶，常规混排以社交和媒体约 7∶1 为目标。优先 WebGL，必要时用 Canvas。地球移出视图时停止绘制。 |
| `briefView.js`、`editionNav.js`、`savedView.js`、`story.js`、`library.js`、`glossary.js` | 简报、收藏、来源、多语言正文、选词与词本联动。同一条实时消息和导入报道可以共享收藏状态。 |
| `tasksView.js`、`taskCalendar.js`、`taskEditor.js`、`schedule.js` | 识别时间、地点、重复周期与类型。只给出可修改的预览。歧义和无效日期按普通文本处理。 |
| `wordsView.js`、`wordCards.js`、`wordSettings.js` | 词表、例句、来源、翻卡与筛选。熟记数据以服务端返回为准。 |
| `timeView.js`、`timeCharts.js`、`chartInteractions.js`、`timeSettings.js` | 分类环、24 小时表盘、7 / 14 日柱形、31 日热力图和日期联动。平均线使用选中日期之前 7 天的有效记录。 |
| `server.py`、`events.py`、`notices.py` | 本机 HTTP 路由、定时检查、SSE 事件合并、提醒动作及有序退出。实时连接有上限，失联时可见窗口退回轮询。 |
| `news.py`、`network.py`、`feeds.py`、`china.py`、`social.py` | 有界网络并发、响应大小限制、超时和退避、来源合并、简报归档和只读翻译快照。 |
| `translator.py`、`vocab.py`、`vocab_stream.py` | 子进程翻译、缓存、词汇难度、批次、论文采词。耗时网络请求结束后重新读取进度，避免覆盖用户期间的操作。 |
| `safe_io.py`、`tasks.py`、`screentime.py` | 同目录唯一临时文件、刷盘、原子替换、短暂占锁重试。删除时先存可恢复副本。轻时写入失败会保留待重试的日数据。 |
| `tray.py`、`windows_session.py`、`desktop_popup.py`、`popup_style.py` | Windows 消息循环、锁屏和空闲检测、DPI 自适应提醒。桌面动作复用任务更新逻辑并通知页面。 |

## 交互动效和内存

- 熟记、收藏和勾选任务都以保存结果为准。只有当前窗口的操作才触发成功反馈。词本保留未变动的卡片、展开的例句和输入焦点。闪卡先保存，再切到下一张。
- `cutWord` 把原文放在六个装饰性文字切片里，切片不接收点击，也不加入无障碍名称。任一时刻最多一组切片，465 毫秒后清理。常规短动效最多同时管理 12 个目标。切页、隐藏、关闭动效和服务退出时会清理。没有新增常驻画布、逐帧定时器或运行时依赖。
- `GET /api/vocab` 和 `POST /api/vocab/*` 返回 `lexiconVersion`。版本覆盖全部词条内容和当组词序。网页只在已有快照时通过 `X-Lexicon-Version` 回传版本。相同版本省略 `all` 和 `daily`，由请求发出时的快照补齐。旧客户端、换组或词条变更仍取全量。每次修改立即写入，连续的词本同步通知在 260 毫秒内合并读取。
- 用 `node tests/edge.cjs --interactions --sample-seed` 检查失败重试、撤销、跨窗口、键盘、窄屏和动效偏好。用 `node tests/edge.cjs --memory --sample-seed` 在单独的 Edge 中连续操作。脚本将 DOM 残留和内存分开报告。若做版本对比，请串行执行，保持相同窗口和显示缩放。用 Locator 等待元素，避免测试代码本身持有旧节点。

## 桌面图标

- 保持 `open.pyw` 的 Edge `--app` 入口。图标通过本地 ICO 提供，通知区大小取自任务栏窗口的实际 DPI，任务栏图标按 24 个逻辑像素计算。200% 缩放时对应 32 和 48 像素。见 [Windows 图标尺寸表](https://learn.microsoft.com/en-us/windows/apps/design/iconography/app-icon-construction)和[通知区域文档](https://learn.microsoft.com/en-us/windows/win32/shell/notification-area)。
- 浏览器标签页继续使用网页图标。Edge 应用窗口会把小图放大，并可能在切换视图时重新设置图标。应用模式在标题变更、重新可见和像素比变化后向 `POST /api/window/icon` 发送空对象。该接口不接收文件路径或窗口句柄。托盘线程确认窗口类、标题与回环应用 ID 后，用 [WM_SETICON](https://learn.microsoft.com/en-us/windows/win32/winmsg/wm-seticon) 设置原生图标。启动和切页后的复核共四次，随后停止。资源管理器重建和缩放变更由 Windows 消息触发。
- 如果某一 Edge 版本更改了应用 ID 格式，先用 `python -I -X utf8 tests/edge_icons.py` 验证。测试使用临时配置文件，检查实际窗口句柄、任务页、词本与简报切换，并在替换了系统托盘接口后模拟资源管理器重建。请保留身份检查。更换图形时按[美术说明](artwork.md)构建 ICO。
- 无需重建快捷方式或清空系统图标缓存。已打开的旧版窗口可以关闭后从原快捷方式重新打开。

## 启动与恢复

- v16.0.1 将本机服务的等待连接队列从 5 扩到 64，静态文件的普通 GET 可以复用 HTTP/1.1 连接。API、POST、异常响应和带请求体声明的 GET 关闭连接，事件流仍有独立的数量上限。正式入口、测试夹具和服务测试使用同一 `AppServer`。
- 如果只出现顶部标志，先查看本机 `/api/status` 和构建号，再检查浏览器是否对静态脚本报告 `ERR_CONNECTION_REFUSED`。保留浏览器存储，避免误删收藏和外观偏好。
- `static/js/startup.js` 是独立的延迟脚本，不依赖主模块。正常启动时 `app.js` 会在首个视图和同步器启动后移除提示。若模块加载失败且本机服务可用，当前窗口自动重载一次，保留提醒链接的片段。继续失败时显示手动恢复入口。服务不在线时从桌面启动再重试。
- `node tests/edge.cjs --startup` 用隔离数据在 Edge 上成对冷启动，并模拟单次、持续及服务离线等故障。一般功能测试会拦截请求，无法单独代表实际加载时的并发情况。

## 数据和接口

- `zhanglingo.appearance` 在浏览器本地保存 `mode` 和 `size`。选择明亮、夜间或跟随系统时，网页将 `appearance` 的值 `light`、`dark` 或 `auto` 发给 `POST /api/preferences`。服务端只合并指定字段，原有 `langMode`、`sfx` 与提醒开关保留。首次使用默认为明亮。自行改变系统外观或阅读字号不会触发此项写盘。
- 新的原生卡片按 `data/options.json` 中的外观选择配色。跟随系统时，创建卡片时只读一次 Windows 应用主题，无法读取则用明亮模式。正在显示的卡片沿用创建时的配色，倒计时复用缓存图像。
- 静态入口、样式和脚本返回 `no-store`。图片和字体可在浏览器私有缓存中保留一小时。改动同名资源时注意缓存，版本更新需同步 `static/index.html`、`static/manifest.json` 和 `server.py` 的构建号。旧窗口若显示退出页，点击重新连接或使用 `Ctrl+F5`。

- 保留 `POST /api/tasks` 的原字段 `title`、`kind`、`dueAt`、`repeat`、`notes`、`progress`、`checkinDays`。外部本机调用使用 JSON 对象和 `application/json`。网页请求需同源。更新和删除可带 `revision`，冲突返回 409，重新读取后再处理。已删除的事项通过 `/api/tasks/restore` 加 `id` 恢复，省略编号时撤销最近一次删除。
- `data/tasks.json` 为当前清单，`tasks.bak.json` 为前一有效版本。`backups/tasks_YYYY-MM-DD.json` 保留 14 份。`tasks_trash.json` 中的删除记录保留 7 天。`vocab_progress.json` 与其备份存词本进度，`vocab_stream.json` 存采词。轻时保留 `screentime/history.tsv`、每日应用明细、小时统计、配置、图标和分类。
- `GET /api/events` 推送状态或失效通知。恢复可见时重新获取快照，隐藏时释放连接。轻时在空闲、锁屏、失联时不本地递增。当天的短时估计由服务端校正。跨日事件刷新词本和任务。
- 导入入口为简报页或 `data/inbox/brief-YYYY-MM-DD.json`，也兼容 `dispatch-YYYY-MM-DD.json`。文件小于等于 1 MB。必填 `date`、带时区的 `asOf`、`title`、`overview`、`stories`。报道至少有 `title`、`source`、HTTP(S) 的 `url`。建议提供 `published`、`summary`、`lang`、经纬度与 `location`。原字段附加 `En`、`Zh` 可指定人工译文。`words` 和 `quiz` 可选。相同日期的上一份手工简报备份在 `data/backups/brief-YYYY-MM-DD.previous.json`。自动阅读清单单独写入 `data/local_briefs`。
- 来源检查的正常间隔为 30 分钟。当成功率低于一半时按 5、10、20、30 分钟重试，单个来源仍遵守各自的退避。所有来源都失败时保留已有的有效缓存。手动刷新也有冷却时间。新闻的发布时间与检查时间分别显示。自动抓取 Google Trends 时，同一个热点优先采用中英模型可处理的拉丁字母报道，标题、发布者和链接必须来自同一条记录。没有可用报道的热点暂不进入自动热榜。已导入的人工简报和浏览器收藏保持原样。

## 安全更新与恢复

1. 使用上面的只读检查确认服务和路径，记录任务、熟记和历史天数。确认旧版本正在运行时才需要重启。只读验证避免输出任务正文。更新前关闭或保存正在编辑的表单。
2. 从界面彻底退出或向已核实的 `/api/shutdown` 发送 JSON 空对象。等原进程退出且端口释放。将代码与 `data/` 复制到用户专属的备份目录，模型很大时可单独保留。浏览器存储与应用目录相互独立。
3. 更新代码文件和静态资源。不要把测试目录下的临时数据拷进正式 `data/`。普通用户可从原快捷方式启动。在受 Shell Job 影响的维护环境下可通过 WMI `Win32_Process.Create` 脱离会话启动 `pythonw.exe server.py`，并确认 Python 路径和工作目录为本机实际安装位置。
4. 核验 `/api/status` 的 `version`、`tracker`、`tray`。检查 `/api/tasks`、`/api/screentime` 和本机词本的已有记录是否保留。重复启动不应生成两个常驻服务。若升级不成功，先恢复旧代码，只在核对后单独恢复确实损坏的数据文件。不要用旧目录整体覆盖新进度。
5. 若主文件和备份都不可读，先保留原件。检查磁盘空间、写权限和备份工具占锁情况。停机后另存副本再核对可用备份，避免空数据回写。

## 自动检查和人工复核

从项目根目录运行 [README 中的测试](../README.md#测试与维护)。Python 测试使用临时数据，生命周期用例创建隐藏窗口并替换通知区接口。Edge 测试通过临时服务获取虚构内容，页面对外请求会被阻止。语音测试会检查朗读内容并保持静音。

`node tests/edge.cjs --layouts` 检查 38 组尺寸、6 个页面和 3 种语言，同时执行 59 次 axe 扫描。增加 `--dark --large` 检查夜间大字组合。单独执行 `node tests/edge.cjs --motion --sample-seed` 可测地球绘制与静止帧数。性能数字受设备和浏览器环境影响，持续旋转的平均帧率只记录，静止后仍重复绘制才判为失败。

如需重新导出演示图，在 PowerShell 中运行以下命令。`--sample-seed` 只额外读取项目的科研基础词表。

```powershell
$preview = Join-Path $env:LOCALAPPDATA 'ZhangLingo\Previews\v16'
$original = $env:ZHANGLINGO_PREVIEWS
try {
    $env:ZHANGLINGO_PREVIEWS = $preview
    node tests/edge.cjs --sample-seed
    if ($LASTEXITCODE -ne 0) { throw 'Light preview failed' }
    $env:ZHANGLINGO_PREVIEWS = Join-Path $preview 'night'
    node tests/edge.cjs --sample-seed --dark
    if ($LASTEXITCODE -ne 0) { throw 'Night preview failed' }
} finally {
    $env:ZHANGLINGO_PREVIEWS = $original
}
```

上述命令导出网页截图。原生样卡另由 `desktop_popup.render_popup_image` 配合 `Notices.preview` 的虚构内容离线渲染，参数 `night=True` 可选夜间。制作样卡时将 `_push` 替换为本地渲染函数，避免发出桌面通知。

人工复核建议覆盖不同缩放的双显示器、真实锁屏、长时间合盖后恢复、声音和输入法。验证提醒请用“桌面提醒”中的预览卡片。论坛、社交热榜和论文接口会发生变化，关注信源详情与本机日志。

## 设计与工程参考

| 参考 | 在项目中的用途 |
| --- | --- |
| [Duolingo 的核心标签页改版](https://blog.duolingo.com/core-tabs-redesign/) 和 [W3C 文字对比度](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html) | 统一页面结构，给不同功能保留自己的颜色和插画，提高次要文字的可读性。 |
| [W3C 焦点可见性](https://www.w3.org/WAI/WCAG22/Understanding/focus-not-obscured-minimum.html) 与 [MDN 滚动边距](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Properties/scroll-margin-top) | 吸顶目录下的正文和按钮留出可见空间，聚焦目录自身时避免移走正文。 |
| [MDN 纹理导数](https://developer.mozilla.org/en-US/docs/Web/API/OES_standard_derivatives) | 地球纹理采样与接缝处理，缺少该扩展时使用兼容路径。 |
| [Windows 应用颜色设置](https://learn.microsoft.com/en-us/windows/apps/develop/settings/settings-common#personalization---colors) | 跟随系统时，新提醒使用 AppsUseLightTheme 指定的配色。 |
| [HTTP 连接关闭](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.6) | 拒绝 POST 时先回应，再限时丢弃已声明长度内的剩余正文，避免响应被连接重置丢弃。 |
| [WAI 模态对话框](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/) | 键盘访问、焦点回到触发按钮，退出时默认聚焦取消。 |
| [Chrono 的日期解析](https://github.com/wanasit/chrono) | 参考相对日期、参考时间和未来日期的处理。项目使用自己的本地中英文规则。 |
| [ActivityWatch 空闲检测](https://github.com/ActivityWatch/aw-watcher-afk) 和 [用户论坛对 AFK 时间的讨论](https://forum.activitywatch.net/t/afk-time-details/1771) | 明确键鼠空闲、锁屏和休眠的不同含义。阅读长文、观看视频时可自行调整阈值。 |
| [GitHub 上关于 NewsNow 的讨论](https://github.com/ruanyf/weekly/issues/5407) 和 [Hacker News API](https://github.com/HackerNews/API) | 对照聚合热榜、来源可追溯性和帖子标识。 |
| [MDN 的 SSE 指南](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events) 和 [Windows DPI 变化消息](https://learn.microsoft.com/en-us/windows/win32/hidpi/wm-dpichanged) | 限制并发长连接、窗口隐藏时释放连接、缩放变化后重新布局。 |
| [Python 文件刷盘](https://docs.python.org/3/library/os.html#os.fsync)、[arXiv API 使用约定](https://info.arxiv.org/help/api/tou.html) 和 [CTranslate2 推理接口](https://opennmt.net/CTranslate2/python/ctranslate2.Translator.html) | 持久化写入、单连接和请求间隔、离线翻译质量控制。 |

地图素材的出处见 [地图来源](../static/geo/SOURCES.md)，图标许可见 [图标许可](../static/icons-LICENSE.txt)。前端没有引入外部运行时框架。
