# Phase 3 Decision Record

> 本轮性质：**决策评审**（只读 + 本文件）。不修改任何 `.py` / `.dart` / API / contract，
> 不解冻 Flutter，不删除任何设置 —— 需要动手的地方**全部登记为 migration item**。
>
> 基线：Backend HEAD `3527836` · UI HEAD `c91a069` · `API_CONTRACT_VERSION = 1`
> 已完成：Phase 2-A（`network.probe_ms` / `57bc019`+`68c3ddb`）、Phase 2-B（history authority / `3527836`）、
> Phase 2-C（契约↔Flutter DTO 门禁，gate `14/14 PASS`）
> 输入证据：`docs/ADR-v1.1.md`、Phase 3 Settings Authority Audit（2026-10-06，逐键 writer/reader 取证）

---

## Context

Phase 2 段把"读侧"收干净了：状态、历史、耗时都有单一后端真源。剩下的分歧全部集中在 **"谁能改、谁能管、谁是权威"**：

1. **自动行为**（自动连接 / 断线自愈 / 重试 / 开机自启 / 连接模式）当前在两侧各有"影子键"，
   而 UI 侧那几个键**没有任何运行期行为**（fake setting）。
2. **检测间隔**两个同名概念（UI 轮询 vs 后端巡检）并存，互不影响，命名也互相暗示。
3. **凭据**三处持久化（WinCred / `config.json` / `settings.json`）且读取优先级与写入方不一致。

这三件事不裁决，Phase 4（凭据统一）与 Phase 5（停止自动连接）都无法开工；而它们又都
**不能靠改 UI 解决**（UI 已冻结 `v2.6.3-ui-frozen`，且生产 UI 已领先 27 提交）。
因此本轮只做一件事：**把最终权威归属定下来**。

---

## Current State

### 1. Owner Matrix（31 键：Flutter 21 + Backend 10）

`类`：A = UI 偏好（合法归 Flutter）· B = 后端业务配置 · **C = fake setting（有 UI 无行为）**
`Authority` = 运行期真正说了算的一方；`Risk` 见第三节。

#### Flutter 侧（`%APPDATA%\CampusLink\settings.json`，整份快照写盘）

| Key | Owner | Writer | Storage | Reader | Runtime effect | Authority | 类 | Risk |
|---|---|---|---|---|---|---|---|---|
| `textContrast` | UI | 外观页 Slider | settings.json | Dashboard/History 排版 | 文字投影/透明度 ✓ | **Flutter** | A | — |
| `nickname` | UI | 外观页 TextField（每击键落盘） | 同上 | 设置页副标题 | 仅一行文案 | **Flutter** | A | 低 |
| `closeToTray` | UI | 高级设置 SegmentedButton | 同上 | `main.dart` 关窗监听 | 关窗=托盘/退出 ✓ | **Flutter** | A | — |
| `background.*`（8） | UI | 外观页 Slider/拖拽/换图 | 同上 | 背景渲染组件 | 渲染/焦点/遮罩 ✓ | **Flutter** | A | 低（`enabled`/`autoFocus` 无控件） |
| `settingsVersion` | UI | `toJson` 恒写 1 | 同上 | **零读者** | 无（无迁移逻辑） | — | A | 中（保存丢未知字段） |
| `account` | UI | 连接页表单 | 同上 | `main.dart:76-87` 启动门闩 | 决定"能否一键连接"（弱） | **三源混用** | A | **高**（见 W1） |
| `school` | UI | 连接页表单 | 同上 | 仅日志文案 | 文案级 | **Flutter** | A | 低 |
| `connection.checkIntervalSec` | UI | 网络设置 Slider(5–60) | 同上 | `_pollInterval` | **UI 轮询节奏（下限钳 10s）** | **Flutter** | A | 中（5–9 假档位；与后端同名） |
| `autoLogin` | UI | 连接页表单开关 | 同上 | **零决策读者** | 无 | — | **C** | 中 |
| `connection.autoConnect` | UI | 侧栏/首页/托盘（3 入口） | 同上 | 仅 UI 显示 | **无（不触发连接）** | — | **C** | **高**（假开关） |
| `connection.retryOnFail` | UI | 无（随快照回写） | 同上 | **零读者** | 无 | — | **C** | 中 |
| `connection.saveLogs` | UI | 无 | 同上 | **零读者** | 无 | — | **C** | 中 |
| `connection.autoStart` | UI | 无 | 同上 | **零读者** | 无 | — | **C** | 中 |
| `connection.mode` | UI | 无（控件禁用） | 同上 | 仅禁用控件显示本地值 | 无 | — | **C** | 低 |

#### Backend 侧（`data\config.json`；本机实况：仅 `username` / `password_dpapi` / `source_ip`）

| Key | Owner | Writer | Storage | Reader | Runtime effect | Authority | 类 | Risk |
|---|---|---|---|---|---|---|---|---|
| `username` | Backend | `--set-password` / 服务迁移链路 / 人工 | config.json + .bak + DB 镜像 | 认证取账号（**WinCred 优先**） | 每次认证 | **WinCred 优先** | B | **高**（W1） |
| `password_dpapi` | Backend | `--set-password` / 间接重写 / 人工 | 同上 | DPAPI 回退 | WinCred 读不到时 | Backend | B | 中 |
| `password_dpapi_machine` | Backend | 服务安装迁移（仅 system） | 同上（**DB 镜像删不掉**） | 机器作用域回退 | SESSION 0 服务 | Backend | B | 中（残留） |
| `settings.portal.url` | Backend | **无**（人工手改） | config.json `settings` | 门户兜底解析 | 仅"探测不到门户"时 | Backend | B | 低（常态不生效） |
| `settings.watch.interval` | Backend | **无**（CLI/env 仅运行期） | 同上 | 守望循环（**启动读一次**） | 巡检节奏 | Backend | B | 中（改了要重启） |
| `settings.log.level` | Backend | **无** | 同上 | `logio.log()` 每条现取 | 日志级别（改文件即时生效） | Backend | B | 低 |
| `settings.database.path` | Backend | **无** | 同上 | `sqlite_store.db_path()` | 换库（不迁移旧库） | Backend | B | 中 |
| `settings.service.enabled` | Backend | **无** | 同上 | `servicectl.install()` 一次 | 仅挡服务安装 | Backend | B | 中（误导指引） |
| `source_ip` | Backend | **无**（人工） | 同上 | CLI / 体检 / 状态 | **守望触发的认证不读它** | Backend | B | 中 |
| `password`（遗留明文） | — | 无写入（无条件 pop） | config.json（若手改存在） | **优先级最高** | 存在即被当口令 | — | B | **高**（安全） |

### 2. 三处结构性问题（Phase 3 Audit 已取证）

| # | 类型 | 内容 |
|---|---|---|
| **W1** | 多写入者 + 优先级倒挂 | 账号/口令三源：WinCred（UI 写）→ `config.json`（CLI 写）；认证读序 **WinCred 优先** ⇒ "用 CLI 改了密码却不生效" |
| **W2** | 影子配置 | `config.json.bak`（每次 `save_conf` 前写）与 `campus.db:config`（逐键 upsert、**不删键**）：手改主文件不同步；主文件损坏时静默回退旧值 |
| **W3** | 无锁写入 | `save_conf` 无跨进程锁（对比 state 有 `STATE_MUTEX`）⇒ 并发写后写者覆盖 |
| **S1–S5** | split brain | ① 间隔（UI 10s vs 后端 5s）② 自启（本地死键 vs 后端任务真值）③ 账号（三源）④ 重试（UI 常量 / 后端策略 / UI 自建退避）⑤ 日志（本地死键 vs 后端 `log.level`） |

### 3. 一句话现状

**读侧单一真源已达成；写侧与"行为开关"仍是一片无人区** —— 6 个 C 类假设置、5 处 split brain、
6 个键**零写入者**（5 项 `settings` + `source_ip`，只能手改文件）。

---

## ADR Consistency

### D-2（Backend 是 network state / authentication result / history / service state 的唯一来源）→ **通过**

| 状态 | 真源 | 证据 |
|---|---|---|
| network state | 后端现场探测（不落盘） | `status_manager._collect_network`；`/api/status.network` |
| authentication result | `campus.db:state`（JSON 镜像） | `store.finish()` → `update_state` |
| history | `campus.db:events`（唯一 INSERT） | Phase 2-B：`docs/phase2b-history-authority-2026-10-06.md` |
| service state | 进程真相 + `state.json.watch` | `service/watch.py::watch_status` |

UI 侧只有**展示**，无写入路径参与这四类状态 ✓（`Discovered ≠ Connected` 握手、`json_reader` 严检）。

### D-17（R-A：不新增 HTTP 写 API）→ **通过**

路由表仍为 5 业务端点 + 1 自述端点，无任何写端点（`api_unit` A5.3 断言 `POST /api/config` **不存在**）。
> 注：任务书把"D-17"记作"Flutter 是否保存业务状态"；按 ADR v1.1 §4.1，D-17 的正式含义是
> **R-A 不新增 HTTP 写 API**（已通过）。"Flutter 保存业务状态"对应的是 **§2.1 单一写入者 + §2.3 Flutter Authority 清单**，
> 该条见下。

### §2.1/§2.3（单一写入者 / Flutter 只管理呈现层偏好）→ **违反 6 项**

Flutter 当前保存了**不属于它**的键：`autoConnect`、`retryOnFail`、`autoStart`、`mode`、`saveLogs`（业务行为语义）、
以及 `account`（凭据语义）。其中 4 个是零读者的死键，`autoConnect` 是可点的假开关。
（合法归属 Flutter 的只有：`textContrast`、`nickname`、`closeToTray`、`background.*`、`checkIntervalSec`。）

### §7.3（禁止假成功）→ **违反（6 处）**

| 严重度 | 情形 | 证据 |
|---|---|---|
| **高** | `autoConnect` 三入口可点（"暂停/启用自动连接"），实际只改本地文件与图标，**后端守望照旧** | `app_tray.dart:84-87`、`sidebar.dart:353-357`、`dashboard_page.dart:155-161` |
| 中 | `autoLogin` 表单开关无行为 | `connection_page.dart:51`，零决策读者 |
| 中 | `service.enabled` 报错让用户"加 `--service=1`"，但服务安装进程不解析 CLI 覆盖 | `servicectl.py:529-533`；`apply_cli(` 真调用仅 `cli/main.py:433` |
| 中 | `retryOnFail` / `saveLogs` 设置页显示硬编码 `true` | `connection_settings_group.dart:86`；`log_settings_group.dart:28-32` |
| 中 | `checkIntervalSec` 允许 5 秒，实际钳到 10 秒 | `app_controller.dart:811-812` |
| 低 | `mode` 禁用控件显示本地文件值 | `connection_settings_group.dart:95-105` |

### §4（multiple writers / split brain / shadow config）→ **违反（W1/W2/W3 + S1–S5）**

见 Current State 第 2 节。**注意**：`settings` 五项与 `source_ip` 的问题不是"多写"，而是**写入者缺失**
（唯一持久化通道 = 人工手改文件），与"单一写入者"原则同样冲突。

---

## Decisions

### D-Q6 AutoConnect（自动行为归属）

**Decision：B —— 自动行为权威归后端 watcher；Flutter 只做"如实显示 + 受控入口"，且入口必须先有后端行为。**

理由（六维，每条都落到本项目既有事实，不靠习惯）：

| 维度 | 事实 | 指向 |
|---|---|---|
| Windows 软件常见架构 | 长驻重连由后台代理/服务承担（VPN、同步盘、更新器），UI 是前端；本项目已有此结构（计划任务 / Windows 服务） | B |
| 崩溃恢复能力 | 服务形态配 `SERVICE_AUTO_START` + 失败重启 3×10s（`servicectl.py:591,617-625`）；守望循环吞异常不退出；UI 崩溃/退出不影响认证 | B |
| 开机启动 | 任务（ONLOGON，**无需密码**）与服务（未登录也跑）都已实现，且"未登录也要认证"是产品既定能力 | B |
| 后台运行 | 后端可完全脱离 UI 运行（`System32` 无环境变量实测 20/20）；UI 不是任何链路的依赖 | B |
| 无 UI 状态 | 用户不开 UI 是常态；若自动连接归 UI，则"关掉 UI = 停止自愈" —— 产品语义直接错误 | B |
| 服务模式 | SESSION 0 解析不到 `%APPDATA%`（ADR §2.4 依据②）⇒ 任何**必须被服务读到**的行为开关都只能在后端 | B |

补充：ADR §2.4 已给出四条切分依据（独立生命周期 / 服务读不到用户级路径 / 派生状态客户端算不出 / 双写漂移已发生过），
本决策与之一致；反过来"Flutter 控制"方案（A）需要新增 HTTP 写端点（违反 R-A）或让 UI 成为自愈链路的单点，均不可接受。

影响：
1. **"自动连接"不是一个 UI 开关，而是后端的托管状态**；真相已由 `/api/status.watch`（`watch_running/phase/last_tick/stale`）与 `/api/config` 提供，UI 只读即可。
2. `connection.autoConnect` 本地键**退役**（它既不是托管开关，也没有行为）。
3. 真正的"停止自动连接" = ADR §7.2 **方案 B**：停守望 + 如实显示"已停止托管"；**落地前 UI 不得给出可点开关**（§7.3 硬规则）。
4. 若将来要"暂停自动连接"成为**持久**行为，其键是后端 `settings.connection.auto_connect`（后端权威），写入走 CLI 子进程（D-18），**不是** HTTP。

迁移方案（只登记，不实施）：

| # | 步骤 | 阶段 | 前置 |
|---|---|---|---|
| MI-5a | UI：`autoConnect` 开关改**只读展示后端守望状态**（或移除三处入口） | 解冻后（Phase 5 同批） | — |
| MI-5b | 后端：`--watch-stop` 语义扩展为"停止托管 + 状态如实"（可复用现有 PID+命令行双校验） | Phase 5 | **Q-1 解冻** `watch_manager.py` / `service/watch.py` |
| MI-5c | UI：把入口接成真正的"停止自动连接"（文案必须是"停止自动连接"，状态必须显示"已停止托管"） | Phase 5 | MI-5b 完成 |
| MI-5d | 后端（可选，需另行决策）：`settings.connection.auto_connect` 持久开关 | Phase 6 | Q-6 决策落地 + CLI 写通道 |

### D-Q9 Interval（检测间隔归属）

**Decision：C —— 两个量各自保留，但必须"强命名分离 + 语义登记"：**

| 量 | 归属 | 键名（目标） | 语义 | 当前状态 |
|---|---|---|---|---|
| 客户端刷新节奏 | **Flutter** | `client.refresh_interval_sec` | UI 每隔多久拉一次 `/api/status` | 已是 `connection.checkIntervalSec`，**口径注释已写清**（见下） |
| 后端巡检节奏 | **Backend** | `watch.interval` | 守望 worker 轮询/认证编排节奏 | 已是五项配置之一，`GET /api/config` 只读可见 |

理由：
1. **UI 现状已经自证口径**：`network_settings_group.dart:25-28` 原文写着"Phase 2：明确口径 —— 这是 **UI 轮询间隔**，
   后端健康检查节奏由后端自己定（5s worker tick / 60s health cadence 都是后端内部策略，**界面改不了也不该改**）"，
   副标题固定声明"不改变后端健康检查节奏"。**决策 C 只是把已经存在的正确语义正式化**，不是新设计。
2. **后端真值已经可读**：`/api/config` 五项已含 `watch.interval`，设置页 `backend_config_group.dart` 已**只读**呈现
   （"本分组没有任何写控件"）⇒ 选项 A 想要的"Flutter 只显示后端 interval"**当前就已成立**，无需改代码。
3. **与既有先例一致**：ADR §5.2 / D-8 已确立"两个量、绝不混用"（`network.probe_ms` 与 `client.rtt_ms`）。
   间隔同理：**客户端节奏是呈现层偏好，后端节奏是业务策略**，混成一个必然产生"改了 5 秒为什么还是 10 秒"的误解。
4. **否定 A/B 的硬理由**：A（后端单 interval 并让客户端服从）需要新增状态字段并把客户端刷新绑到业务策略上，
   且 UI 冻结期无法消费；B（Flutter 控制后端 interval）需要写通道，等于让 UI 偏好改变**冻结的守望策略**
   （`watch.interval` 在冻结清单内），与"老 UI 无感"和"禁止 UI 改后端策略"两条同时冲突。

影响：
1. 契约**不动**（`watch.interval` 已在 `/api/config`）；`API_CONTRACT_VERSION` 保持 1。
2. UI 侧需两项（解冻后，纯文案/命名，不改行为）：① 键名语义化（`client.refresh_interval_sec`）；
   ② 滑杆下限改 10（消灭 5–9 假档位）。
3. ADR §5.1 权威归属表登记两行，并在 §5.2 追加"两个节奏量"的平行条款。

### Credential Authority（凭据权威）

**Decision：后端 `data/config.json`（`username` + `password_dpapi`；服务形态另加 `password_dpapi_machine`）
是唯一"读取权威"；WinCred 退役为认证来源；写入只走 CLI 子进程；UI 只读掩码状态。**

Target Architecture：

```
                    ┌──────────── 写入（唯一通道，D-18 子进程）────────────┐
   UI 表单/CLI ─────► autologin 的凭据写入口（非交互，需新增；禁止 HTTP）
                    └──────────────────────────────┬────────────────────┘
                                                   ▼
                     data/config.json : username + password_dpapi (+ _machine)
                                    ▲
                                    │ 读取（唯一权威）
             认证链路（CLI / 守望 worker / API 的 POST /api/login）
                                    │
                                    ▼
             只读对外：GET /api/config.credentials（configured / has_username /
                       has_password / dpapi_ok / source_ip / detail —— 永不含明文）
```

理由：
1. **物理可达性**：服务形态（SESSION 0）读不到 WinCred 与 `%APPDATA%` ⇒ 只有 `config.json` + DPAPI 两条作用域能同时服务"用户态运行"与"未登录服务"两种形态（ADR §3.2 的决定性依据）。
2. **单写者原则**：当前三源 + 优先级倒挂（W1）导致"改了不生效"；收敛为一个真源后，写入者只剩一个通道，语义可验证（purge 已有双向自检）。
3. **安全工程已在位**：DPAPI 双作用域、原子写 + `.bak`、`--purge-credentials` 覆盖三处并复核、契约禁止凭据经 HTTP 外传（`contract.py:1200-1217`）。
4. **UI 侧无需承担凭据**：`GET /api/config.credentials` 已能提供掩码账号与布尔状态，UI 的 `account/school/autoLogin` 是冗余副本。

影响：
1. **读序反转**：认证取凭据不再优先查 WinCred（退役后 `config.json` 即唯一来源）。
2. `settings.json` 的 `account/school/autoLogin` 退役；"能否一键连接"改由 `credentials.has_username`（已有字段）判断。
3. 凭据迁移必须**幂等且可回滚**（ADR §3.5：旧文件改名保留，不静默删除）。
4. 三项安全加固进入 Phase 3-B：`.bak-*` 类残留纳入 purge（ADR D-22）、`drop-machine-scope` 后 **DB 镜像删键**、遗留明文 `password` 的读取路径移除（只保留"清除"语义）。

---

## Non-goals

本阶段（Phase 3 Decision Review）**明确不做**：

- ❌ 修改 Flutter UI / Dart DTO / 任何 `.dart`（UI 冻结 `v2.6.3-ui-frozen`，前 27 个提交不在本轮范围）
- ❌ 修改 API / contract schema / `API_CONTRACT_VERSION`
- ❌ 修改状态机、OCR、retry/backoff、health cadence、`WATCH_INTERVAL`、`next_attempt_at`
- ❌ 新增 HTTP 写端点（R-A / D-17 仍然是硬规则）
- ❌ 删除任何设置键（只登记迁移项；"删除"一律发生在解冻后的 UI 批次里）
- ❌ 解冻 Flutter、触碰冻结 UI
- ❌ 修改任何 `.py`（本轮只产出本文档）

---

## Migration Plan

### Phase 3-B —— 后端配置收口（**只允许**：后端配置收口 / 删除无效写入 / 增加安全保护）

| # | 项目 | 类型 | 验收 |
|---|---|---|---|
| MI-1 | 五项 `settings` 的**持久化写通道**：非交互 CLI（复用 `save_conf()`，`settings` 节；幂等、明确 rc） | 配置收口 | `--settings` 与 `/api/config` 同源一致；重复执行幂等；非法值有 rc 与文案 |
| MI-2 | 凭据读序收口（`config.json` 优先）+ **移除遗留明文 `password` 读取路径** | 删除无效写入 | 明文手改不再被使用；凭据读取仍只回落 DPAPI |
| MI-3 | 残留清理：`drop-machine-scope` 后 DB 镜像**删键**；`.bak-*` 纳入 purge 覆盖面（D-22） | 增加安全保护 | purge 后重读三处零残留；drop 后 DB 不再有机器作用域密文 |
| MI-4 | `save_conf` 加跨进程锁（对标 `STATE_MUTEX`） | 增加安全保护 | 并发写不再后写覆盖；单测覆盖并发场景 |
| MI-5 | 生效边界与误导文案：`watch.interval` 的"须重启才生效"写入 `--settings`/文档；`servicectl` 的 `--service=1` 提示改为真实可用通道；`source_ip` 对守望认证的边界如实声明（或让 worker 传入） | 删除无效写入 | 提示与实际行为一致（不得再出现"照提示做也没用"） |

### Phase 5 —— autoConnect 真行为（依赖 **Q-1 解冻**）

| # | 项目 | 前置 |
|---|---|---|
| MI-6 | 后端"停止托管"语义（`--watch-stop` 扩展 + 状态如实反映），并明确"任务/服务下次登录是否拉起"的行为 | Q-1 解冻 `watch_manager.py` / `service/watch.py` |
| MI-7 | UI 把 `autoConnect` 接成"停止自动连接"（文案与状态如实，禁止假成功） | MI-6 完成 + UI 解冻 |

### 解冻后批次（UI 侧，本阶段只登记）

```
MI-8  6 个 C 类键处理：retryOnFail / saveLogs / autoStart / mode 删除（配 settings.json 迁移）；
      autoLogin 接 Phase 5 语义或删除；autoConnect 按 MI-7 接实
MI-9  checkIntervalSec → client.refresh_interval_sec（改名）+ 滑杆下限 10
MI-10 account/school/autoLogin 退役，改用 credentials.has_username（已有字段）
```

---

## Decision Summary

```text
Phase 3 Decision Review:
  Status: DECIDED

  Q-6 AutoConnect : B —— 自动行为权威 = 后端 watcher；
                        UI 只显示 + 受控入口（Phase 5 才有真行为，之前不得可点）
  Q-9 Interval    : C —— 两个量保留、强命名分离：
                        client.refresh_interval_sec（UI 刷新节奏）
                        watch.interval（后端巡检节奏，只读展示）
  Credential      : 后端 config.json(+DPAPI) 为唯一读取权威；WinCred 退役；写走 CLI 子进程；
                        UI 只读掩码状态

  Next phase      : Phase 3-B（后端配置收口：MI-1..MI-5，纯后端、老 UI 无感、不新增 API）
                    随后 Phase 5（autoConnect 真行为，需 Q-1 解冻）

  Code changes    : NONE

  Risk:
    P0: 无（本轮未发现会导致数据损坏/认证失败/安全越界且必须立刻改码的缺陷）
    P1: ① autoConnect 假开关（用户级欺骗，ADR §7.3 禁止；现只能登记+解冻后修）
        ② 凭据三源 + 优先级倒挂（改密码可能"改了不生效"）
        ③ 遗留明文 password 被优先读取 + .bak 历史残留面
        ④ drop-machine-scope 后 DB 镜像仍留机器作用域密文
    P2: ① source_ip 对守望触发的认证不生效 ② service.enabled 的 CLI 提示无效
        ③ settingsVersion 无迁移且保存丢未知字段 ④ checkIntervalSec 5–9 假档位
        ⑤ mode 显示本地文件值 ⑥ 五项 settings 与 source_ip 零写入者（只能手改）
```
