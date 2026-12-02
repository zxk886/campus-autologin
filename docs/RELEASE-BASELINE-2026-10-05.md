# Release Baseline

> 本文件是 `14a1086` 的**正式交接基线**：架构现状、冻结决策、证据分级、
> 已知技术债、复现步骤。**接手开发者先读本文件，再读 `代码库全览.md`。**
> 生产代码自 14a1086 起**冻结**；本文件随后以 **DOC_ONLY** 提交（不改任何 `src/`）。

```
Production baseline commit : 14a1086
Date                       : 2026-10-05
Decision                   : BASELINE_FROZEN_WITH_DOC_FIX
                             （仅文档索引/交接说明补齐，生产代码零改动）
```

---

## Architecture（当前稳定架构：分层 + 依赖方向）

```
domain/       纯业务规则（零 IO / 零 ctypes / 零网络 / 零项目内依赖；只允许 import re）
  ↑
core/         常量 · 日志 · RSA+DPAPI 加密 · 进程 · 设置中枢            ← 基础层
  ↑
database/     JSON 原子写 · SQLite · 跨进程锁 · 唯一数据网关
network/      源地址绑定 HTTP · 网卡/SSID/网关 · 五项体检
portal/       门户探测 · 验证码 OCR · 登录提交                        ← 协议层
  ↑
application/  登录编排 · 守望业务 · 状态汇总 · 日志查询                ← 编排层（不碰 cli/ui）
  ↑
service/      守望循环 · 单实例 · Windows 服务宿主
cli/          参数解析 · 退出码
api/          本地回环 HTTP（只依赖 application + core）
  ↑
ui/contract.py  UI ↔ 后端契约（只声明，不实现）
autologin.py    纯兼容门面（只再导出，零业务逻辑）
```

- **依赖方向是机器门禁**（`static_audit.py`，28 条断言，如 `domain_is_pure` / `core_no_upward_import`
  / `no_storage_bypass_in_upper_layers` / `api_no_low_level_import` / `contract_matches_backend`）。
- 规模：`src/**/*.py` 约 **11.5k 行**（量级参考，精确值见 `代码库全览.md` §三）。
- 各层职责与四条主流程（认证 / 守望 / 服务化 / 本地 API）见 `代码库全览.md` §四·§五。

---

## Frozen Production Scope

自 14a1086 起冻结，**除非发现新的明确 correctness/security bug，不得主动修改**：

```
watch_manager.py · login_manager.py · domain/backoff.py · portal/probe.py
OCR production pipeline（原图 → ddddocr default → probability → digits_only_decode）
retry policy（KEEP_CURRENT）
health cadence          WATCH_HEALTH_INTERVAL = 60s（墙钟）
watch tick              WATCH_INTERVAL = 5s（worker tick）
backoff 曲线            BACKOFF_STEPS = (5, 15, 60, 300, 1800)，上限 30 min
退避闸门                next_attempt_at（gate 不是 timer）
失败恢复行为            failure → next do_login = 48.5s（streak 1~2）
                        streak=3 = 108.5s
network-unavailable     WIFI_DOWN / 公网不可达 ⇒ 不认证（只重体检）
```

**特别禁止（"为了更快"）**：降低 60s health cadence · 加 5s 高频探测 ·
改 `BACKOFF_STEPS` · 改 48.5s · 改 OCR decoder · 扩大验证码处理逻辑。

---

## Verified Engineering Evidence

| 项 | 结论 | 证据 |
|---|---|---|
| engineering baseline | **VERIFIED** | gate 11/11；`evidence/gate-results.json` |
| retry policy | **VERIFIED / FROZEN** | W23.1~3 + W9 + mutation M1/M2/M3 + `retry-policy-audit-2026-10-05/`（含 `repro-2026-10-05.md` 实跑复现） |
| watchdog | **VERIFIED** | watch_unit 46/46 + 心跳墙钟口径修正 |
| state machine | **VERIFIED** | failure-matrix 13 行（全部终态/上限）+ `release-audit-2026-10-04/` |
| probe | **VERIFIED** | `probe-timing-2026-10-02.md`（18.02s→1.204s）+ B4.14~24 |
| auth channel | **VERIFIED** | CAPTCHA = SERVER_ENFORCED（`auth-flow-audit`，矩阵 B/C/D 实测） |
| data integrity | **VERIFIED WITH DOCUMENTED P2** | db_unit 72/72 + 坏库自愈 + drift 可见/自愈 |
| reproducibility | **VERIFIED** | gate 可复跑；streak 计时本轮精确复现 48.5/48.5/108.5 |
| auth 主链路 | **VERIFIED（真机）** | `live-auth-2026-10-02.md`（守望自动跑通） |

---

## Limited Evidence

| 项 | 数值 | 状态 |
|---|---|---|
| human-verified OCR baseline | **60.0% exact / 87.5% character / n=50**（CI [46.2%, 72.4%]） | **LIMITED** |
| E2E latency | 分段齐（startup/probe/auth/retry/recovery）；**端到端未直接测量** | **PARTIAL** |

⚠ OCR 50 张组的**来源口径在仓库内存在冲突**（`risk-register.md` 22:46 记"无真人签字"、
`CONCLUSION.md` 记"用户逐张确认"）——已标 LIMITED 并记录，**未选边**。

---

## Invalid / Self-Referential Evidence

| 项 | 为何不可用 |
|---|---|
| 200-image 99.0% | **SELF_REFERENTIAL**：GT 底表≈模型双解码输出（194/200 无独立标签）⇒ 不是 accuracy evidence |
| 30-image 93.3% / 86.7% | **DEPRECATED**：AI 单人判读、未复核，已被 60.0% 取代 |
| 150-image 合计 86.7% | 被"AI 判读==模型输出"的 B 组抬高 ⇒ 不可用 |

**不受影响**：字符集 **0-8（无数字 9）** 结论独立成立（180 张/720 字符位零个真 9，
`(9/10)^720≈10⁻³³`，两批判读者不同）⇒ **STRONGLY_SUPPORTED**。

---

## Known Technical Debt

全部 **NON-BLOCKER / DOCUMENTED**；不因"理论上可以更完美"而扩大修改范围。

| 项 | 位置 | 判定 |
|---|---|---|
| state.json / campus.db 双写非原子（有 drift 可见 + 自愈） | `database/store.py` | NON-BLOCKER |
| `finish()` 落盘失败时 FAILED 退避不落库（窗口小，有在线探测兜底） | `database/store.py` | NON-BLOCKER |
| `config.json` 无跨进程锁（低频） | `database/config.py` | DOCUMENTED TECH DEBT |
| `update_state` 重试可能写重复条目（DB UNIQUE 去重，无实害） | `database/store.py` | DOCUMENTED TECH DEBT |
| 验证码答案进日志（授权环境可接受，短时效） | `portal/login.py` · `portal/captcha.py` | DOCUMENTED TECH DEBT |
| `_OCR_SNIPPET` 是 `digits_only_decode` 手工副本（B4.49 钉语法防漂移） | `portal/captcha.py` | DOCUMENTED TECH DEBT |

---

## Reproduction Procedure

> 全程在项目根目录，用项目自带解释器 `.venv\Scripts\python.exe`。
> **任何会写 `data/` 的 benchmark 都不得与 gate 并行。**

```bat
:: 1) 跑普通测试（顺序执行，勿并行——共享沙箱会互相污染）
.venv\Scripts\python.exe -B tests\harness\watch_unit.py       :: 期望 46/46
.venv\Scripts\python.exe -B tests\harness\unit_core.py        :: 期望 135/135
:: 2) 跑全套网关（唯一可靠口径，11 步）
.venv\Scripts\python.exe -B tests\harness\gate.py             :: 期望 11/11
:: 3) 复现 retry 计时基准（真时钟；仅 stub OCR/认证动作，守望主循环走真实代码）
.venv\Scripts\python.exe -B evidence\retry-policy-audit-2026-10-05\streak_bench.py 55
::    期望末三行：delta = 48.5s / 48.5s / 108.5s
:: 4) 看证据
::    evidence\release-readiness-2026-10-05\final-closure-audit.md   ← 最终收口
::    evidence\gate-results.json / unit-results.md / static-audit.txt
:: 5) 确认工作树
git status --short            :: 期望为空（clean）
```

⚠ **端到端冷/热启动无法复现**（门户 5 个 logout 路径全 404，构造不出"未认证"起点）⇒
标 NOT REPRODUCIBLE，禁止补猜测数字。

---

## Remaining Evidence Gap

```
RELEASE LIMITATION：
  OCR 真实准确率尚未建立独立、完整的 Ground Truth 锚定
  ⇒ 不得对外宣称任何"真实性能数字"。
  当前唯一诚实的估计 = 约 60%（CI 宽达 26pp），且该数字本身亦无全量真人签字。
```

**唯一的解除动作**：由**真人**对 200 张做一次终检
（`scripts\终检.bat` / `annotator.py --review` 单键流，约 40 分钟）⇒ 真实准确率定案，
并顺带消除上记的 GT 来源口径冲突。**在此之前维持本基线决策。**

---

## Files Changed（本轮 · DOC_ONLY）

```
docs/README.md                       ← 补登 2026-10-04 缺失文档 + 指向本基线
docs/RELEASE-BASELINE-2026-10-05.md  ← 本文件（新增）
```

（上一轮 14a1086 已提交：README 口径修正 4 处 + final-closure-audit + repro 记录。）

---

## Verification

```
watch_unit:              46/46
unit_core:               135/135
gate:                    11/11
working_tree:            clean
production_code_changed: NO
```

---

## 结论

> **`14a1086` 应作为后续开发的正式基线（YES）。**
> 工程侧已被冻结且全绿、无 P0/P1、失败有重试与人工兜底、证据分级清晰；
> 唯一未闭合的是 OCR 真实准确率（仅影响"对外宣称性能"，不影响内部可用性）。
> 除非发现新的明确 correctness/security bug，否则不得打开冻结的生产代码。
