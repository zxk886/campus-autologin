# Campus Link Backend Integration Audit v2

> **审计日期**：2026-10-06　**方式**：只读通读 + 逐条取证　**本轮未修改任何代码、未创建提交**
> **取代关系**：本报告取代 v1（`docs/UI-Backend闭环审计与补全规划-2026-10-06.md`）。
> v1 中**已被本次取证推翻的两条结论**在 §0.2 明确列出。
>
> **审计对象与基线**
>
> | 仓 | 路径 | HEAD | 版本标识 |
> |---|---|---|---|
> | Backend | `D:\campus-autologin\campus-autologin` | `29f5040` | `VERSION=1.0.1`；`API_CONTRACT_VERSION = 1`（`src/ui/contract.py:650`） |
> | Flutter | `D:\campus-autologin\ui 1\campus_net_flutter`（**独立 git 仓**） | `c91a069` | tags `v1.0.0` / `v1.0.1` / **`v2.6.3-ui-frozen`**；`pubspec.yaml:6` = `1.0.1+1` |
>
> **证据口径**：每条结论都带 `文件:行号`。凡代码无法证实的，一律写"未确认"，**不推测填充**。

---

## 0. 扫描范围与前提更正

### 0.1 实际扫描范围

| 侧 | 要求扫描 | 实际 |
|---|---|---|
| Backend | `src/api` `src/application` `src/domain` `src/network` `src/database` `tests` | ✅ 全部存在并已读 |
| Flutter | `lib/core` `lib/data` `lib/domain` `lib/presentation` | ⚠️ **`lib/domain/` 不存在**（`Glob` 无结果）。抽象接口实际在 **`lib/core/services/`**（13 文件），数据模型在 `lib/core/models/`（10 文件）。其余三个目录存在 |

后端**没有 `src/services/`**（任务描述里提到过）—— 能力在 `src/application/`（6 个 manager）+ `src/domain/`（纯规则）+ `src/network/`。

### 0.2 对 v1 的两条更正（本次取证推翻）

| v1 的结论 | 事实 | 证据 |
|---|---|---|
| ❌ "Flutter 未见 v2.6.3 标识" | ✅ **`v2.6.3-ui-frozen` 是 Flutter 仓的 git tag**（UI 冻结版本确实存在） | `git tag` @ `c91a069` |
| ❌ "网关未在 status 段输出，需追加 `gateway` 作为第一个 Commit" | ✅ **`gateway` 早已在 `/api/status` 里**：`status_manager.py:131-133` 产出 `net["gateway"]` / `net["gateway_text"]`，Flutter `status_dto.dart:72-73` 解析，`devices_page.dart:101` 显示；契约 `contract.py:325` 已登记 `network.gateway_text` | 同上 |
| | ⇒ **v1 的"Commit 1：追加 gateway"作废**，网关是 `FULL`，不需要任何改动 | |

### 0.3 与 2026-10-05 规划的关系（继承并更正）

`docs/v3-next-phase-planning-2026-10-05.md` 结论为 **`PHASE1_BLOCKED`**，理由是缺三个前置：

| 它认为缺的前置 | 实测 |
|---|---|
| ① UI **形态决策**（进程内 Python UI vs 跨进程 Flutter/WebView2） | **事实上已定**：Flutter 原生工程已存在、已冻结（tag `v2.6.3-ui-frozen`）且在调 `/api/`，与它 §4 的论证一致 |
| ② 前端**代码库/目录** | **存在，但在本仓之外** —— 该规划只扫了本仓，故判"尚未决定" |
| ③ UI **验收方式**（旧 `ui_probe` 已随旧界面删除） | ❌ **仍缺**：Flutter 侧只有 `test/`，与后端 `gate.py`（12 步 / 511 例 / 28 断言）无对齐 |

**⇒ 阻塞前提 ①② 已由库外事实解除，只剩 ③。**

**同时继承该规划的两条硬约束**（对本报告的优先级与路线影响很大）：

- **G5 安全门**：v3 §7 明记"**加写端点前必须先做安全评估**，不能顺手加" ⇒ §7 的 P0-A（设置写通路）**不能直接开工**。
- **冻结区**：`application/watch_manager.py`（R2 根因未定位，明令不得动）与 `service/watch.py`（最重的一层）⇒ §5/§7 里任何"停守望/控守望"的设计都会碰到它们。

---

## 1. 当前架构图

### 1.1 实际调用链（逐段取证）

```
┌─ Flutter Desktop (ui 1/campus_net_flutter @ c91a069, tag v2.6.3-ui-frozen) ─────────┐
│  presentation/  ── 6 页 + shell(sidebar/tray/快捷键) + controllers/app_controller  │
│        │  (AppController 是 UI 侧唯一状态汇聚点 app_controller.dart:128)            │
│  core/services/  ── 13 个抽象接口（ConnectionService / NetworkService / …）         │
│  data/services/  ── 生产实现 real_* 9 个（main.dart:99-138 注入，无 mock 注入）      │
│  data/api/       ── api_client(握手+发现) · api_endpoints · json_reader · dto/*(5) │
└───────────────────────────┬────────────────────────────────────────────────────────┘
                            │  localhost HTTP（仅 GET/POST；只绑 127.0.0.1）
                            │  check_origin 只放行 Sec-Fetch-Site ∈ {none, same-origin, loopback}
                            │  ⇒ 原生客户端天然放行（v3 规划 §4 已论证）
                            │  实发 5 条业务路径 + 1 条握手，见 §6.1
┌───────────────────────────┴────────────────────────────────────────────────────────┐
│  src/api/  router.py（ROUTE_TABLE 唯一真相）· server.py（HTTP + 自述 + 错误码）        │
│            routes/ status.py · login.py · logs.py · config.py · history.py          │
│            ⚠ 门禁：api/ 不得 import portal/database/network（api_unit.py:148-173）    │
├─────────────────────────────────────────────────────────────────────────────────────┤
│  src/application/  ←── 业务状态权威层                                                │
│    login_manager     认证编排 → 连接状态权威写方（login:57 / ensure_login:66）        │
│    watch_manager     守望循环 → 守望/心跳权威写方（run_watch_loop:310）**冻结区**      │
│    status_manager    只读聚合（collect_status:235 / STATUS_ITEMS:57）                │
│    log_manager       日志+凭据只读（read_log_tail:148 / credentials_status:164）      │
│    history_manager   台账只读（read_history:40）                                     │
│    live_verify       认证主链路验收（写 evidence，非 API）                            │
├─────────────────────────────────────────────────────────────────────────────────────┤
│  src/domain/（纯规则）  src/network/（iface · health · http）                          │
│  src/core/（constants · logio · crypto · settings · campus · mask · atomic · proc）   │
│  src/database/（repository 唯一网关 · sqlite_store · store · config · purge · digest） │
├─────────────────────────────────────────────────────────────────────────────────────┤
│  落盘：data/config.json（凭据+settings） · data/state.json（运行状态权威）             │
│        data/campus.db（events/config/state/meta 四表） · data/autologin.log · service.log │
└─────────────────────────────────────────────────────────────────────────────────────┘
        ↑ Windows 服务 / 计划任务（servicectl：SCM ctypes，不需要 sc.exe）
```

### 1.2 谁才是"业务状态权威"（本报告的判定基础）

| 状态 | 权威所在 | 证据 |
|---|---|---|
| 连接结果 / 最近认证成功 / 累计次数 | `data/state.json` 的 `last_result` / `last_login_ok` / `login_count` | 写入 `database/store.py:411,419,420` |
| 网络身份（SSID/IP/最后可见） | `state.json` 的 `network` | `store.py:445-446` |
| 连接流水（最近 20 条） | `state.json` 的 `history` | `store.py:241-257,462` |
| 守望心跳/阶段 | `state.json` 的 `watch` | `store.py:376-382,304`；`watch_manager.py:446-449` |
| 台账（可翻页） | `campus.db` 的 `events` 表 | `history_manager.py:40,51`；`sqlite_store.py:544,592` |
| 凭据 | `data/config.json` 的 `username` / `password_dpapi(_machine)` | `database/config.py:126,140-153` |
| **`online`（是否联网）** | ❌ **不落盘**，每次实时算 | `status_manager.py:118`（由 `diagnose` 的 verdict 得出）；`state.json` 白名单里**没有 `online`**（`sqlite_store.py:336-339`） |
| **latency / 延迟** | ❌ 后端不产出 | 见 §5.2 |
| **用户设置** | ⚠️ **分裂**：`%APPDATA%\CampusLink\settings.json`（Flutter）vs `data/config.json` 的 `settings` 节（后端） | 见 §4 |

---

## 2. UI Feature Matrix

> 状态判据：`FULL` = UI + API + 后端真实逻辑；`PARTIAL` = 有 API 但业务不完整；`MOCK` = 只有 UI（含"只写本地、后端不读"）；`MISSING` = 完全没有。

| 功能 | UI 位置 | Backend API | 真实数据来源 | 状态 |
|---|---|---|---|---|
| 网络状态显示（四段） | `dashboard_page.dart` | `GET /api/status` | `status_manager.collect_status:235` ← `diagnose` / `load_state` / `watch_status` / `autostart_status` | **FULL** |
| 重新检测网络 | `dashboard_page.dart:255-259` | `GET /api/status?deep=1` | 同上（深探测） | **FULL** |
| 连通性握手 | `api_client.dart:105-136` | `GET /api/` | `server.py:417-421` 自述 | **FULL** |
| Connect | `dashboard_page.dart:137-149`；`connection_page.dart:146-149` | `POST /api/login` | `login_manager.login:57` → 门户真实认证 | **FULL** |
| **Disconnect** | `connection_page.dart:134-145`；`primary_action_button.dart:108-114` | **无** | — | **MISSING**（UI 依 `LoginApi.disconnectSupported` 置灰 `login_api.dart:14`；`real_connection_service.dart:42-43,87-90` 是空实现） |
| **Auto Connect 开关** | `dashboard_page.dart:155-161` · `sidebar.dart:353-357` · `app_tray.dart:121-124` | **无** | Flutter 本地 `%APPDATA%\CampusLink\settings.json` → `connection.autoConnect` | **MOCK**（后端零读零写） |
| **Auto Start 开关** | `connection_settings_group.dart:76-80`（`onChanged:null`） | 写：无；读：`status.service.autostart_*` | 后端**有**写入能力 `servicectl.install:515`/`uninstall:653`（需管理员） | **MISSING** |
| **Retry 开关** | `connection_settings_group.dart:85-89`（禁用，`value:true` 硬编码） | **无** | Flutter 本地 `connection.retryOnFail`（无写路径） | **MISSING** |
| **Connection Mode** | `connection_settings_group.dart:96-106`（禁用） | **无** | Flutter 本地 `connection.mode`（无写路径） | **MISSING** |
| 检测间隔滑块 | `network_settings_group.dart:31-39` | **无** | Flutter 本地 `connection.checkIntervalSec`，由 `app_controller.dart:810-813` 消费 | **PARTIAL**（后端另有 `watch.interval`，两套参数不连通） |
| **延迟显示** | `dashboard_page.dart:244-252`；`devices_page.dart:104-107` | **无此字段** | **客户端 `Stopwatch` 实测** `/api/status` 往返：`api_client.dart:170-177` → `real_backend_status_service.dart:38-39` → `real_network_service.dart:19-22` | **MOCK**（客户端自造；⚠️ 后端其实已有耗时测量但被丢弃，见 §5.2） |
| 最近连接时间 | `dashboard_page.dart:167`；`history_page.dart:125`；`devices_page.dart:108` | `status.service.last_login_at` | `state.json` 的 `last_login_ok` | **FULL**（⚠️ UI 曾先写本地真值 `app_controller.dart:583`，随后被 `:970-971` 覆盖） |
| **session history（内存）** | 无独立页面 | **无** | Flutter `_history` 内存列表（上限 50，`app_controller.dart:388-392`；写 `:1183-1189`；**不持久化**） | **MOCK** |
| 历史台账列表 | `history_page.dart` | `GET /api/history` | `campus.db` events 表 | **FULL** |
| 历史刷新 | `history_page.dart:277-283` | `GET /api/history?limit=50` | 同上 | **FULL** |
| 历史翻页 | `history_page.dart:79-85` | `GET /api/history?limit&before_id` | 同上（游标分页） | **FULL** |
| **历史连接时长 / 起止** | 无此列 | **无** | events 无 `session_id`/`started_at`/`ended_at` | **MISSING** |
| 日志查看 | `logs_page.dart` | `GET /api/logs?lines=800` | `log_manager.read_log_tail:148` 读 `data/autologin.log` · `service.log` | **FULL** |
| **日志搜索** | `log_search_bar.dart:58-77` | 无对应参数 | **客户端内存过滤** | **PARTIAL** |
| **日志等级筛选** | `log_filter_chips.dart:26-45` | 无对应参数 | **客户端内存过滤** | **PARTIAL** |
| **清空日志** | `log_toolbar.dart:120` | **无** | 只清本地视图（`real_log_service.dart:84-92`） | **PARTIAL**（后端有 `clear_logs` 能力未暴露） |
| 网络信息（SSID/IP） | `devices_page.dart:88-139` | `GET /api/status`（network 段） | `iface.local_ip` / `current_ssid` | **FULL** |
| 网关 | `devices_page.dart:101` | ✅ `status.network.gateway` | `iface.default_gateway:147` → `status_manager.py:131-133` | **FULL**（v1 曾误判为缺口） |
| DNS / HTTPS 体检 | `dashboard_page.dart`（状态段） | `GET /api/status?deep=1` | `network/health.py:185 diagnose` | **PARTIAL**（浅探测为"未测"，如实标注） |
| **IPv6 / DNS 服务器 / MAC / 网卡型号** | `devices_page.dart`（恒"暂未获取"） | **无** | 后端**无此能力** | **MISSING** |
| **公网 IP** | `devices_page.dart:97-100`（传 `null`） | **无** | — | **MISSING** |
| 后端配置只读 | `backend_config_group.dart:60-65,122-148` | `GET /api/config` | `settings_explain` + `credentials_status`（`config.py:39,54`） | **FULL** |
| 凭据状态 | `credential_status_group.dart:33-79` | `GET /api/config` → `credentials` | `log_manager.credentials_status:164` | **FULL** |
| 清除凭据 | `credential_clear_group.dart:47-52,155-230` | **无 HTTP**（走 CLI 子进程 `--purge-credentials --yes --keep-events`） | `database/purge.py:87` | **FULL**（契约明令禁止做成端点 `contract.py:1200-1217`） |
| **修改凭据** | `credential_status_group.dart:72-76`（`Not supported`） | **无** | — | **MISSING** |
| 外观（昵称/背景/缩放/遮罩/文字增强） | `appearance_settings_group.dart` | **无**（有意本地） | `%APPDATA%\CampusLink\settings.json` | **MOCK**（设计上可接受，但需在契约里写明） |
| 关闭窗口行为 | `advanced_settings_group.dart:24-37` | **无** | Flutter 本地 `closeToTray` | **MOCK**（同上） |
| 代理设置 | `advanced_settings_group.dart:51-56`（永久禁用）/ `:58-73`（占位文案） | **无** | — | **MISSING** |

**统计（33 项）**：`FULL` 14 · `PARTIAL` 5 · `MOCK` 6 · `MISSING` 8
⇒ 纯闭环率 = **14/33 ≈ 42%**；核心体验加权后 ≈ **56%**。

---

## 3. API 覆盖情况

### 3.1 端点清单（后端**全部** HTTP 面）

| 方法 | 路径 | handler | 数据来源 | Flutter 调用 |
|---|---|---|---|---|
| GET | `/api/` | `server.py:417-421`（不在 `ROUTE_TABLE`） | 自述 `name`/`prefix`/`endpoints`。**不含 `contract_version`** | ✅ `api_client.dart:116` |
| GET | `/api/status` | `routes/status.py:51` | `collect_status`：`state.json` + `campus.db` + `watch_status` + `autostart_status`；`deep=1` 另调 `health.diagnose` / `probe.portal_state` / `ocr_status` | ✅ `:30`（含 `measureLatency` `:39`） |
| POST | `/api/login` | `routes/login.py:37` | `login_manager.login:57` / `ensure_login:66` → **门户真实认证** | ✅ `real_connection_service.dart:52` |
| GET | `/api/logs` | `routes/logs.py:23` | 读 `autologin.log` / `service.log` 文件 | ✅ `real_log_service.dart:55` |
| GET | `/api/config` | `routes/config.py:36` | `settings_explain` + `credentials_status` | ✅ `real_backend_config_service.dart:26` |
| GET | `/api/history` | `routes/history.py:23` | `campus.db` events 表 | ✅ `real_history_service.dart:51,84` |

### 3.2 三类问题排查结果

| 问题类型 | 结论 | 证据 |
|---|---|---|
| ① UI 调用**不存在**的 API | **0 条** ✅ | UI 实发 5 条业务路径，全部在后端 `EXPECTED_ROUTES` 白名单内（`api_unit.py:56-60`）。Disconnect 按钮**刻意不调**不存在的路径，而是依 `disconnectSupported` 置灰 |
| ② API 存在但返回 **mock** 数据 | **0 条** ✅ | 6 个端点全部读真实来源；浅探测下的 `unknown`/`未测`/`online=null` 是**如实标注**（`status_manager.py:121-128,158-159`） |
| ③ Backend **已有能力但未暴露** | **11 条** ⚠️ | 见下表 |

### 3.3 已有能力但 HTTP 不可达（闭环的最大缺口）

| # | 能力 | 函数位置 | 现状 |
|---|---|---|---|
| 1 | 网络体检五项（WiFi/SSID/IP/DNS/HTTPS） | `network/health.py:185 diagnose` | 仅经 `status?deep=1` **间接**；CLI 有 `--net-health` |
| 2 | **清空日志** | `core/logio.py clear_logs` | 无端点（UI「清空」只清本地视图） |
| 3 | **守望启停** | `service/watch.py:54 do_watch`；`cli/main.py:105 cmd_watch_stop` | **无 HTTP 入口**（`watch_status` 只读可达） |
| 4 | 连接状态机 phase | `application/watch_manager.py:310`；`constants.py:239-248` | 仅 phase 只读可达 |
| 5 | 引导式登录（弹浏览器） | `portal/login.py prompt_manual_login` | 无端点 |
| 6 | OCR 识别 | `captcha.py:336 ocr_captcha` | 状态可达；**识别不可达** |
| 7 | **凭据清除** | `database/purge.py:87` | **契约禁止暴露**（`contract.py:1200-1217`），走 CLI（有意设计） |
| 8 | **开机自启写入** | `service/servicectl.py:515 install` / `:653 uninstall` | 无端点（需管理员；受 `service.enabled` 闸 `:529`）；只有 `autostart_status:379` 只读可达 |
| 9 | 在线探测 / 门户解析 | `probe.py:240 check_online` / `:263 resolve_portal` | 仅被 status/login 内部调用 |
| 10 | 服务状态子结构 | `autostart_status` 返回 `{mode, ok, text, service, task}`（`servicectl.py:437`） | API 只外露 `mode/ok/text`，`service`/`task` 子字典**不外露** |
| 11 | **耗时测量**（已有但被丢弃） | `probe.py:93 elapsed_ms`（`as_pair():105-114` 丢弃）；`watch_manager.py:177,210 time.monotonic`（仅日志）；`live_verify.py:98-108`（仅 evidence） | **无任何耗时进入 API 或 state.json** |

### 3.4 契约门禁现状（改动的硬边界）

- `API_CONTRACT_VERSION = 1`（`contract.py:650`）；`contract.py:636-655` 规定：**追加**字段（带默认值）不需升版本；**删/改字段名/类型/语义** = 破坏性变更，必须升版本。
- `contract_check` 在 `static_audit.py:1195-1217` 被调用，失败即 rc=1。断言包括：端点清单 ↔ `ROUTE_TABLE` **等值**（`contract_check.py:252-259`）、五组 DTO **逐字段 + 反向"多键报红"**（`:99-223`）、错误码封闭（`:277-306`）、`API_BASE_HOST`/`API_PATH_PREFIX` 常量对齐（`:271-275`）。
- `api_unit.py:148-173`：`api/` **不得** import `portal`/`database`/`network`。
- `api_unit.py:500-502`：断言**不存在** `POST /api/config`。
- ⚠️ **缺口**：`ApiContract.contract_version()`（`contract.py:1143`）声明了版本，但 `GET /api/` 自述体**不返回它**（`server.py:418-420`）→ 契约声明与实现不一致。

---

## 4. 双真源问题

### 4.1 设置：**不是两个真源，是"写方与读方完全不重叠"**

| 侧 | 落盘位置 | 证据 |
|---|---|---|
| Flutter | `%APPDATA%\CampusLink\settings.json` | 目录名 `file_settings_repository.dart:20`、文件名 `:21`、路径拼接 `:37`（`APPDATA` 读自 `:36`） |
| Backend | `data/config.json` 的 `settings` 节 | `core/settings.py:180-212` |

**Flutter 本地键全清单（`toJson()` 真实写出的键）**：

| 键 | 类型 | 默认 | 定义 | 后端是否读 |
|---|---|---|---|---|
| `settingsVersion` | int | 1 | `app_settings.dart:90,165` | ❌ |
| `closeToTray` | bool | true | `:95,188` | ❌ |
| `nickname` | String | `''` | `:98,190` | ❌ |
| `textContrast` | double | 0.22 | `:101,190` | ❌ |
| **`account`** | String | `''` | `:104,191` | ❌（凭据的另一份真源，见 §4.2） |
| **`school`** | String | `''` | `:105,191` | ❌ |
| **`autoLogin`** | bool | false | `:106,193` | ❌ |
| **`connection.autoStart`** | bool | false | `connection_config.dart:14,55` | ❌ |
| **`connection.autoConnect`** | bool | false | `:15,56` | ❌ |
| **`connection.retryOnFail`** | bool | true | `:16,58` | ❌ |
| **`connection.checkIntervalSec`** | int | 10 | `:17,58` | ❌（后端另有 `watch.interval`） |
| **`connection.saveLogs`** | bool | true | `:18,59` | ❌ |
| **`connection.mode`** | String | `'auto'` | `:19,47,60-65` | ❌ |
| `background.imagePath` / `isAsset` / `alignmentX` / `alignmentY` / `scale` / `overlayOpacity` / `enabled` / `autoFocus` | — | — | `app_settings.dart:41-48,51-60,67-74` | ❌ |

**Backend 真正会读的只有 5 项**（`core/settings.py:108-119`）：`portal.url` / `watch.interval` / `log.level` / `database.path` / `service.enabled`。
- 读取语义：**嵌套与扁平都认**（`settings.py:200-207` 按 `k.name.split(".")` 下钻；`:209-211` 取扁平键）。
- 兑现情况：`watch.interval` → `cli/main.py:487`；`portal.url` → `probe.py:285`；`log.level` → `settings.py:434`；`database.path` → `sqlite_store.py:114`；`service.enabled` → `servicectl.py:529`（**仅安装时读**）。

### 4.2 凭据：**三处真源**（比任务描述更严重）

| # | 位置 | 内容 | 证据 |
|---|---|---|---|
| 1 | Windows 凭据管理器 | `loginTarget = 'CampusLink/login'` | `core/services/credential_store.dart:17,22`；实现 `data/services/windows_credential_store.dart` |
| 2 | `%APPDATA%\CampusLink\settings.json` | `account` / `school` | `app_settings.dart:104-105,191` |
| 3 | `data/config.json` | `username` / `password_dpapi`(+`_machine`) | `database/config.py:126,140-153` |

⇒ 后端认证用的是 #3；#1/#2 是 Flutter 自留。**同一个账号存在三份**，且没有任何同步机制。

### 4.3 关键事实：`data/config.json` 的 `settings` 节点**根本没有写入方**

`save_conf` 在生产代码里**只有 3 个调用点**：

| 调用点 | 写什么 |
|---|---|
| `cli/main.py:100` | `cmd_set_password`：`username` + `password_dpapi` |
| `service/servicectl.py:467` | 建立机器作用域密文：加 `password_dpapi_machine` |
| `service/servicectl.py:482` | 撤销机器作用域：删 `password_dpapi_machine` |

⇒ **没有任何代码写 `settings` 节点，也没有任何代码写 `source_ip`**（全仓无 `conf["source_ip"] =` 赋值）。
⇒ 结论：五个后端设置项在实践中**只能靠 CLI 参数 / 环境变量 / 手工编辑 `config.json`** 生效。
⇒ `api/routes/config.py:22` 的注释也印证这是**有意的只读设计**（"写它需要走 `save_conf()`（原子写 + 备份 + DPAPI 处理）"）。

### 4.4 影响范围（P0-A 的直接后果）

| 现象 | 后果 |
|---|---|
| 用户在 UI 打开 Auto Connect | 只改本地 json，**后端守望行为不变** |
| 用户拖动检测间隔 | 只改 `checkIntervalSec`（UI 轮询用），**后端 `watch.interval` 不变** |
| 用户以为改了"设置" | 后端 `/api/config` 仍显示原值 → **UI 与后端的"设置"是两个世界** |

---

## 5. 状态归属问题

### 5.1 权威归属总表

| 状态项 | 当前权威 | 是否应为后端唯一权威 | 依据 |
|---|---|---|---|
| 是否在线 / 认证结果 / 次数 | ✅ 后端（`state.json`） | 是（已是） | `store.py:411-420` |
| 网络身份（SSID/IP/网关） | ✅ 后端 | 是（已是） | `store.py:445`；`status_manager.py:131-133` |
| 历史台账 | ✅ 后端（`campus.db`） | 是（已是） | `history_manager.py:40` |
| 日志 | ✅ 后端（文件） | 是（已是） | `log_manager.py:148` |
| **latency** | ❌ **Flutter 客户端** | **应是后端**（且后端已有测量可复用，见 5.2） | `api_client.dart:170-177` |
| **最近连接时间** | ⚠️ **双重写**：Flutter 先写本地 `DateTime.now()`，随后被后端值覆盖 | 应是后端 | 写 `app_controller.dart:583,647`；覆盖 `:970-971` |
| **session history** | ❌ **Flutter 内存**（50 条，不持久化） | 应是后端（并入 `events` 或 `state.history`） | `app_controller.dart:388-392,1183-1189` |
| **用户设置** | ❌ **两侧各一份，互不通** | **分而治之**：后端生效类归后端；外观类留本地（需契约写明） | §4.1 |
| 凭据 | ⚠️ 三处 | 认证口径必须是后端 `config.json`；UI 本地副本应删 | §4.2 |

### 5.2 latency 的特殊结论：**后端已经有测量，只是被丢掉了**

| 位置 | 测了什么 | 去向 |
|---|---|---|
| `portal/probe.py:93` 字段 `elapsed_ms`（算于 `:215,233`） | 探针收口耗时 | **仅日志**；`as_pair():105-114` **显式丢弃它** → `check_online:261-262` 不返回 → 不进 `/api/status` |
| `application/watch_manager.py:177,210` `time.monotonic`（`spent` 算于 `:220-222`） | 一次认证真实耗时 | **仅日志** `:300-302`；未写 state |
| `application/live_verify.py:98-108,358` | 验收各环节耗时 | 只写 `evidence/live-verify.json/.txt` |

⇒ 这两条重要含义：
1. **"后端提供 latency"不需要新增加计时能力**，只需要把已有的 `elapsed_ms` / `spent` 接出来（`as_pair()` 目前主动丢弃）——属于"接通"而非"新建"。
2. 但要区分两种语义：UI 现在展示的是**HTTP 往返延迟**（客户端↔后端），而 `elapsed_ms` 是**门户探测耗时**。二者不是同一个量。**契约里必须写清是哪一个**，否则就是换了个地方继续歧义。

### 5.3 `online` 的一个易被忽略的事实

`online` **不落盘**、每次实时算（`status_manager.py:118`）。所以"Backend 成为唯一状态来源"并不意味着"所有状态都要持久化"——`online` 属于**实时派生值**，客户端不得自行缓存为权威。当前 Flutter 的做法基本正确（浅探测 `online==null` 时保持原值不乱跳，`app_controller.dart:939-979`），但**没有任何契约条文禁止它自己推断**，这属于契约缺口。

---

## 6. 耦合点

### 6.1 路径耦合（穷尽 8 处，全部硬编码）

| # | 文件:行 | 路径 | 方法 |
|---|---|---|---|
| 1 | `api_client.dart:116` | `GET /api/` | `_handshakeFor` |
| 2 | `real_backend_status_service.dart:30` | `GET /api/status` | `fetchStatus` |
| 3 | `real_backend_status_service.dart:39` | `GET /api/status` | `measureLatency` |
| 4 | `real_connection_service.dart:52` | `POST /api/login` | `login` |
| 5 | `real_log_service.dart:55` | `GET /api/logs` | `refresh` |
| 6 | `real_backend_config_service.dart:26` | `GET /api/config` | `fetchConfig` |
| 7 | `real_history_service.dart:51` | `GET /api/history` | `refresh` |
| 8 | `real_history_service.dart:84` | `GET /api/history` | `loadMore` |

- `api_endpoints.dart` **不含任何请求路径**（它是"地址发现器"：动态端口 + `/api/` 前缀规范化断言 `:352,355`）⇒ **路径常量没有单一出处**，这正是耦合点。
- 全 `lib/` 无其它 HTTP 路径字面量（已穷尽）。

### 6.2 DTO 解析的契约脆弱性

- `json_reader.dart` 提供 `readMap:17` / `readList:24` / `readString:33` / `readBool:48` / `readBoolOrNull:66` / `readInt:77` / `readStringList:88` / `readDynamic:100`。
- **缺键 / 类型不符 → 抛 `ApiContractError`**（`:20,26,38,43,53,57,70,81,92`），不静默兜底 —— 这点是**优点**（漂移会立刻炸）。
- 但：`allowNull:true` 降级为空串 `''` / `false`（`:36,52`）；`readDynamic` **无校验**（`:100`，用于 `config_dto.dart:64`）；枚举词按自由 String 读、**未知词透传**（`status_dto.dart:144-146`、`history_dto.dart:30-32`）。
- **无 JSON Schema、无版本校验**：两侧的字段清单是**两份人工同步的列表**（后端 `contract.py` 的 DTO 常量 vs Flutter 的 5 个 DTO 文件）。
- 后端契约的"多键报红"断言（`contract_check.py:99-223`）只保护**后端**不许多发字段；Flutter 侧没有任何等价保护。

### 6.3 契约层现状（一个反直觉的发现）

- `src/ui/contract.py` 有两套 Protocol：`Backend`（**实测 17 方法**，`contract.py:347-477`，进程内）与 `ApiContract`（**实测 7 方法，而代码注释写"6 方法"**，`:1121-1179`，跨进程）。
- **两套在 Python 侧都没有生产调用方**：`src/ui/` 只有 `contract.py` + `__init__.py`，无界面实现；`from ui import contract` 只出现在文档字符串（`contract.py:19`）。
- 真正消费它们的是：门禁（`static_audit.py:327-341` 逐方法核对可调用性；`contract_check.py:261-268` 校验 DTO 名可解析）与 `selftest.py:287`（经门面调 `set_manual_tag`）。
- `ApiContract` 的**实际实现方就是库外的 Flutter 前端**——也就是说：**契约层已经存在，但只在 Python 侧被门禁校验，跨进程那一半靠人工对齐。**

### 6.4 协议外耦合（HTTP 之外的隐式依赖）

| 耦合 | 证据 | 换后端/Rust 时的代价 |
|---|---|---|
| 凭据清除走**子进程 CLI** | `real_credential_purge_service.dart:104-116`（argv `--purge-credentials --yes --keep-events`） | 高：依赖 Python 解释器与 CLI 语义 |
| 后端**发现文件**（端口/pid） | `api_discovery_diagnosis.dart`；后端 `api_discovery_path()`（`contract.py:469`） | 中：需保持一致的 json 形状 |
| Flutter 自己写 `%APPDATA%\CampusLink\settings.json` | `file_settings_repository.dart:37` | 中：与后端 `data/` 是两棵树 |
| Windows 凭据管理器 | `credential_store.dart:22 loginTarget='CampusLink/login'` | 低（原生平台能力） |
| 握手依赖 `name` + `prefix` 字段 | `api_client.dart:105-136` | 低，但需写进契约 |

### 6.5 Contract Layer 方案（建议，非本轮实施）

```
contracts/                      ← 单一真源：由后端 contract.py 派生（它已是门禁真相）
  status.schema.json            # STATUS_DTO_PATHS + NETWORK/PORTAL/WATCH/SERVICE/HEALTH/META
  logs.schema.json              # LOGS_DTO_FIELDS + level 封闭词表
  history.schema.json           # HISTORY_DTO_FIELDS（items 恰好 8 键）
  config.schema.json            # CONFIG_DTO_FIELDS（items 恒 5）+ credentials
  connection.schema.json        # LOGIN_RESPONSE_PATHS
  meta.schema.json              # /api/ 自述（name/prefix/endpoints/**contract_version**）
```

- Flutter 侧**生成**路径常量 + 字段名常量（消除 §6.1 的 8 处硬编码），并用标准库脚本生成，**不引入重型代码生成依赖**（Flutter 依赖只有 `provider`/`window_manager`/`tray_manager`，务必保持轻）。
- debug 构建下对每个响应做 schema 校验 → **字段漂移立刻报错**，而不是靠人工对表。
- 收益：未来 Python → Rust，Flutter 只需改"发现逻辑 + base URL"，DTO 与字段名不动。

---

## 7. 优化优先级

> 每项按用户要求的六要素写：**当前问题 → 影响范围 →（方案在 §8）**。**本轮不实施，等确认。**

### P0（影响核心体验 / 违反"UI 展示必须有真实能力"）

| # | 当前问题 | 影响范围 | 风险点 |
|---|---|---|---|
| **P0-A** | **设置双真源**：Flutter 侧 20 个键写 `%APPDATA%\CampusLink\settings.json`；后端 5 个键读 `data/config.json` 的 `settings` 节，而 §4.3 证明**无人写该节点**。UI 改设置 = 后端不知道 | 所有"设置"类功能；`/api/config` 显示值恒为 CLI/env/手工值 | ⚠️ **撞 G5 安全门**（加写端点前必须先做安全评估） |
| **P0-B** | **4 个假功能**：Auto Start / Retry / Connection Mode 三项 UI 禁用且**无任何写路径**；Auto Connect 可点但只写本地 | 用户对产品的信任；"设置页看起来能配，实际不生效" | 后端**有** autostart 写入能力但需管理员（`servicectl.install:515`，`is_admin()` 校验 `:534`）→ 权限与失败回显设计 |
| **P0-C** | **检测间隔两套参数**：UI `connection.checkIntervalSec`（`connection_config.dart:17`，消费于 `app_controller.dart:810-813`）vs 后端 `watch.interval`（`cli/main.py:487`）。**改一个不影响另一个** | 用户改了间隔"没效果" | 合并键名会动到后端 settings 语义 → 需契约同步 |
| **P0-D** | **Disconnect 无后端能力**：门户层无 logout（`portal/login.py` 只有认证）；UI 依 `disconnectSupported` 置灰 | 连接页有一个不可用的主要动作 | ⚠️ 若走"停守望"路线，必然触碰**冻结区**（`watch_manager.py` / `service/watch.py`） |
| **P0-E** | **清空日志不清后端**：UI 只清本地视图（`real_log_service.dart:84-92`），后端 `clear_logs` 能力未暴露 | 用户以为清了、实际没清 → 行为可预期性 | 属"写"操作，同受 G5 安全门与"仅 login 是写入口"的现状约束 |

### P1（重要，补齐后闭环明显提升）

| # | 当前问题 | 影响范围 |
|---|---|---|
| P1-A | 日志过滤在前端内存做（`log_filter_chips.dart:26-45`、`log_search_bar.dart:58-77`），后端只认 `lines`/`which`（`logs.py:36-40`） | 日志页在大文件下无服务端分页/时间过滤 |
| P1-B | 历史算不出连接起止/时长（events 无 `session_id`/`started_at`/`ended_at`，唯一键 `(ts,result)` `sqlite_store.py:80-81`，同秒同结果会合并） | 历史页永远只能展示"某次结果快照" |
| P1-C | **latency 客户端自造**（`api_client.dart:170-177`），而后端已有 `elapsed_ms` 却丢弃（`probe.py:105-114`） | 两个页面的延迟值非后端权威；且语义（HTTP 往返 vs 门户探测）未定义 |
| P1-D | **session history 留在内存**（`app_controller.dart:388-392`，50 条不持久化） | 重启即丢；与后端 `events` 台账/A `state.history` 形成第二份流水 |
| P1-E | `GET /api/` 自述**不返回 `contract_version`**，但 `ApiContract.contract_version()` 声明了它（`contract.py:1143`） | UI 无法做版本协商；契约声明与实现不一致 |
| P1-F | 最近连接时间**先写本地再被覆盖**（`app_controller.dart:583,647` → `:970-971`） | 短暂的双真源窗口 |

### P2（体验优化）

| # | 当前问题 |
|---|---|
| P2-A | Devices 页 IPv6 / DNS 服务器 / MAC / 网卡型号恒"暂未获取"（后端**无能力**，非未暴露）→ 需新增 `GetAdaptersAddresses`（ctypes，标准库，**不需要管理员**） |
| P2-B | 公网 IP 恒 `'Not available'`（`devices_page.dart:97-100` 传 `null`） |
| P2-C | 代理设置永久禁用 + "高级网络"占位文案（`advanced_settings_group.dart:51-73`） |
| P2-D | 「修改凭据」`Not supported`（`credential_status_group.dart:72-76`） |
| P2-E | `contracts/` schema 层 + 生成脚本（§6.5） |
| P2-F | 外观设置"有意不回后端"未写入契约 → 后人容易误判为缺失 |
| P2-G | 凭据三处真源（§4.2）：UI 本地 `account`/`school` 与 Windows 凭据库应明确职责或删除 |

---

## 8. 推荐实施路线

> **原则**：Backend 能力优先 → UI 随后接入；**每一步都先走"问题 → 影响 → 方案 → 文件 → 风险 → 等确认"**，不合并提交、不顺手改。
> 后端每步跑 `gate.py --full`（当前 12/12）；Flutter 侧各自提交。

### 8.1 阶段划分

| 阶段 | 目标 | 主要文件 | 验收 | 风险 / 前置 |
|---|---|---|---|---|
| **0（非代码）** | **过 G5 安全门**：设置写端点的威胁模型（谁能调 / 凭据能否经此泄漏 / 回环与 `check_origin` 边界 / 失败回滚 / 是否保留写审计） | 结论落 `docs/` | — | **未过则 P0-A 不开始** |
| **1** | **日志服务端过滤**（`level`/`since`/`until`/`offset`，全部可选、缺省行为不变）+ 把 `read_log_tail` 的"整文件读入"改成**尾部反向读** | `src/api/routes/logs.py`、`src/application/log_manager.py`、`src/ui/contract.py` | `gate.py --full` + 新增过滤用例 | 低。**纯追加参数、不动 DTO 形状**，不碰契约版本 |
| **2** | **`contract_version` 接通**：`GET /api/` 自述体补该字段；Flutter 握手时校验 | `src/api/server.py`、`src/ui/contract.py`、Flutter `api_client.dart` | 握手用例 + 契约断言 | 低。属追加字段 |
| **3** | **latency 归属定案**：二选一 ——（a）后端把已有 `elapsed_ms` 接出为 `network.probe_ms`；（b）契约明文规定"latency 由客户端测算"。**必须先定语义** | （a）`src/application/status_manager.py` + `portal/probe.py`（去掉 `as_pair()` 的丢弃）；（b）仅契约 | 语义对齐 + 契约字段 | ⚠️ `probe.py` 属探测路径，改动要极小；**先定案再动** |
| **4** | **设置写通路**（P0-A）——**仅在阶段 0 通过后** | `src/application/settings_manager.py`（新）、`src/api/routes/settings.py`（新）、`src/api/router.py`、`src/ui/contract.py`、`tests/harness/{contract_check,api_unit,settings_unit}.py` | 端到端：UI 改 → 读 `/api/config` 复核 | ⚠️ 撞 `api_unit.py:500-502` 的既有断言（须**有意修改并说明**）；⚠️ 键名合并动后端语义 |
| **5** | **UI 接线**：Auto Connect / 检测间隔先接；Auto Start 单独一步（**需管理员 + 失败如实回显**） | Flutter `real_settings_service.dart`（新）、`connection_settings_group.dart`、`network_settings_group.dart`、`app_controller.dart`、`file_settings_repository.dart`（迁移策略） | Flutter `test/` + 与后端对拍 | 中。**必须处理已有本地 json 的迁移**，否则老用户设置丢失 |
| **6** | **Disconnect 定案**：A 逆向 logout / B 语义降级为"停止自动重连" / C 移除按钮。选 B 需先决定**是否解冻** `watch_manager.py`+`service/watch.py`；**无论选哪条都不许返回假成功** | 视方案而定 | 真实网络验证 | 🔴 **最高风险**：碰冻结区 |
| **7** | **Contract Layer**（§6.5）：`contracts/*.schema.json` + 生成脚本 + Flutter debug 期校验 | 双侧 | 漂移能被自动检出 | 低-中。注意保持 Flutter 依赖轻量 |
| **8** | P1-B（历史会话字段，**需升 `API_CONTRACT_VERSION`**）、P2-A（`adapters.py`）等 | 视范围 | 各自门禁 | ⚠️ 升版本 = 破坏性变更，独立立项 |

### 8.2 提交序列（建议，向后兼容优先）

```
① backend  logs: server-side level/since/until/offset + tail reverse read
② flutter  logs: push filters down to backend
③ backend  api: expose contract_version in GET /api/
④ flutter  api: negotiate contract_version at handshake
⑤ backend  api: expose probe latency as network.probe_ms        (待阶段 3 定案)
⑥ [安全评估通过后] backend  settings: add GET/POST /api/settings via application/settings_manager
⑦ flutter  settings: wire Auto Connect + check interval, migrate local json
⑧ [单独一步] flutter  settings: wire Auto Start (+ admin prompt & honest failure)
⑨ [拍板后]  disconnect: 方案 A / B / C
⑩ contracts/  schema layer + validators
```

**为什么把日志排在第一位**：它是**唯一同时满足**"零契约破坏、零新端点在写面上、且能让 UI 立刻看到真实效果"的项目，用来先跑通"两侧协作 + 门禁"的流程，再动高风险项。

### 8.3 风险与前置

| 类别 | 具体项 |
|---|---|
| **必须真实校园网才能验** | `online` / `portal` / `campus_connected` / 真实认证（`POST /api/login`）/ DNS·HTTPS 体检 / 任何 latency 的真实数值 |
| **本地可完整模拟** | 日志过滤与分页 · 设置读写往返 · history 分页 · 契约与 DTO 一致性 · 自述握手 · `gateway` 展示 |
| **涉及 Windows 权限** | **Auto Start 写入**（`servicectl.install/uninstall`，`is_admin()` 校验 `:534,655`；受 `service.enabled` 闸 `:529`）· 服务安装卸载（UAC）· 凭据清除（子进程 CLI） |
| **不涉及权限** | `GetAdaptersAddresses`（P2-A，纯 ctypes） |
| **契约破坏风险** | history 加字段（须升 `API_CONTRACT_VERSION`）· 放开写端点（撞 `api_unit.py:500-502`）· `logs` DTO 形状（`LOGS_DTO_FIELDS` 有反向"多键报红"） |
| **冻结区风险** | `application/watch_manager.py`（R2 未定位）· `service/watch.py`（最重的一层）→ 只有"Disconnect = 停守望"会碰到 |
| **双仓协作风险** | 两侧独立 git 仓，靠 `contract.py` + 门禁人工对齐 → 建议阶段 1–4 期间两侧**同步升级**，避免 UI 先行使旧后端连不上 |
| **"假成功"风险** | `disconnect`、`device/network` 空字段、Auto Start 无权限时 —— **宁可显示"暂不支持"，也不返回 200 却什么都不做** |

### 8.4 需你拍板的 4 件事（阻塞实施）

1. **Disconnect** 走 A（逆向 logout）/ B（语义降级为"停止自动重连"）/ C（移除按钮）？
   —— 选 B 还要额外决定**是否解冻** `watch_manager.py` / `service/watch.py`。
2. **`API_CONTRACT_VERSION` 能否升**？不能升则 P1-B（历史起止/时长）**无法实现**。
3. **写路径是否放开**（设置 / 清空日志）？需 ①过 G5 安全评估 ②有意修改 `api_unit.py:500-502` 的既有断言。
4. **UI 验收方式怎么建**（§0.3 前置③）？否则 UI 侧始终"改了没证据"，与后端 `gate.py`（12 步 / 511 例 / 28 断言）的严谨度不对等。

---

## 9. 结论

1. **架构是健康的，契约没有漂移**：UI 未调用任何不存在的端点（0 条），后端未返回 mock 数据（0 条）。
2. **闭环缺口集中在三处**：① 11 项后端能力只差 HTTP 出口；② 设置/凭据**四处真源**（Flutter json / 后端 json / Windows 凭据库 / 内存）；③ UI 自养 3 项业务真值（latency、session history、最近连接时间）。
3. **一个反直觉事实**：后端的 `data/config.json` 的 `settings` 节点**没有任何写入方**（`save_conf` 全仓仅 3 个调用点，都不写它）—— 所以 P0-A 不是"把 A 改成 B"，而是"**从零建立设置的写通路**"，且**被 G5 安全门挡在前面**。
4. **latency 不需要新造能力**：`probe.py:93 elapsed_ms` 已算出来却被 `as_pair():105-114` 主动丢弃 —— 属"接通"，但**必须先定清语义**（HTTP 往返 ≠ 门户探测耗时）。
5. **本轮未修改任何代码**，未创建提交。
