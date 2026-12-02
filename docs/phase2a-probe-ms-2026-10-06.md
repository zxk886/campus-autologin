# Phase 2-A 状态真源收口

> **阶段**：ADR v1.1 §7 的 **Phase 2-A**（状态真源收口第一阶段）
> **依据**：`docs/ADR-v1.1.md` §7.5 Phase 2 / §5.2（latency 两口径）/ D-8
> **提交**：`57bc019`（后端仓）· **UI 仓本轮零改动**
> **性质**：把后端**已经算出来但被丢弃**的门户探测耗时，提升为**结构化业务状态**。
> **零破坏性变更**：`API_CONTRACT_VERSION` 仍为 **1**，无新增 endpoint，无字段删改。

---

## 目标

把 **portal probe 的 `elapsed_ms`** 暴露为 API 状态字段 **`network.probe_ms`**。

改前的事实（审计结论，逐处有据）：

| 事实 | 证据 |
|---|---|
| 值**已经存在** | `src/portal/probe.py:93` `ProbeEvidence.elapsed_ms: int = 0` |
| 值**算得出来** | `probe.py:179` `t0 = time.time()`（起探针线程**之前**）→ `:215` / `:233` `(time.time()-t0)*1000` |
| 但**在 status 路径上被丢掉** | 唯一生产调用者 `check_online()`（`probe.py:240`，`:261` 调 `collect_probe_evidence`）默认 `with_evidence=False` ⇒ 只回 `as_pair()` 的 `(bool, url)`；`portal_state`（`:288`）是**唯一探测发起者**也是**唯一丢弃点** |
| 于是 HTTP 上无从取值 | `/api/status` 的 `network` 段源自 `report["network"]`，其中无任何耗时字段 |

**这一段唯一的生产调用链**（审计基线 `53e28b6`）：

```text
collect_probe_evidence()  probe.py:149
  └── check_online()      probe.py:240        ← 唯一生产调用者
        ├── login_manager.py:79 / :139 / :191 / :243
        ├── live_verify.py:239 / :317
        ├── cli/main.py:559   ·  selftest.py:101 / :143
        └── probe.py:271     ← portal_state 内部（:288）
              └── status_manager.py:156     ← /api/status 深探测路径
```

---

## 数据流

```text
ProbeEvidence.elapsed_ms
    产生： portal/probe.py:215 / :233（int，毫秒；口径 B）
    边界： t0 = probe.py:179（起探针线程之前） → 收口
          含 DNS + TCP + TLS + HTTP 首包 + 收口等待（FAST/TOTAL deadline）
          不含 凭据解密、门户参数解析
        ↓
portal_state
    portal/probe.py:288
    改前： probe = check_online(source_ip)                    ← ★ 耗时在此被丢
    改后： _ev = check_online(source_ip, with_evidence=True)  ← 既有文档化逃生口
           probe = _ev.as_pair()                              ← 兼容层语义逐字不变
           probe_ms = int(_ev.elapsed_ms)
    返回： {state, text, portal_base, has_params, probe_ms}   ← 第 5 键为本次新增
        ↓
status_manager
    application/status_manager.py
    · _collect_auth()     先取 ps = portal_state(...)，再 return ps.get("probe_ms")
      （门户探测发生在 auth 侧，耗时归属 network 侧 ⇒ **返回值交出去，不跨段写**）
    · collect_status()    落位 report["network"]["probe_ms"]
      （它是唯一知道段结构的地方 ⇒ 保持"network 段只有一个写方"）
        ↓
GET /api/status
    api/routes/status.py:64   "network": report.get("network") or {}   （直接透传）
    响应： network 段 12 键 = 既有 11 键 + probe_ms
        ↓
Flutter
    data/api/dto/status_dto.dart  —— **本轮未消费**（具名键解析，未知键不参与）
    Dashboard 的 "Latency" **仍来自口径 A**（客户端 Stopwatch），与本字段无关
```

**口径 B 的消费方现状：为空。** 后端只负责暴露；UI 侧接入属"UI 解冻后"事项（ADR §7.5 明列）。

---

## 架构决策

### 1. `probe_ms` ≠ `client.rtt_ms`（两个量，严禁混用）

| 口径 | 定义 | 字段 | 归属 |
|---|---|---|---|
| **A** HTTP client round-trip | Flutter ↔ 本机后端的往返 | `client.rtt_ms` | 客户端（**仅作 UI 诊断**，非业务状态） |
| **B** Backend portal probe | 后端探测门户（BRAS 重定向/门户响应）的耗时 | **`network.probe_ms`** | **后端**（Backend Authority） |

依据 ADR v1.1 §5.2 / D-8。**禁止**把 A 的值填进 `network.probe_ms`，也**禁止**把 B 标成"客户端延迟"。
为什么用户真正关心的是 B：它决定"认证/门户那条路有多慢"；A 只是"本机 UI 到本机后端"，后端停了它也会超时，当"网络延迟"展示是**误导**。

### 2. 单位：**milliseconds**

与 `ProbeEvidence.elapsed_ms` 同单位同类型，**不做换算、不引入浮点**（值在产生处已 `int()` 截断）。

### 3. 类型：**`int | null`**

可空整数。**不用 `0` 占位** —— `0` 与"测得极快"无法区分；本项目对"哨兵值必须能与真值区分"有明确取向（见 `tests/harness/contract_check.py` 的 `_Missing` 注释）。

### 4. `null` 的含义：**本轮未执行门户探测**（不是"探测失败了"）

| `null` 的四种情形 | 原因 |
|---|---|
| `?deep=0`（浅探测） | **零网络请求**（设计如此） |
| health 判 `online` | `portal_state` **短路**，一个门户请求都不发 |
| health 判 `wifi-down` / `no-ip` | 同上（这两个前提下探测必然失败，白等一轮 deadline） |
| 调用方传入 `probe=` 复用已有结果 | 本轮**没有"本次耗时"** |

> ⚠ **probe timeout ≠ null**：三探针总在 FAST/TOTAL deadline 内收口，且收口处**无条件**计算耗时
> （`probe.py:215`/`:233`）⇒ 探测过就一定是一个**真实数值**（≈deadline），此时 `state=unknown`、
> `portal` 段如实显示"未捕获门户"。把"探测过但没通"写成 `null` 会把两件事混为一谈。

### 5. **不进入 watch 周期**

守望每轮跑的是 `diagnose()`（`application/watch_manager.py:392`）——**五项体检（WiFi/SSID/IP/DNS/HTTPS），不是门户三探针**；`NetworkHealth`（`network/health.py:60`）**没有任何耗时字段**。

⇒ 守望周期**根本不产生**该量。要让"watch 周期更新 `probe_ms`"只有两条路：
① 在守望里**新增一次门户探测**（多发网络请求、改变耗时特性）；
② 改**冻结区** `watch_manager.py` / `service/watch.py`。
**两者都不该做**（ADR §7.5 明确"只读利用探测结果、不得改变探测行为与耗时特性"；冻结区需 Q-1 授权）。

⇒ 采用 **on-demand**：`probe_ms` = **本次 `/api/status` 调用所发起的门户探测耗时**；该调用没探测就是 `null`。
这样它永远与"同一次响应里的 `online`/`portal`"同源同时刻，**不存在"陈旧数字当现值"**。

---

## 修改记录

**Commit**：`57bc019` — `feat(api): network.probe_ms 暴露门户探测耗时（Phase 2-A 状态真源收口）`

### 生产代码（3 个文件 · +67 / −11）

| Files | 行数 | 改了什么 |
|---|---|---|
| `src/portal/probe.py` | +30 / −7 | `portal_state`：`check_online(src)` → **`check_online(src, with_evidence=True)`**，从中取 `elapsed_ms`；返回 dict 增加第 5 键 `probe_ms`（6 个 return 全部覆盖）；补 docstring 说明口径与 null 语义。**判定规则、探测次数、耗时特性零改动** |
| `src/application/status_manager.py` | +18 / −3 | `_collect_auth` 返回门户探测耗时；`collect_status` 落位 `report["network"]["probe_ms"]`（不跨段写）；浅探测分支的 `portal_state` 桩同形补 `probe_ms: None` |
| `src/ui/contract.py` | +19 / −1 | **契约声明**（不是 Flutter）：`NetworkStatusDTO.probe_ms: Optional[int] = None` + `NETWORK_DTO_FIELDS` + `STATUS_DTO_PATHS` 追加 `"network.probe_ms"` |

### 测试（4 个文件 · 新增 7 条断言）

| Files | 变化 | 新增/修正 |
|---|---|---|
| `tests/harness/unit_core.py` | +28 / −0（135 → **137**） | **B4.35** 真实 `portal_state`（只替身底层 `A.http`）⇒ `probe_ms` 是 `int` 且 ≥ 0；**B4.36** 复用 `probe=` 时为 `None`（**不谎报 0**） |
| `tests/harness/status_unit.py` | +26 / −2（24 → **26**） | **S2.4** 浅探测 `probe_ms` 键在且为 `None`；**S5.4** 深探测 `probe_ms` == 桩注入的 **137**（端到端接线；用可辨认非零值避免恒真断言） |
| `tests/harness/api_unit.py` | +43 / −2（82 → **85**） | **A4.2a/b/c** 真实 HTTP：键存在 · 类型 `int\|null`（非 0 占位/非字符串）· `network` 既有 10 字段**键名与类型逐字未变**。另把 status 罐头桩补全为**真实 `deep=0` 的 12 键形状**（原只给 5 键 = 桩太松） |
| `tests/harness/sandbox_util.py` | +17 / −7 | `_StubEvidence` 补 `elapsed_ms`（生产现在读它；**桩缺一个生产真正读的属性 = 掩盖错误的桩**）；`install(probe_ms=…)` 可注入 |

> 两处**松桩**是被新断言暴露后**改忠实**的，不是放宽断言：
> ① `_StubEvidence` 少了 `elapsed_ms`（会导致 `portal_state` AttributeError）；
> ② `api_unit` 的 status 罐头桩只给 5 个 network 键（真实 12 个）。

---

## 验证

### `gate.py --full --discovery` → **13/13 PASS**

```
.venv\Scripts\python.exe -B tests\harness\gate.py --full --discovery --discovery-n 5
生成时间 2026-10-06 19:59:01 · passed/total = 13/13
  unit_core        OK    137/137      watch_unit       OK     46/46
  db_unit          OK     96/96       service_unit     OK     67/67
  health_unit      OK     34/34       static_audit     OK   （.py + 全部 .bat/.vbs）
  readonly_probe   OK      9/9        status_unit      OK     26/26
  settings_unit    OK     52/52       live_verify_unit OK     26/26
  api_unit         OK     85/85       atomic_repro     OK
  discovery_smoke  OK   T4 15/15
```

### `api_unit`：**85/85**

```
[PASS] A4.2a  network.probe_ms 键存在（契约声明为必给；浅探测下为 null）
[PASS] A4.2b  network.probe_ms 是 int 或 null（不是 0 占位、不是字符串）
[PASS] A4.2c  老 UI 无感：network 既有字段键名与类型逐字未变
api_unit 小结：85/85 通过
```

### 真实链路（真起后端 · 真发请求）

| 场景 | 结果 |
|---|---|
| `GET /api/status?deep=0` | `probe_ms = null`（`NoneType`）· 0.03 s · **零网络请求** |
| `GET /api/status?deep=1`（health 判 `online`） | `probe_ms = null` —— 门户探测**短路**，**如实 null、不谎报 0** |
| 绕过短路、直发真实门户探测 | `portal_state() → probe_ms = 55`（`int`）· `ProbeEvidence.elapsed_ms = 76`（同源） |

### Flutter：**StatusDto compatibility PASS**

用 Flutter 仓**真实** `StatusDto.fromJson`（经严检的 `json_reader`）解析**真实**新响应：

```text
deep=0 → 响应 network 键 12 个（含 probe_ms） → @@COMPAT@@ ok=true
deep=1 → 响应 network 键 12 个（含 probe_ms） → @@COMPAT@@ ok=true
```

（临时探针 `tool/_status_compat_probe.dart` **用完即删**；UI 仓工作区与本阶段开始前**一字未变**。）

### 另一项真实复验

用 Flutter 仓**真实** `ApiClient`（含 `ensureConnected` 握手）对改过的后端跑 `tool/discovery_probe.dart`：
`D8_API_READY`，47 ms，自述 `name`/`prefix` 校验通过。

### 复现命令（供复核）

```bash
cd <后端仓>
.venv\Scripts\python.exe -B tests\harness\gate.py --full --discovery      # 13/13
.venv\Scripts\python.exe -B tests\harness\api_unit.py                     # 85/85
.venv\Scripts\python.exe -B tests\harness\status_unit.py                  # 26/26
.venv\Scripts\python.exe -B tests\harness\unit_core.py                    # 137/137
```

---

## ADR 对齐

| 要求 | 结论 | 依据 |
|---|---|---|
| **老 UI 无感**（ADR v1.1 §4.3 R-C / D-19） | ✅ **成立**。纯追加字段；`network` 既有 10 字段键名/类型/语义**逐字未变**（A4.2c）；Flutter 解析器**只读具名键**、不拒绝未知键 ⇒ 新增键完全不参与解析。**实测**：真实 `StatusDto.fromJson` 吃真实新响应 → `ok=true`（深/浅）。**本轮未改 Flutter** | ADR §4.3 C-1..C-4 |
| **contract v1 无破坏** | ✅ **成立**。`API_CONTRACT_VERSION` 仍为 **1**；新字段**可空**且带默认值语义；无字段删改/改名/改类型；无端点增删。ADR §6.4 的四条升版判据**一条都不满足** | ADR §6.2 / §6.4 |
| **单一写入者**（ADR D-1 / §2.1） | ✅ **成立**。`probe_ms` 的写方**只有** `collect_status` 一处（`status_manager.py`）；`portal_state` 只**返回**不落位，`_collect_auth` 只**转交**不写 network 段 —— 刻意避免跨段写 | ADR §2.1 |
| **无新增 endpoint** | ✅ **成立**。`/api/status` 是既有端点；本轮**未新增任何 HTTP 写端点**（写面仍为 0 个新端点），也未改路径/方法面 | ADR §7.5 / D-17 |

**附加：未触碰的冻结面**（逐条核对）

| 冻结项 | 本轮 |
|---|---|
| `portal/*` 探测算法的**判定规则** | ✅ 未动（`_classify_probe` / `_pick_evidence` / `ProbeEvidence` 定义零改动；`as_pair()` 语义逐字不变） |
| 探测**行为与耗时特性** | ✅ 未动（调用次数不变、无新增请求；`with_evidence=True` 只是**多返回一个已有对象**） |
| `login_manager` / `watch_manager` / `service/watch` | ✅ 未动 |
| OCR / 登录流程 | ✅ 未动 |
| retry/backoff / health cadence / `WATCH_INTERVAL` | ✅ 未动 |
| Credential Manager / DPAPI / purge 语义 | ✅ 未动 |
| CORS / Origin / Sec-Fetch-Site / 只绑回环 | ✅ 未动 |

> ⚠️ **一处实现细节值得记录**：`portal_state` **刻意继续调用 `check_online()`**（只是加了
> `with_evidence=True`），而不是直接调 `collect_probe_evidence()` —— 因为验收夹具
> `sandbox_util.Stubs` 打的就是 `check_online`，绕开它会让既有桩**拦不住**，测试会**真发网络请求**。
> `with_evidence=True` 是该项目**早已存在并文档化**的逃生口（`probe.py:240` docstring）。

---

## 遗留与边界（如实记录）

1. **口径 B 的 UI 消费方为空**：`StatusDto` 不读 `probe_ms`；Dashboard 的 "Latency" 仍是口径 A（客户端 `Stopwatch`）。UI 侧切换属**解冻后**事项（ADR §7.5 明列）。
2. **`min_client_version` 未加**：同属 ADR §7.4/§7.5 的宽泛范围，但不在本阶段"只做 `probe_ms`"的授权内。
3. **既有偶发**：首次完整网关曾出现 1 次 `settings_unit T5.10`（`log.level=error` 丢弃 info）失败；单跑 6/6、网关单步 2/2、最终完整网关 13/13 全绿 ⇒ 判定**既有 flaky**，与本次改动文件**零交集**，**登记待查**，本轮未修。
4. **契约反向核对只在顶层实现**：契约文档写"后端多给字段而契约没声明也要报红"，但实现里反向核对只覆盖 `STATUS_DTO_FIELDS`（顶层），`network` 段内部多给键**抓不到**。本阶段主动把 `probe_ms` 声明进 `STATUS_DTO_PATHS` 以取得"漏给即报红"的可检出力；**该缺口本身未修**（属契约层改造，不在本阶段范围）。

---

## 一句话结论

> 后端**已经算出来**的门户探测耗时，从"算完即丢的内部计算"提升为
> **`network.probe_ms`（毫秒 · `int|null` · 未探测为 `null`）**；
> 语义与既有的 `online` 三态同源同时刻，**不进入 watch 周期**；
> **零破坏性变更**（契约仍为 v1）、**老 UI 实测无感**、**单一写入者**、**无新增 endpoint**。
