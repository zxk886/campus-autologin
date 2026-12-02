# Campus Link Backend Integration Readiness Report

> **审计性质**：只读架构审计（Backend Integration Readiness Audit v1.0）。
> 本轮**未修改任何代码**、未新增/修改 API、未改动 API Contract、未重构、未提交 git。
> 唯一产物是本文档（`docs/Backend-Integration-Readiness-Report.md`）。
>
> **审计对象**
> | 项 | 值 |
> |---|---|
> | Backend 仓 | `D:\campus-autologin\campus-autologin`，HEAD `29f5040` |
> | API Contract Version | `1`（`src/ui/contract.py:650`） |
> | 后端 HTTP 面 | 5 业务端点 + 1 自述端点（`src/api/router.py:60-66`、`src/api/server.py:417-422`） |
> | UI 仓 | `D:\campus-autologin\ui 1\campus_net_flutter`，工作区 = `c91a069` + 本地未提交的**测试类**改动 |
> | UI 声明基线 | tag `v2.6.3-ui-frozen` = `87971a8`（2026-10-04） |
> | 判据来源 | `docs/Backend_Integration_Decision_Record_v1.0.md`（ADR v1.0，628 行） |
> | 交叉引用 | `docs/Campus Link Backend Integration Audit v2.md`、`docs/UI-Backend闭环审计与补全规划-2026-10-06.md`、`docs/discovery-stability-2026-10-06.md` |
>
> **总体判定：CONDITIONALLY READY —— 读侧就绪（READY），写侧未就绪（NOT READY）。**
> 后端已是 Flutter 唯一可靠的**读**来源且无任何 Mock/漂移；但**所有写入型能力（设置、凭据录入、停止自动连接、日志清空、自启控制）都不在 HTTP 面上**，且其中 4 个键后端**根本没有对应行为**。ADR 符合度加权 **6.8 / 10**。

---

## 0. 审计范围、方法与前提更正

### 0.1 方法与限制

- 全部结论来自**代码与既有文档的直接阅读**（逐处给出 `路径:行号`），关键判据做了二次独立核验：
  - 探针耗时是否真被丢弃 → 全 `src/` 检索 `elapsed_ms`：**仅 `src/portal/probe.py` 三处赋值，零消费者**（`:93`、`:126`、`:131`、`:140`）⇒ ADR §5.2「后端算了即丢」**成立**。
  - 客户端解析严格度 → `lib/data/api/json_reader.dart:33-59`：**缺键/null 即抛 `ApiContractError`**（仅显式 `allowNull` 与 `network.online` 三态例外）⇒ ADR §6.2/§6.3「追加字段老 UI 无感、删改字段硬崩」**成立**。
- 未执行任何写操作；未运行 `flutter`/后端测试（本轮无验收要求）。

### 0.2 三条前提更正（与任务描述不符的事实）

| # | 任务描述 | 实测事实 | 证据 |
|---|---|---|---|
| **M-1** | 「UI baseline: v2.6.3-ui-frozen，UI 已冻结」 | tag `v2.6.3-ui-frozen` = `87971a8`（2026-10-04），而 UI 工作区/HEAD 已在此基础上**前进 27 个提交**（95 文件，+16969/−275），其中包含 v1.0.1 发布元数据、发现链路 D1..D8 + 握手、Setup 冒烟三件套 | `git show v2.6.3-ui-frozen`；`git log --oneline v2.6.3-ui-frozen..HEAD`（27 条）；`git diff --stat v2.6.3-ui-frozen HEAD` |
| **M-2** | 隐含「API 层可能存在 Mock / 临时计算」 | **后端零 Mock**：所有端点返回值均来自真实 manager / SQLite / 日志文件 / 现场探测（C 类 = 0）。风险不在"假数据"，而在**能力不可达** | 见 §1.3 |
| **M-3** | — | 「UI 已冻结」与「UI 工作区已前进 27 提交」并存：**必须先澄清"冻结"指 tag 基线还是当前工作区**，否则 ADR 中若干 UI 行号引用（如 `credential_form.dart`、`api_client.dart:170-177`）对 `87971a8` 不一定成立。本报告的 UI 侧取证**基于当前工作区**并逐处标注 | §4 风险 R-9 |

---

## 1. 当前架构总结

### 1.1 API 层审计：端点全表

路由唯一真源 `src/api/router.py:60-66`；`/api/` 由 `src/api/server.py` 特判（不走路由表）。

| Endpoint | Method | 当前用途 | 数据来源 | 是否真实后端状态 | Flutter 可直接接入 | 证据 |
|---|---|---|---|---|---|---|
| `/api/` | GET | 自述端点（`ok/name/prefix/endpoints[]`）：身份确认与接口自检 | 常量 `API_SELF_NAME` + `router.routes_view()` | 否（静态元数据） | 可（握手/发现用，非业务） | `src/api/server.py:417-422`；`src/api/router.py:72-77` |
| `/api/status` | GET | 运行状态（network/portal/service/watch/health/meta），`?deep=0` 浅探测 | `status_manager.collect_status(deep)`：现场探测 + 状态库 + 进程核对 + 自启探测 + OCR 探测 | **是**（混合真实） | 可 | `src/api/routes/status.py:51-95`；`src/application/status_manager.py:107-255` |
| `/api/login` | POST | 触发一次认证（同步阻塞，最坏 ~90s），body `{"force":bool}` | `login_manager.login()` → 联网探测 + 凭据解密 + 门户提交 + 落库 | **是**（真实认证链路） | 可（须长超时） | `src/api/routes/login.py:37-77`；`src/application/login_manager.py:57-66` |
| `/api/logs` | GET | 日志末尾 N 行（`lines=1..5000&which=main\|service`） | `log_manager.read_log_tail()` 读 `data/autologin.log`/`service.log` | **是** | 可 | `src/api/routes/logs.py:23-55`；`src/application/log_manager.py:125-161` |
| `/api/config` | GET | 五项受管配置的值与来源（只读）+ 凭据"配没配" | `core/settings.settings_explain()`（四级优先级）+ `log_manager.credentials_status()` | **是** | 可 | `src/api/routes/config.py:36-58`；`src/core/settings.py:322-333` |
| `/api/history` | GET | 连接事件台账（只读，最新在前，游标分页） | `history_manager.read_history()` → `events` 表 | **是** | 可 | `src/api/routes/history.py:23-39`；`src/application/history_manager.py:40-80` |

**非业务方法（Flutter 会碰到）**：`OPTIONS` → `405 cors-not-allowed`（`server.py:387-390`）；`PUT`/`DELETE` → `405 method-not-allowed`（`:392-396`）；路径存在但方法不符 → `405` 且 `detail.allowed=["POST"]`（`router.py:90-96`）；`HEAD/PATCH/TRACE/CONNECT` → 落到标准库 `501`。安全边界：非回环 → `403 non-loopback`；非法 Origin → `403 origin-rejected`（`server.py:400-407`）。

### 1.2 能力存在性核对（任务书六项）

| 能力 | 结论 | 关键证据 |
|---|---|---|
| 状态查询 | **有**（深/浅两态） | `src/api/routes/status.py:51-95` |
| 日志 | **只有读**（无清空、无 level/时间过滤） | `src/api/routes/logs.py:6-8` |
| 历史记录 | **只有读**（游标分页，无写） | `src/api/routes/history.py:23-39` |
| 设置 | **只有读**（`GET /api/config`）；**无写入口**（`POST /api/config` 被测试断言禁止） | `src/api/routes/config.py:19-24`；`tests/harness/api_unit.py:500-502`（A5.3） |
| 凭据状态 | **有**（仅布尔+说明，内嵌 `/api/config`、`/api/login`） | `src/application/log_manager.py:164-229`；`src/ui/contract.py:681-700` |
| 健康检查 | **无独立端点**（合并进 `status.health`） | `src/api/routes/status.py:82-89` |

> **写入型端点只有 1 个**：`POST /api/login`（触发认证）。除此之外**全后端没有任何写端点**——这是就绪度缺口的根，不是"没实现"。

### 1.3 数据性质分类（A/B/C/D）

分类口径：A=后端真实状态；B=请求时临时计算；C=Mock；D=UI 辅助/占位串。

**全局结论：C（Mock）= 0。**

| 端点 | 字段 | 类别 | 证据 |
|---|---|---|---|
| `/api/` | `name/prefix/endpoints` | D | `server.py:417-421` |
| `/api/login` | `rc/rc_text`、`credentials.*`（布尔） | A | `login_manager.py:57-66`；`log_manager.py:164-229` |
| `/api/config` | `items[].value/source` | A（四级优先级真实求值） | `core/settings.py:270-333` |
| `/api/config` | `items[].source_text`（"命令行/环境变量/…"） | B | `api/routes/config.py:32-33,44` |
| `/api/logs` | `text/entries[]` | A | `log_manager.py:93-161` |
| `/api/logs` | `omitted`、"…（已省略前 N 行…）" | B/D | `log_manager.py:143-144` |
| `/api/history` | `items[].{id,ts,network_state,ssid,ip,result,reason}` | A | `history_manager.py:55-69` |
| `/api/history` | `result_text`、`total/has_more/next_before_id`、固定 `order` | B | `history_manager.py:37,67,71-79` |

**`GET /api/status` 逐段来源**（响应经 `routes/status.py:51-95` 显式重排，非直接转发）：

- **network**：`wifi/ssid/ip/dns/https/online/verdict/detail` 为**现场探测**（deep=1，`status_manager.py:110-119`）；`gateway/gateway_text` 为**本地 ctypes 查询**（深浅都取，`:130-133`）；`wifi_text` 为**代码→中文映射**（B，`:129`）；deep=0 时 `ssid="未检测"`、`dns/https="未测"`、`online=null`（**D 占位**，`:120-128`）。
- **portal**：deep=1 现场探测门户（`:155-163`）；deep=0 为 `text="未检测（浅探测没发门户请求）"`、`portal="unknown"`（**D**）。
- **service**：`db_*` ← SQLite `db_status()`（含 drift 结论，`:187-226`）；`last_login*/login_count/last_result*/last_error` ← `state.json`（`:139-153`）；`autostart_*` ← `servicectl.autostart_status()`；`ocr_*` ← `portal.captcha.ocr_status()`。
- **watch**：`watch_running` = **PID 存活 + 命令行核对双证**（深探测才核命令行）；真实进程态 A（`service/watch.py:260-372`）。
- **health / meta / 顶层 ok**：请求时计算（B，`status_manager.py:249-275`）。
- **⚠ 结构性缺口**：门户探测耗时 `ProbeEvidence.elapsed_ms`（`portal/probe.py:93`）**算出即丢**——`as_pair()`（`:105-114`）只返回 `(bool, url)`，全 `src/` 无消费者 ⇒ **任何"延迟"字段都无法从结构化落点取得**（ADR §5.2 口径 B 的依据）。

### 1.4 运行形态与调用链

| # | 形态 | 入口 | 生命周期归属 | 单实例互斥 | 证据 |
|---|---|---|---|---|---|
| ① | 会话内守望 `--watch`（正典，**内嵌 API**） | `autologin.py --watch` | 本进程 | `WATCH_MUTEX` + `watch.pid` 抢占 | `cli/main.py:481-497`；`service/watch.py:31-51,96-104` |
| ② | 计划任务（`ONLOGON`） | `schtasks … --watch` | 任务计划程序（无密码） | 同抢 `WATCH_MUTEX` | `scripts/安装.bat:104`；`core/constants.py:232` |
| ③ | Windows 服务 | `CampusAutoLoginService.exe` | SCM（会话 0，未登录也跑，崩溃重启 3 次） | 同抢 `WATCH_MUTEX` | `service/winservice.py:47,56,175-186`；`service/servicectl.py:587-625` |
| ④ | localhost API（独立 `--api` 或嵌入 ①） | `autologin.py --api` | 自身进程 / 守望 daemon 线程 | **不抢**，靠 `data/api.json` | `cli/main.py:327-356,359-404`；`api/server.py:74-75` |

互斥体常量：`WATCH_MUTEX=CampusNetAutoLogin-Watch`、`LOGIN_MUTEX=…-Login`、`STATE_MUTEX=…-State`（`core/constants.py:224,252,253`）。

**依赖方向**：Flutter → HTTP → `api/*`（薄转发，禁越层 import `portal`/`database`/`network`，门禁 `static_audit.py:1377`）→ `application/*`（业务）→ `domain/portal/network/database`。**后端是生产者，Flutter 只是消费者。**

### 1.5 状态所有权审计

| 状态 | 当前保存位置 | 当前写入者 | 符合 ADR（Backend 唯一真源） | 证据 |
|---|---|---|---|---|
| 网络在线状态 | **不落盘**，实时探测 | 无（派生） | ✅（后端实时判定，UI 无法自持） | `portal/probe.py:240`；`status_manager.py:117` |
| 登录/认证状态 | `state.json` + `campus.db:state`（`last_result/last_error/last_login_ok`） | `database/store.py::finish` → `update_state` | ✅（写路径单一） | `store.py:410-420`；`sqlite_store.py:336-339` |
| 认证统计（次数/失败/退避） | 同上（`login_count/fail_streak/next_attempt_at`） | 同上 | ✅ | `store.py:418-443` |
| 网络身份（SSID/IP 快照） | `state.json.network{ssid,ip,last_seen_at}` | `store.py:444-446` | ✅ | 同左 |
| 网络身份（网关/DNS/HTTPS） | **不落盘**，实时查询 | 无 | ✅ | `iface.py:147-157`；`health.py:122-182` |
| 网络身份（MAC） | **全仓不存在**（解析 SSID 时显式排除 BSSID） | 无 | 不适用 | `iface.py:56`；`health.py:100` |
| 连接历史 | **真源 `campus.db:events`**；`state.json.history` 仅滚动 20 条镜像 | `store.py::record_event` → 同事务落表 | ✅ | `store.py:232-257`；`sqlite_store.py:353-390` |
| 日志 | 文件即真源（`autologin.log`/`service.log` + `.old*`） | `core/logio.py:57-94` | ✅ | 同左 |
| 后端运行参数（API 端口） | `data/api.json` | `api/server.py::claim_discovery` | ✅ | `server.py:263-270` |
| **后端运行参数（配置项）** | `data/config.json`（`settings` 节 + `source_ip`） | **无任何写入方**（详见 §1.6） | ❌ **违规**：实际写入者是"人工手改文件" | `core/settings.py:180-212`；`database/config.py:53-87` |
| watch 状态 | 进程真相 = `data/watch.pid`；心跳 = `state.json.watch{pid,last_tick,phase,…}` | `watch_manager.py:443-449`（15s 墙钟） | ✅ | `service/watch.py:305-345` |
| **latency** | **无结构化落点**：探针耗时算完即丢；守望 worker 的 `spent` 只进日志文本 | — | ❌ 未收口 | `portal/probe.py:93,105-114`；`watch_manager.py:164-168,210-222,301` |
| **session history** | Flutter 内存 50 条（不持久化） | UI 自己 | ❌ 与后端两份流水重叠 | `app_controller.dart:388-392`；`store.py:241-257` |
| **最近连接时间** | UI 先写本地（`:583`）再被后端覆盖（`:970-971`） | 双写（短暂窗口） | ⚠ 部分违规 | `app_controller.dart:583,970-971` |
| 连接状态（本次连接是否成立） | 不落盘；`network.online` 三态 + `service.last_result` | 后端判定 | ✅ | `status_manager.py:117,139-153` |
| 连接状态（WiFi 网卡态） | 不落盘 | 后端判定 | ✅ | `health.py:84-115` |
| watch heartbeat / stale | `state.json.watch.last_tick`；`stale` 为**读时计算** | `watch_manager.py:443-449` | ✅ | `watch.py:345`（`max(6*interval,60)`） |

**四项重点结论**：① **latency 后端既没存储、也没出口**（仅两条日志文本线索）；② **session history 真源已是 `events` 表**，UI 内存那份是第二份；③ **watch heartbeat 真源 = `state.json.watch.last_tick`**，15s 墙钟，`stale` 读时算；④ **connection state 有两个不同判据**（网卡态 vs 公网可达），都不落盘、均由后端现场判定。

### 1.6 配置系统审计

**`data/config.json` 结构（实测）**：

| key | 内容 | 写入方 | 读方 | 证据 |
|---|---|---|---|---|
| `username` | 账号（**明文手机号**） | `cli/main.py::cmd_set_password:96` | `database/config.py:138`；`log_manager.py:199` | 同左 |
| `password_dpapi` | 口令（DPAPI **用户作用域**密文） | 同上（`:98-99`） | `config.py:140-143` | 同左 |
| `password_dpapi_machine` | 口令（DPAPI **机器作用域**密文） | `servicectl.py:465-467`（`--account system` 安装时） | `config.py:150-153` | 同左 |
| `password`（历史明文） | 明文口令（遗留） | **无**（`save_conf` 无条件 `pop`，`.bak` 也清） | `config.py:139`（回退，恒空） | `config.py:61-70,73,78` |
| `source_ip` | 出口 IP | **无任何代码写入方**（README 引导手改） | `cli/main.py:501`、`watch_manager.py:391` 等 | `README.md:942` |
| `settings` | 五项受管配置 | **无任何写入方** | `core/settings.py:180-212` | `docs/history/settings-system.md:280`（自认） |

> **`settings` 节与 `source_ip` 均无写入方** ⇒ 配置持久化事实上只有"人工手改文件"这一条路，**与 ADR「单一写入者」原则冲突**（写入者缺失，实际由人充当）。

**环境变量**（`os.environ` 只允许在 `core/settings.py` 读，门禁 `no_env_read_outside_settings`）：`CAMPUS_AUTOLOGIN_ROOT`（引导，白名单例外）、`CAMPUS_PORTAL_URL`、`CAMPUS_WATCH_INTERVAL`、`CAMPUS_LOG_LEVEL`、`CAMPUS_DATABASE_PATH`、`CAMPUS_SERVICE_ENABLED`（`core/settings.py:109-117`；`constants.py:131`）。

**CLI 配置能力**：**不存在** `--config-*`；只有五个**运行期**覆盖 flag（`--portal-url=`、`--interval=`、`--log-level=`、`--database-path=`、`--service=`），**均不落盘**（`core/settings.py:108-119,166-177`）。`--settings` 只读总览（`cli/main.py:54-82`）。

**五项配置（`GET /api/config`）**：`portal.url` / `watch.interval` / `log.level` / `database.path` / `service.enabled`（`core/settings.py:108-119`），四级优先级 = CLI > 环境变量 > `config.json settings` > 默认值，每项带 `source`（`cli/env/config/default`）。

**归属对照（任务书分类）**：

| Key | 当前归属 | 理想归属（ADR §4） | 差距 |
|---|---|---|---|
| theme / background / nickname / closeToTray / textContrast / settingsVersion | Flutter 本地 | **Client**（ADR §4.2） | ✅ 已一致 |
| `portal.url` / `watch.interval` / `log.level` / `database.path` / `service.enabled` | 后端（**只读**，无写方） | Backend | ❌ 缺写通道 |
| `connection.auto_connect` / `connection.retry` / `connection.mode` | Flutter 本地（键存在） | Backend | ❌ **后端无对应行为**（先有行为才有键） |
| `connection.autoStart` / `autoLogin` | Flutter 本地 | Backend（自启/托管） | ❌ 后端只有只读报告 |
| `connection.checkIntervalSec`(默认 **10**) | Flutter 本地 | Backend | ❌ 与后端 `watch.interval`(**5**) 参数打架 |
| `account` / `school` | Flutter 本地 | Backend（掩码账号） | ⚠ 与 `credentials.has_username` 重叠 |
| `source_ip` | 后端文件（**无写方**） | Backend | ❌ 靠手改 |

### 1.7 凭据安全审计

| 位置 | 保存内容 | 保护方式 | 风险 | 迁移建议（依 ADR §3） | 证据 |
|---|---|---|---|---|---|
| Windows 凭据管理器 `CampusLink/login` | 账号 + **口令** | OS 凭据库（`CRED_PERSIST_LOCAL_MACHINE`，用户级） | 用户级保险库，**会话 0 服务读不到**；多一份口令副本 | C-1/C-2：口令用途**退役**，账号项按 Q-5 决策 | `database/config.py:23,108-133`；`core/wincred.py:95-123` |
| `data/config.json:username` | 账号（**明文**） | 无 | 文件可读即泄露账号（非口令） | 保留（掩码展示 + §3.3 C-3） | `cli/main.py:96` |
| `data/config.json:password_dpapi` | 口令 | **DPAPI 用户作用域** | 同用户任何进程可解 | **保留为唯一口令真源**（§3.2） | `core/crypto.py:78-81` |
| `data/config.json:password_dpapi_machine` | 口令 | **DPAPI 机器作用域** | 本机任何进程可解（强度更低） | 保留（LocalSystem 服务必需），按 Q 决策收敛 | `core/crypto.py:82-93`；`servicectl.py:465-466` |
| `data/config.json:password`（遗留） | 明文口令 | 无 | 历史残留 | 已由 `save_conf` 强制清除 | `database/config.py:73,78` |
| `campus.db:config` | config.json 镜像（密文） | 同 DPAPI | 与文件同风险；库未加密 | 不新增 | `sqlite_store.py:620-649` |
| Flutter `%APPDATA%\CampusLink\settings.json` | `account` / `school`（**不含口令**） | 无 | 账号双份；用户级路径，服务不可达 | 删除（§3.5） | `app_settings.dart:104-105,191` |
| Flutter 内存 | 口令（表单 + 启动读回） | — | 进程内存暴露面 | C-1：不落盘，瞬时窗口 | `main.dart:77-86`；`connection_page.dart:47-54`；`app_controller.dart:516-531` |
| 日志 `data/autologin.log`/`service.log` | **不含口令**；账号掩码，验证码 token 只前 8 位 | `mask_text`/`mask_account` 兜底 | 低（账号掩码） | 保持 | `core/mask.py:25-50`；`logio.py:37`；`portal/login.py:185-187` |
| `data/last_rejected_captcha.jpg` | 被拒验证码图 | 无 | 非凭据（诊断物证） | — | `portal/login.py:63,197-198` |
| **`data/config.json.bak-<日期>`**（实测存在） | **含 DPAPI 密文的旧备份** | 无 | **purge 只清 `config.json.bak`，带日期的手工备份不在清理范围** → 真实残留面 | 扩展 purge 覆盖面 | `database/purge.py:87-169`（边界表 `:14-16`） |

**四项确认**：① **口令不会进日志**（全仓 `log(...)` 无口令值，账号一律掩码，token 截断）；② **密码会进 Flutter 内存**（启动读回 + 表单），但**不落 Flutter 存储**；③ **DPAPI 密钥由 Windows 托管**（应用不持密钥），双轨（用户/机器作用域）；④ **purge 能力存在且带自检**：`--purge-credentials` 删 `config.json` + `.bak` + `config` 表 +（默认）`events` 表 + CredMan 条目，**不可逆**，交互需输入字面量 `PURGE`、非交互需 `--yes`，清完重读三处复核（`purge.py:192-220`）。

### 1.8 CLI 能力审计

| 参数 | 作用 | 写入 | 幂等 | 非交互 | 证据 |
|---|---|---|---|---|---|
| `--settings` | 五项配置值+来源（**在 `ensure_ready` 之前**） | 否 | 是 | 是 | `cli/main.py:54-82` |
| `--status [--no-probe]` / `--check` / `--net-health` / `--dump-portal` / `--is-configured` | 状态与体检（只读） | 否 | 是 | 是 | `cli/main.py:503-562` |
| `--version` | 打印 `1.0.1` | 否 | 是 | 是 | `cli/main.py:439-443` |
| `--live-verify` | 真实提交一次认证 + 落证据 | **是** | 否 | 是 | `cli/main.py:407-426` |
| `--set-password` | 交互录入账号+口令 → DPAPI 落 config.json | **是** | 否 | **否**（`input`/`getpass`） | `cli/main.py:84-104` |
| `--watch-stop` | 停守望（PID + **命令行双校验**后 taskkill，删 `watch.pid`） | **是** | 是 | 是 | `cli/main.py:105-181` |
| `--watch [--no-api] [--api-port] [--interval]` | 运行守望（长驻，内嵌 API） | **是** | 否 | 是 | `cli/main.py:481-497,359-404` |
| `--api [--api-port]` | 起 localhost API（长驻） | **是** | 否 | 是 | `cli/main.py:327-356` |
| `--purge-credentials [--keep-events] [--yes] [--stop-first]` | 彻底清凭据（见 §1.7） | **是** | 是 | 非交互需 `--yes` | `cli/main.py:246-326` |
| （无 flag）/ `--force` | 确保在线/认证一次（`--force` 忽略护栏与退避） | **是** | 否 | 是 | `cli/main.py:499-568` |
| 服务侧 `--install/--uninstall/--start/--stop/--restart/--drop-machine-scope/--status/--autostart-check` | 服务与凭据作用域管理 | 部分 | 多数是 | 多数是（`--account user` 可能交互） | `servicectl.py:816-911` |

**可复用作 Flutter 写入通道（非交互 + rc 明确）**：`--purge-credentials --yes`（**已被 UI 正式采用**，契约固化 `PURGE_CLI_ARGS`，`ui/contract.py:1207-1237`；UI 侧 `real_credential_purge_service.dart:104-128`）、`--watch-stop`、`--watch`/`--api`、服务类命令。
**不可复用**：`--set-password`（交互式）⇒ 凭据录入需按 ADR §3.4 另定通道。
**只读/诊断**：`--status`/`--check`/`--net-health`/`--settings`/`--is-configured`/`--dump-portal`/服务 `--status`。

### 1.9 Service / Watch 生命周期审计

1. **能否脱离 Flutter 独立运行？→ 能，且这是默认生产形态。** 计划任务动作不含 UI（`scripts/安装.bat:104`）；守望循环零 HTTP 依赖（`watch_manager.py:349-449`）；嵌入 API 是**可关的 daemon 线程**（`cli/main.py:374-380`）；S6 场景在 `cwd=System32`、无 `CAMPUS_*` 环境下 20/20 通过（`docs/discovery-stability-2026-10-06.md:307-310,373`）。
2. **watch_manager 现状**：10 阶段机（`constants.py:239-248`）；心跳 15s 墙钟落 `state.json.watch`（`watch_manager.py:443-449`）；`stale = (now-last_tick) > max(6*interval,60)`（`watch.py:345`）；双闸单实例（互斥体 + `watch.pid` 原子抢占），已运行则 `RC_SKIPPED(4)`；**有 `--watch-stop`，但只杀进程 + 删 pid 文件，不碰计划任务** ⇒ 下次登录仍会被 `ONLOGON` 拉起（`scripts/停止守望.bat:7`、`卸载.bat:22-24` 注释确认）。
3. **冻结点**：`watch_manager.py`（R2 根因未定位，明令不得动）、`service/watch.py`（常驻主循环）——ADR §7.1 明确方案 B **必然触碰这两处**，需 Q-1 人工解冻。
4. **「停止自动连接」是否具备实现条件？→ 现有能力不足。** 三条路径均缺关键环节：
   - 路径 1 停进程：`--watch-stop` 已有，但**不阻止下次登录拉起**、**无 HTTP 入口**；
   - 路径 2 禁用计划任务：后端只**只读探测**任务（`servicectl.py:320-348`），**无 enable/disable** 实现；
   - 路径 3 配置开关：唯一相关键 `service.enabled` 只挡**服务安装**（`servicectl.py:529-533`），不挡守望/任务；**无 `connection.auto_connect` 行为**。
   ⇒ 真正落地需解冻冻结区，且 ADR §7.3「禁止假成功」要求 B 落地前 `disconnectSupported` 保持 `false`。

### 1.10 Flutter Mock → Backend API 映射审计

**装配事实**：生产对象图**只注入 Real 实现**（`lib/main.dart:99-138`），Mock 仅存于 `data/services/mock_*.dart` 供测试/预览。

| Flutter 接口 | 当前实现 | 用到 Backend 能力 | 状态 | 证据 |
|---|---|---|---|---|
| `NetworkService`（网络/设备信息） | Real | `GET /api/status` | **已闭环** | `main.dart:108`；`real_network_service.dart:19-34` |
| ├ 公网 IP | Real 恒返回 `''` | **无** | 缺后端能力 | `real_network_service.dart:34`；`app_controller.dart:963-966` |
| ├ latency | UI `Stopwatch` 自测 | **无字段** | 缺后端能力 | `api_client.dart:170-177`；`backend_snapshot.dart:103-107` |
| `ConnectionService` / `LoginApi` | Real | `POST /api/login` | **已闭环** | `main.dart:106-107`；`real_connection_service.dart:47-71` |
| ├ 断开 | `disconnectSupported=false`（空操作） | **无** | 缺后端能力（**UI 如实置灰，不伪造**） | `real_connection_service.dart:41-43,87-90` |
| `LogService`（读） | Real | `GET /api/logs` | **已闭环（读）** | `main.dart:109`；`real_log_service.dart:52-72` |
| ├ 清空日志 | `backendClearUnsupported=true` | **无** | 缺后端能力 | `real_log_service.dart:38-44,84-92` |
| `BackendHistorySource` | Real | `GET /api/history` | **已闭环** | `main.dart:112`；`real_history_service.dart:48-103` |
| `BackendConfigService`（读） | Real | `GET /api/config` | **已闭环（只读）** | `main.dart:103`；`real_backend_config_service.dart:25-55` |
| 后端配置（写） | **无实现** | **无** | 缺后端能力 | `core/services/backend_config_service.dart:1-16` |
| `SettingsRepository`（UI 偏好） | Real（本地文件） | **无** | 已闭环（本地，符合 ADR §4.2） | `file_settings_repository.dart:47-103` |
| `CredentialStore`（保存/查询） | Real（FFI → CredMan） | 间接（后端读同一 target） | 已闭环 | `windows_credential_store.dart:108-161` |
| 凭据状态（有没有） | Real | `GET /api/config → credentials` | 已闭环 | `real_backend_config_service.dart:46-52` |
| `CredentialPurgeService` | Real（**唯一破坏性子进程**） | CLI `--purge-credentials --yes --keep-events` + 复核 `GET /api/config` | 已闭环 | `main.dart:118`；`real_credential_purge_service.dart:104-128`；`app_controller.dart:220-290` |
| `AutostartService` | **生产未注入**（Mock 留存） | `/api/status` 仅只读报告 | 缺后端能力 | `main.dart:119-121`；`connection_settings_group.dart:71-81` |
| tray / 窗口行为 | Real（本地） | 无 | 已闭环（本地） | `main.dart:37-50,145-152` |
| 自动更新 | 未发现任何实现 | — | 不适用 | 全库无命中 |

**UI 侧"本地判定/占位"清单**（非后端真值）：latency（客户端实测，`app_controller.dart:1191-1201`）；publicIp 恒 `'Not available'`（`:965-966`）；本机 IP 空值归一（`:963-964`）；SSID 占位串 `未检测` 被丢弃保留旧值（`:957-958`）；网关/DNS/WiFi 占位串由界面归一（`devices_page.dart:159-172`）；Dashboard 时间/文案本地格式化（`dashboard_page.dart:191-200`）；设置页 6 处开关为写死的展示值（`connection_settings_group.dart:82-107`、`log_settings_group.dart:23-52`、`advanced_settings_group.dart:51-73`）；主题固定深色不持久化（`app.dart:33-40`）。

**UI 侧期待但拿不到的后端能力（代码内明确表达）**：配置写入、断开、后端侧停止自动连接、清空后端日志、开机自启控制、UI 修改凭据、连接模式、公网 IP、MAC/网卡型号、DNS/MTU 等高级参数、latency 后端值。

**UI 本地持久化键（`%APPDATA%\CampusLink\settings.json`）**：`settingsVersion`、`closeToTray`、`nickname`、`textContrast`、`account`、`school`、`autoLogin`、`connection.{autoStart,autoConnect,retryOnFail,checkIntervalSec,saveLogs,mode}`、`background.*`（8 键）（`app_settings.dart:41-60,90-106`；`connection_config.dart:6-11`）。**无 `theme` 键、无口令**。**双真源重叠 5 处**：`account` / `autoLogin` / `connection.autoConnect` / `connection.mode` / `connection.autoStart`。

---

## 2. 已满足条件

| # | 条件 | 证据 |
|---|---|---|
| S-1 | **读侧完全闭环**：状态/日志/历史/配置/凭据状态五个读面全部由后端真实产出，**后端零 Mock**（C=0），生产 UI **零 Mock 注入** | §1.3；`lib/main.dart:99-138` |
| S-2 | **认证链路真闭环**：UI 只发 `POST /api/login`，**不传口令**；后端自行取凭据；HTTP 200 ≠ 认证成功的语义已在 UI 侧正确处理 | `routes/login.py:37-77`；`login_api.dart:1-25` |
| S-3 | **契约稳定且有硬门禁**：`API_CONTRACT_VERSION=1`；`contract_check` 做端点等值、必填路径、键集闭集、错误码封闭、常量对齐、反向"多键报红" | `ui/contract.py:650`；`tests/harness/contract_check.py:99-306`；`static_audit.py:1425` |
| S-4 | **状态写路径单一**：`state`/`config` 的所有写都经 `repository`/`save_conf` 网关；SQLite 为权威、JSON 为镜像，且内置 drift 检测 | `database/store.py:410-443`；`sqlite_store.py:336-339`；`status_manager.py:187-226` |
| S-5 | **凭据工程完整**：DPAPI 双轨、原子写 + `.bak`、`--purge-credentials` 覆盖三处真源并**双向自检**、契约禁止凭据经 HTTP 外传 | `core/crypto.py:60-103`；`database/purge.py:87-220`；`ui/contract.py:1200-1217` |
| S-6 | **口令不落日志**：账号掩码 + token 截断 + 逐行掩码兜底 | `core/mask.py:25-50`；`logio.py:37`；`portal/login.py:185-187` |
| S-7 | **后端可完全脱离 Flutter 运行**（三种常驻形态，双闸单实例，`System32` 无环境变量实测 20/20） | `scripts/安装.bat:104`；`service/watch.py:31-104`；`docs/discovery-stability-2026-10-06.md:307-310` |
| S-8 | **安全边界未破**：只绑 `127.0.0.1`；Origin / Sec-Fetch-Site 拒绝；method 白名单；body 上限 4096；`api/` 不得越层 import | `api/server.py:95-133,387-407`；`static_audit.py:1377,1419` |
| S-9 | **发现链路已抗竞态且可诊断**（D1..D8 + 握手 + 读侧重试），`api.json` 动态端口由后端独占写入 | `docs/discovery-stability-2026-10-06.md`；`api_client.dart:96-136` |
| S-10 | **无漂移**：UI 未调用不存在端点 = 0；后端返回 Mock = 0；端点清单三方（契约/路由/实现）等值 | `contract_check.py:252-259`；`UI-Backend闭环审计...md:§2.2` |

---

## 3. 缺失能力

> 缺口性质（一句话）：**不是"接口没实现"，而是"能力没暴露" + 4 个键"后端根本没行为"。**

**A. 写通道缺失（后端有能力，HTTP 无出口）**

| 能力 | 现状 | 已有可复用通道（不新增 API 的前提） | 证据 |
|---|---|---|---|
| 设置持久化 | **完全没有写入口**：`settings` 节无写入方、无 CLI 写命令、无 `POST /api/config` | `save_conf()` 原子写 + 契约键表 | `database/config.py:53-54`；`ui/contract.py:570-573` |
| 凭据录入/修改 | **没有**（`--set-password` 交互式，Flutter 不可用） | 需按 ADR §3.4 定通道；现有先例=purge 子进程 | `cli/main.py:84-104`；`real_credential_purge_service.dart:104-128` |
| 停止自动连接 | **没有**（`--watch-stop` 只停进程，任务仍会拉起；无 HTTP 入口） | `cmd_watch_stop` | `cli/main.py:105-181` |
| 清空后端日志 | **没有**（UI 只清本地视图） | `core/logio.py::clear_logs/rotate_log`（当前无出口） | `routes/logs.py:6-8`；`real_log_service.dart:84-92` |
| 开机自启控制（任务/服务 enable/disable） | **没有**（仅只读探测） | `servicectl.py` 有 install/uninstall/start/stop，**无 disable** | `servicectl.py:320-348,504` |
| 网络体检 / live-verify 触发 | **没有** | `--net-health` / `--live-verify` | `cli/main.py:407-426,516-535` |

**B. 状态真源未收口**

| 缺口 | 现状 | 证据 |
|---|---|---|
| latency（两种口径） | 后端：探针耗时**算出即丢**、worker `spent` 只进日志文本；UI：客户端自测并当"网络延迟"展示 | `portal/probe.py:93,105-114`；`watch_manager.py:301`；`api_client.dart:170-177` |
| session history | UI 内存 50 条（不持久化），与后端 `events` + `state.history` 三份流水 | `app_controller.dart:388-392`；`store.py:241-257` |
| 最近连接时间 | UI 先写本地再被后端覆盖（短暂双写窗口） | `app_controller.dart:583,970-971` |
| 后端运行参数 | `settings` 节 / `source_ip` **无写入方**，靠人工手改 | `core/settings.py:180-212`；`README.md:942` |

**C. 语义缺口（后端无行为，先有行为才能有键）**：`connection.auto_connect`、`connection.retry`、`connection.mode`、UI `autoLogin`（ADR §4.3 明确标注 ⚠）。**只做写通道 = 另一种"假成功"。**

**D. 契约可观测性**：`GET /api/` 自述体不返回 `contract_version`（契约声明 `ui/contract.py:1143`，实现 `api/server.py:417-422` 未提供），亦无 `min_client_version`；追加字段时客户端需同步放宽解析（`json_reader.dart` 严检）这一点尚未成对登记。

**E. 参数打架**：UI `connection.checkIntervalSec`（默认 10）与后端 `watch.interval`（默认 5）互不影响（ADR Q-9）。

**F. 凭据四源未收敛**：CredMan（口令）/ Flutter `settings.json`（账号）/ 后端 `config.json`（账号+DPAPI 口令）/ 内存（工作副本）；另有 `config.json.bak-<日期>` 落在 purge 覆盖面之外。

**G. 只读侧语义依赖 UI 自行归一**：深浅探测的占位串（`未检测`/`未测`/`''`/`null`）由 UI 判空（`devices_page.dart:159-172`、`app_controller.dart:957-964`）——契约未把这些占位串"定义"成字段语义。

---

## 4. 风险列表

| # | 风险 | 等级 | 说明与证据 |
|---|---|---|---|
| R-1 | **UI 冻结 × 后端演进** | 高 | 两侧独立 git 仓、无共同提交边界；`json_reader` 缺键即抛 ⇒ 任何"客户端必须改代码"的变更都是破坏性，须升版本 + 声明最低 UI 版本（ADR §6.4/§6.5）。UI 冻结期间无法联动 ⇒ **所有 Phase 必须"老 UI 无感"** |
| R-2 | **假成功** | 高 | ADR §7.3 四条硬禁止（200/ok:true 而状态未变、UI 本地改状态、文案包装无操作、未实现却可点）。当前 UI 的 `disconnectSupported=false` + 置灰是**正确基线**，必须保持 | 
| R-3 | **冻结区冲突** | 高 | 方案 B（停止自动连接）必碰 `application/watch_manager.py`（R2 根因未定位·明令不得动）与 `service/watch.py`（常驻主循环）⇒ 需人工解冻授权（ADR Q-1） |
| R-4 | **单一写入者被绕过** | 中高 | `settings` 节与 `source_ip` 无写入方，"人工手改文件"成为事实写入者 ⇒ 与 ADR §2.1 冲突，且手改内容无校验、无 `source` 语义 |
| R-5 | **契约脆弱性** | 中 | 8 处硬编码路径 + 无 `contracts/*.schema.json` + `LoginResponse` 存在"拍平契约 vs 嵌套实现"两种形状（`ui/contract.py:948-964`） |
| R-6 | **凭据残留面** | 中 | `config.json.bak-<日期>` 不在 purge 范围；CredMan 与 Flutter json 各留一份账号 ⇒ C-5"清除全部副本"尚未兑现 |
| R-7 | **参数/语义双份** | 中 | `checkIntervalSec(10)` vs `watch.interval(5)`；`mode`/`retry`/`autoConnect` 后端无行为 ⇒ 用户改 UI 开关只改本地观感 |
| R-8 | **回归覆盖不对称** | 中 | 后端 gate 12 步/511 例/28 断言 vs UI 侧仅 `flutter test`；旧 `ui_probe` 已随旧界面删除 ⇒ 集成后跨侧回归无对等门禁（ADR Q-8） |
| R-9 | **冻结基线歧义** | 中 | tag `v2.6.3-ui-frozen`(`87971a8`) 落后工作区 **27 提交 / 95 文件 / +16969 行**；若真以该 tag 为集成对象，ADR 中若干 UI 行号引用不成立，需重新取证（见 §0.2 M-1） |
| R-10 | **心跳/阶段未暴露** | 低 | watch `phase`/`stale` 已在 `state.json`，但 `status.watch` 只暴露 3 键；UI 无法展示"正在认证/退避中" |
| R-11 | **latency 语义** | 低 | 若把口径 A 填进 `network.probe_ms`，等于**语义变更**（ADR §6.3 视为破坏性） |
| R-12 | **审计基线可复现性** | 低 | 本轮后端 `evidence/` 归档存在"summary 与 rows/metrics 口径不一致 + 冒烟异常被吞"的既有问题（与就绪度无直接关系，但影响证据可信度） |

---

## 5. ADR 符合度评分

评分为 **0–10**，判据 = 代码实测 vs ADR 决策；括号内为主要扣分项。

| 维度 | 权重 | 得分 | 依据 |
|---|---|---|---|
| **API 契约** | 20% | **8.5** | 版本常量 + 双向门禁 + 零漂移（S-3、S-10）；（扣）`contract_version` 未在自述端点暴露、无 schema 层、`LoginResponse` 两种形状 |
| **状态归属** | 20% | **6.5** | 网络/认证/统计/历史/日志/watch 已归后端（§1.5）；（扣）latency、session history、最近连接时间仍 UI 自持；`settings`/`source_ip` 无写入方 |
| **设置管理** | 15% | **3.5** | 读通路与四级来源完整（`GET /api/config`）；（扣）**写通路从零建立**、4 个键后端无行为、`checkIntervalSec` 与 `watch.interval` 打架 |
| **凭据安全** | 15% | **7.0** | DPAPI 双轨 + purge 双向自检 + 口令不落日志 + 契约禁凭据外传（S-4、S-5、S-6）；（扣）四源未收敛、账号明文入 `config.json`、机器作用域强度、`.bak-*` 在 purge 外 |
| **CLI 能力** | 15% | **8.0** | 覆盖面广、多数幂等且非交互、rc 语义清晰、purge 已被 UI 正式采用（§1.8）；（扣）无 `settings` 写命令、`--set-password` 交互、无任务 enable/disable |
| **Service 能力** | 15% | **7.0** | 4 形态 + 双闸单实例 + 心跳/stale + 可脱离 UI 运行（§1.9）；（扣）只能停不能禁、无暂停语义、watch 阶段未暴露、落地"停止自动连接"必碰冻结区 |

**加权总分 = 8.5×0.20 + 6.5×0.20 + 3.5×0.15 + 7.0×0.15 + 8.0×0.15 + 7.0×0.15 = 6.83 ≈ 6.8 / 10**

**判定**：

| 面向 | 结论 |
|---|---|
| 读侧接入（状态/日志/历史/配置/凭据状态/认证） | **READY**（可直接接入，无需改后端） |
| 写侧接入（设置/凭据/停止自动连接/日志清空/自启） | **NOT READY**（能力在、通道无；4 键无行为） |
| 状态唯一真源 | **PARTIAL**（主状态已归后端；latency/session history/最近连接时间未收口） |
| 总体 | **CONDITIONALLY READY（6.8/10）** |

---

## 6. Phase 实施建议

> **贯穿全部 Phase 的三条硬约束**：
> ① **老 UI 无感**（UI 处于冻结状态）：只允许纯追加字段/纯可选参数；任何"客户端必须改代码"的变更一律**推迟到 UI 解冻**或按 §6.4 升契约版本；
> ② **不新增 API**（优先复用 CLI 子进程通道，ADR §3.4 先例 = 凭据 purge）；
> ③ **禁止假成功**（ADR §7.3）：后端无行为的键绝不做"只写通道"。
> 本节不含实现代码、不含重构方案。

### Phase 0 — 决策冻结与基线对齐

| 项 | 内容 |
|---|---|
| 前置条件 | 无（可立即执行） |
| 修改范围 | **仅文档/决议**：拍板 ADR 的 Q-1..Q-9 + 本轮新增 Q-10（`settings`/`source_ip` 的写入者归属与手改兼容）、Q-11（UI 冻结基线歧义：以 `87971a8` 还是当前工作区为集成对象）；签署冻结区解冻清单（R-3） |
| 验收标准 | 11 项决议各有明确结论与责任人；"UI 冻结基线"歧义书面澄清；本报告作为就绪度基线归档 |

### Phase 1 — 契约可观测性（纯追加、老 UI 无感）

| 项 | 内容 |
|---|---|
| 前置条件 | Phase 0 确认 `contract_version`/`min_client_version` 字段形态（ADR §6.6） |
| 修改范围 | `GET /api/` 自述体**追加**两个只读字段；契约常量与 `contract_check` 登记（追加而非改语义）；**不动** 5 个业务端点、不动 HTTP 方法面 |
| 验收标准 | 老 UI 握手/发现不受影响（发现链路 smoke + 老 UI 冒烟全绿）；`api_unit`/`contract_check`/gate 全绿；`GET /api/` 返回体新字段有默认值语义 |

### Phase 2 — 状态真源收口（后端侧先行）

| 项 | 内容 |
|---|---|
| 前置条件 | Q-7 明确 `elapsed_ms` 计时边界（DNS/TCP/TLS 是否计入） |
| 修改范围 | 后端**追加** `network.probe_ms`（口径 B：门户探测耗时，来自 `ProbeEvidence.elapsed_ms`）+ 文档化语义；**不删不改**既有字段；session history / 最近连接时间的 UI 侧撤退**列入"UI 解冻后执行"清单**，本轮不动 |
| 验收标准 | 新字段出现在 `/api/status.network` 且有明确语义文档；老 UI 解析不受影响（未知键被忽略）；gate + `api_unit` + 发现链路 smoke 全绿；`probe_ms` 与 UI 自测 RTT 永不混用（ADR §5.2 第 4 条） |

### Phase 3 — 设置写入通路（不新增 API）

| 项 | 内容 |
|---|---|
| 前置条件 | **Q-6 先定义后端行为**：`connection.auto_connect` / `retry` / `mode` 的语义与冻结区影响；确认走 CLI 子进程通道（ADR §3.4） |
| 修改范围 | 后端新增**非交互 CLI 写入命令**（复用 `save_conf()` 原子写 + `settings` 节；幂等、明确 rc）；契约登记参数；**不新增 HTTP 写端点**；UI 侧改动（若有）列为解冻后事项 |
| 验收标准 | 写后后端进程能读到新值（`--settings` 与 `/api/config` 同源一致）；重复执行幂等；非法值有明确 rc 与错误文案；不破坏 5 端点契约；`source` 字段如实反映 `config` 来源 |

### Phase 4 — 凭据统一（C-1..C-5）

| 项 | 内容 |
|---|---|
| 前置条件 | Q-4（凭据写入通道）、Q-5（CredMan 退役 vs 降级）拍板 |
| 修改范围 | 后端侧：扩展 purge 覆盖面（覆盖 `.bak-<日期>` 类残留 + CredMan 条目，兑现 C-5）、保持"账号掩码可读"能力；UI 侧变更（删 `settings.json.account`、停用 CredMan 口令）**列入解冻后执行**；迁移须**幂等且可回滚**（旧文件改名保留） |
| 验收标准 | purge 后重读三处（config.json / DB / CredMan）**零残留**（既有 `leftover` 自检）；回滚路径可验证；日志/HTTP 无明文字段（`CONFIG_DTO_FIELDS` 门禁不变） |

### Phase 5 — 停止自动连接（ADR §7 方案 B）

| 项 | 内容 |
|---|---|
| 前置条件 | **Q-1 解冻授权**（`application/watch_manager.py` + `service/watch.py`）+ 文案修正方案（按钮必须叫「停止自动连接」，状态如实显示"已停止托管"） |
| 修改范围 | 受控入口（复用 `--watch-stop` 语义，必要时后端新增"停止托管"状态语义）；**任务/服务层的"不再拉起"语义需明确**（`ONLOGON` 任务现状会把守望拉回）；不得触碰登录核心流程、OCR、retry/backoff、health cadence |
| 验收标准 | ADR §7.3 四条硬规则**逐条可验证**：不返回成功而未改变状态、不由 UI 单方面改状态、不用文案包装无操作、未实现前按钮不可点；`disconnectSupported=false` 在 B 落地前保持；冻结区解冻范围内的回归（`watch_unit`/`service_unit`）全绿 |

### Phase 6 — 增强项与验收对齐

| 项 | 内容 |
|---|---|
| 前置条件 | Phase 1–5 收敛；Q-2（是否升 `API_CONTRACT_VERSION=2`）、Q-3（G5 安全评估）、Q-8（UI 验收方式）、Q-9（间隔参数合并取值）拍板 |
| 修改范围 | 逐项**独立立项、独立可回滚**：日志过滤/清空出口、自启读写能力、`contracts/*.schema.json` 层、UI 侧验收对等门禁、`events` schema 扩展（连接起止/时长）评估、devices 增强（MAC/网卡/IPv6）评估 |
| 验收标准 | 每项独立提交、独立 gate 步骤、独立回滚点；任何契约变更按 §6.4 判定清单决定是否升版本；老 UI 兼容性矩阵逐项书面确认 |

---

## 附录 A · 冻结区清单（落地时必须绕开或人工解冻）

| 冻结项 | 约束来源 | 证据 |
|---|---|---|
| `application/login_manager.py` | RELEASE-BASELINE §Frozen | `docs/RELEASE-BASELINE-2026-10-05.md:49`；`docs/discovery-stability-2026-10-06.md:12` |
| `application/watch_manager.py` | 同上（R2 根因未定位，明令不得动） | `docs/v3-next-phase-planning-2026-10-05.md:84,100`；`docs/UI-Backend闭环审计与补全规划-2026-10-06.md:44` |
| `service/watch.py` | 同上（"最重的一层"） | `docs/UI-Backend闭环审计与补全规划-2026-10-06.md:45`；`ADR:316` |
| `domain/*`（纯函数约束） | 门禁 `domain_is_pure` | `tests/harness/static_audit.py:1359` |
| `portal/probe.py`（探测兼容性敏感区） | ADR §5.2 前置 | `ADR:239` |
| `portal/*` + 登录核心流程、OCR 流水线 | RELEASE-BASELINE / DS | `RELEASE-BASELINE-2026-10-05.md:50,61-62`；`discovery-stability-2026-10-06.md:12-13` |
| retry policy / backoff 曲线 / `next_attempt_at` 闸门 | RELEASE-BASELINE（KEEP_CURRENT） | `RELEASE-BASELINE-2026-10-05.md:51,54,55,71` |
| health cadence 60s / `WATCH_INTERVAL=5` | RELEASE-BASELINE | `RELEASE-BASELINE-2026-10-05.md:52-53`；`core/constants.py:198,206` |
| `/api/*` 契约（5 端点、错误码集合、禁凭据字段） | DS / ADR §6 | `discovery-stability-2026-10-06.md:14`；`ADR:266-278` |
| Credential Manager / DPAPI / purge 语义 | DS / ADR §3 | `discovery-stability-2026-10-06.md:15`；`ADR:119-123` |
| CORS / Origin / Sec-Fetch-Site / 只绑回环 | DS + 门禁 | `api/server.py:8-27,95-133`；`static_audit.py:1419` |
| 不换架构（不引入 IPC/Named Pipe/WebSocket、不 Rust 重写） | ADR §1.3 | `ADR:37,593` |
| 打包/脚本硬约束（CRLF、禁硬编码盘符、子进程必须 `timeout=`、AST 门禁、四处分包登记） | 代码库全览 §八 | `docs/代码库全览.md:446-487`；`static_audit.py:1272,1236,1390` |

---

## 附录 B · 待人工拍板项（阻塞实施）

| # | 问题 | 出处 |
|---|---|---|
| Q-1 | Disconnect 选 B 是否解冻 `watch_manager.py` / `service/watch.py` | `ADR:580` |
| Q-2 | 是否允许升 `API_CONTRACT_VERSION` 到 2 | `ADR:581` |
| Q-3 | G5 安全评估结论（写型端点安全门） | `ADR:582` |
| Q-4 | 凭据写入走 CLI 还是 HTTP | `ADR:583` |
| Q-5 | CredMan 彻底移除还是降级为"仅账号显示缓存" | `ADR:584` |
| Q-6 | `auto_connect` / `retry` / `connection.mode` / `autoStart` 的后端语义 | `ADR:585` |
| Q-7 | `elapsed_ms` 计时边界（是否含 DNS/TCP/TLS） | `ADR:586` |
| Q-8 | UI 侧验收方式（与后端 gate 对等门禁） | `ADR:587` |
| Q-9 | `checkIntervalSec`(10) 与 `watch.interval`(5) 合并取哪个值 | `ADR:588` |
| **Q-10** | `settings` 节与 `source_ip` 无写入方：写入者归属如何定？与"人工手改文件"如何兼容/废弃？ | 本报告 §1.6、R-4 |
| **Q-11** | "UI 冻结"以 tag `v2.6.3-ui-frozen`(`87971a8`) 为准还是以当前工作区（领先 27 提交）为准？前者需重取 UI 侧证据 | 本报告 §0.2 M-1、R-9 |

---

*End of report — Backend Integration Readiness Audit v1.0（只读审计，未改动任何代码）。*
