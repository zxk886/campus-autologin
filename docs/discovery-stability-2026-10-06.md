# CAMPUS LINK · BACKEND DISCOVERY STABILITY REPORT

- **日期**：2026-10-06
- **后端基线**：`96ae89c`（含 `33f4cbd` / `61839b9` / `2b508b4` / `24e6c4e` 之后的发布链）
- **UI 基线**：`b7adc83` / `ae7574a`（`D:\campus-autologin\ui 1\campus_net_flutter`）
- **本轮性质**：**只读定位 → 100+ 次可重复复现 → 最小修复 → 稳定性回归**
- **证据目录**：`evidence/discovery-stability-baseline/`（修复前）·
  `evidence/discovery-stability-after/`（修复后）

## 冻结清单遵守情况

**未改动**：`login_manager.py` · `watch_manager.py` · `domain/*` · `portal/*` ·
OCR 算法 · retry/backoff policy · health cadence · `WATCH_INTERVAL` ·
`next_attempt_at` · `/api/*` 契约（`API_CONTRACT_VERSION` 仍为 1，5 个端点不变）·
Windows 凭据管理器 · DPAPI · 凭据清除语义 · CORS · `Origin` / `Sec-Fetch-Site`。
**未做**：Rust / IPC / Named Pipe / WebSocket 重写、API 重设计。

新增的 UI 侧「启动窗口」是**独立新增**的有界短重试（≤2.2 s），
**没有动** 15/30/60 秒退避策略（它仍然管"启动之后"的重连节奏）。

---

## Architecture

```text
Windows 任务计划 / 守望
        │  --watch（自带 localhost API，后台 daemon 线程）
        ▼
   api/server.py::serve_forever
        │  ① ApiServer.start()      → ThreadingHTTPServer bind + listen
        │  ② claim_discovery(srv)   → write_json_atomic(data/api.json)
        │  ③ serve_forever 循环
        ▼
   <root>/data/api.json   {pid, port, started_at, address, prefix, auto_picked}
        │  （UI 只读；写者只有后端）
        ▼
   Flutter UI  ApiEndpointLocator.locate()
        │  候选：CAMPUS_LINK_API_URL → CAMPUS_AUTOLOGIN_ROOT
        │        → exe 目录 → 上一级
        ▼
   127.0.0.1:<动态端口>  +  GET /api/ 握手（name/prefix 校验）
```

关键事实（本轮实测确认，**不是假设**）：

| 事实 | 证据 |
|---|---|
| **顺序正确**：先 `bind/listen` 后发布 `api.json` | T1：20/20 次 `bind_done < write_enter ≤ api_json_visible`（`~41.6 ms < ~48.5 ms`，机器级纳秒埋点） |
| `api.json` 已经是**原子发布**（`tmp + fsync + os.replace`） | `core/atomic.py`；T2 撕裂 = 0 |
| 端口**动态分配**，重启必换 | S2：20/20 次 stale→new 端口不同；release_smoke 既有覆盖 |
| 后端 `--watch` **自带** API（生产形态有东西写 api.json） | `cli/main.py::_start_embedded_api`；S1/S6 实测 |
| `api.json` 由后端**独占**，UI 只读不删 | T2/§4 断言；`clear_discovery` 只清自己 pid 那份 |
| 根目录**不依赖 cwd** | S6：cwd=`C:\Windows\System32`、无 `CAMPUS_*` 环境变量，20/20 成功且 System32 无泄漏 |

---

## Root Cause

### RC-1（主因，已实测复现）Windows `os.replace` 的**共享冲突**，而 UI 读侧**零重试**

后端的发布动作是 `os.replace(tmp, api.json)`。Windows 的
`MoveFileEx(REPLACE_EXISTING)` 在替换进行的那一瞬间，会让**读方 open 被拒**
（`ERROR_ACCESS_DENIED / PermissionError(13)`）—— 这是对称的：
谁在读、谁在写，谁就吃到拒绝。

实测（T2，修复前，100 轮替换 + 无间隙读）：

```text
reads = 842    撕裂 = 0    读方被拒 = 3   (0.36%)
样本：PermissionError(13, 'Permission denied')
```

而 UI 侧当时是这样的：

```dart
// api_endpoints.dart（修复前）
raw = file.readAsStringSync();          // ← 一次 FileSystemException 就抛
→ ApiDiscoveryError → kind = backendUnavailable
→ 界面：Backend unavailable — 找不到后端地址……
→ 进入 15 秒退避（再失败 30 / 60）
```

**一次亚毫秒级的读写撞车 = 15 秒的"找不到后端"**，而且用户看到的是
"找不到后端地址"这种**指向完全错误**的文案。这就是"**有时候经常找不到
Backend**"的真身：窗口极短、概率不高、症状却像后端没装。

### RC-2（放大因子，已实测）所有故障被压成同一句话，且把"正在启动"说成"找不到"

`ApiDiscoveryError.kind` **恒为** `backendUnavailable`，且没有 D1..D8 细分：
"没装 / 路径不对 / 权限不够 / 文件被占用 / 正在启动 / 端口换了"在界面上
**长得一模一样**。用户无法判断"等一会儿"还是"去重装"。

### RC-3（已实测）启动竞态 + 旧退避 → 首屏必错、13.6 秒才恢复

后端从进程启动到 `api.json` 落地实测 **450–513 ms**（S1，20/20；
计划任务的解释器冷启动只会更慢）。UI 与后端同时开机时，
UI 的第 0 秒探测必然扑空：

```text
S4（真退避 0/15/30/60）：第 1 次 D2 → 第 2 次（+15 s）D8
恢复延迟 min/avg/max = 13563 / 13609 / 13696 ms
```

即：**用户开机后最长看到约 13.7 秒的"Backend unavailable"**，而这期间后端
其实早就好了。用户的主观感受就是"找不到后端"。

### RC-4（已实测）写侧共享冲突耗尽重试 → 嵌入 API **静默退出**，`api.json` 永不出现

`write_json_atomic` 自带 6 次 `PermissionError` 重试。在敌意读者下这不够：
Dart 侧同预算的压测里 **400 轮有 71 次耗尽**（8 次预算）、**400 轮有 2 次耗尽**
（24 次预算）。而 `claim_discovery` 一旦抛 `OSError`：

```text
claim_discovery → OSError → _start_embedded_api 的 except → 只留一行日志
→ 嵌入 API 线程退出 → api.json 永不出现 → 界面永远 Backend unavailable
```

### RC-5（已实测）只读 `data/` → 后端**静默死亡**，UI 只能看到误导性文案

T3（等价"手拷进 Program Files 但没跑安装程序"）：

```text
icacls 拒写 data/ → api.json 生成 = False
后端 rc = 3（退出）
UI 看到 = D2_API_JSON_NOT_FOUND（"找不到后端地址"）
真实原因 = 权限被拒 —— 修复前这条原因**任何地方都看不到**
```

### RC-6（已实测）旧 `api.json` 指向被**无关进程**占用的端口 → 后端永久拒绝启动

`claim_discovery` 的拒绕判据是"真实 bind 试探"。若陈旧文件里的端口被**别的
软件**复用占住，后端每次都判定"已有实例在跑" → **永久拒绝启动**，
`api.json` 永远停在那个别人的端口上。T4b 复现了这个形态。

### 次要项

- 第一个候选的 `api.json` 损坏会**直接放弃**整次发现，不再看后面的候选。
- 冗余：`ApiClient.handshake()`（DISCOVERED → CONNECTED 的握手）**存在但从未被调用**，
  生产路径把"文件存在"当成了"后端可用"。

---

## Reproduction

两批**同一套夹具、同一构建**的隔离 Release Smoke，每场景 20 次
（S1–S7 共 140 次迭代 + T1 20 + T2 100 轮 + T3 1 + T4 60 项）。

| 场景 | 修复前 | 修复后 |
|---|---|---|
| S1 Cold Start | 20/20 | 20/20 |
| S2 Warm Start（陈旧文件 + 残留 .tmp） | 20/20 | 20/20 |
| S3 Backend Restart（硬杀 A → B 换端口） | 16/20 ⚠ | **20/20** |
| S4 UI First（真退避 15/30/60） | 夹具缺陷未测 ⚠ | **20/20** |
| S5 Backend First | 20/20 | 20/20 |
| S6 Task Startup（cwd=System32、无环境变量） | 20/20 | 20/20 |
| S7 UI First（短启动窗口） | —（修复新增） | **20/20** |
| T1 时序（bind 必须先于发布） | 18/20 ⚠ | **20/20** |
| T2 原子读（100 轮并发） | 读方被拒 3/842 | 撕裂 0 · 重试读 0 失败 · 写 0 失败 |
| T3 只读 `data/` | 静默死 + 误导文案 | 仍会失败，但**原因可见** |
| T4 重复后端 / 发现文件所有权 | 4b2 形态**永久卡死** | **60/60** |

> ⚠ 标注的两处是**夹具自身缺陷**，不是产品失败，如实记录、不掩盖：
> ① S3 的 4 次"未就绪"来自 `dart run` 偶发空输出（沙箱资源竞争，与项目无关），
> 夹具加了空结果重试与记账后消失；② T1 的 2 次"违例"来自我最初的判据用了
> `write_done`（写线程自己回填的时间戳，可能晚于观察线程看到文件）——改用
> `write_enter` 后 20/20。

指标（口径：**只把"尝试时后端已就绪"的 attempt 计入分母**；S4/S7 在
`t_ready` 之前的等待属设计内，单独统计）：

| 指标 | 修复前 | 修复后 |
|---|---|---|
| Discovery success rate | 100.0% (111/111) | **100.0% (160/160)** |
| First-connect success rate | 95.0% (95/100) | **100.0% (100/100)** |
| Restart reconnect success rate | 80.0% (16/20) | **100.0% (20/20)** |
| UI-first recovery success rate | 未测（夹具缺陷） | **100.0% (20/20)** |
| UI-first 短窗口成功率 | — | **100.0% (20/20)** |
| Restart reconnect latency | 563 ms（min/max 532/613） | 568 ms（min/max 540/621） |
| UI-first latency（旧退避） | — | 13609 ms（min/max 13563/13696） |
| UI-first latency（启动窗口） | — | **241 ms（min/max 174/321）** |

---

## Failure Modes

修复前（同一批 attempt 的细分）：**D1–D7 一个都分不出来** —— 因为 UI 侧
根本没有这套码。修复后同一批 attempt 的分布：

| 码 | 含义 | 修复后出现次数 | 说明 |
|---|---|---|---|
| D1 ROOT_NOT_FOUND | 没有合法后端根目录 | 0 | 由 §2 自检覆盖 |
| D2 API_JSON_NOT_FOUND | 有根目录但没 api.json | 140 | **全部是 S4/S7 在 `t_ready` 之前的正常等待** |
| D3 API_JSON_READ_FAILED | 文件在但读不出来 | 0 | 读侧重试已吸收（裸读被拒 1–3 次/千次，属 OS 行为） |
| D4 API_JSON_INVALID | 内容不合法 | 0 | §3 自检覆盖（半截 JSON / 非回环 / 端口非法） |
| D5 STALE_DISCOVERY | 陈旧发现文件 | 0（S3 观察位在杀 A 后立即探到 D6） | §6 自检覆盖 |
| D6 ENDPOINT_UNREACHABLE | 端口连不上 | 20 | **S3 故意打向已死端口**的观察位 |
| D7 BACKEND_STARTING | 装了但 api.json 未发布 | 0 | §2 自检覆盖 |
| D8 API_READY | 发现 + 握手成功 | **160** | 100% |

| 失效模式 | 修复前速率 | 修复后 |
|---|---|---|
| `api.json` 缺失（后端未起） | 0（就绪态尝试里） | 0 |
| `api.json` 不合法 | 0 | 0 |
| **陈旧发现文件** | 存在形态（S2 stale 端口 20/20 被正确顶掉） | 0 误判 |
| **端点连不上** | 20/20 会报"找不到后端地址" | 20/20 报 D6（且能区分 D5） |
| **启动竞态** | **100% 复现**（0 ms 探测 vs 450 ms 发布） | 首屏静默等待，241 ms 内恢复 |
| **读侧共享冲突** | 3/842（0.36%）→ 15 s 卡顿 | 重试读 0 失败（35 万次读） |
| **写侧共享冲突耗尽** | 8 次预算下 71/400 耗尽 | 24 次预算 + 外层次退避；生产强度 0 失败 |
| **只读 data/** | api.json 永不生成 + 原因不可见 | 原因**显式写日志**（T3 抓到了原文） |
| **无关进程占旧端口** | 后端永久拒启 | 正向身份确认后照常启动（T4b2 20/20） |
| **重复后端** | 未测 | 0（T4a 20/20：拒绝 + 不改写发现文件 + 原实例仍在听） |

---

## Fix

### 后端（`campus-autologin`）

| # | 文件 | 改动 | 针对 |
|---|---|---|---|
| F1 | `src/api/server.py::claim_discovery` | 写发现文件加**3 层外层重试 + 0.15/0.30/0.45 s 退避**；失败时**先记 warn 日志**，再抛**带可操作原因的 OSError**（点明"data 目录不可写"与"被杀软/索引器占用"）。**拒绝路径不变**。 | RC-4 / RC-5 |
| F2 | `src/api/server.py::probe_api_identity`（新增） | 用 `GET /api/` 的**自述标识**做三态身份确认（`ours`/`other`/`unknown`）。只有**明确证明是别的服务**时才照常启动；`unknown` 一律保守拒绝 —— 既解开"被无关进程永久卡死"，又**不引入第二个本 API 的可能**。 | RC-6 |
| F3 | `src/api/server.py::API_SELF_NAME`（新增常量） | 把自述标识收敛成一处，与 UI 侧握手校验同一个值，两边不许分叉。 | 一致性 |

### UI（`campus_net_flutter`）

| # | 文件 | 改动 | 针对 |
|---|---|---|---|
| F4 | `lib/data/api/api_discovery_diagnosis.dart`（新增） | `DiscoveryStage`（D1..D8）+ `DiscoveryCandidate`（逐候选留痕）+ `DiscoveryDiagnosis`（一行可诊断文案 + 结构化 JSON）。纯逻辑零依赖。 | RC-2 |
| F5 | `lib/data/api/api_errors.dart` | `ApiDiscoveryError` / `ApiConnectionError` / **`ApiTimeoutError`** 携带 `stage`；`userMessage` 前缀 `[D7 BACKEND_STARTING]` 这类标签。`kind` **语义不变**（超时仍是 `timeout`）。 | RC-2 |
| F6 | `lib/data/api/api_endpoints.dart::locate` | ① 逐候选记录 `DiscoveryCandidate`（root / api.json 路径 / 存在性 / 可读 / mtime / pid / port / 详情）；② **一个候选坏了继续试后面的**；③ 全失败时按"候选目录像不像后端安装目录"给出 **D1 / D2 / D7**。 | RC-2 + 次要项 |
| F7 | `lib/data/api/api_endpoints.dart::parseDiscoveryFileAsync`（新增） | 读发现文件**有界重试**（0/15/35/70/120 ms，≈240 ms 上限）。写方原子 ⇒ 重试只会读到**完整的旧文件或完整的新文件**。同步版 `parseDiscoveryFile` 保留（无重试），两者共用 `_parseRaw`，判定完全一致。 | **RC-1（主因）** |
| F8 | `lib/data/api/api_client.dart::ensureConnected` | **DISCOVERED ≠ CONNECTED**：定位到 endpoint 后必须 `GET /api/` 握手并校验 `name`/`prefix`，才算连上。每次（重新）发现只握手一次（`_connected` 缓存），**不放大轮询成本**。`handshake()` 改为委托它（消灭第二条握手路径）。 | 次要项 |
| F9 | `lib/data/api/api_client.dart::_stageForConnectionFailure` | 用**发现文件 mtime vs 本实例创建时刻**（2 s 容差）区分 **D5 陈旧** 与 **D6 连不上**。**不探测进程存活**（要更高权限的 API，且 pid 会被复用）。 | RC-2 |
| F10 | `lib/data/services/real_backend_status_service.dart::fetchStatus` | 取状态**前先握手**。 | F8 接线 |
| F11 | `lib/presentation/controllers/app_controller.dart::startBackendSync` | 新增**启动窗口**（150/250/400/600/800 ms，累计 ≈2.2 s）内的**静默**短重试。窗口内失败**不写错误横幅、不排退避、不记日志**；窗口结束仍不行才走原来的 15/30/60。 | RC-3 |

**未采纳**（按任务书 §29，先证明机制本身是否不可靠）：换 IPC / Named Pipe /
WebSocket。证据显示 `api.json + localhost HTTP` 本身**没有问题**——
T1 顺序正确、T2 撕裂 0、动态端口发现 100%。问题全在
**竞态 / 原子性边界 / 陈旧态 / 路径权限 / 启动环境**这一类"边角"。

---

## Discovery Flow

```text
locate()
 ├─ CAMPUS_LINK_API_URL 有值 → 校验回环 + 端口 → endpoint
 └─ 逐个候选 root：
      ├─ 记录 DiscoveryCandidate（含 looksLikeBackend / mtime）
      ├─ api.json 不存在        → 记候选，继续
      ├─ parseDiscoveryFileAsync（带重试）成功 → endpoint（DISCOVERED）
      └─ D3/D4 失败             → 记候选 + 留 lastError，**继续下一个候选**
 全部失败 →
      roots 为空 / 都不存在        → D1 ROOT_NOT_FOUND
      都不像后端安装目录           → D2 API_JSON_NOT_FOUND
      有一个像后端安装目录         → D7 BACKEND_STARTING
      有文件但读不了 / 不合法      → D3 / D4（保留最精确的那个）

ensureConnected()   ← 生产 UI 的入口（fetchStatus 第一步）
 ├─ endpoint()                 DISCOVERED
 ├─ 已 _connected → 直接用
 └─ GET /api/ 握手 + 校验 name/prefix
      SocketException                → D6（或 D5，见下）
      TimeoutException               → D6 / D5（Windows 上拒连有时表现为不响应）
      200 但 name/prefix 不符         → D4
      通过                           → CONNECTED（_connected = true）
```

## Retry Flow

```text
读侧（F7，新增）
 0ms → open 失败？→ 15 → 35 → 70 → 120 ms 再试 → 仍失败才抛 D3
（只吸收"亚毫秒撞车"，不改任何重连策略）

写侧（F1，新增外层）
 write_json_atomic（内含 6 次 PermissionError 重试）
   失败 → warn 日志 → 退避 0.15s → 再来一轮（共 3 轮）→ 仍失败 → 抛带原因的 OSError

UI 重连（**未改**）
 成功：poll interval（用户设置，下限 10 s）
 失败：15 → 30 → 60 s 封顶
 启动窗口（新增，仅首屏）：150/250/400/600/800 ms，静默
```

## Recovery

| 形态 | 修复前 | 修复后 |
|---|---|---|
| 后端已在跑，UI 后起 | 100% | 100%（首探即 D8） |
| UI 先起，后端晚 1.5 s 起 | 首屏报错，**13.6 s** 后恢复 | 首屏静默，**241 ms**（174–321）后恢复 |
| 后端 A 被杀 → B 换端口 | 重新发现并连上（563 ms），但 A 的死端口那一次会报"找不到后端地址" | 同样 **568 ms** 连上；中间那次正确报 **D6**，并能与 **D5** 区分 |
| 陈旧 `api.json`（上次残留） | 会读到旧端口 → 报笼统错误 | 20/20 被新实例顶掉；若确属陈旧则明确报 **D5** |

## Windows / Program Files

- **安装器的 data 授权是存在的**（读 `scripts/installer/campus_link.iss` 确认）：
  安装时 `ForceDirectories({app}\data)` + `icacls "{app}\data" /grant *S-1-5-32-545:(OI)(CI)M /T /C /Q`，
  即程序目录只读、`data\` 对 Users 可写 —— 与"运行时只有 data 需要可写"的设计一致。
- **但这条 ACL 一旦缺失（手拷绿色目录 / 手工搬到 Program Files），后端就是静默死亡**：
  T3 用 `icacls /deny` 复现，实测 `api.json` 永不生成、后端 rc=3。
  修复后后端会把这句原话写进日志：
  > `无法写入端口发现文件 …（PermissionError(13)）。…常见原因：① data 目录不可写 ——
  > 手动拷进 Program Files 而没跑安装程序时 data 未授予 Users 修改权限；② …被占用。`
- **cwd 无关性已实测**（S6）：`cwd=C:\Windows\System32`、环境变量里**没有**
  `CAMPUS_AUTOLOGIN_ROOT` / `CAMPUS_LINK_API_URL`，`src/` 用副本 ⇒
  20/20 成功，`api.json` 落在**副本自己的** `data/` 下，**System32 无任何泄漏**。
  （`core/constants.py` 的 `BASE_DIR` 由 `__file__` 推导，与 cwd 无关。）
- 计划任务的**动作/工作目录/参数**：`schtasks /Create /TN CampusNet-AutoLogin
  /TR "\"<pyw>\" \"<app>\src\autologin.py\" --watch" /SC ONLOGON /F`
  —— 绝对路径 + 不依赖 cwd ⇒ 本轮的 cwd 无关性证据覆盖了它。

## Tests

新增（**全部可重复、隔离、不触发真实认证**）：

| 文件 | 内容 |
|---|---|
| `tests/discovery/backend_runner.py` | 隔离 root 里跑**真实** `serve_forever` + 纳秒级时序埋点（只在本进程内包 3 个名字，不改生产文件） |
| `tests/discovery/discovery_smoke.py` | 编排器：S1–S7 + T1–T4（`--n` 控制次数） |
| `tests/discovery/metrics.py` | 指标（四个成功率 + 延迟分布 + 直方图，固定分母口径） |
| `tests/discovery/README.md` | 用法 + 场景表 + 踩坑清单 |
| `<UI>/tool/discovery_probe.dart` | 用**真实** `ApiClient`/`ApiEndpointLocator` 驱动一次"发现→握手"，输出可诊断 JSON |
| `<UI>/tool/discovery_selftest.dart` | **25 项**纯 Dart 自检（D1–D8 判定 / 握手 / 只读 / 并发读×写） |
| `tests/harness/gate.py --discovery` | 把 discovery 套件接进验收网关（缺 UI 仓或 Dart SDK **报失败，不跳过**） |

一条命令：

```bash
.venv\Scripts\python.exe -B tests\harness\gate.py --full --discovery   # 后端 12 步 + discovery
.venv\Scripts\python.exe -B tests\discovery\discovery_smoke.py --backend <后端仓> --ui <UI 仓> --n 20
.venv\Scripts\python.exe -B tests\discovery\metrics.py evidence\discovery-stability-after
cd <UI 仓> && dart run tool/discovery_selftest.dart
```

## Regression

| 项 | 结果 |
|---|---|
| `gate.py --full` | **12/12 步通过**（`unit_core` 135 · `watch_unit` 46 · `db_unit` 96 · `service_unit` 67 · `health_unit` 34 · `static_audit` · `readonly_probe` 9 · `status_unit` 24 · `settings_unit` 52 · `live_verify_unit` 26 · **`api_unit` 79/79** · `atomic_repro`） |
| `/api/*` 契约 | 未变（`API_CONTRACT_VERSION = 1`，端点与字段一字未动；`api_unit` 79/79） |
| UI 自检 | **25/25 通过**（含并发 37 万次读 0 失败） |
| 性能 | 未做大回归（按任务书 §25）。仅记延迟：discovery ≈4 ms(命中) / 冷发布时间 450–513 ms / 重连 540–621 ms |

> ⚠ **未闭合项（必须说清）**：本沙箱**无法运行既有 Flutter widget 测试**
> （`test/*.dart`，`dart test` 缺 `package:test`，`flutter test` 受沙箱管道限制）。
> 我逐个文件核对了可能与本次改动交互的用例（`api_endpoints_test` /
> `api_client_test` / `real_services_test` / `devices_history_api_test` /
> `login_api_test` / `settings_*`），确认：
> ① `getJson`/`postJson` 的请求序列**未变**（`api_client_test` 里
> `expect(stub.paths, ['GET /api/'])` 仍成立 —— F8 的握手只挂在
> `fetchStatus` 上，不进 `getJson`）；
> ② 错误文案只**加前缀**，`startsWith('Backend unavailable')` 类断言仍成立；
> ③ 桩后端本来就实现了 `GET /api/`（`real_services_test` 的 `StubBackend`），
> 新增握手不会 404。
> **但这仍是"静态核对"而不是"跑过"** —— 请在能跑 `flutter test` 的环境复跑一次。

---

## Final Decision

```text
DISCOVERY_STABILITY_FIXED
```

对照任务书 §27 的验收目标：

| 目标 | 结果 |
|---|---|
| Cold startup discovery 100% | ✅ 20/20 |
| Backend-first discovery 100% | ✅ 20/20（S5）· 20/20（S6 计划任务环境） |
| UI-first recovery 100% | ✅ 20/20（旧退避）· 20/20（启动窗口，241 ms） |
| Backend restart reconnect 100% | ✅ 20/20（540–621 ms） |
| Dynamic port discovery 100% | ✅ 20/20（S2 stale→new 端口必换） |
| Atomic JSON read 100% | ✅ 撕裂 0 / 重试读 0 失败（Dart 侧 37 万次读 0 失败） |
| Stale endpoint recovery 100% | ✅ 20/20（S2）· D5/D6 可区分 |
| Duplicate Backend 0 | ✅ T4a 20/20 拒绝且不改写发现文件 |

**每一个修复前的失败都被解释**（不是靠加无限重试掩盖）：

| 观察到的失败 | 归因 |
|---|---|
| 读方被拒 3/842（T2） | Windows `os.replace` 共享冲突 + UI 读侧零重试（RC-1） |
| S3 4 次"未就绪" | **夹具**：`dart run` 偶发空输出（已加空结果重试） |
| T1 2 次"违例" | **夹具**：判据用了写线程回填的 `write_done`（已改 `write_enter`） |
| S4 未测 | **夹具**：`probe` 返回元组被当字典（已修） |
| 首屏 13.6 s 报错 | 启动竞态 + 旧退避策略（RC-3） |
| T3 api.json 永不生成 | data 目录权限（RC-5） |
| T4b2 永久卡死 | 拒绕判据分不清"自己人"与"无关进程"（RC-6） |

**残余风险 / 已知边界**（已尽力，但不假装没有）：

1. **D7 无法区分"正在启动"与"装了但从没起来"** —— 本仓刻意不做进程存活探测
   （需更高权限的 Windows API，且 pid 会被复用）。文案已如实写成
   "可能正在启动，也可能没在运行"。要彻底解决需要后端在校验期就留下一个
   **不依赖 API 就绪**的标记（例如进程启动即写 `data/watch.pid` 并让 UI 读它）。
2. **写侧在极端对抗压力下仍可能耗尽有界预算**（3 读者不间断读 + 400 轮替换：
   19/400）。该强度远超真实 UI（真 UI 每次发现才读一次），生产强度下 0 失败；
   但"有界重试"本身是概率性保障，不是证明。
3. **既有 Flutter 测试未能在本机执行**（见 Regression 的警告）。
4. **真正的校园网线上验证仍未做**（本机不在校园网）——与既有 P0 同因。
5. **计划任务仍指向已删除的 `autologin.py`**（既有 P0，未在本轮范围内）。
