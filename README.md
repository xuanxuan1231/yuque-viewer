# 语雀文章只读分析

输入语雀文章链接（可附 Token / 登录 Cookie），只读抓取文章正文、互动数据、历史版本、目录资源、**读者与每位读者的可见阅读时间线**，并按用户 ID 汇总所有涉及用户与组织内部门（如“北大附中 - 教师 - 高中部”）。提供**本地 Web 页面**、**Vercel 部署**与 **命令行（CLI）**多种用法。

- **只读**：对语雀只发送 `GET` 请求，不修改、不删除、不回滚任何云端数据。
- **服务端不存凭据**：Token / Cookie 只随当次抓取请求进入内存，不写入服务端磁盘、日志、报告或抓取记录；浏览器端保存方式可在页面选择（默认 `sessionStorage`，可改为 `localStorage` 或仅内存）。
- **抓取记录保存在浏览器**：成功抓取的记录自动保存在当前浏览器 `localStorage`（最多 12 条，超出配额时自动清理最早记录），可随时查看、删除或清空；不会上传到服务端。
- **零第三方依赖**：仅使用 Python 3 标准库；页面不加载任何 CDN 资源。
- **本地 / Vercel 均可运行**：本地 Web 服务默认只监听 `127.0.0.1`；部署到 Vercel 后通过同源 `/api/inspect` Python Serverless Function 执行只读抓取。

> **关于部门**：语雀把“北大附中 - 在校学生 - 2029届 - 弘毅书院”“北大附中 - 教师 - 高中部”这类组织内部门放在登录会话专用的组织资料接口（`departments`）里，**仅凭 API Token 或未登录访问拿不到**。在页面“高级选项 → Cookie”粘贴浏览器登录 Cookie 后，工具会逐个读取并展示；不填 Cookie 时部门如实标为“未知”，不会误标成“未填写”。Cookie 同时解锁读者明细与更完整的组织 / 团队列表。

## 网页版（推荐）

### 启动

双击 `启动网页版.bat`，或在项目目录执行：

```powershell
python web_server.py --open
```

浏览器会打开 `http://127.0.0.1:8765/`。也可以手动访问该地址，或指定端口：

```powershell
python web_server.py --port 9000
```

### 使用

1. 填写**文章链接**，例如 `https://pkuschool.yuque.com/tqpgmr/helloswx/myxlf`。
2. 填写**语雀 Token**（密码框，可点眼睛图标临时显示）。不填 Token 也能抓取公开页面与 Web 只读接口，但正文 Markdown、阅读量、历史版本等官方 v2 数据会缺失。
3. 点击**开始抓取**，页面状态栏会实时显示阶段进度、已用时间和最近几条进度记录（本地与 Vercel 部署均流式返回）。

**高级选项**（一般保持默认即可）：

| 选项 | 默认 | 说明 |
| --- | --- | --- |
| Cookie | 空 | 可选但推荐。粘贴浏览器请求头里的 `cookie` 原值后，可读取**组织内部门**（多部门完整路径，如“北大附中 - 教师 - 高中部”）、读者明细，以及更完整的组织 / 团队列表；需登录状态，读者明细还需文档管理权限 |
| 历史版本正文 | 不抓取 | 额外抓取最近 1 / 3 / 10 个版本的正文详情 |
| Token / Cookie 保存方式 | 仅本次标签页（`sessionStorage`） | 可选“仅本次标签页（`sessionStorage`，默认更安全，关闭标签页自动清除）”、“本机持久保存（`localStorage`，下次打开自动填充）”或“不保存（仅当前页面内存）”；可随时点击“清除已保存凭据” |
| 补全用户资料 | 开 | 逐用户查询资料（部门 / 职位 / 所在地 / 组织 / 团队）；默认 24 路并发只读 GET + HTTP 长连接复用 |
| watch / follow 用户 | 开 | 尝试抓取收藏、关注用户列表（通常为空） |
| 团队成员 | 关 | 额外尝试 `group:read` 接口，需要对应 Token 权限 |
| 团队统计 | 关 | 额外尝试 `statistic:read` 接口，需要对应 Token 权限 |

**如何获取 Cookie**：在已登录语雀的浏览器中打开任意 `*.yuque.com/api/...` 请求（DevTools → Network），复制 Request Headers 里 `cookie:` 的完整值，粘贴到“高级选项 → Cookie”。Cookie 仅用于当前浏览器到抓取服务的请求；服务端只在当次请求内存中使用，不写入磁盘、日志、报告或抓取记录。

**本地抓取记录（localStorage）**：每次成功抓取后，页面会把完整结果（报告、Markdown、正文）保存到当前浏览器的 `localStorage`，并在页面“本地抓取记录”中列出标题、保存时间、阅读量 / 用户数摘要。支持点击“查看”重新载入历史记录、单条“删除”和“清空记录”。记录仅保存在当前浏览器，不会上传或跨设备同步；受浏览器配额限制（通常约 5 MB），空间不足时会自动清理最早的记录，若单条记录过大则提示未保存（仍可正常查看与导出）。Token 与 Cookie 不会写入这些记录。

### 部署到 Vercel

项目已包含 Vercel 配置，可直接通过 GitHub 仓库部署，无需构建步骤、无需第三方依赖：

1. 把仓库推送到 GitHub（SSH remote：`git@github.com:xuanxuan1231/yuque-viewer.git`）。
2. 在 [Vercel Dashboard](https://vercel.com/new) 点击 **Add New… → Project**，导入 `xuanxuan1231/yuque-viewer`。
3. Framework Preset 选 **Other**，Build Command、Output Directory、Install Command 均留空（使用默认值），点击 **Deploy**。
4. 部署完成后访问分配的 `https://*.vercel.app` 域名即可使用；也可以安装 Vercel CLI 后在项目根目录执行 `vercel --prod`（需要本机有 Node.js）。

部署结构：

- 静态页面：`vercel.json` 把 `/`、`/static/style.css`、`/static/app.js` 重写到 `web/` 目录下的文件，并附加 CSP / 安全响应头。
- 抓取接口：`api/inspect.py` 是 WSGI 形式的 Python Serverless Function（路由 `POST /api/inspect`），复用 `yuque_reader.run_inspect`，并且只读 GET 访问语雀；`vercel.json` 中通过 `includeFiles` 打包 `yuque_reader.py`，函数最长执行时间设为 **300 秒**（Vercel Fluid Compute Hobby 计划上限）。
- 实时进度：Vercel 函数采用 WSGI 流式生成器 + 后台线程，边抓取边通过 NDJSON 推送 `start / progress / result / error` 事件，浏览器状态栏实时显示当前阶段、累计用时和最近进度日志；无需轮询，也不需要额外的数据库或队列。
- 凭据与记录：Vercel 服务端不保存任何 Token / Cookie / 抓取记录；凭据只在当次函数请求内存中使用，抓取记录只存在访问者浏览器的 `localStorage`。
- 完整抓取与时间预算：默认函数时间预算为 **280 秒**（为报告生成和传输预留约 20 秒），逐用户资料补全采用 24 路并发 + 长连接复用，正常规模（含 Cookie 读取读者明细与 1000+ 位用户资料补全）通常可在约 1 分钟内完整返回。若未来数据量异常大而接近 280 秒，服务端会停止剩余的可选用户资料请求并正常返回已抓取内容，报告和接口状态中会明确标注“因时间预算跳过”，不会静默丢失数据或直接 504 超时；可通过环境变量 `YUQUE_TIME_BUDGET_SECONDS` 调整预算（需与 `vercel.json` 中的 `maxDuration` 协调，例如 Pro 计划可提高到 600 以下）。如果部署后仍遇到 60 秒超时，请在 Vercel 项目 **Settings → Functions** 确认已启用 Fluid Compute（新项目默认启用）。

### 页面内容

- **本地抓取记录**：展示当前浏览器 `localStorage` 中保存的历史抓取记录（默认载入最近一条），可查看、单条删除或全部清空；记录中不含 Token / Cookie。
- **概览**：文章标题、简介、作者与时间信息、阅读量 / 点赞 / 评论 / 版本 / 贡献者 / 涉及用户统计，以及 JSON、Markdown、正文三种导出。
- **正文**：渲染后的文章正文（白名单清洗 HTML）与 Markdown 原文切换。
- **用户**：所有涉及用户按 ID 去重。支持关键字搜索、按角色筛选、按部门状态（已知 / 未填写 / 未知）筛选、**按具体部门筛选**（如“北大附中”“北大附中 - 在校学生 - 2029届 - 弘毅书院”，选上级部门会包含其下所有子部门）、按所在地筛选、排序、展开查看多部门、组织内名称、参与记录与各来源原始快照。表格的部门列展示最具体的部门路径（完整多部门见悬停提示与详情）。搜索可匹配姓名、登录名、ID、部门（原始与格式化文本）、所在地、角色等。
- **读者**：独立的“读者”标签页。顶部概要展示总阅读量（`pv`）、读者数（`uv`）、可见阅读记录条数及时间范围；当 `pv_list` 只返回最近 1,000 条而总阅读量更高时，会明确提示还有多少次更早的阅读未返回。支持两种视图：
  - **阅读时间线**：把 `pv_list` 可见的每一次阅读按时间排列（默认最新在前，可切换最早在前），可按姓名 / 登录名 / ID / 部门搜索，默认展示 50 条并可“显示更多”。
  - **按读者**：`pv_list` 与 `uv_list` 合并去重后的读者列表，可按最近阅读、最早阅读、可见阅读次数排序；每位读者行内显示可见阅读次数、首次 / 最近阅读时间与部门。`pv_list` 中出现的读者可点击 **“查看 N 次记录”** 展开其全部可见访问时间（最新在前），截断时在明细底部说明更早记录接口未提供；仅出现在 `uv_list` 的读者标注“仅 uv_list”，只展示最近访问时间。
  - 没有 Cookie 或无文档管理权限时展示空状态与原因，不编造读者数据。
- **评论**：按回复关系还原楼层。
- **点赞**：点赞用户列表与点赞时间（北京时间）；如有 watch / follow 用户一并展示。
- **历史版本**：版本列表、发布者聚合、已抓取版本正文。
- **目录与资源**：知识库目录与当前文档位置、正文链接、正文图片。
- **接口状态**：逐项展示各接口成功 / 失败（含 HTTP 状态）/ 未尝试，失败原因与处理提示，以及全部只读 GET 请求日志。

## 命令行（CLI）

```powershell
# 方式一：环境变量（推荐）
$env:YUQUE_TOKEN = "你的 Token"
$env:YUQUE_COOKIE = "可选的浏览器 Cookie（读取组织内部门与读者明细）"
python yuque_reader.py "https://pkuschool.yuque.com/tqpgmr/helloswx/myxlf" --out-dir out

# 方式二：.env 文件（复制 .env.example 为 .env 后填写）
Copy-Item .env.example .env
python yuque_reader.py "https://pkuschool.yuque.com/tqpgmr/helloswx/myxlf"

# 不配置 Token：仅公开数据
python yuque_reader.py "https://pkuschool.yuque.com/tqpgmr/helloswx/myxlf"
```

运行后会在输出目录生成：

- `*.report.json`：完整结构化报告（含各来源原始快照、能力状态、请求日志）
- `*.report.md`：Markdown 分析报告（第 9 节为读者：阅读时间线、按读者汇总、按读者逐次可见访问时间、各端点识别到的用户）
- `*.article.md`：纯正文 Markdown

常用参数（完整列表见 `python yuque_reader.py -h`）：

| 参数 | 说明 |
| --- | --- |
| `--token` / `--cookie` | 显式传入凭据（也可用环境变量或 `.env`）；`--cookie` 用于组织内部门（`departments`）与读者明细 |
| `--out-dir` | 输出目录，默认 `out` |
| `--no-enrich-users` | 跳过逐用户资料补全，速度更快，但部门 / 职位 / 所在地变为未知 |
| `--enrich-workers N` | 用户资料补全的并发 GET 数，默认 24（上限 64；只读，1000+ 位读者时明显更快） |
| `--workers N` | 独立接口 / 历史版本详情 / 读者明细 / 互动列表等并发 GET 数，默认 4（只读；`--delay` 仍作为全局最小请求间隔） |
| `--readers auto\|on\|off` | 读者明细探测策略，默认 `auto` |
| `--no-extra-actions` | 不尝试 watch / follow 用户列表 |
| `--version-detail-count N` | 额外抓取最近 N 个版本详情 |
| `--group-members` / `--group-stats` | 额外尝试团队成员 / 团队统计接口 |
| `--max-pages N` | 分页接口最多抓取页数，默认 10 |
| `--delay` / `--max-retries` | 全局最小请求间隔（默认 0.012 秒）与重试次数 |
| `-v` / `--verbose` | 在终端打印每次 GET 请求（不含 Token / Cookie） |

## 数据来源与边界

### 使用的只读接口

- **公开文章页面**：解析 `window.appData`（组织 / 团队 / 知识库 / 文档元数据），并作为无 Token 时的回退来源。
- **官方 v2 接口**：`/api/v2/repos/{group}/{book}`、`/docs/{slug}`、`/toc`、`/doc_versions`（Token）。
- **Web GET 接口**：`/api/docs/{id}`、`/contributors`、`/api/comments`、`/api/actions/users`、`/api/users/{uid}/profile|organizations|groups`；读者明细探测 `pv_list / uv_list / context_users`。
- **组织内用户资料（Cookie）**：`GET https://{组织站点}.yuque.com/api/users/{uid}/profile`（如 `https://pkuschool.yuque.com/...`）。只有携带登录 Cookie 时才返回 `departments` 多部门完整路径、`orgName`、组织内 `job_title` 等字段；未登录只返回空壳 `{"_serializer": "web.user_profile"}`。组织站点取自公开页面 `window.appData.organization.host`（回退链接域名），并校验必须是 `https://*.yuque.com` 才会发送 Cookie。

### 字段口径

- **部门**：优先取组织空间 `profile` 的 `departments` 原始路径列表（保留根到叶的完整路径，如 `["北大附中", "北大附中-在校学生-2029届-弘毅书院"]`），并生成 `departments_display`（如 `"北大附中 - 在校学生 - 2029届 - 弘毅书院"`，仅用于展示）；`department` 为接口的单个部门/根组织名。支持同一人属于多个部门。
  - `department_status = known`：读到至少一个部门（含备用来源）。
  - `department_status = not_filled`：组织内资料成功返回（有组织字段）但部门列表为空，即用户确实未填写/未加入部门。
  - `department_status = unknown`：未配置 Cookie、Cookie 无效、用户非本组织成员、查询失败或禁用补全；此时 `department_note` 写明原因（例如“公开资料未提供部门；组织内部门需配置登录 Cookie 后读取”）。公开资料接口在未登录时 `department` 恒为 `null`，**不能**据此断言用户未填写。
  - 备用来源：公开 `profile.department` → 快照内嵌 `profile` → `organizations/groups` 原始字段。绝不编造部门。
- **组织内名称 / 职位 / 所在地 / 简介**：有 Cookie 时组织内资料优先（更贴近语雀网页端用户卡片显示），其次公开资料与评论/点赞快照。原始组织内资料保存在该用户 `sources["web.org_profile"]`，JSON 同时保留 `org_name`。
- **阅读量**：取官方 v2 文档详情的 `read_count`（实时计数，会随访问变化）。
- **逐读者明细**：`pv_list / uv_list / context_users` 需要浏览器登录 Cookie，且当前账号对文档具备管理 / 更新权限（`canViewReaders`）。仅凭普通 Token 通常返回 `401`，页面会如实展示失败原因；成功时提取到的读者会并入用户页（角色含“读者”）。
  - `GET /api/docs/{id}/pv_list?book_id={book_id}`：返回文档总阅读量 `pv` 与最近访问记录 `recentVisitHistory`（**最多最近 1,000 条**，实测对 `page/offset/limit/size/next/start_time/end_time` 等参数均不生效，固定返回同一批记录）。每条记录含访问时间 `updated_at` 与用户信息。
  - `GET /api/docs/{id}/uv_list?book_id={book_id}`：返回独立访客数 `uv` 与最近访客 `recentVisitors`，**只提供最近访问时间**，不含历史 visit 列表。
  - `GET /api/docs/{id}/context_users?book_id={book_id}`：返回出现在文档上下文的用户（本工具实测为 10 条），**不提供阅读时间**。
  - **每次访问的可见范围**：每位读者的“每一次访问记录”来自 `pv_list` 返回的最近最多 1,000 条记录；同一用户在这 1,000 条中出现的每一次时间都会被列出。当总阅读量大于返回条数时，更早的访问记录**没有可用接口取回**（语雀前端“访问人员信息”弹窗同样只用这两个接口，下载只导出当前已加载数据，且没有按用户拉取历史的接口），因此工具不会承诺补全更早的历史记录。
  - 读者 JSON 模型：`interactions.readers.visits`（逐次记录，按 `read_at` 倒序）、`interactions.readers.visitors`（按用户聚合，含 `visit_count`、`first_read_at`、`last_read_at`、`last_read_source`、`in_pv_list`、`in_uv_list` 等）、`interactions.readers.summary`（`pv`、`uv`、`visit_records`、`visitor_count`、`visitors_in_pv`、`visitors_only_in_uv`、`pv_records_truncated`、`first_read_at`、`last_read_at`）；对应用户对象上补充 `last_read_at`、`first_read_at`、`visit_count`、`last_read_source` 与角色“读者”的参与记录。
- **历史版本**：官方接口最多返回最近 100 个已发布版本。
- **团队成员 / 团队统计**：分别需要 `group:read` / `statistic:read` 权限，失败不影响其他数据。
- **原始数据**：每个用户的各来源快照保留在“用户详情”和 JSON 报告的 `sources` 中；接口返回什么就展示什么。

### 已知限制

- 语雀 Web 接口未在官方文档中公开，可能随语雀升级而变动；失败会记录 HTTP 状态与原因，不影响其他模块。
- 页面展示的所有时间均由 UTC 转为北京时间（UTC+8），与浏览器所在时区无关。
- 组织内部门只在登录 Cookie 有效、且目标用户属于该组织并已加入部门时可读；不配置 Cookie 时只能读到公开 `department`（通常为 `null`）。
- 抓取阶段已对相互独立的只读 GET 启用多线程并发：知识库/文档详情、目录/贡献者/历史版本（含版本详情）/评论/互动列表/读者明细、团队统计、以及逐用户资料补全；结果与能力列表顺序保持确定。
- 大量用户补全优化：逐用户资料补全默认并发 **24 路**（`--enrich-workers` 可调，上限 64），每个工作线程对 `*.yuque.com/api/` 只读 GET 复用 HTTP(S) 长连接（keep-alive，省去逐请求 TLS 握手；使用系统代理时自动回退），并实时显示 `已完成/总数、百分比、人/秒、预计剩余时间`。实测 40 位用户（120 次资料请求）约 2–3 秒完成；1000+ 位读者通常可在约 1 分钟内完成（受网络延迟与是否触发限流影响）。
- 限流保护：所有并发请求共享全局最小请求间隔（`--delay`，默认 0.012 秒，约 83 次/秒上限）。若收到 HTTP 429，会全局暂停所有并发请求（优先遵循 `Retry-After`）、自动放慢后续间隔并按 `--max-retries` 重试，避免其它线程继续撞击限流；普通 5xx/网络错误仍按原策略重试。
- 读者逐次访问记录受语雀接口限制：`pv_list` 只返回最近最多 1,000 条，超过部分（更早的访问）无法通过 API 获取；`uv_list` 独有的读者只能看到最近访问时间，看不到更早的逐次记录。工具会明确显示截断与数据来源，不会编造记录。

## 只读与隐私

- `HttpClient` 只实现 `get_json` / `get_text`，底层 `urllib.request.Request` 始终为 `GET`；不存在 `POST / PUT / PATCH / DELETE` 调用。
- 网页中的“开始抓取”是浏览器到同源 `/api/inspect` 的请求：本地运行时由 `web_server.py` 处理，Vercel 部署时由 `api/inspect.py` Serverless Function 处理；服务端再向语雀发起只读 GET。
- Web 页面使用 `Content-Security-Policy`（本地由 `web_server.py` 响应头下发，Vercel 由 `vercel.json` 下发），仅允许加载本站脚本与样式；正文 HTML 经过标签 / 属性白名单清洗。
- **凭据存储**：默认保存到当前标签页的 `sessionStorage`（关闭标签页自动清除），可在页面改为 `localStorage` 持久保存或仅内存；Token / Cookie 从不写入 URL、抓取记录、报告、服务端日志，也不在响应中回显。`sessionStorage` / `localStorage` 均以明文保存在浏览器中，任何同源脚本都能读取；共享设备建议使用“不保存”并在使用后点击“清除已保存凭据”。
- 抓取记录保存在 `localStorage`（键 `yuque.viewer.history.v1` 与 `yuque.viewer.record.v1.*`），记录中不包含 Token / Cookie；`.env` 已列入 `.gitignore`，请勿把真实 Token 提交到版本库或发给他人。
- 报告中的凭据状态只显示“已配置 / 未配置”，不会出现 Token 或 Cookie 原文。

## 测试

```powershell
python -m unittest discover -s tests -v
```

单元测试覆盖链接解析、`window.appData` 解析、正文资源提取、多部门合并与状态判定、组织内 profile（Cookie 模式）与站点域名校验、只读 HTTP 客户端（含长连接复用、断线重连、429 全局退避）、并发抓取与输出确定性、时间预算 / 截止点降级、读者时间线 / 按读者聚合 / 截断标记、Markdown 报告生成（含读者逐次访问）、Web 静态 / 流式接口、Vercel 配置与 WSGI 流式 Serverless 入口，不访问外部网络。

## 项目结构

```text
yuque_reader.py          采集内核 + 报告生成 + CLI + run_inspect 共用事件流
web_server.py            本地 Web 服务（流式 NDJSON）
api/inspect.py           Vercel Python Serverless Function（WSGI 流式 NDJSON，POST /api/inspect）
vercel.json              Vercel 重写、函数配置与安全响应头
.vercelignore            部署时排除 out/、.env、测试与缓存
web/index.html           页面骨架
web/style.css            界面样式
web/app.js               前端逻辑（DOM 构建、搜索筛选、正文清洗、本地记录、凭据存储、导出）
启动网页版.bat            Windows 一键启动
.env.example             环境变量示例（仅键名）
tests/test_core.py       标准库单元测试
out/                     示例文章的一次测试输出（可删除，不部署）
```

`out/` 中保留了需求示例文章 `https://pkuschool.yuque.com/tqpgmr/helloswx/myxlf` 的一次实际运行结果，供对照字段结构；阅读量等实时数据在你重新抓取时会更新。
