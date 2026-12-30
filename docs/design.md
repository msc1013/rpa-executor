# RPA执行器 · 设计方案

> 版本：v0.1（设计稿，待确认后开工）
> 技术栈：pywebview（WebView2 Fixed Version 随软件携带） + Vue3 + Naive UI + ECharts；后端 Python；Nuitka standalone 编译 + Inno Setup 按用户安装
> 原则：免登录、免管理员、数据全部在安装目录、卸载即清、激活码由独立工具签发

---

## 1. 总体结构

两套独立项目：

| 项目 | 作用 | 使用者 |
|---|---|---|
| `rpa-executor`（RPA执行器） | 交付给客户的执行器本体 | 客户 |
| `rpa-activator`（激活码生成器） | 根据安装码签发激活码，保存发放台账 | 你自己 |

**正式安装目录（客户机）**

```
RPA执行器\
├─ RPA执行器.exe                  # Nuitka 编译
├─ runtime\WebView2\              # WebView2 Fixed Version 运行时（整目录随包）
├─ tools\ffmpeg.exe               # 极简录屏 ffmpeg
├─ data\                          # 所有运行数据（唯一可写位置）
│  ├─ rpa.db (+ -wal / -shm)
│  ├─ install.json                # 安装标识 install_id
│  ├─ license.json                # 已激活的授权
│  ├─ logs\app.log                # 软件自身日志
│  ├─ records\<run_id>\           # 每次执行一个目录：run.log / screen.mp4 / meta.json
│  └─ webview2\                   # WebView2 用户数据（缓存/localStorage）
└─ unins000.exe
```

- 默认安装目录 `%LOCALAPPDATA%\Programs\RPA执行器`，向导允许改到 `D:\RPA执行器` 等普通用户可写目录；启动时做一次写权限探测。
- 不写注册表（仅可选的 HKCU Run 开机自启）、不装服务、不建计划任务、不装系统级组件。
- 单实例：启动时用命名互斥量/锁文件（锁文件放 `data\`，记录 pid）。

---

## 2. 开发目录骨架

```
D:\Projects\rpa-executor\
├─ docs\design.md
├─ pyproject.toml
├─ src\rpa_executor\
│  ├─ __main__.py              # 入口：单实例 → 路径/写权限 → DB 迁移 → 激活检查 → 启动调度 → 开窗口
│  ├─ paths.py                 # 安装目录 / 数据目录 / 资源目录解析（全部相对 exe）
│  ├─ const.py                 # 版本、默认设置、状态/触发枚举
│  ├─ events.py                # 事件总线：run_updated / log_appended / dashboard_dirty → evaluate_js 推送
│  ├─ api.py                   # js_api：暴露给前端的所有方法（见 §6）
│  ├─ db\
│  │  ├─ connection.py         # sqlite3 连接、WAL、外键、事务封装
│  │  ├─ migrations.py         # schema_version 迁移
│  │  ├─ repo_settings.py
│  │  ├─ repo_flows.py
│  │  ├─ repo_schedules.py
│  │  └─ repo_runs.py
│  ├─ license\
│  │  ├─ fingerprint.py        # MachineGuid + 系统盘卷序列号 → 机器指纹
│  │  ├─ install_code.py       # install_id 生成/持久化、安装码编码
│  │  ├─ verify.py             # Ed25519 验签（内置公钥）
│  │  └─ guard.py              # 激活状态判定、写入 license.json
│  ├─ flows\
│  │  ├─ introspect.py         # AST 静态解析 argparse → 参数 schema；--help 回退
│  │  ├─ validate.py           # python/脚本/目录 校验
│  │  └─ command.py            # schema + 值 → argv 列表（不拼 shell）
│  ├─ runner\
│  │  ├─ manager.py            # 全局队列、并发数、每流程互斥、生命周期
│  │  ├─ process.py            # Popen 启动、Job Object/进程树终止、超时
│  │  ├─ log_pipe.py           # stdout/stderr 逐行采集 → run.log + 事件
│  │  ├─ recorder.py           # ffmpeg 拉起/优雅停止/启动清孤儿
│  │  └─ retention.py          # 按保留天数清理 records
│  ├─ scheduler\
│  │  └─ service.py            # APScheduler 封装：规则→trigger、重载、立即一次、下次时间
│  └─ resources\
│     ├─ public_key.b64        # 验签公钥
│     ├─ web\                  # 前端构建产物（Vue dist）
│     └─ icons\                # 应用图标、托盘图标
├─ web\                        # 前端工程（Vue3 + Vite + Naive UI + ECharts）
│  ├─ src\
│  │  ├─ main.js  App.vue
│  │  ├─ bridge.js             # 封装 window.pywebview.api 调用 + 事件订阅
│  │  ├─ views\
│  │  │  ├─ DashboardView.vue      # 看板（首页）
│  │  │  ├─ FlowListView.vue       # 流程列表
│  │  │  ├─ FlowEditView.vue       # 流程新增/编辑（含参数表单）
│  │  │  ├─ ScheduleView.vue       # 定时计划
│  │  │  ├─ RunListView.vue        # 执行记录（筛选）
│  │  │  ├─ RunDetailView.vue      # 执行详情：概览 / 日志 / 录屏
│  │  │  ├─ SettingsView.vue       # 设置（录屏、保留、并发、自启、关于）
│  │  │  └─ ActivationView.vue     # 激活弹窗
│  │  └─ components\           # StatCard / TrendChart / StatusTag / ArgsForm / LogViewer / VideoPlayer ...
│  └─ package.json  vite.config.js
├─ packaging\
│  ├─ build_web.ps1            # npm run build → 拷贝到 resources\web
│  ├─ build_exe.ps1            # Nuitka standalone 命令
│  ├─ installer.iss            # Inno Setup 脚本
│  ├─ runtime\WebView2\        # Fixed Version 运行时（大文件，不进 git）
│  └─ tools\ffmpeg.exe         # 极简 ffmpeg（不进 git，单独管理）
└─ tests\                      # introspect / command / license / run 状态机 单测

D:\Projects\rpa-activator\
├─ src\rpa_activator\
│  ├─ app.py                   # 极简界面（pywebview 单页）或命令行
│  ├─ signer.py                # Ed25519 签名，生成激活码
│  ├─ ledger.py                # 发放台账 SQLite
│  └─ keys\
│     ├─ private_key.b64       # 私钥（不进 git，自行备份）
│     └─ public_key.b64        # 导出给执行器内置
├─ activator.db                # 发放台账（不进 git）
└─ README.md
```

---

## 3. 数据表（SQLite，WAL）

### 3.1 settings — 键值设置

| key | 默认值 | 说明 |
|---|---|---|
| schema_version | 1 | 迁移版本 |
| concurrency | 1 | 全局同时执行数（默认 1；录屏时建议保持 1） |
| record_fps | 10 | 录屏帧率 |
| record_screen | primary | 录制屏幕（主屏；预留区域配置） |
| log_retention_days | 30 | run.log 保留天数 |
| video_retention_days | 14 | 录屏保留天数 |
| close_to_tray | 1 | 关闭窗口最小化到托盘（调度保持运行） |
| auto_start | 0 | 开机自启（写 HKCU Run，免管理员） |

### 3.2 flows — 流程

| 列 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK AUTOINCREMENT | |
| name | TEXT NOT NULL UNIQUE | 流程名称 |
| description | TEXT DEFAULT '' | 说明 |
| python_path | TEXT NOT NULL | python.exe 绝对路径 |
| script_path | TEXT NOT NULL | 启动脚本绝对/相对路径 |
| work_dir | TEXT NOT NULL | 执行目录 |
| args_schema | TEXT DEFAULT '[]' | JSON：参数定义数组（见下） |
| args_source | TEXT DEFAULT 'none' | ast / help / manual / none（来源） |
| default_args | TEXT DEFAULT '{}' | JSON：参数名 → 默认值 |
| record_video | INTEGER DEFAULT 0 | 是否录屏 |
| timeout_sec | INTEGER DEFAULT 0 | 超时秒数，0=不限 |
| enabled | INTEGER DEFAULT 1 | 流程启用开关 |
| created_at / updated_at | TEXT | ISO 时间 |

**args_schema 单项结构**

```json
{
  "name": "date", "flag": "--date", "label": "日期",
  "kind": "str",             // bool | int | float | str | choice
  "required": false, "default": "", "choices": null,
  "help": "要处理的日期", "positional": false, "index": 0
}
```

### 3.3 schedules — 定时计划

| 列 | 类型 | 说明 |
|---|---|---|
| id | INTEGER PK AUTOINCREMENT | |
| flow_id | INTEGER NOT NULL REFERENCES flows(id) ON DELETE CASCADE | |
| name | TEXT DEFAULT '' | 计划名称 |
| rule_type | TEXT NOT NULL | daily / weekly / interval / cron |
| rule_json | TEXT NOT NULL | 规则 JSON（见下） |
| args_override | TEXT DEFAULT '{}' | JSON：本次计划的参数覆盖（空=用流程默认） |
| enabled | INTEGER DEFAULT 1 | 启用开关 |
| last_run_at | TEXT | 最近一次触发时间 |
| created_at / updated_at | TEXT | |

**rule_json 示例**

| rule_type | rule_json | 转 trigger |
|---|---|---|
| daily | `{"time":"09:30"}` | cron `30 9 * * *` |
| weekly | `{"days":[1,3,5],"time":"09:30"}` | cron `30 9 * * 1,3,5`（1=周一） |
| interval | `{"minutes":30}` | IntervalTrigger(minutes=30) |
| cron | `{"expr":"*/10 * * * *"}` | CronTrigger.from_crontab |

### 3.4 runs — 执行记录

| 列 | 类型 | 说明 |
|---|---|---|
| id | TEXT PK | `20261229-113015-a1b2c3`（时间+随机） |
| flow_id | INTEGER NOT NULL | |
| flow_name | TEXT NOT NULL | 冗余快照，防流程改名 |
| schedule_id | INTEGER NULL | 定时触发时记录 |
| trigger_type | TEXT NOT NULL | manual / schedule / rerun |
| status | TEXT NOT NULL | queued / running / success / failed / timeout / cancelled / error |
| params_json | TEXT DEFAULT '{}' | 实际生效参数 |
| command_json | TEXT DEFAULT '[]' | 实际 argv 快照 |
| cwd | TEXT DEFAULT '' | 执行目录快照 |
| exit_code | INTEGER NULL | 退出码 |
| created_at | TEXT NOT NULL | 入队时间 |
| start_time / end_time | TEXT NULL | |
| duration_ms | INTEGER NULL | |
| log_path / video_path | TEXT NULL | 相对 data 目录的路径 |
| error_message | TEXT NULL | 启动失败/异常说明 |

索引：`idx_runs_flow_time(flow_id, created_at DESC)`、`idx_runs_status(status)`、`idx_runs_start(start_time)`。

### 3.5 activation — 激活信息（单行表）

| 列 | 说明 |
|---|---|
| id | 固定 1 |
| install_code | 本机安装码 |
| license_code | 已通过的激活码原文 |
| customer / issued_at | 从授权载荷解析 |
| activated_at | 激活时间 |

### 3.6 运行时文件（非 DB）

- `data\install.json`：`{"install_id": "<uuid4 hex>", "created_at": "..."}`
- `data\license.json`：`{"code": "...", "payload": {...}, "activated_at": "..."}`
- `data\records\<run_id>\meta.json`：该次运行快照（流程、参数、命令、时间、退出码、状态）

---

## 4. 激活方案

### 4.1 安装码（执行器侧生成）

1. 首次启动（安装后第一次打开）若无 `data\install.json` → 生成 `install_id = uuid4().hex` 写入。
2. 机器指纹 `fp = sha256(MachineGuid + "|" + 系统盘卷序列号)`（注册表 HKLM\SOFTWARE\Microsoft\Cryptography\MachineGuid + GetVolumeInformation，均普通权限可读，不用 wmic）。
3. `digest = sha256(install_id + "|" + fp)` 取前 10 字节，Base32 去填充去易混字符 → 16 位分 4 组，显示为 `RPA-XXXX-XXXX-XXXX-XXXX`。
4. 激活时重新计算并与授权里的安装码比对：删除安装目录重装 → 新 install_id → 旧码失效；换机器 → 指纹变 → 失效。

### 4.2 激活码（激活器签发）

- 载荷：`{"v":1,"code":"RPA-XXXX-XXXX-XXXX-XXXX","customer":"客户名","iat":"2026-12-29"}`（JSON，键排序、紧凑分隔）
- 签名：Ed25519（`cryptography` 库），私钥仅存激活器 `keys\private_key.b64`
- 激活码格式：`RPA1.<base64url(payload)>.<base64url(signature)>`（一整串文本，复制粘贴即可；同时支持另存 .lic 文件）
- 不含到期时间，激活后永久有效直到卸载。

### 4.3 激活器（独立软件）

- 输入：安装码（带格式校验）、客户名、备注
- 输出：激活码（一键复制），写入台账 `activator.db`：`issued(id, install_code, customer, note, payload, code, created_at)`
- 功能：签发、按安装码/客户筛选查台账、复制历史激活码
- 形态：极简本地页面（pywebview）或命令行，单独目录、单独维护，不随执行器分发

### 4.4 执行器启动流程

```
启动 → 单实例检查 → 写权限探测
     → 加载/迁移 DB → 读取 install.json（无则生成）
     → 读取 license.json → 验签 + 安装码比对
          ├─ 通过：进入主界面（看板）
          └─ 不通过：弹出激活窗口（显示安装码、输入激活码、退出按钮），主界面不可用
```

激活成功后写 `data\license.json` + `activation` 表，重启后直接进看板。

---

## 5. 核心业务设计

### 5.1 参数自动识别（flows/introspect.py）

1. **主路径：AST 静态解析**（不执行脚本）
   - 解析 `argparse.ArgumentParser(...)` 及其 `add_argument(...)` 调用；
   - 提取 flag、dest（由最长选项推导）、`action`（store_true/store_false/count → bool）、`type`（int/float/str）、`default`、`required`、`choices`、`help`、`nargs`；
   - 生成 `args_schema`（`args_source="ast"`）；`parse_args` 之前的模块级赋值/从文件 import 的常量不做求值，取不到的默认值留空。
   - 位置参数保留声明顺序作为 `positional` 字段；subparsers 暂不支持，提示改为手动维护。
2. **回退：`--help` 文本解析**（超时 5 秒，cwd=执行目录，仅用户点"识别参数"时执行）
   - 解析 usage/options 段：`--flag TYPE`、`(default: x)`、`{a,b}` choices、中文说明。
3. **兜底：手动编辑** schema（名称、flag、类型、默认值、必填、说明）。
4. 每次保存流程时存 schema 与来源；流程编辑页有"重新识别参数"按钮。

**命令拼装（flows/command.py）**

`argv = [python_path, script_path] + 参数部分`，全程列表、不经过 shell：
- bool：值为真才追加 flag；
- 其他：`[flag, str(value)]`；
- positional：按 index 顺序追加值；
- 窗口创建标志 `CREATE_NO_WINDOW`，环境变量注入 `PYTHONIOENCODING=utf-8`、`PYTHONUTF8=1`、`PYTHONUNBUFFERED=1`。

### 5.2 执行管线（runner/）

```
触发(立即执行 / 计划到点 / 立即一次 / 重跑)
  → 生成 run 记录 status=queued
  → 全局队列（按 concurrency，默认 1；同一 flow 互斥）
  → status=running，建 data\records\<run_id>\
  → 若 record_video：拉起 ffmpeg 录屏（gdigrab 主屏，mp4，h264 ultrafast，fps 取设置）
  → Popen(argv, cwd=work_dir, stdout/stderr→PIPE, creationflags=CREATE_NO_WINDOW)
  → log_pipe 逐行读取（utf-8/replace）→ 写 run.log（带时间戳）→ 事件推送到前端实时滚动
  → 结束：
       exit_code==0 → success；非 0 → failed；超时 → timeout（杀进程树）；手动取消 → cancelled；
       启动前校验失败/异常 → error
  → 停止录屏（向 ffmpeg stdin 写 q 等 5 秒，不退再 terminate）
  → 写 meta.json，更新 run 记录（end_time、duration_ms、exit_code、video_path）
```

- 进程树终止：Windows Job Object 绑定子进程（CREATE_SUSPENDED/AssignProcessToJobObject）或降级 `taskkill /PID <pid> /T /F`。
- 取消按钮只对 queued/running 生效。
- 孤儿录屏清理：启动时扫描 `data\records\*\` 中没有对应 running 记录的 ffmpeg 进程并结束（只认安装目录 `tools\ffmpeg.exe`）。
- 保留清理：启动时 + 每日一次，按 `log_retention_days` / `video_retention_days` 删除过期文件（DB 记录保留，路径置空或标注已清理）。

### 5.3 定时调度（scheduler/）

- APScheduler `BackgroundScheduler`，内存 jobstore；启动时把所有 `enabled=1` 的计划加载；增删改/开关即时重载。
- 计划触发 → 生成 run（trigger_type=schedule，记录 schedule_id，参数 = 流程默认 + args_override）。
- `coalesce=True`、`max_instances=1`、`misfire_grace_time=300s`；同一流程互斥，到点仍在跑则跳过本次并写一条 app.log。
- **立即启动一次**：每条计划行上的按钮 → 直接入队并记一条 `trigger_type=schedule` 的运行（不等到点，不改下次触发时间）。
- 显示了"下次运行时间"：由调度器计算，刷新到界面。
- 软件关闭后不补跑；关闭窗口默认最小化到托盘，调度继续运行；右键托盘退出才真正退出。

### 5.4 录屏（runner/recorder.py）

```
tools\ffmpeg.exe -y -f gdigrab -framerate <fps> -i desktop -c:v libx264 -preset ultrafast -pix_fmt yuv420p -movflags +frag_keyframe+empty_moov data\records\<run_id>\screen.mp4
```
- 主屏整屏录制（`-i desktop` 自动取主屏）；停止走 stdin `q` 保证 mp4 收尾可播放；崩溃残留文件在启动清理时标记"录屏不完整"。
- 录屏与脚本进程绑定：脚本结束即停录，录屏失败不影响任务本身（记 app.log）。

### 5.5 看板（首页）

- 顶部 KPI 卡：流程总数（启用/停用）、今日执行次数、今日成功/失败、运行中/排队中、近 7 天成功率
- 图表（ECharts）：
  - 近 7 天执行趋势（按天堆叠柱：成功 / 失败 / 其他）
  - 各流程近 7 天执行次数 Top（横向堆叠条：成功 / 失败）
- 列表：
  - 正在执行 / 排队中（流程名、开始时间、已运行时长、状态、取消按钮）
  - 即将执行的定时计划（计划名、流程、下次时间）前 5 条
  - 最近执行记录 前 8 条（点击进详情）

---

## 6. 前后端桥接（js_api，即 api.py 方法）

| 分组 | 方法 | 说明 |
|---|---|---|
| app | `get_bootstrap()` | 版本、激活状态、安装码、设置、枚举 |
| app | `activate(code)` | 校验并保存激活码，返回结果 |
| app | `get_settings()` / `save_settings(patch)` | 设置读写 |
| app | `pick_file(kind, filters)` / `pick_folder()` | 原生文件/目录对话框 |
| app | `open_path(path)` | 用系统资源管理器/默认程序打开 |
| app | `quit_app()` / `hide_to_tray()` | 退出/最小化托盘 |
| dashboard | `get_dashboard()` | 看板全部数据 |
| flows | `list_flows(keyword)` | 列表 |
| flows | `get_flow(id)` / `save_flow(payload)` / `delete_flow(id)` / `duplicate_flow(id)` / `toggle_flow(id, enabled)` | CRUD |
| flows | `introspect_script(python_path, script_path, work_dir)` | 识别参数，返回 schema+source+原始帮助文本 |
| flows | `validate_flow(payload)` | 路径/解释器/脚本可执行性检查 |
| flows | `run_flow_now(id, params_override)` | 立即执行（参数可临时改） |
| schedules | `list_schedules(flow_id?)` / `save_schedule(payload)` / `delete_schedule(id)` / `toggle_schedule(id, enabled)` | CRUD |
| schedules | `run_schedule_now(id)` | 立即启动一次 |
| runs | `list_runs(filters)` | 筛选+分页：flow_id、status、trigger_type、date_from、date_to、page、page_size |
| runs | `get_run(id)` | 详情 |
| runs | `cancel_run(id)` / `rerun(run_id)` | 取消 / 重跑（trigger_type=rerun） |
| runs | `get_run_log(id, offset)` | 增量读日志（历史用；运行中走事件推送） |
| 事件 | Python → 前端 `evaluate_js` | `run_updated(run)`、`log_appended(run_id, lines)`、`dashboard_dirty`、`schedule_changed` |

前端 `bridge.js` 统一包装 `window.pywebview.api.*`，并挂载 `window.__rpaEvents.emit` 供 Python 推事件。

---

## 7. 页面清单

| 页面 | 内容 |
|---|---|
| 看板（首页） | §5.5 |
| 流程列表 | 搜索、状态/启用筛选；列：名称、python、脚本、参数数、录屏、最近执行、操作（立即执行 / 编辑 / 复制 / 删除 / 启停） |
| 流程编辑 | 基本信息 → 路径（原生选择器） → 参数（重新识别 + 可编辑表格 + 默认值） → 录屏/超时开关 → 保存前校验 |
| 定时计划 | 列表（流程、规则中文描述、启用、下次运行时间、最近触发）+ 编辑弹窗（可视化规则 + cron）+ 立即启动一次 |
| 执行记录 | 筛选区（流程、状态、触发方式、时间范围）+ 分页表格；操作（详情 / 取消 / 重跑 / 打开日志目录） |
| 执行详情 | 概览（状态、退出码、耗时、起止、命令、参数）+ 日志（实时跟随、自动滚动）+ 录屏（内置播放，失败可系统播放器打开） |
| 设置 | 录屏参数、保留天数、并发数、关闭到托盘、开机自启、数据目录打开、激活状态/安装码/重新激活、关于 |
| 激活弹窗 | 安装码（大字 + 复制）、激活码输入框、激活/退出按钮、错误提示 |

---

## 8. 界面与打包落地要点

- **WebView2 Fixed Version**：下载 x64 Fixed Version 包解压到 `runtime\WebView2\`；启动时在创建窗口前设 `WEBVIEW2_BROWSER_EXECUTABLE_FOLDER=<安装目录>\runtime\WebView2`；pywebview `storage_path=<安装目录>\data\webview2`。
- **无需本地端口**：全部走 pywebview `js_api` 同步/异步调用 + `evaluate_js` 推事件。
- **Nuitka**：`--standalone --windows-console-mode=disable --include-data-dir=src\rpa_executor\resources=resources`（含 web dist、公钥、图标），带上 pywebview/pythonnet 所需的 `Microsoft.Web.WebView2*.dll`、`WebView2Loader.dll`、VC 运行库，不开 onefile、不开 UPX。
- **Inno Setup**：`PrivilegesRequired=lowest`；`DefaultDirName={localappdata}\Programs\RPA执行器`；`DisableDirPage=no`；`[UninstallDelete]` 删除 `{app}\data`、`{app}\runtime` 等运行生成物（实现卸载即清、激活失效）；可选 HKCU Run 自启。
- **依赖清单**：Windows 10 1809+ / 11 x64、.NET Framework 4.7.2+（系统自带）、其余全部随包（WebView2 Fixed、ffmpeg、VC 运行库）。

---

## 9. 建议实施顺序

1. 骨架：入口、paths、DB 迁移、js_api 框架、前端工程与激活拦截窗
2. 流程管理 + 参数识别 + 手动执行 + 实时日志
3. 调度 + 立即启动一次 + 执行记录筛选 + 详情
4. 录屏 + 回放 + 看板
5. 激活器（独立项目）+ 激活流程联调
6. Nuitka + Inno 打包、无管理员账户实测、Defender/360/火绒误报检查

---

## 10. 界面设计定稿（已确认）

- **主题**：只做浅色商务风；主色 `#1677FF`、页面底 `#F5F7FA`、卡片白 `#FFFFFF`、边框 `#E8ECF2`；圆角卡片 10px、按钮 6px；字体 `"Microsoft YaHei UI", "Segoe UI"`；图标 `lucide-vue-next`。
- **窗口**：原生 Windows 标题栏，支持最小化、最大化、拖动缩放；默认 1360×860，最小 1120×700。
- **定位**：软件只做“执行端”，**没有流程设计器**（无拖拽画布、无步骤编排、无组件库）；“流程”仅指登记一个已有的 Python 脚本（python.exe、启动脚本、执行目录、参数）。页面上的“编辑流程”只改这些登记信息。
- **导航**：左侧 216px 白色侧栏，顶部图标 + “RPA执行器”，菜单为 看板 / 流程列表 / 定时计划 / 执行记录 / 设置；底部版本号 + 激活状态。
- **首页**：看板。
- **顶部区域**：仅“页面标题 + 本页操作按钮”（如流程列表页的“新增流程”、定时计划页的“新增计划”）；**没有全局“立即执行”按钮**（执行入口只有：流程列表行的“立即执行”、流程编辑里的试运行、定时计划行的“立即启动一次”、执行记录行的“重跑”）；**没有用户头像 / admin / 退出登录**（软件无登录）。
- **激活**：打开即弹激活遮罩卡片（安装码 + 激活码输入），未激活不能进入主界面。
- 看板 KPI 卡文案：流程总数、今日执行、今日成功、今日失败、运行中；图表：近 7 天执行趋势（成功/失败堆叠柱）、流程执行排行（横向堆叠条）；列表：正在执行/排队中、即将执行的定时计划、最近执行记录。
