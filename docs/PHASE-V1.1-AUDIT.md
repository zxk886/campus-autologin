# Campus Link v1.1 第一阶段审计（只读）

> 基线：**v1.0.2 · RELEASE_CLOSED**（tag `v1.0.2`；后端 `dc5557e` / UI `dd606ea`）。
> 本文件是 **v1.1 的功能缺口审计**，全程只读 —— 未修改任何生产代码。
> 方法：对两个仓逐行走查真实调用链（禁止依据变量名判定"是否支持"），
> 每条结论均带 `path:line` 证据；无法判定的一律标 `NOT DETERMINED`。

---

## 1. Current Architecture

```
Flutter UI（lib/presentation/**  + lib/design/**，v2.6.3 视觉冻结）
      │  provider（AppController 唯一持有服务）
      ▼
Real Service 层（lib/data/services/real_*.dart）
      ├── ApiClient ──127.0.0.1──▶ 后端 5 个业务端点（src/api/Router，API_CONTRACT_VERSION=1）
      ├── dart:io / dart:ffi（平台能力：Platform.*、Windows Credential Manager）
      └── 子进程（后端既有 CLI：--purge-credentials、--migrate-credential-authority）

Backend（src/，无 HTTP 写 API 之外的写通道）
      ├── api/      5 端点：GET /api/status · GET /api/logs · GET /api/config · GET /api/history · POST /api/login
      ├── application/  login_manager · watch_manager · status_manager · history_manager · log_manager
      ├── service/   watch（守望）· winservice · servicectl（计划任务/服务管理）
      ├── portal/ · network/ · ocr · domain/（backoff 纯函数）· database/（campus.db + state.json）
      └── core/      settings（5 受管键）· atomic · logio · wincred · mask
```

**两条既定的写入硬规则**（ADR v1.1，v1.1 不得突破）：① 不新增 HTTP **写** API；② 写操作优先走**后端既有 CLI 子进程**。

## 2. Existing Real Services

| UI 服务 | 真实实现 | 后端对应 | 状态 |
|---|---|---|---|
| `ConnectionService` / `LoginApi` | `real_connection_service.dart:29` | `POST /api/login` → `login_manager` → `portal/login` | **REAL**（端到端闭环） |
| `BackendStatusService` | `real_backend_status_service.dart:41-75` | `GET /api/status`（29 字段） | **REAL**（消费 PARTIAL，见 §5） |
| `LogService` / `BackendLogSource` | `real_log_service.dart:52-118` | `GET /api/logs` | **REAL** |
| `HistoryService` / `BackendHistorySource` | `real_history_service.dart:48-103` | `GET /api/history` | **REAL**（真源 = `campus.db:events`） |
| `BackendConfigService` | `real_backend_config_service.dart` | `GET /api/config` | **REAL**（只读） |
| `SettingsRepository` | `file_settings_repository.dart:19-39` | 无（本地 `%APPDATA%\CampusLink\settings.json`） | **REAL（本地）** |
| `CredentialStore` | `windows_credential_store.dart`（dart:ffi） | WinCred 条目 | **REAL** |
| `CredentialAuthoritySync` | `real_credential_authority_sync.dart` | CLI `--migrate-credential-authority` | **REAL** |
| `CredentialPurgeService` | `real_credential_purge_service.dart` | CLI `--purge-credentials` | **REAL** |
| **`AutostartService`** | **无**（仅 `mock_autostart_service.dart`） | servicectl 能力齐备但无 UI 通道 | **EMPTY（生产不注入，全库无调用）** |
| **`NetworkService`** | `real_network_service.dart:19-34` | 复用 `/api/status` | **PARTIAL**（`getPublicIp()` 恒 `''`） |
| **`DeviceInfo`** | **不存在** | — | **MISSING**（且经判定**不需要**新抽象，见 §5/GAP-13） |

## 3. UI Capability Matrix

| 能力 | UI 入口 | 可操作性 | 实际写/读去向 |
|---|---|---|---|
| 连接 | 首页主按钮 `primary_action_button.dart:117-121` · 连接页 `:146-149` · 托盘 `app_tray.dart:111-119` | 可点 | `POST /api/login`（真实） |
| 断开 | 同上，`disconnectSupported=false` 时置灰 | **置灰** | 空实现，后端无端点 |
| 停止自动连接 | **无任何入口** | — | 后端有 `--watch-stop` |
| 自动连接（首页/侧栏/托盘开关） | `dashboard_page.dart:155-161` · `sidebar.dart:310,355` · `app_tray.dart:121-123` | **可点** | 仅写本地 `settings.json.connection.autoConnect`，**无消费者** |
| 自动连接（设置页） | `connection_settings_group.dart:53-70` | 置灰只读 | 显示后端 `watch.watch_running`（真实） |
| 失败重试 | `connection_settings_group.dart:82-90` | 置灰，硬编码 `true` | `retryOnFail` 无消费者 |
| 检查间隔 | `network_settings_group.dart:23-40` | **可拖** | 只改 UI 轮询间隔，**不改后端守望节奏** |
| 连接模式 | `connection_settings_group.dart:91-107` | 置灰 `Not supported` | 无后端概念 |
| 保存日志 / 保存时间 | `log_settings_group.dart:23-52` | 置灰 / `Not supported` | 后端日志恒开、按大小轮转 |
| 开机启动（显示） | `connection_settings_group.dart:71-81` | 置灰只读 | 显示后端 `service.autostart_*`（真实） |
| 修改凭据 | `credential_status_group.dart:72-76` `Not supported` | 置灰 | 改密实际走连接页提交路径 |
| 清空日志 | `log_toolbar.dart:62-99` | 可点 | **仅清内存视图**，后端文件不动 |
| 设备/网络信息 | `devices_page.dart` | 只读 | 见 §5 数据源表 |

## 4. Backend Capability Matrix

| 后端能力 | 实现位置 | 是否有 UI 入口 | 分类 |
|---|---|---|---|
| 认证（真实门户） | `portal/login.py:104` | ✅ 连接 | REAL |
| 守望（自动连接真身） | `watch_manager.py:310` `run_watch_loop` · `service/watch.py:54` | ✅ 只读显示状态 | REAL（无控制入口） |
| **停止守望** | `cli/main.py:360-436` `cmd_watch_stop`（PID+命令行核对后 taskkill） | ❌ | **REAL（仅 CLI）** |
| 启动守望 | 计划任务 `CampusNet-AutoLogin` `安装.bat:104` | ❌ | REAL |
| 重试 / 退避 | `domain/backoff.py:17` `BACKOFF_STEPS=(5,15,60,300,1800)` · `login_manager.py:111-125` | ❌ | REAL（**策略冻结、不可配**） |
| 状态聚合 | `status_manager.py:107-134` | ✅ | REAL |
| 自启管理 | `servicectl.py`：`autostart_status:379` · `_try_remove_task:503` · `install:526` · `uninstall:664` · `start:696` · `stop:729` · `restart:763` | ❌ | **REAL（仅 CLI）** |
| 凭据状态 | `log_manager.py:164-244` `credentials_status()`（归因走 `get_credentials(with_source)`） | ✅ 只读 | REAL（三态区分 PARTIAL） |
| 清日志文件 | `core/logio.py:165-192` `clear_logs()` | ❌ | **MISSING（无任何 CLI/API 调用者）** |
| 动态端口 | `api/server.py:521` 写 `data/api.json` | ✅ 自动发现 | REAL |
| 设备采集（公网 IP/MAC/网卡型号/CPU/内存） | 无 | ❌ | **DATA SOURCE GAP** |

## 5. Gap Matrix

> 列含义：UI=UI 是否有入口 · BE=后端是否有能力 · Real=是否有真实行为 · Ctr=契约是否声明 · Prod=生产是否接通 · Value=用户价值 · Risk=实施风险

| ID | Pri | Feature | UI | BE | Real | Ctr | Prod | Value | Risk | Recommendation |
|---|---|---|---|---|---|---|---|---|---|---|
| **GAP-01** | **P0** | 自动连接开关**假能力**（3 处可点仅落盘） | YES | YES | **NO** | — | NO | HIGH | LOW | **IMPLEMENT**：开关→经既有 CLI 控制守望（start/stop） |
| **GAP-02** | **P0** | 停止自动连接**无入口**（后端 `--watch-stop` 已真实可用） | NO | YES | YES | — | NO | HIGH | LOW | **IMPLEMENT**：复用既有 CLI，不新增 API |
| **GAP-03** | **P0** | 状态回写滞后：浅探测 `online=null` 保留旧值；`watch_phase` 未消费（退避中无独立 UI 态） | YES | YES | PARTIAL | YES | YES | HIGH | LOW | **IMPLEMENT**：UI 消费 `watch_phase` + 处理 `null` 语义 |
| **GAP-04** | **P1** | **改账号但口令留空 → 仍把旧凭据迁入 config ⇒ 认证用旧账号** | YES | — | **NO（缺陷）** | — | YES | HIGH | LOW | **IMPLEMENT（正确性缺陷，建议与 P0 同批）**：UI 前置校验+明确提示 |
| GAP-05 | P1 | 开机启动**无 UI 控制**（后端 servicectl 全套齐备） | NO | YES | YES | — | NO | MED | LOW | IMPLEMENT：走既有 CLI（同 GAP-1 子进程模式） |
| GAP-06 | P1 | **用户看不到"当前实际用哪个账号"**（连接页不回填、设置页无账号、`/api/config` 刻意不回 username） | PARTIAL | PARTIAL | — | — | NO | HIGH | LOW | IMPLEMENT：仅显示"后端凭据已配置 + 账号尾号"，不新增 API |
| GAP-07 | P1 | **认证失败原因不可见**（后端有确定性词「用户名或密码」`domain/policy.py:44`，但不进 `/api/login` 响应体） | YES | YES | PARTIAL | **NO** | NO | HIGH | **MED** | **先决策**：需响应体扩展 ⇒ 可能 **UNFREEZE_REQUIRED**（或改用既有 `rc_text` + 日志侧呈现） |
| GAP-08 | P1 | 凭据来源**三态不可区分**（`detail` 只分 DPAPI/WinCred；config 用户/机器作用域被合并） | YES | PARTIAL | PARTIAL | YES | YES | MED | LOW | IMPROVE：`detail` 文案细化（后端小改） |
| GAP-09 | P1 | 学校/运营商信息**硬编码**（`school.dart:8-14`），与真实认证域无关联 | YES | NO | **MOCK** | — | — | LOW | LOW | **DEFER / 或澄清文案**（无真实数据源） |
| GAP-10 | P2 | 日志 `debug` 被合并为 `info` ⇒ **无法单独筛 debug** | YES | YES | PARTIAL | YES | YES | LOW | LOW | IMPLEMENT（映射保真，小改） |
| GAP-11 | P2 | 后端**清日志文件无入口**（UI 只清视图，`查看日志.bat` 只 `type`） | PARTIAL | YES | — | — | NO | LOW | **HIGH** | **NOT RECOMMENDED**（破坏性写面）；保持"只清视图"并强化文案 |
| GAP-12 | P2 | **契约少声明 3 个真实字段**（`contract.py:757-762` 只声明 9，后端实发 12：`wifi`/`gateway`/`detail`） | — | YES | — | **NO** | YES | MED | LOW | **HARDEN**：补声明（= v1.0.2 RISK-1 的实例） |
| GAP-13 | P2 | 公网 IP / MAC / 网卡型号·信道·信号 / CPU·内存 **无数据源** | PARTIAL | NO | **GAP** | — | — | LOW | MED | **NOT RECOMMENDED**（需新增采集，收益低）；**不新建 `DeviceInfo` 抽象** |
| GAP-14 | P2 | 「检查间隔」**同名不同义**（UI 轮询 vs 后端 `watch.interval`） | YES | YES | REAL（各一层） | — | YES | MED | LOW | CLARIFY：文案/标签消歧（**不改行为**） |
| GAP-15 | P2 | 「保存时间」日志保留期 `Not supported` | YES | NO | — | — | — | LOW | MED | DEFER（后端按大小轮转） |
| GAP-16 | P2 | Windows 版本**可取而未用**（`Platform.operatingSystemVersion`） | NO | — | 可用 | — | — | LOW | LOW | OPTIONAL（仅展示） |
| GAP-17 | P3 | `DeviceInfo` 抽象 | — | — | — | — | — | LOW | MED | **NOT NEEDED**（现有 `/api/status` + `Platform` 已够；缺的是采集层） |

**统计：P0 = 3 · P1 = 6 · P2 = 7 · P3 = 1（共 17）**

### 数据源真值（§八 要求逐项判定）

| 信息项 | 后端真值 | UI 展示 | 数据源 | 分类 |
|---|---|---|---|---|
| online 三态 | `true/false/null` | 状态行 | `network.online` | 真实 |
| SSID / WiFi | 真实（深探测）/ 占位（浅） | ✅ | `netsh wlan show interfaces` | 真实 |
| 本机 IP | 真实 | ✅ | UDP connect 取出口 IP | 真实 |
| 网关 | 真实（浅/深皆有） | ✅ | `GetBestRoute` + `route print` 兜底 | 真实 |
| DNS / HTTPS | `通/不通/未测` | DNS ✅ / HTTPS ❌ | `probe_dns` / `probe_https` | 真实（HTTPS 未展示） |
| 延迟 | 无字段 | ✅ | **客户端**往返（非后端） | 真实（客户端口径） |
| `probe_ms` | 真实（ms 或 null） | ❌ **UI 丢弃** | 门户三探针墙钟 | 真实·未消费 |
| 公网 IP | **不存在** | 占位 | 无 | **DATA SOURCE GAP** |
| MAC / 网卡型号·信道·信号 | **不存在** | 占位/静态文案 | 无（netsh 原始输出未解析） | **DATA SOURCE GAP** |
| CPU / 内存 | **不存在** | 未展示 | 无 | **DATA SOURCE GAP** |
| 电脑名 | 无 | ✅ | `Platform.localHostname` | 真实（本地） |
| Windows 版本 | 无 | ❌ | `Platform.operatingSystemVersion` | 可用·未用 |
| 软件版本 | 无 | ✅ | 本地 `AppInfo.version` | 真实（本地） |

## 6. Priority

排序依据 = 用户价值 + 核心工作流影响 + 实施风险 + 架构影响（§十三）。

### P0 —— 直接影响「自动连接 / 连接 / 重新连接 / 停止自动连接」

```
GAP-01  自动连接开关是假能力（可点、落盘、无行为）        ← 违反「禁止假成功」
GAP-02  没有「停止自动连接」入口（后端本已具备）          ← 核心工作流缺一半
GAP-03  状态回写滞后（退避中无独立 UI 态；浅探测 null 保留旧值）
```

### P1 —— 账号 / 启动 / 网络信息 / 日志 / 历史

```
GAP-04  改账号留空口令 ⇒ 用旧账号认证                 ← 正确性缺陷（建议与 P0 同批）
GAP-05  开机启动无 UI 控制（后端能力齐备）
GAP-06  用户不知道当前实际用哪个账号
GAP-07  认证失败原因不可见（需契约决策，可能 UNFREEZE）
GAP-08  凭据来源三态不可区分（信息性）
GAP-09  学校信息硬编码（无数据源）
```

### P2 / P3 —— 改善性（可延后）

```
GAP-10 debug 不可筛 · GAP-11 后端清日志无入口(不做) · GAP-12 契约补声明 ·
GAP-13 设备信息无数据源(不做) · GAP-14 「间隔」同名不同义 · GAP-15 日志保留期 ·
GAP-16 Windows 版本可选展示 · GAP-17 不新建 DeviceInfo 抽象
```

## 7. Recommended Implementation Order

> **对 §十六 默认顺序的调整**：把 **GAP-02 提前到 GAP-01 之前并合并**（它们是同一能力的正反面，
> 共享后端 `--watch` / `--watch-stop` 通道）；把 **GAP-04 从"凭据 UX"里独立提前**（它是正确性缺陷，
> 不是体验改善）；GAP-07 因可能触碰契约冻结，**单独排为决策项**而不夹在实施流里。

| 序 | 目标 | 内容 | 冻结面影响 |
|---|---|---|---|
| **1** | **自动连接控制（GAP-01 + GAP-02）** | 让开关真正 start/stop 守望；新增「停止自动连接」入口 | 无（复用既有 CLI） |
| 2 | **账号一致性（GAP-04）** | 改账号而口令留空时**不得**迁移旧凭据；明确提示 | 无（UI 侧校验，不动读序） |
| 3 | 状态保真（GAP-03） | 消费 `watch_phase`；定义浅探测 `null` 语义 | 无（只读侧） |
| 4 | 开机启动（GAP-05） | 开关 → 既有 servicectl CLI | 无 |
| 5 | 账号可见性（GAP-06） | 显示"后端凭据已配置 / 账号尾号" | 无（不新增 API） |
| 6 | 契约补声明（GAP-12） | `NETWORK_DTO_FIELDS` 补 `wifi/gateway/detail` | 契约**加声明**（非破坏） |
| 7 | 凭据来源细化（GAP-08）· 日志 debug（GAP-10）· 间隔消歧（GAP-14） | 文案/映射小改 | 无 |
| 8 | **决策项：GAP-07** | 认证失败原因是否外传 | **可能 UNFREEZE_REQUIRED** |
| — | 不做 | GAP-11 · GAP-13 · GAP-15 · GAP-17（理由见 Gap Matrix） | — |

## 8. Risks

| 风险 | 说明 | 处置 |
|---|---|---|
| **R-A 假成功仍在** | 首页/侧栏/托盘的"自动连接"开关会落盘但无行为（GAP-01）；"检测间隔"滑杆只改 UI 轮询（GAP-14） | 作为 P0 首批修掉；修前**不得**用文案掩盖 |
| **R-B 账号歧义** | 改账号留空口令仍迁移旧凭据 ⇒ 认证用旧账号，且 UI 不显示实际账号（GAP-04 + GAP-06） | 两个 GAP 同批处理，先做 GAP-04（正确性） |
| **R-C 状态滞后** | 浅探测 `online=null` 保留旧值；`timeout` 分支有意不清状态 ⇒ UI 可能显示 connected 而实际已掉线（GAP-03） | 明确 UI 状态语义；不引入新真源 |
| **R-D 契约反向覆盖不足** | 后端已发 12 字段而契约只声明 9（GAP-12）—— 即 v1.0.2 登记的 RISK-1 实例；"多给字段"不会报红 | 补声明（加声明不破坏兼容） |
| **R-E 冻结面误触** | GAP-07 需要响应体扩展；GAP-11 需要新增破坏性写入口 | 均**先决策**；若确需突破 → 先输出 `UNFREEZE_REQUIRED` |
| **R-F 第二历史真源** | 经审计 **不存在**：`campus.db:events` 为唯一真源，UI 内存 `_history` 已被标注为"本次会话" | 保持现状，实施时不得新建第二来源 |
| **R-G 设置同名陷阱** | UI 与后端键名**不重叠**，但"间隔/日志"语义相近易混（GAP-14） | 只做文案消歧，不改行为 |

## 9. Frozen Areas

v1.1 **不得**重开（除非发现 P0/P1 correctness bug 并先报 `UNFREEZE_REQUIRED`）：

```
Credential Authority   config DPAPI authoritative → machine DPAPI → WinCred fallback
Atomic Config Write    save_conf() / update_conf()（读-改-写进锁）
Logging Hardening      _emergency_report()（5 处静默点收口）
API Contract           API_CONTRACT_VERSION = 1（现有 5 端点语义）
Database Schema        campus.db 表/字段/索引；state.json 结构
Login Core             login_manager / portal / OCR baseline
Retry / Backoff        domain/backoff.py 曲线与 login_manager 退避闸门
Health Cadence         watch 周期与 health 探测节奏
发布闭环               Phase 3-B · 4.1 · 4.2 · 4.3 · 4.4 · 4.5 不再重开
```

**特别声明**：GAP-07（认证失败原因）与 GAP-11（后端清日志）**可能触及冻结面**；实施前必须先输出
`UNFREEZE_REQUIRED` 说明原因与影响，不得自行修改。

## 10. Proposed V1.1 Scope

**纳入（按第 7 节顺序）**：GAP-01 · GAP-02 · GAP-04 · GAP-03 · GAP-05 · GAP-06 · GAP-12 · GAP-08 · GAP-10 · GAP-14
**决策后再定**：GAP-07（可能 UNFREEZE）
**明确不做**：GAP-11（破坏性写面）· GAP-13（无数据源、收益低）· GAP-15（后端已有轮转策略）· GAP-17（不需要抽象）· GAP-09（无真实数据源，仅文案澄清）· GAP-16（可选展示）

**完成定义（§十七）**：一个功能只有同时具备 UI + Interface + Real Service + Backend Capability + State Feedback + Error Handling + Tests 才算 DONE；**"按钮能点" ≠ 完成**。

**门禁要求（§十八）**：每完成一个 P0/P1 功能跑 `flutter test` + `gate.py --full --discovery`；
基线为 **204/204** 与 **14/14**，测试数增加时记录新实际值（不强行维持 204）。
涉及状态机/配置的功能按 §十九 覆盖：正常路径 · 失败路径 · 重复调用 · 异常恢复（必要时 mutation）。

---

## First Implementation Target

```
GAP-01 + GAP-02  自动连接控制（合并实施）
  · 让首页/侧栏/托盘的开关真正 start/stop 守望
  · 新增「停止自动连接」入口
  · 通道：后端既有 CLI（--watch / --watch-stop），不新增 API、不触碰冻结面
  · 必须：真实状态回写 + 失败可见 + 测试（含重复调用与异常恢复）
```

理由：核心工作流影响最大（自动连接是本产品的主价值）；后端能力**已经存在**（`cli/main.py:360-436`），
纯属"能力未接通"；实施风险低；且它同时消灭一个**假成功**（可点开关无行为），与本项目"禁止假成功"的硬约束一致。