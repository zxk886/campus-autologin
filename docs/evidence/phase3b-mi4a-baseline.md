# Phase 3-B · MI-4A 基线（Before MI-4A baseline）

```text
生成时间:   2026-10-06（Step 0 冻结检查点，MI-4A 动代码之前）
用途:       记录双仓状态与门禁基线，供 MI-4A 的"改动面 / 行为恒等"对照使用。
⚠ 本文件是**记录**，不是判据：执行每一步时必须**重新实测**，不得引用本文件的历史值。
```

---

## 1. Repository

| 项 | 值 |
|---|---|
| Backend HEAD | `3527836` docs(phase2b): 归档 Phase 2-B 状态真源收口（Connection History 已满足 Backend authority） |
| Backend `git status --short` | 见下（4 类：tests/harness · docs · evidence 产物 · .gitignore/data 产物） |
| UI HEAD | `c91a0699652c1e69aef88efbfde3a38c130f8b65` fix(discovery): 发现故障细分 D1..D8 + DISCOVERED≠CONNECTED 握手 + 读侧抗共享冲突 |
| UI `git status --short` | 见下（全部落在 `test/` 与 `tool/`） |
| `API_CONTRACT_VERSION` | `1`（`src/ui/contract.py`） |

**Backend 未提交项（逐字）**

```text
 M .gitignore
 M data/last_rejected_captcha.jpg
 M evidence/discovery-stability/discovery-smoke.json
 M evidence/discovery-stability/rows.jsonl
 M evidence/gate-results.json
 M evidence/readonly-probe.json
 M evidence/readonly-probe.txt
 M evidence/unit-results.json
 M evidence/unit-results.md
 M tests/harness/gate.py
?? docs/phase3-decision-record-2026-10-06.md
?? docs/phase3b-implementation-spec-2026-10-06.md
?? docs/phase3b-execution-plan-2026-10-06.md
?? tests/harness/flutter_contract_check.py
```

**UI 未提交项（逐字）**

```text
 M test/devices_history_api_test.dart
 M test/devices_history_ui_test.dart
 M test/login_api_test.dart
 M test/login_ui_test.dart
 M tool/discovery_probe.dart
?? test/api_post_body_framing_test.dart
```

### 结论三条（核对后）

1. **无未提交业务代码**：`git diff --stat -- src` = 空。未提交项全部分布在 `tests/harness/`（1 处 +5 行、1 个未跟踪门禁）、`docs/`（3 份未跟踪文档）、`evidence/`（gate 产物）、`.gitignore`、`data/last_rejected_captcha.jpg`（data 产物被 git 跟踪，属既有仓库卫生问题，本轮不处理）。
2. **Flutter 仓无产品代码变化**：未提交的 5 改 + 1 新增**全部**在 `test/` 与 `tool/`；`lib/**`（含 `data/api/api_client.dart`）相对 HEAD 干净。
3. **API / 契约无变化**：`src/api/**` 与 `src/ui/contract.py` 相对 HEAD 无 diff；契约版本仍为 1。

---

## 2. Test baseline（后端 `gate.py --full --discovery`）

```text
命令: .venv\Scripts\python.exe -B tests\harness\gate.py --full --discovery
      （环境需 PYTHONIOENCODING=utf-8，原因见 §3）
结果: 网关小结：14/14 步通过    rc=0    用时 635.7s
明细: evidence/gate-results.json（本次运行已重新生成）
```

| # | 步骤 | 结论（首行摘要） | 用时 |
|---|---|---|---|
| 1 | `unit_core` | 合计 137 项，通过 137，失败 0；未解释的生产差异：无；守望：未在跑 | 10.8s |
| 2 | `watch_unit` | 合计 46 项，通过 46，失败 0 | 14.0s |
| 3 | `db_unit` | SQLite 存储层验收：合计 96 项，通过 96，失败 0 | 3.2s |
| 4 | `service_unit` | 服务化单测：合计 67 项，通过 67，失败 0 | 2.6s |
| 5 | `health_unit` | 网络健康诊断验收：合计 34 项，通过 34，失败 0 | 1.1s |
| 6 | `static_audit` | 小结：29/29 通过 | 6.8s |
| 7 | `readonly_probe` | 只读探测：9 项，通过 9，失败 0；生产差异＝探测自身日志 `['data/autologin.log']` | 1.9s |
| 8 | `status_unit` | 26/26 通过 | 0.2s |
| 9 | `settings_unit` | 52/52 通过 | 0.4s |
| 10 | `live_verify_unit` | 26/26 通过 | 0.1s |
| 11 | `api_unit` | **85/85 通过** | 3.3s |
| 12 | `flutter_contract` | 断言 20 项，通过 20，失败 0（契约路径 108 条 / Dart 读取 117 处 / 未决 0） | 0.1s |
| 13 | `atomic_repro` | rc=0（自报：读取端瞬时 `FileNotFoundError` 5 次 —— 这是它**复现**的既有读侧瞬时现象，见 §3 注） | 2.2s |
| 14 | `discovery_smoke` | T4 Duplicate n=60 pass=60 fail=0；产物 `evidence/discovery-stability` | 589.1s |

**指定五项（本轮重点）**：`unit_core` 137/137 · `db_unit` 96/96 · `service_unit` 67/67 · `api_unit` 85/85 · `static_audit` 29/29 —— 全绿。

---

## 3. 环境注记（实测发现，**非产品缺陷**，本轮不改代码）

```text
① gate 在 GBK 控制台/管道下会崩在**自己**的打印上：
   gate.py:158 `print("     %s" % ln)` → UnicodeEncodeError: 'gbk' codec can't encode '\ufffd'
   同时 unit_core（137 项那个）在同一环境下也会因打印 `✓` 直接 rc=1。
   ⇒ **判别**：单独跑 unit_core（PYTHONIOENCODING=utf-8）→ 137/137 rc=0；
     加 UTF-8 环境重跑 gate → 14/14 rc=0。
   ⇒ 结论：先前那次"unit_core FAIL / gate 中断"是**采样环境**（GBK 管道）造成的假失败，
     不是产品或 harness 逻辑缺陷。本轮基线一律以 `PYTHONIOENCODING=utf-8` 采。
   ⇒ 建议（登记，不在 MI-4A 内做）：gate.py 与各 harness 统一在入口设 UTF-8 输出，
     或 gate 在子进程里显式传 PYTHONIOENCODING=utf-8。

② atomic_repro 的 5 次 `重试仍失败-FileNotFoundError`：
   这是它**故意**观察到的读端现象（Windows `os.replace` = 删除+改名，读端可能撞上
   一瞬"文件不存在"），已在 database/store.py::_load_json 的重试语义里被处理。
   MI-4A 只动 config 的**写**路径，不改 state/读侧，故此数不应变化（复跑时对比）。
```

---

## 4. UI 基线（MI-4A 不触碰 UI 仓任何文件）

```text
flutter test    : 191/191 通过（All tests passed!）
flutter analyze : No issues found!
```

---

## 5. 冻结面确认（MI-4A 全程禁止触碰）

```text
☐ src/api/**                       ☐ src/ui/contract.py / API_CONTRACT_VERSION
☐ database schema（表/列/索引）      ☐ application/login_manager.py
☐ application/watch_manager.py      ☐ service/watch.py
☐ domain/** · portal/**             ☐ OCR 流水线 · retry/backoff · health cadence
☐ WATCH_INTERVAL · next_attempt_at  ☐ Flutter 仓（lib/** · test/** · tool/**）
```

MI-4A 允许面（本轮唯一）：`src/core/atomic.py`、`src/database/config.py`、
`src/database/store.py`（仅"删本地类 + 改 import"，因抽取要求所必需）、
`tests/harness/*`、`docs/*`。
