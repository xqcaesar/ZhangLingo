# 维护指南 · v15.1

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
| `static/desk.css`、`static/css/`、`static/art/sky-*.svg` | 全局色板、控件、导航、页面布局与六套主题背景。更新静态入口时同步调整版本查询参数。 |
| `static/js/state.js`、`i18n.js`、`ui.js`、`sync.js` | 偏好、三种显示模式、转义、焦点、模态框、实时事件和版本化请求。浏览器存储兼容旧 `dispatch.*`。 |
| `mapView.js`、`feed.js`、`static/globe.js`、`geo.js`、`surface.js` | 热门、国内和海外，紧急消息置顶，常规混排以社交和媒体约 7∶1 为目标。优先 WebGL，必要时用 Canvas。地球移出视图时停止绘制。 |
| `briefView.js`、`savedView.js`、`story.js`、`library.js`、`glossary.js` | 简报、收藏、来源、多语言正文、选词与词本联动。同一条实时消息和导入报道可以共享收藏状态。 |
| `tasksView.js`、`taskEditor.js`、`schedule.js` | 识别时间、地点、重复周期与类型。只给出可修改的预览。歧义和无效日期按普通文本处理。 |
| `wordsView.js`、`wordCards.js`、`wordSettings.js` | 词表、例句、来源、翻卡与筛选。熟记数据以服务端返回为准。 |
| `timeView.js`、`timeCharts.js`、`timeSettings.js` | 分类环、24 小时表盘、7 / 14 日柱形、31 日热力图和日期联动。平均线使用选中日期之前 7 天的有效记录。 |
| `server.py`、`events.py`、`notices.py` | 本机 HTTP 路由、定时检查、SSE 事件合并、提醒动作及有序退出。实时连接有上限，失联时可见窗口退回轮询。 |
| `news.py`、`network.py`、`feeds.py`、`china.py`、`social.py` | 有界网络并发、响应大小限制、超时和退避、来源合并、简报归档和只读翻译快照。 |
| `translator.py`、`vocab.py`、`vocab_stream.py` | 子进程翻译、缓存、词汇难度、批次、论文采词。耗时网络请求结束后重新读取进度，避免覆盖用户期间的操作。 |
| `safe_io.py`、`tasks.py`、`screentime.py` | 同目录唯一临时文件、刷盘、原子替换、短暂占锁重试。删除时先存可恢复副本。轻时写入失败会保留待重试的日数据。 |
| `tray.py`、`windows_session.py`、`desktop_popup.py` | Windows 消息循环、锁屏和空闲检测、DPI 自适应提醒。桌面动作复用任务更新逻辑并通知页面。 |

## 数据和接口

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

从项目根目录运行 [README 中的测试](../README.md#维护)。已验证 Node 24.15 和 Windows Edge。Python 测试使用临时数据，生命周期用例创建隐藏窗口并替换通知区接口。Edge 测试用临时服务和虚构数据，禁止出站请求，用静音模拟检查语音文本。独立调用可用 `node tests/edge.cjs`，加 `--layouts` 将检查 38 组尺寸、6 个页面、3 种语言，并执行 18 次主页面和 14 次交互状态的 axe 扫描。自动检测覆盖窗口溢出和部分无障碍规则，仍需人工查看排版和真实设备。

如需重新导出演示图，在 PowerShell 中运行以下命令。`--sample-seed` 只额外读取项目的科研基础词表。

```powershell
$env:ZHANGLINGO_PREVIEWS = Join-Path $env:LOCALAPPDATA 'ZhangLingo\Previews\v15'
node tests/edge.cjs --sample-seed
Remove-Item Env:ZHANGLINGO_PREVIEWS
```

人工复核建议覆盖不同缩放的双显示器、真实锁屏、长时间合盖后恢复、声音和输入法。验证提醒请用“桌面提醒”中的预览卡片。论坛、社交热榜和论文接口会发生变化，关注信源详情与本机日志。

## 设计与工程参考

| 参考 | 在项目中的用途 |
| --- | --- |
| [Duolingo 的核心标签页改版](https://blog.duolingo.com/core-tabs-redesign/) 和 [W3C 文字对比度](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html) | 统一页面结构，给不同功能保留自己的颜色和插画，提高次要文字的可读性。 |
| [WAI 模态对话框](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/) | 键盘访问、焦点回到触发按钮，退出时默认聚焦取消。 |
| [Chrono 的日期解析](https://github.com/wanasit/chrono) | 参考相对日期、参考时间和未来日期的处理。项目使用自己的本地中英文规则。 |
| [ActivityWatch 空闲检测](https://github.com/ActivityWatch/aw-watcher-afk) 和 [用户论坛对 AFK 时间的讨论](https://forum.activitywatch.net/t/afk-time-details/1771) | 明确键鼠空闲、锁屏和休眠的不同含义。阅读长文、观看视频时可自行调整阈值。 |
| [GitHub 上关于 NewsNow 的讨论](https://github.com/ruanyf/weekly/issues/5407) 和 [Hacker News API](https://github.com/HackerNews/API) | 对照聚合热榜、来源可追溯性和帖子标识。 |
| [MDN 的 SSE 指南](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events) 和 [Windows DPI 变化消息](https://learn.microsoft.com/en-us/windows/win32/hidpi/wm-dpichanged) | 限制并发长连接、窗口隐藏时释放连接、缩放变化后重新布局。 |
| [Python 文件刷盘](https://docs.python.org/3/library/os.html#os.fsync)、[arXiv API 使用约定](https://info.arxiv.org/help/api/tou.html) 和 [CTranslate2 推理接口](https://opennmt.net/CTranslate2/python/ctranslate2.Translator.html) | 持久化写入、单连接和请求间隔、离线翻译质量控制。 |

地图素材的出处见 [地图来源](../static/geo/SOURCES.md)，图标许可见 [图标许可](../static/icons-LICENSE.txt)。前端没有引入外部运行时框架。
