# Backend Integration Decision Record v1.0

> ⚠️ **本文已被 [ADR-v1.1.md](ADR-v1.1.md) 取代（2026-10-06）。**
> **仍有效的部分**：D-1..D-15（ADR v1.1 §5 有逐条对照表）；§6 契约演进规则；§9 迁移策略。
> **已被修正、不要再引用的部分**：
> ① §1.3 / §4 / §6.5 / §9 中"UI 已冻结 `v2.6.3-ui-frozen`"的前提 —— 该 tag 只是**视觉冻结**，
> **集成基线是 Flutter HEAD**（ADR v1.1 §1 / D-16）；
> ② §3.1「三处凭据真源」与 §3.3 **C-5**「`--purge-credentials` 已扩展到清除全部副本」——
> 实测落点至少 5 处，且 `config.json.bak-<日期>` **不在** purge 覆盖面内（ADR v1.1 §3 M-4 / D-22）；
> ③ Phase 顺序（§8 的 Phase 0-7）已由 ADR v1.1 §7 重排为 Phase 0-6。
> **查"现在该怎么办"请看 ADR v1.1；本文只作决策追溯。**

> **文档类型**：架构决策记录（ADR）——**不是**实施计划、**不含代码**、**不建议立即改文件**
> **日期**：2026-10-06　**状态**：待人工确认（见文末 Architecture Decision Summary）
> **决策依据**：`docs/Campus Link Backend Integration Audit v2.md`（逐行取证）+ `docs/v3-next-phase-planning-2026-10-05.md`（G5 安全门 / 冻结区）+ `docs/BACKEND-CONTRACT-history-2026-10-05.md`
> **基线**：Backend `29f5040`（`API_CONTRACT_VERSION = 1`）· Flutter `c91a069`（tag `v2.6.3-ui-frozen`）
>
> **本轮范围声明**：本文只冻结决策。**不新增 API、不改代码、不做重构**。
> 文中出现的"新增字段/新增端点"均属**决策内容**（供后续立项），不代表本轮执行。
> 凡与既有硬约束冲突处，本文一律显式标注，**不绕过**。

---

# 1. Integration Goal

## 1.1 阶段定义

Campus Link 从 **UI Prototype 阶段**进入 **真实 Backend 驱动阶段**。

分水岭不在于"UI 能不能显示数据"——当前 UI 已经在调真实 API（5 条业务路径全部命中后端实现，UI 调用不存在的端点 = 0 条）。真正的分水岭是：

> **UI 上可交互的每一个动作，其后果都必须由 Backend 真实产生，且 Backend 是这些后果的唯一权威记录者。**

## 1.2 目标（本 ADR 要冻结的五件事）

| # | 目标 | 当前差距（取证） |
|---|---|---|
| G-1 | **Backend 成为业务状态唯一来源** | 3 项状态仍由 Flutter 自持：latency（客户端 `Stopwatch` 实测 `api_client.dart:170-177`）、session history（内存 50 条 `app_controller.dart:388-392`）、最近连接时间（先本地写 `:583` 再被后端覆盖 `:970-971`） |
| G-2 | **Flutter 只负责展示与交互** | 大体成立；但 UI 还在承担"设置写入方"角色（20 个键写 `%APPDATA%\CampusLink\settings.json`）而其中 7 个键**本应属于后端**（§4） |
| G-3 | **设置职责明确** | 后端 `data/config.json` 的 `settings` 节**没有任何写入方**（`save_conf` 全仓仅 3 个调用点：`cli/main.py:100`、`servicectl.py:467`、`:482`，**都不写它**）⇒ 设置写入通路是**从零建立**，不是"迁移" |
| G-4 | **凭据安全统一** | 3 处持久化真源（§3），无同步机制；其中 1 处是**后端不可达**的（Windows Credential Manager 是用户级保险库，会话 0 的服务读不到） |
| G-5 | **API 契约稳定** | `API_CONTRACT_VERSION = 1`，`contract_check` 有逐字段 + 反向"多键报红"门禁（`contract_check.py:99-223`），无漂移。**唯一既有缺口**：`ApiContract.contract_version()` 声明了版本（`contract.py:1143`），但 `GET /api/` 自述体不返回它（`server.py:418-420`） |

## 1.3 非目标（明确排除，防止范围蔓延）

- ❌ 不重新设计 UI 页面（UI 已冻结 `v2.6.3-ui-frozen`）
- ❌ 不更换 localhost HTTP 架构、不引入 IPC / Named Pipe / WebSocket
- ❌ 不做 Rust 重写（但**所有决策必须为其留路**，见 §2.4）
- ❌ 不改 OCR 识别算法与登录核心流程
- ❌ 不改 Installer 结构

---

# 2. Source Of Truth Decision

## 2.1 决策：**单一写入者原则（Single Writer per Key）**

对每一个状态项，**全系统只能有一个进程有权写它**，其余一律只读消费。
不存在"两侧都写、靠同步保持一致"的选项。

## 2.2 Backend Authority（必须由 Backend 管理）

| 状态 | 权威载体（已存在） | 证据 |
|---|---|---|
| 网络在线状态 | **不落盘，实时派生** | `status_manager.py:118`（由 `diagnose` verdict 得出）；`state.json` 白名单中**无 `online`**（`sqlite_store.py:336-339`） |
| 登录状态 / 认证结果 | `state.json`：`last_result` / `last_error` | `store.py:411-415` |
| 最近认证成功 / 累计次数 | `state.json`：`last_login_ok` / `login_count` | `store.py:419-420` |
| 网络身份 | `state.json`：`network{ssid,ip,last_seen_at}` | `store.py:445-446` |
| 历史记录 | `campus.db` 的 `events` 表 + `state.json` 的 `history`（滚动 20） | `history_manager.py:40`；`store.py:241-257,462` |
| 日志 | `data/autologin.log` · `data/service.log` | `log_manager.py:148` |
| 后端运行参数 | `data/config.json` 的 `settings` 节（**当前无写方**） | `core/settings.py:108-119,180-212` |
| 守望心跳 / 阶段 | `state.json`：`watch` | `store.py:376-382`；`watch_manager.py:446-449` |

## 2.3 Flutter Authority（只管理呈现层偏好）

| 类别 | 现有键（`%APPDATA%\CampusLink\settings.json`） | 证据 |
|---|---|---|
| UI 主题 / 外观 | `textContrast` · `background.{imagePath,isAsset,alignmentX,alignmentY,scale,overlayOpacity,enabled,autoFocus}` | `app_settings.dart:41-60,67-74` |
| 窗口行为 | `closeToTray` | `app_settings.dart:95,188` |
| 昵称 | `nickname` | `app_settings.dart:98,190` |
| 设置 schema 版本 | `settingsVersion` | `app_settings.dart:90,165` |

## 2.4 为什么这样切分（四条依据，非偏好）

**依据 1：Backend 有独立于 UI 的生命周期。**
Windows 服务跑在**会话 0**，目标是"用户没登录也自动认证"（`docs/manual.md` 第十一节）。此时 Flutter 进程**根本不存在**。若"登录状态"由 UI 持有，则服务态下这个状态**没有任何载体**。

**依据 2：服务读不到 `%APPDATA%`。**
`%APPDATA%\CampusLink\settings.json`（`file_settings_repository.dart:36-37`）是**用户级**路径。服务以 LocalSystem 或另一账户运行时，该路径解析到**另一个目录**。⇒ 任何"影响后端行为"的键放在 Flutter 本地，在服务形态下**必然失效**。这是**技术不可行**，不是设计偏好。

**依据 3：派生状态客户端无法独立得出。**
`online` 由后端探测门户得出（`status_manager.py:118`）；客户端只能观测"到后端的 HTTP 是否通"，这与"能否上网"是两件事（后端与本机同机，回环永远通）。

**依据 4：双写漂移在本项目已是**已知**风险。**
后端已内置漂移检测（`drift_status` / `drift_consistent`，见 `codebase` 的 `static_audit` 记忆与 `sqlite_store.py` 白名单），说明"两处写同一事实"会真的发生漂移。本节决策就是为了**不再新增第二个漂移点**。

## 2.5 对未来的含义（Python → Rust）

若未来替换 Backend，**状态权威的边界不变**，只换实现：
Flutter 侧不持有任何业务状态 ⇒ 替换后端时 Flutter 的改动面**收敛为**"地址发现 + 契约字段名"（见 §6 与 §10）。
**反例警示**：若放任 UI 继续自持 latency / session history，则每多一项，替换成本就多一处。这正是当前必须先冻结本决策的原因。

---

# 3. Credential Architecture Decision

## 3.1 现状：三处持久化真源（+ 一处工作副本）

| # | 位置 | 内容 | 能否被"会话 0 的服务"读取 | 证据 |
|---|---|---|---|---|
| 1 | **Windows Credential Manager** | account + password（`loginTarget = 'CampusLink/login'`） | ❌ **不能**（用户级保险库） | `core/services/credential_store.dart:17,22`；实现 `data/services/windows_credential_store.dart` |
| 2 | **Flutter `settings.json`** | `account` / `school` | ❌ 不能（`%APPDATA%` 用户级） | `app_settings.dart:104-105,191` |
| 3 | **Backend `data/config.json`** | `username` / `password_dpapi` / `password_dpapi_machine` | ✅ **能**（DPAPI 用户作用域 + 机器作用域双轨） | `database/config.py:126,140-153` |
| — | （工作副本）UI 内存中的凭据表单值 | 进程内，不落盘 | — | `credential_form.dart:40-68` |

## 3.2 决策：**Backend `data/config.json` + DPAPI 是唯一凭据真源**

**理由（按决定性排序）**：

1. **只有它能同时服务两种运行形态。** 用户态守望用 `password_dpapi`（DPAPI 用户作用域）；LocalSystem 服务用 `password_dpapi_machine`（`config.py:150-153` 为回退分支）。#1/#2 在服务形态下**物理不可达**。
2. **它是唯一的"认证消费端"。** 真正要用口令提交门户的是 Backend（`login_manager`）。把真源放在消费端，避免"读取→传递→再解密"的额外暴露面。
3. **它已有完整的安全工程支撑**：原子写 + `.bak` + `--purge-credentials` 双向自检（`database/purge.py:87`）+ 契约明令禁止凭据经 HTTP 外传（`contract.py:1200-1217`）。
4. **#1/#2 的信息在 HTTP 上已经被安全地部分暴露**：`/api/config` 的 `credentials` 段已有 `configured` / `has_username` / `has_password` / `dpapi_ok`（`log_manager.credentials_status:164`）。UI 需要的"我知道账号是什么"可用**掩码账号**满足（后端已有 `core/mask.py`：`mask_account`，手机号中间 4 位变 `****`）。

## 3.3 决策细则

| 规则 | 内容 | 理由 |
|---|---|---|
| **C-1** | **密码永不进入 Flutter 的任何持久化存储**（含 Credential Manager、json、SharedPreferences） | 消除 #1 的密码副本；密码只在"UI 收集 → 立即传递 → 后端加密落盘"的瞬时窗口内存在于内存 |
| **C-2** | **Windows Credential Manager 退役密码用途**；是否保留为"仅账号显示缓存"见待确认项 | 保留一份不可被服务读取的账号副本，收益低于维护与漂移成本 |
| **C-3** | **UI 只能读凭据状态**（`configured` / `has_username` / `dpapi_ok`），**不得读明文** | 与既有契约一致（`CONFIG_DTO_FIELDS` 的 credentials 段无明文） |
| **C-4** | **修改凭据必须走既有安全流程，且复用"敏感操作走 CLI 子进程"的既定模式** | ⚠️ 这是本 ADR 最关键的架构选择，见 §3.4 |
| **C-5** | **`--purge-credentials` 的语义扩展到"清除全部凭据副本"** | 否则"清除"仍留下 #1/#2 的残片，与"安全统一"矛盾 |

## 3.4 C-4 的展开：**不新增 API，复用已验证的 CLI 子进程通道**

本项目已有**先例**：凭据清除被**有意排除在 HTTP 之外**——契约明文规定（`contract.py:1200-1217`），UI 通过**子进程**调用 `--purge-credentials --yes --keep-events`（`real_credential_purge_service.dart:104-116`，含哨兵与解释器路径解析）。

**决策：凭据写入（录入/修改密码）沿用同一条通道**（`--set-password` 等价的 CLI 入口），而不是新增 `POST /api/credentials`。

理由：
- **零新增 API**，满足本次"不新增 API"的约束；
- **不必打开 G5 安全门**（v3 §7 规定"加写端点前必须先做安全评估"）；子进程通道不进 HTTP 攻击面，不涉及 `check_origin` / CORS / 回环暴露；
- 与 purge **同一套**解释器解析、哨兵校验、失败回显机制，**复用而非复制**；
- 服务形态下同样可用（不依赖 UI 是否能连上 API）。

代价（必须承认）：子进程方式比 HTTP 慢、错误反馈更粗糙、需要处理解释器路径。**这是为了不扩大攻击面而接受的代价**，与 purge 的既有取舍一致。

## 3.5 迁移方案（详见 §9）

- `Flutter settings.json` 的 `account` → **删除**，改为从后端掩码账号渲染；
- **Windows Credential Manager 的 password** → **删除**（`delete(target)` 已被 `CredentialStore` 支持 `credential_store.dart:17`）；account 项按 C-2 决策处理；
- 后端 `config.json` → **不动**（已是真源，无需迁移）；
- 迁移必须**幂等**且**可回滚**（旧文件改名保留，不静默删除）。

---

# 4. Settings Architecture Decision

## 4.1 决策：**按"是否需要被服务读到"拆分**（唯一判据）

```
                     这个键会不会改变后端/服务在 UI 不运行时的行为？
                                  │
                          ┌───────┴───────┐
                         是              否
                          │               │
                 Backend Settings   Client Settings
                 （data/config.json）  （Flutter 本地）
```

**判据只有一个**，不是"重不重要"、不是"复不复杂"。理由见 §4.4。

## 4.2 Client Settings（Flutter 权威，**不进后端**）

| 键 | 现状 | 决策 |
|---|---|---|
| `textContrast` | 已在本地 | ✅ 保持本地 |
| `background.*`（8 键） | 已在本地 | ✅ 保持本地 |
| `nickname` | 已在本地 | ✅ 保持本地 |
| `closeToTray` | 已在本地 | ✅ 保持本地 |
| `settingsVersion` | 已在本地 | ✅ 保持本地（本地 schema 版本，与 API 契约无关） |
| `theme` | **当前不存在** | 未来新增时**必须留本地**（前端指出 UI 有主题/外观分组，但代码中未见 theme 键，见"未确认"） |

## 4.3 Backend Settings（Backend 权威）

| 目标键 | 后端现有对应 | 后端消费点 | Flutter 现有对应 |
|---|---|---|---|
| `connection.auto_connect` | ⚠️ **无**（后端没有"自动连接"开关；守望总是在跑） | — | `connection.autoConnect`（`connection_config.dart:15`） |
| `connection.retry` | ⚠️ **无直接键**（重试在守望循环内） | — | `connection.retryOnFail`（`:16`） |
| `watch.interval` | ✅ **已有** | `cli/main.py:487` | `connection.checkIntervalSec`（`:17`，默认 10）⚠️ **与后端默认 5 不一致** |
| `service.enabled` | ✅ 已有 | `servicectl.py:529`（**仅安装时读**） | 无 |
| `log.level` | ✅ 已有 | `settings.py:434` | 无（UI 只有"保存日志"开关） |
| `portal.url` | ✅ 已有 | `probe.py:285` | 无 |
| `database.path` | ✅ 已有 | `sqlite_store.py:114` | 无 |
| `connection.mode` | ⚠️ **无**（`auto/manual` 语义需先定义后端对应行为） | — | `connection.mode`（`:19`） |

⚠️ **重要事实**：上表说明"后端设置"里有 **2 项（`auto_connect` / `retry`）后端根本不存在对应行为**。
⇒ 对这两项，**不能只做"写通路"**，必须先定义后端语义（否则就是 §7 所说的"假成功"的另一形态：UI 写了、后端存了、但没有任何行为改变）。

## 4.4 为什么不能混合（三条硬理由）

| # | 理由 | 证据 |
|---|---|---|
| 1 | **服务形态下 `%APPDATA%` 不可达** | `file_settings_repository.dart:36-37` 是用户级路径；服务在会话 0 ⇒ 后端**永远读不到** Flutter 本地键。混合 = 该键在服务态静默失效 |
| 2 | **写入者必须唯一**（§2.1） | 两侧都写同一键 = 新增漂移点（§2.4 依据 4） |
| 3 | **清除语义冲突** | `--purge-credentials` 应只清凭据；若外观偏好混在后端配置里，"清除凭据"与"恢复出厂"的边界会模糊（`docs/history/P0-实施方案.md` §2.2 已确立"purge 不碰 state.json/日志"的边界原则） |

**补充（正向理由）**：外观类偏好**必须在后端不可用时仍可使用**。用户在后端没启动、或校园网未连上的情况下，仍应能改主题、换背景、改昵称。把它们塞进后端 = 给一个纯本地能力人为加上远程依赖。

## 4.5 命名与落盘约定（决策）

- 后端键沿用**点分名**（`connection.auto_connect`）——与现有 `settings` 节一致，且读取器**嵌套与扁平都认**（`settings.py:200-207` 按 `split(".")` 下钻；`:209-211` 取扁平键）。⇒ **两种写法都可，不引入新格式**。
- 客户端键**不加 `connection.` 之类的前缀**（避免与后端键名混淆），仅保留层级化的 `background.*`。
- `settingsVersion`（客户端）与 `API_CONTRACT_VERSION`（契约）**是两个独立的概念**，禁止互相引用或共用常量。

---

# 5. State Ownership Decision

## 5.1 权威归属表（最终）

| 状态 | 权威 | 传输通道 | 当前差距 |
|---|---|---|---|
| `online` | **Backend** | `GET /api/status` → `network.online`（三态：true/false/null） | ✅ 已一致（UI 浅探测 `null` 时保持原值不乱跳 `app_controller.dart:939-979`） |
| 连接状态（认证结果） | **Backend** | `status.service.last_result` / `last_result_text` | ✅ 已一致 |
| 网络身份（SSID/IP/网关） | **Backend** | `status.network.{ssid,ip,gateway,gateway_text}` | ✅ 已一致（含网关 `status_manager.py:131-133`） |
| 历史记录 | **Backend** | `GET /api/history`（游标分页） | ✅ 已一致 |
| 日志 | **Backend** | `GET /api/logs` | ⚠️ 过滤在前端做（`log_filter_chips.dart:26-45`） |
| 最近连接时间 | **Backend** | `status.service.last_login_at` ← `state.json:last_login_ok` | ⚠️ UI 会先写本地再被覆盖（`:583` → `:970-971`） |
| **latency** | **Backend**（口径见 5.2） | 待定字段（追加，见 §6） | ❌ 当前由客户端 `Stopwatch` 自造 |
| **session history** | **Backend**（并入 `events` 或复用 `state.history`） | 现有 `GET /api/history` 或 `state.history` | ❌ 当前在 Flutter 内存（50 条、不持久化） |

## 5.2 latency 的专门决策：**两个量，绝不混用**

| 口径 | 定义 | 当前状态 | 测量点 |
|---|---|---|---|
| **A. HTTP client round-trip latency** | Flutter ↔ 本机后端的 HTTP 往返耗时 | ✅ 已实现，**但被当成"网络延迟"展示** | `api_client.dart:170-177` |
| **B. Backend portal probe latency** | 后端探测门户（BRAS 重定向/门户响应）的耗时 | ⚠️ **后端已经算出来了却主动丢弃** | `portal/probe.py:93 elapsed_ms`（算于 `:215,:233`）→ 被 `as_pair():105-114` 丢弃 → 不进 `check_online` 返回 → 不进 `/api/status` |

**决策：**

1. **A 与 B 必须是两个独立字段，且命名必须自证口径**：
   - `network.probe_ms` = 口径 B（**门户探测耗时**，后端产出）
   - `client.rtt_ms` = 口径 A（**HTTP 往返**，客户端自测，**明确标注非后端数据**）
2. **UI 上"延迟"两个字的默认含义 = 口径 B。** 理由：对校园网助手而言，用户真正关心的是"认证/门户那条路有多慢"（决定他会不会卡住）。口径 A 只是"本机 UI 到本机后端"的耗时——后端停了它也会是 0 或超时，把它当"网络延迟"展示是**误导**。
3. **字段归属**：`network.probe_ms` 属 **Backend Authority**（追加进既有 `network` 段，不新增端点）；`client.rtt_ms` **留在客户端**，但必须作为**"UI 诊断指标"**而非"业务状态"呈现（可放诊断/关于页，不放网络状态主位）。
4. **禁止**：把 A 的值填进 `network.probe_ms`；或把 B 的值标成"客户端延迟"。
5. **前置**：口径 B 落地需改动探测路径（`portal/probe.py`），属**探测兼容性敏感区**——必须先确认 `elapsed_ms` 的语义是否包含 DNS/TCP/TLS 全过程，否则会给出"技术正确但含义模糊"的数字。**未确认**：`elapsed_ms` 的起止边界（需在 Phase 3 前单独取证）。

## 5.3 session history 的决策

**决策：取消 Flutter 的 `_history` 作为业务状态。**

- 它当前是"本次会话内存流水，上限 50，不持久化"（`app_controller.dart:388-392,1183-1189`），与后端已有**两份**流水重叠：`state.json:history`（滚动 20，`store.py:241-257`）与 `campus.db:events`（可翻页台账，`history_manager.py:40`）。
- **保留其唯一合理用途**：作为**UI 交互反馈的瞬时列表**（"我点了连接→正在连→成功"），但必须：
  1. 不与后端流水混排展示；
  2. 重启后**不承诺存在**（当前它确实不存）；
  3. 在 UI 上不得被当作"历史记录"页面的数据源。
- "历史记录"页面的数据源**只能**是 `GET /api/history`。

---

# 6. API Evolution Rules

## 6.1 保持 `API_CONTRACT_VERSION = 1`

**已确认：本轮及 Phase 1–7 的绝大部分工作，不需要升版本。** 依据 `contract.py:636-655` 的既有规则。

## 6.2 允许（非破坏性，无需升版本）

| 允许项 | 边界 |
|---|---|
| **新增响应字段** | ✅ 必须有**默认值**；Flutter 侧解析必须容忍其缺失（`json_reader.dart` 现有行为是**缺键即抛**（`:20,26,38`）⇒ **追加字段时客户端必须同步放宽该字段的解析**，这点必须在实施时成对处理） |
| **新增可选请求参数** | ✅ 缺省行为必须与旧版**逐字一致**（如日志过滤的 `level/since/until/offset`） |
| **新增端点** | ⚠️ 技术上属非破坏性，但**必然触发**契约门禁：`API_ENDPOINTS ↔ ROUTE_TABLE` **等值断言**（`contract_check.py:252-259`）⇒ 必须两侧同时改。**且**：写类端点须先过 G5 安全门 |
| **新增端点说明文档** | ✅ 纯文档 |

## 6.3 禁止（破坏性）

| 禁止项 | 说明 |
|---|---|
| ❌ **删除字段** | 客户端会因 `json_reader` 严检而**硬崩**（不是降级） |
| ❌ **修改字段类型** | 同上；三态 bool 与普通 bool 的区别尤其危险（`json_reader.dart:66-74`） |
| ❌ **修改字段语义** | 最隐蔽：类型不变、字段名不变，但含义变了（如 `network.gateway` 从"读不到为 `""`"变成"读不到为 `null`"、或 `probe_ms` 变更计时边界）。**语义变更必须视为破坏性变更** |
| ❌ **改端点路径 / 方法** | 8 处硬编码路径（§6.5）全部会断 |
| ❌ **改错误码集合** | `contract_check.py:277-306` 断言错误码封闭 |
| ❌ **在响应中新增凭据明文字段** | 与 §3.3 C-3 及 `contract.py:1200-1217` 冲突 |

## 6.4 何时必须升版本（判定清单）

**满足任一即必须升 `API_CONTRACT_VERSION`：**

1. 删除 / 重命名 / 改类型 / 改语义（§6.3 任一项）；
2. 改变**既有字段的"缺省/未知"表示法**（如 `""` ↔ `null` ↔ 字段消失）；
3. 改变端点的**幂等性或副作用**（例如把只读 `GET` 变成有副作用）；
4. 客户端**必须改代码才能正确工作**的任何变更——这是最实用的判据：**"老版本 Flutter 能否照旧工作？"答否 ⇒ 升版本**。

## 6.5 与 UI 冻结的联动（重要）

Flutter 已 `v2.6.3-ui-frozen`，且**两侧是独立 git 仓**（无单一提交边界）。因此：

- **同期的 Backend 变更必须是"老 UI 无感"的**（纯追加 / 纯可选参数）；
- 任何会让老 UI 出错的变更 ⇒ **升版本 + 明确最低兼容 UI 版本**；
- 建议在 Phase 1 先把 `contract_version` 接通（§8 Phase 1），**让版本协商在需要它之前就可用**——否则等真需要升版本时，客户端连"对面是几版"都问不出来。

## 6.6 建议追加的契约元数据（决策，非本轮执行）

`GET /api/` 自述体裁**已**返回 `name` / `prefix` / `endpoints`（`server.py:418-420`），**建议追加**：

| 字段 | 类型 | 作用 |
|---|---|---|
| `contract_version` | int | 兑现 `ApiContract.contract_version()`（`contract.py:1143`）的既有声明 |
| `min_client_version` | string | 声明最低兼容 UI 版本，配合 §6.5 |
| `api_prefix` | string | 与 `prefix` 的关系需先澄清（**未确认**：`prefix` 与 `API_PATH_PREFIX` 是否同义） |

---

# 7. Disconnect Decision

## 7.1 三方案对比

| 方案 | 内容 | 技术可行性 | 成本 | 风险 |
|---|---|---|---|---|
| **A. 真实 logout** | 逆向门户 logout 接口并实现 | ⚠️ **未知**（需抓包验证门户是否有 logout；`portal/login.py` 当前**只有认证**） | 高（逆向 + 端点 + 契约 + 安全） | 触碰**冻结的 portal 层**；且与"不改登录核心流程"的约束边缘冲突 |
| **B. 停止自动连接** | 语义降级为"停止自动重连"：停守望 + 状态如实反映"已停止托管" | ✅ **能力真实存在**（`cli/main.py:105 cmd_watch_stop`；守望有 `stop_event`） | 中 | ⚠️ **必然触碰两个冻结区**：`application/watch_manager.py`（R2 根因未定位，明令不得动）与 `service/watch.py`（最重的一层） |
| **C. 删除按钮** | 移除断开按钮 | ✅ 最简单 | 最低 | 产品体验退化 |

## 7.2 推荐：**B**（配合文案修正），并把 A 降级为"未来增强、独立立项"

**为什么是 B 而不是 A —— 按校园网特点论证：**

1. **校园网的本质是"一次性授权、长期有效"。** 认证成功后，授权在 BRAS 侧生效（门户参数经 302 重定向获取，`docs/manual.md` 第三节），**主动放弃授权对用户几乎没有正向价值**。用户不会想"断开校园网"，只会想"别再自动帮我连"。
2. **A 的价值与成本严重不匹配。** 真实 logout 需要：抓包确认门户 logout 入口 → 实现 → 新增端点（撞 G5 安全门）→ 改契约 → 加安全评估。而它解决的场景（"我想真的下线"）在本产品里是**边缘需求**。
3. **B 的能力已经存在，只差一个受控入口。** `cmd_watch_stop` 已实现且被验证（含 PID + 命令行双重校验，防误杀）。缺的只是"把它暴露给 UI"。
4. **B 有一个必须同时做的配套动作：改文案。** 按钮必须叫**「停止自动连接」**（不是"断开连接"），且状态区必须如实显示"已停止托管 / 守望未运行"。**只改行为不改文案 = 让用户以为已断网 = 欺骗**。

**A 的定位**：列为 **Phase 7 的候选增强**，前置条件是"门户存在 logout 且经抓包证实"，且需独立安全评估。

**C 的定位**：B 的兜底（若因冻结区无法实施 B，则移除按钮，而不是保留一个假按钮）。

## 7.3 硬规则：**禁止假成功**（本次决策的最强约束）

> `POST /api/disconnect`（或任何断开语义的实现）**在任何情况下都不得**返回成功状态而实际未改变系统状态。

具体禁止：
- ❌ 返回 200/`ok:true` 但守望仍在运行；
- ❌ UI 本地把状态改成"已断开"而未经后端确认；
- ❌ 用"已断开"文案包装"什么都没做"；
- ❌ 在未实现前让按钮可点。

**当前 UI 的做法是正确的、应当保持**：`disconnectSupported` 标志（`login_api.dart:14`）+ 置灰（`connection_page.dart:134-145`）。⇒ 决策：**在 B 落地之前，`disconnectSupported` 保持 `false`**。

---

# 8. Implementation Order

> 说明：本节是**决策**（阶段划分与验收口径），不是本轮执行项。
> 每阶段都遵循"Backend 能力优先 → UI 随后接入"，且**每阶段独立可验收**。
> ⚠️ 用户给定的阶段顺序（Phase 1 = contract_version）**被采纳**：虽比"日志优先"多一步，但它让版本协商**在需要之前**就可用（§6.5），是正确的次序。

## Phase 0 —— 安全评估（**门禁，非代码**）

| 项 | 内容 |
|---|---|
| **目标** | 对"设置写入"与"日志清空"两类写操作做威胁模型，决定是否开放写通路 |
| **修改范围** | 无代码。产出评估结论文档（落 `docs/`） |
| **依据** | v3 §7：**加写端点前必须先做安全评估**（G5） |
| **必须回答** | 谁能调（回环是否足够）· 是否可能经受影响字段泄漏凭据 · 与 `check_origin` 的交互 · 失败回滚语义 · 是否需要写审计 |
| **风险** | 若评估结论为"不开放"，则 Phase 5 的 HTTP 写通路作废，**必须退回到"敏感操作走 CLI 子进程"模式**（§3.4 已有先例） |
| **验收** | 评估文档结论明确（开放 / 不开放 / 有条件开放 + 条件） |

## Phase 1 —— `contract_version` 接通

| 项 | 内容 |
|---|---|
| **目标** | 让客户端能问出"对面是哪个契约版本"，为后续所有变更提供协商基础 |
| **修改范围** | `GET /api/` 自述体追加 `contract_version`（读 `contract.py:650` 的常量）；契约门禁同步；Flutter 握手时读取并记录 |
| **风险** | 低。纯追加字段。**注意**：`contract_check` 对 DTO 有反向"多键报红"，自述体不在五组 DTO 之列，但**必须确认**自述体是否被某条断言约束（未确认） |
| **验收** | `gate.py --full` 全绿；`GET /api/` 返回 `contract_version: 1`；老 UI 行为不变 |

## Phase 2 —— 日志服务端过滤

| 项 | 内容 |
|---|---|
| **目标** | 把日志过滤从客户端内存搬到服务端，并修掉"整文件读入"的伸缩问题 |
| **修改范围** | `routes/logs.py`（追加**可选**参数 `level` / `since` / `until` / `offset`）· `application/log_manager.py`（过滤逻辑 + **尾部反向读**）· 契约字段不变（**不改 DTO 形状**） |
| **风险** | 低-中。① `level` 必须在既有封闭词表内（`contract_check.py:126-154` 断言 level 词表）；② 缺省行为必须与旧版**逐字一致**；③ 尾部反向读改变了实现，需保证轮转（`.old`）场景行为不变 |
| **验收** | `gate.py --full` 全绿 + 新增过滤用例（含"不传参数=旧行为"的回归断言）+ 大日志下的耗时对比 |

## Phase 3 —— 状态统一

| 项 | 内容 |
|---|---|
| **目标** | 消除 UI 自持的业务状态：latency（口径 B 归后端）、session history、最近连接时间 |
| **修改范围** | `application/status_manager.py` + `portal/probe.py`（把已算出的 `elapsed_ms` 接出为 `network.probe_ms`，去掉 `as_pair():105-114` 的丢弃）· `network` 段追加字段 · Flutter 侧：延迟展示改口径、`_history` 降级为交互反馈、去掉本地 `DateTime.now()` 先写 |
| **风险** | ⚠️ **中-高**。① 改 `portal/probe.py` 属**探测路径**，是登录链路的敏感区（端到端耗时 18.02s→1.204s 的优化成果必须不被破坏）；② `elapsed_ms` 的**计时边界未确认**，必须先取证再加字段（否则数字含义模糊）；③ 追加 `network.probe_ms` 需客户端同步放宽解析（§6.2） |
| **验收** | 探测总耗时**不退化**（与既有基线对比）· `network.probe_ms` 有真实数值且与日志中的耗时一致 · UI 不再自算"网络延迟" · `state.json` 无新增漂移 |

## Phase 4 —— 凭据统一

| 项 | 内容 |
|---|---|
| **目标** | 三处真源收敛为一处（Backend `config.json` + DPAPI），密码不再有 Flutter 侧副本 |
| **修改范围** | Flutter：删除 `settings.json` 的 `account`（改用后端掩码账号）、删除 Credential Manager 的 password 项、`CredentialStore` 契约收缩 · Backend：`credentials` 段追加**掩码账号**（复用 `core/mask.py`）；`--purge-credentials` 语义扩展到清除历史副本（§3.3 C-5） |
| **风险** | ⚠️ **高**。① 删错东西会导致**老用户认证失败**（凭据丢失）；② 掩码账号是**新增字段**，需客户端容忍缺失；③ purge 语义扩展会影响既有 `db_unit` / `service_unit` 用例；④ **必须确认** Windows Credential Manager 条目是否还被其他路径使用 |
| **验收** | 认证仍成功（真实校园网）· Flutter 侧全仓无密码持久化（可静态断言）· `--purge-credentials` 后三处均无凭据残留（双向自检）· 老 UI（未升级）行为不变 |

## Phase 5 —— 设置写入闭环

| 项 | 内容 |
|---|---|
| **目标** | 让"后端生效类"设置真正可达后端；UI 与后端不再各说各话 |
| **修改范围** | 依 **Phase 0 结论**二选一：<br>（a）**过安全门** ⇒ 新增 `application/settings_manager.py` + 设置读/写端点（须同步改 `api_unit.py:500-502` 的既有断言，**要有意识、并说明原因**）<br>（b）**不过安全门** ⇒ 沿用 §3.4 的 CLI 子进程通道（零新增 API）<br>另：`connection.checkIntervalSec`(默认 10) 与 `watch.interval`(默认 5) **必须合并为同一语义**；`auto_connect` / `retry` **必须先定义后端行为**（§4.3 ⚠️） |
| **风险** | ⚠️ **高**。① 撞 G5 安全门；② 撞既有 `no_POST_config` 断言；③ **`auto_connect`/`retry` 无后端行为**——只做写通路 = 另一种"假成功"；④ `service.enabled` **仅安装时读**（`servicectl.py:529`），做成运行时可变是**假承诺** |
| **验收** | UI 改值 → `GET /api/config` 显示新值 → **且后端行为真的改变**（间隔类可观测：守望周期实测变化）· 老 UI 不受影响 |

## Phase 6 —— Flutter 接入

| 项 | 内容 |
|---|---|
| **目标** | 让 UI 消费前五阶段的成果，且**不破坏 UI 冻结**（不改页面布局、不改 Clean Architecture 分层） |
| **修改范围** | `lib/data/api/api_endpoints.dart`（把 8 处硬编码路径集中）· DTO 解析放宽（容忍追加字段）· `real_settings_service`（新，若 Phase 5 走 HTTP）· 设置页 4 个禁用控件的启用（逐一，不批量）· 延迟展示口径修正 |
| **风险** | ① "启用禁用控件"会**暴露尚未实现的后端行为** ⇒ 必须与 Phase 5 严格同批；② DTO 放宽不能放过真正的类型错误（`json_reader` 的三态 bool 尤其要小心）；③ UI 冻结意味着**只允许接线，不允许重排页面** |
| **验收** | Flutter `test/` 全绿 · 与后端对拍（同一状态下两端口径一致）· 页面布局零改动（可用截图对拍）· **建立 UI 侧验收方式**（§8.9 的缺口） |

## Phase 7 —— 高级能力（独立立项）

| 项 | 内容 |
|---|---|
| **目标** | 补齐 P2 级能力 |
| **范围候选** | ① 设备网络信息（IPv6 / DNS 服务器 / MAC / 网卡型号）—— 需新增 `GetAdaptersAddresses`（ctypes，**不需要管理员**）<br>② 真实 logout（§7 方案 A）<br>③ 历史会话时长（`events` 加 `session_id`/`started_at`/`ended_at`）—— **需升 `API_CONTRACT_VERSION`**（§6.4）<br>④ `contracts/*.schema.json` 契约层<br>⑤ 公网 IP |
| **风险** | ① 历史会话字段是**破坏性变更**（唯一键 `(ts,result)` 会去重合并同秒同结果，`sqlite_store.py:80-81`）；② schema 层要防止把 Flutter 依赖做重（当前仅 `provider`/`window_manager`/`tray_manager`）；③ logout 需抓包验证 |
| **验收** | 各自独立验收，逐项立项 |

## 8.9 贯穿全部阶段的**缺口**：UI 验收方式

v3 §4 明记：旧 `ui_probe` **已随旧界面一起删除**。当前 Flutter 侧只有 `test/`，与后端 `gate.py`（12 步 / 511 例 / 28 断言）**严重不对等**。

⇒ **决策**：Phase 6 **不得**在"没有 UI 验收方式"的情况下开工。最低要求：
1. 契约一致性检查（字段名/类型与后端 `contract.py` 对齐）；
2. 一个"能起来 + 能取到 status"的冒烟；
3. 设置的往返验证（改 → 读 → 行为）。

---

# 9. Migration Strategy

## 9.1 迁移对象与原则

| 对象 | 是否需要迁移 |
|---|---|
| Flutter `%APPDATA%\CampusLink\settings.json` | ✅ 需要（拆分：客户端键留下，后端键上移） |
| Windows Credential Manager（`CampusLink/login`） | ✅ 需要（退役/降级） |
| Backend `data/config.json` | ❌ **不需要**（已是真源） |
| Backend `data/state.json` / `campus.db` | ❌ 不需要（不受影响） |

**三条底线**：**不能丢设置** · **不能泄漏密码** · **不能状态混乱**。

## 9.2 客户端键 → 后端键的映射（唯一依据表）

| Flutter 键 | 默认 | 目标 | 冲突处理 |
|---|---|---|---|
| `connection.checkIntervalSec` | **10** | → 后端 `watch.interval` | ⚠️ **默认值冲突**：后端 `WATCH_INTERVAL = 5`（`constants.py:198`）。**决策**：迁移时以**后端现值**为准，并在 UI 上提示"检测间隔已由后端接管"；**不得**用 UI 的 10 静默覆盖后端 5（会改变现网守望周期） |
| `connection.autoConnect` | false | → 后端 `connection.auto_connect` | ⚠️ 后端**无该行为**，Phase 5 需先定义（§4.3） |
| `connection.retryOnFail` | true | → 后端 `connection.retry` | ⚠️ 同上 |
| `connection.mode` | `'auto'` | → 后端 `connection.mode` | ⚠️ 后端无对应语义，需先定义 |
| `connection.saveLogs` | true | → 后端 `log.level` 相关？ | ⚠️ **语义不等价**（"是否保存日志"≠"日志级别"）⇒ **决策：先不迁移**，待语义定义 |
| `connection.autoStart` | false | → 后端 `service.enabled` + 自启状态 | ⚠️ **不等价**（"开机启动"≠"服务启用"）⇒ **需先定义映射**（见待确认） |
| `account` | `''` | → **删除**（改读后端掩码账号） | 删除前必须确认后端已有可显示账号 |
| `school` | `''` | → 保留本地（学校是 UI 概念，后端只用 `portal.url`） | 无冲突 |
| `autoLogin` | false | ⚠️ **与 `connection.autoConnect` 语义重叠** | **需人工确认**两者关系（未确认） |
| `nickname` / `closeToTray` / `textContrast` / `background.*` / `settingsVersion` | — | **留在本地** | 无冲突 |

## 9.3 迁移机制（决策）

1. **版本标记**：`settings.json` 的 `settingsVersion`（现为 1，`app_settings.dart:90,165`）**升到 2**，作为"已完成设置拆分"的标记。
2. **顺序**：**先建后端写入通路（Phase 5），再迁移**。反过来会丢数据。
3. **幂等**：迁移脚本/逻辑可重复执行；以 `settingsVersion >= 2` 判定已迁移，重复执行必须是 no-op。
4. **不静默删除**：迁移完成后，原 `settings.json` 中的后端类键**保留一个版本周期**（或改为写入 `settings.migrated.json`），**不直接抹掉**。
5. **凭据迁移**：
   - `account`：**先**确认后端 `credentials` 能给出掩码账号，**再**删除本地副本；
   - CredMan password：删除前**必须**先验证后端 DPAPI 密文可用（否则老用户会认证失败）；
   - **任何一步失败 ⇒ 中止迁移并保持原状**（不做"半迁移"状态）。
6. **失败可见**：迁移失败必须在 UI 与日志同时留痕（不能静默）。
7. **可回滚**：凭据迁移失败时，保留原 CredMan 条目；设置迁移失败时，`settingsVersion` 不升，下次重试。

## 9.4 明确禁止

| ❌ 禁止 | 为什么 |
|---|---|
| 先删本地设置再写后端 | 后端写失败 ⇒ **设置永久丢失** |
| 迁移时把密码写入任何 Flutter 侧存储 | 违反 §3.3 C-1 |
| 迁移后 UI 显示"已断开/未配置"而实际有值 | 状态混乱；违反 §7.3 |
| 让老版本 Flutter 读到新格式后崩溃 | `json_reader` 缺键即抛（`:20,26,38`）⇒ 新格式必须是**向后兼容的追加**，或同时升 `contract_version` |

---

# 10. Final Architecture Diagram

```mermaid
graph TB
    subgraph FLUTTER["Flutter Desktop UI（v2.6.3-ui-frozen · 只展示与交互）"]
        direction TB
        P["presentation/<br/>6 页 + shell + controllers"]
        CS["core/services/<br/>13 个抽象接口"]
        DS["data/services/<br/>real_* 生产实现"]
        API["data/api/<br/>api_client · endpoints · json_reader · dto/"]
        LOCAL["本地设置（客户端键）<br/>%APPDATA%\\CampusLink\\settings.json<br/>外观 / 窗口 / 昵称"]
        P --> CS --> DS --> API
        P -.->|"只读写这些"| LOCAL
    end

    subgraph TRANSPORT["传输层（不可更换）"]
        HTTP["localhost HTTP · 仅 GET/POST<br/>只绑 127.0.0.1 · check_origin 放行原生客户端<br/>API_CONTRACT_VERSION = 1"]
    end

    subgraph BACKEND["Python Backend（业务状态权威）"]
        direction TB
        ROUTER["api/ router.py + server.py<br/>routes: status · login · logs · config · history"]
        APP["application/（权威层）<br/>login_manager · watch_manager<br/>status_manager · log_manager<br/>history_manager · live_verify"]
        DOM["domain/（纯规则）"]
        INFRA["core/ · network/ · portal/ · service/"]
        ROUTER --> APP --> DOM
        APP --> INFRA
    end

    subgraph STORES["持久化与外部系统"]
        CONF["Config Store<br/>data/config.json<br/>username · password_dpapi(_machine)<br/>settings{} ← 待建写入方"]
        STATE["State Store<br/>data/state.json<br/>last_result · last_login_ok · login_count<br/>network · history · watch"]
        DB["Database<br/>data/campus.db<br/>events · config · state · meta"]
        LOGS["Log System<br/>data/autologin.log · service.log"]
        CRED["Windows Credential Manager<br/>（决策：密码退役）"]
        SCM["Windows SCM / 计划任务<br/>服务 · 自启（需管理员）"]
    end

    API -->|"HTTP"| HTTP --> ROUTER
    APP --> CONF
    APP --> STATE
    APP --> DB
    APP --> LOGS
    INFRA -->|"DPAPI 加解密"| CONF
    INFRA -->|"SCM ctypes"| SCM
    FLUTTER -.->|"凭据写入：CLI 子进程<br/>（与 purge 同一通道，不经 HTTP）"| CONF
    FLUTTER -.->|"退役"| CRED

    classDef authority fill:#1b5e20,stroke:#0f3d15,color:#fff
    classDef client fill:#0d47a1,stroke:#082f6e,color:#fff
    classDef pending fill:#e65100,stroke:#a63a00,color:#fff
    class APP,STATE,DB,LOGS authority
    class LOCAL,CRED client
    class CONF pending
```

**图例**：🟩 绿色 = 业务状态权威 · 🟦 蓝色 = 客户端权威（仅呈现层）· 🟧 橙色 = 待建（`settings{}` 写入方 / 凭据写入通道的接线）

**三条读图要点**：
1. **Flutter 侧不再有业务状态容器**——`LOCAL` 只装外观与窗口行为，且**不经 HTTP**。
2. **凭据写入走虚线通道（CLI 子进程）**，与 HTTP 面**物理隔离**——这是 §3.4 决策的可视化。
3. **`Config Store` 是唯一的橙色块**：它是当前唯一"读得到、写不进"的存储（§1.2 G-3）。

---

# Architecture Decision Summary

## A. 已确认决策（本 ADR 冻结）

| # | 决策 | 章节 |
|---|---|---|
| D-1 | **单一写入者原则**：每个状态项全系统只有一个写方，禁止双写同步 | §2.1 |
| D-2 | **Backend Authority**：网络状态 / 登录状态 / 认证结果 / 网络身份 / 历史 / 日志 / 后端运行参数 归后端 | §2.2 |
| D-3 | **Flutter Authority** 仅限：UI 主题 / 窗口行为 / 背景图 / 昵称 / 外观偏好 | §2.3 |
| D-4 | 拆分判据唯一：**"该键是否会改变 UI 不运行时的后端行为"** | §4.1 |
| D-5 | **凭据唯一真源 = Backend `data/config.json` + DPAPI**（唯一能同时服务用户态与 LocalSystem 服务态） | §3.2 |
| D-6 | 密码**永不**进入 Flutter 任何持久化存储；UI 只读凭据**状态** | §3.3 C-1/C-3 |
| D-7 | **凭据写入复用 CLI 子进程通道**（与 `--purge-credentials` 同模式）⇒ **零新增 API、不必打开 G5 安全门** | §3.4 |
| D-8 | **latency 拆为两个独立字段**：`network.probe_ms`（后端门户探测，UI 默认展示）与 `client.rtt_ms`（HTTP 往返，仅作 UI 诊断）。**严禁混用** | §5.2 |
| D-9 | **`session history` 取消业务状态地位**；历史页数据源只能是 `GET /api/history` | §5.3 |
| D-10 | **保持 `API_CONTRACT_VERSION = 1`**；只允许追加（带默认值），删除/改类型/改语义一律禁 | §6 |
| D-11 | **Disconnect 采用方案 B（停止自动连接）+ 文案必须同步改为「停止自动连接」**；A 降级为 Phase 7 候选 | §7.2 |
| D-12 | **禁止假成功**（任何断开实现不得返回成功而实际未改变状态）；B 落地前 `disconnectSupported` 保持 `false` | §7.3 |
| D-13 | **Phase 1 先接通 `contract_version`**，让版本协商在需要之前可用 | §6.5 / §8 |
| D-14 | **Phase 6 不得在"没有 UI 验收方式"的情况下开工** | §8.9 |
| D-15 | **迁移顺序：先建后端写入通路，再迁移**；迁移必须幂等、可回滚、不静默删除 | §9.3 |

## B. 待人工确认事项（**阻塞实施**）

| # | 待确认 | 阻塞什么 | 为什么必须你定 |
|---|---|---|---|
| Q-1 | **Disconnect 选 B 是否批准解冻** `application/watch_manager.py`（R2 未定位）与 `service/watch.py`（最重的一层）？ | Phase 7 / disconnect 全部 | 冻结是**既有产品决策**（v3 §5），解冻需你授权 |
| Q-2 | **是否允许把 `API_CONTRACT_VERSION` 升到 2**？ | Phase 7 的历史会话字段（时长/起止） | 不升版本则该能力**无法实现**（§6.4） |
| Q-3 | **G5 安全评估的结论是否开放写端点**？（Phase 0 产出） | Phase 5 的 (a)/(b) 分支 | v3 §7 明令先评估 |
| Q-4 | **凭据写入确认走 CLI 子进程**（D-7）还是你希望走 HTTP？ | Phase 4 | D-7 是为"零新增 API + 不碰攻击面"选的；若你要求 HTTP，则 G5 评估范围必须扩大到凭据 |
| Q-5 | **Windows Credential Manager 彻底移除，还是降级为"仅账号缓存"**？ | Phase 4 迁移范围 | 涉及老用户凭据是否保留 |
| Q-6 | **`auto_connect` / `retry` / `connection.mode` / `autoStart` 的后端语义如何定义**？（后端当前**无**对应行为） | Phase 5 | 不定义清楚 ⇒ 写通路 = 另一种假成功（§4.3 ⚠️） |
| Q-7 | **`elapsed_ms` 的计时边界**（是否含 DNS/TCP/TLS 全过程）？ | Phase 3 | 决定 `probe_ms` 的数字含义是否可解释（**未确认项**） |
| Q-8 | **UI 验收方式怎么建**（Flutter 侧 harness 形态）？ | Phase 6 | 否则 UI 侧"改了没证据"（§8.9） |
| Q-9 | **`connection.checkIntervalSec`(10) 与 `watch.interval`(5) 合并后取哪个值**？ | Phase 5 / §9.2 | 取 UI 值会**改变现网守望周期**（行为变更） |

## C. 禁止事项（硬约束，来自既有决策 + 本 ADR）

**架构层**
- ❌ 更换 localhost HTTP 架构 · ❌ 引入 IPC / Named Pipe / WebSocket · ❌ Rust 重写（本轮）
- ❌ 修改 `API_CONTRACT_VERSION` 的值（升版本须走 §6.4 判定 + 人工批准）
- ❌ 破坏 `contract.py` 门禁、`contract_check` 的逐字段与"多键报红"断言、`API_ENDPOINTS ↔ ROUTE_TABLE` 等值断言
- ❌ `api/` 越层 import `portal` / `database` / `network`（`api_unit.py:148-173`）
- ❌ 修改 Installer 结构

**业务层**
- ❌ 修改 OCR 识别算法 · ❌ 修改登录核心流程 · ❌ **修改 `portal/probe.py` 的探测语义**（Phase 3 的 `elapsed_ms` 接出必须是**只读利用**，不得改变现有探测行为与耗时特性）
- ❌ 触碰冻结区 `application/watch_manager.py` / `service/watch.py`（除 Q-1 批准）
- ❌ 反模式：`service.enabled` 做成"运行时可变"却不说明需重装服务（**假承诺**）

**数据层**
- ❌ 密码进入 Flutter 任何持久化存储
- ❌ 在 HTTP 响应中返回凭据明文（`contract.py:1200-1217`）
- ❌ 删除/改类型/改语义的契约变更
- ❌ 双写同一状态（§2.1）
- ❌ 迁移时先删后写（会丢设置）

**表达层**
- ❌ **假成功**：任何"返回 200 但什么都没发生"的实现（§7.3）
- ❌ 只改行为不改文案（"断开"实为"停止自动连接"却写"已断开"= 欺骗）
- ❌ 把 `client.rtt_ms` 当作"网络延迟"展示（§5.2）
- ❌ 让 disabled 控件保持可点（当前 4 个禁用控件的做法是正确的，**要么接线、要么保持禁用**，不许出现"能点但无效"）

---

## 附：本文档与既有文档的关系

| 文档 | 关系 |
|---|---|
| `docs/Campus Link Backend Integration Audit v2.md` | **本文的事实来源**（逐行取证）。审计回答"现在是什么"，本 ADR 回答"以后怎么办" |
| `docs/v3-next-phase-planning-2026-10-05.md` | 本文继承其 **G5 安全门**与**冻结区**两条约束（§1.2 / §7.2 / §8 Phase 0） |
| `docs/RELEASE-BASELINE-2026-10-05.md` | 生产冻结基线；本文所有 Phase 均在冻结范围之外的新增能力 |
| `docs/BACKEND-CONTRACT-history-2026-10-05.md` | `/api/history` 的冻结契约；§5.3 与 §8 Phase 7 涉及历史时必须遵守 |
| `docs/代码库全览.md` | 代码现状权威描述 |
