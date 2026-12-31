# RPA执行器

一个 Windows 本地 Python 脚本执行器：免登录、免管理员、数据全部保存在安装目录 `data\`，支持多流程管理、参数自动识别、定时计划、任务执行记录、实时日志、任务录屏回放和本地离线激活。

> 技术栈：pywebview（WebView2 Fixed Version 随包携带） + Vue 3 + Vite + Naive UI + ECharts；后端 Python + SQLite + APScheduler；发布使用 Nuitka standalone + Inno Setup。

![看板](docs/screenshots/dashboard.png)

## 特性

- **轻量本地使用**：无需登录、无需服务器；所有数据保存在 `安装目录\data\`，不写系统级目录，不申请管理员权限。
- **流程管理**：登记 Python 解释器、启动脚本、执行目录，支持录制屏幕、超时、启停、复制、删除；自动解析脚本 `argparse` 参数（AST 解析 + `--help` 回退），也可手动维护参数。
- **定时计划**：每天 / 每周 / 每月 / 间隔 / Cron 规则；每天、每周、每月支持多个执行时间；提供常用快速模板；支持立即启动一次、启停、下次运行时间预览。
- **任务执行**：队列调度、同流程互斥、并发控制、超时、取消、重跑；执行日志实时查看；任务录屏（自带精简 ffmpeg 录制）可在详情页直接回放。
- **执行记录与联动筛选**：按流程、定时计划、状态、触发方式、时间范围筛选；流程列表点击“最近执行”可直接进入该次执行详情；执行记录采用两行布局展示流程/定时计划、开始/结束时间、触发方式与耗时；流程列表、定时计划、执行记录之间可点击统计数量/名称互相跳转并自动带上筛选条件。
- **运营看板**：流程总数、定时计划、今日执行/成功/失败、运行中 6 张 KPI 卡片；近 7 天执行趋势、流程执行排行 Top 5、正在执行/排队中任务、即将执行的定时计划、最近执行记录；支持停止运行中任务。
- **演示数据**：设置页一键生成/清除演示数据（流程、定时计划、近 7 天执行记录与日志），方便快速体验界面。
- **列表体验**：流程列表、定时计划、执行记录默认按窗口宽度自适应分配列宽；拖拽列宽后切换为自定义并记住设置，可一键恢复默认列宽；窄窗口才出现横向滚动，长文本单行省略，鼠标悬停显示完整内容。
- **离线限时激活**：Ed25519 签名激活码绑定安装码，支持固定有效期（默认签发 30 天）和永久授权；未激活/已过期时只加载独立激活页，不加载主界面代码，不启动任务/定时/录屏服务，业务 API 全部被后端拦截；运行中到期后当前任务可跑完，后续新任务和定时触发会被阻止；带基础时钟回退防护。
- **授权到期飞书通知**：设置页可配置飞书自建应用机器人或群自定义机器人 Webhook；授权剩余不足 3 天时每天 12:00 后发送一次提醒（同一天只发一次），彻底过期时发送一次通知；通知卡片会 @所有人；支持读取机器人已加入的群列表（也支持手动填写 chat_id）和发送测试通知；Webhook 可选加签密钥。
- **自动清除更新缓存**：前端资源版本变化时自动清理 WebView2 缓存，覆盖升级后不会停留在旧界面。

## 界面预览

### 看板

![看板](docs/screenshots/dashboard.png)

### 流程列表

![流程列表](docs/screenshots/flows.png)

### 流程配置（参数自动识别）

![流程配置](docs/screenshots/flow-edit.png)

### 定时计划

![定时计划](docs/screenshots/schedules.png)

### 新增/编辑定时计划

![新增定时计划](docs/screenshots/schedule-edit.png)

### 执行记录

![执行记录](docs/screenshots/runs.png)

### 执行详情（日志 / 录屏）

![执行详情](docs/screenshots/run-detail.png)

### 设置与演示数据

![设置](docs/screenshots/settings.png)

### 飞书通知设置

![飞书通知设置](docs/screenshots/settings-feishu.png)

### 激活页（未激活时唯一加载的界面）

![激活页](docs/screenshots/activation.png)

## 目录结构

```text
rpa-executor/
├─ src/rpa_executor/          # 后端 Python 包
│  ├─ __main__.py             # 启动入口、激活门禁、WebView 窗口
│  ├─ api.py                  # pywebview JS API（未激活统一拦截）
│  ├─ license/                # Ed25519 授权校验、安装码、设备指纹
│  ├─ db/                     # SQLite 连接、迁移与仓储
│  ├─ flows/                  # 参数识别、校验与命令拼装
│  ├─ runner/                 # 任务队列、日志、录屏、清理
│  ├─ scheduler/              # 定时规则与 APScheduler 服务
│  ├─ media_server.py         # 本地录屏回放服务（随机端口 + token）
│  ├─ demo.py                 # 演示数据
│  └─ resources/              # 公钥（前端构建产物在打包/运行时生成）
├─ web/                       # 前端 Vue 3 + Vite 源码
│  ├─ activation.html         # 独立激活页入口（未激活时加载）
│  ├─ index.html              # 主界面入口（激活后加载）
│  └─ src/                    # 页面、组件、样式与桥接
├─ tests/                     # pytest 测试（测试内置临时测试密钥）
├─ examples/                  # 示例 Python 脚本
├─ docs/
│  ├─ design.md               # 详细设计方案
│  └─ screenshots/            # 界面截图
└─ packaging/                 # Nuitka + Inno Setup 打包脚本
```

## 开发运行

环境要求：Windows 10/11 x64，Python 3.11+，Node.js 18+。

```powershell
# 1. 后端依赖
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# 2. 前端构建，并把产物复制到后端资源目录
cd web
npm install
npm run build
cd ..
xcopy /E /I /Y web\dist src\rpa_executor\resources\web

# 3. 运行（源码运行数据默认在项目根目录 data\）
.\.venv\Scripts\python.exe -m rpa_executor --debug
```

也可以直接执行 `pwsh -File packaging\build_exe.ps1` 一键完成前端构建、Nuitka 编译和组装（需要本机准备好 WebView2 Fixed Version 运行时和 ffmpeg，见下文）。

## 测试

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

测试使用随机生成的临时 Ed25519 密钥对签发测试激活码，不依赖真实激活器或私钥；覆盖数据库、安装码、激活有效期、时钟回退、格式拒绝、激活拦截、飞书卡片与到期通知触发/去重/失败重试、流程配置、参数识别、执行/取消/超时、定时规则与调度、执行记录、录屏（需要桌面会话可抓屏）与看板数据。

## 激活与安全设计

- 执行器只内置 Ed25519 **公钥**（`src/rpa_executor/resources/public_key.b64`），用于离线验签；签发激活码的私钥及激活码生成器不随本仓库提供，单独保管。
- 安装码由安装目录 `data\install.json` 中的随机 `install_id` 与本机机器指纹计算得到；激活码绑定安装码，卸载删除 `data\` 后安装码变化，旧激活码失效。
- 激活码格式为 `RPA2.<payload>.<signature>`，payload 包含 `v=2`、安装码、客户、签发时间 `iat` 和可选 UTC 到期时间 `exp`；没有 `exp` 表示永久有效。仅支持该格式的激活码，其他格式会被拒绝；升级后需重新签发并手动激活。
- 有效期由激活器按“签发当天 + N 天”的本地 23:59:59 换算成 UTC 写入激活码（默认 30 天）；执行器按绝对到期时间判断，不依赖剩余天数倒计时，因此修改系统时间或重装软件都不会延长有效期。运行中到期时允许当前执行中的任务跑完，但会阻止后续新任务和定时计划触发；执行器会在 `data\license_state.json` 记录已见到的最大 UTC 时间，检测到系统时间明显回拨时标记 `clock_rollback` 并按最大时间判断。
- 飞书通知状态保存在 `data\license_notify_state.json`：剩余不足 3 天时每个本地自然日最多通知一次（本地时间 12:00 后触发，当天错过 12 点后启动会补发），过期通知按“安装码 + 到期时间”只发一次；发送失败不会记为已通知，约 30 分钟后重试；续期更换激活码后状态自动重置。
- 未激活启动时不启动任务执行器、定时服务和录屏服务，也不加载主界面代码，只加载独立的 `activation.html`；后端 API 通过统一守卫拦截，返回 `NOT_ACTIVATED`。
- 前端 `resources\web\index.html`/`activation.html` 指纹写入 `data\web_fingerprint.txt`，版本变化时启动前自动清理 `data\webview2` 缓存，避免升级后显示旧界面。

## 数据目录

打包安装后数据位于 `安装目录\data\`（源码运行时为项目根目录 `data\`）：

```text
data/
├─ rpa.db              # SQLite：settings / flows / schedules / runs / activation
├─ install.json        # 安装标识 install_id（安装码来源）
├─ license.json        # 已激活授权
├─ license_state.json  # 时钟回退防护记录（last_seen_utc）
├─ license_notify_state.json  # 到期飞书通知去重状态
├─ logs/app.log        # 程序日志
├─ records/<run_id>/   # 每次执行的 run.log、screen.mp4、meta.json
└─ webview2/           # WebView2 用户数据与缓存
```

设置页可一键生成/清除演示数据；演示数据统一带 `演示 · ` / `demo-` 前缀，不污染真实流程和记录。

## 打包说明

发布使用 Nuitka standalone 编译后端并组装成便携目录，再用 Inno Setup 生成按用户安装的安装包（`PrivilegesRequired=lowest`，默认安装到 `%LOCALAPPDATA%\Programs\RPA执行器`）。打包脚本在 `packaging\build_exe.ps1`，安装脚本在 `packaging\installer.iss`。

仓库不包含以下大文件/第三方二进制，需要本地自行准备：

- `packaging\runtime\webview2_extract\Microsoft.WebView2.FixedVersionRuntime.<version>.x64\`：WebView2 Fixed Version 运行时（按脚本内版本号放置）；
- `packaging\tools\ffmpeg.exe`：用于任务录屏的精简 ffmpeg；
- `packaging\languages\ChineseSimplified.isl`：Inno Setup 简体中文语言包（仓库已包含，来自 Inno Setup 社区汉化）。

```powershell
# 1) 构建便携目录 output\app（含 runtime\WebView2 与 tools\ffmpeg.exe）
pwsh -File packaging\build_exe.ps1

# 2) 生成安装包
& 'C:\Users\msc\AppData\Local\Programs\Inno Setup 6\ISCC.exe' packaging\installer.iss
```

更多设计细节见 [docs/design.md](docs/design.md)。
