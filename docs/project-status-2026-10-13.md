# Campus Link 项目状态总览（2026-10-13）

> 本文件是**本次整理轮（2026-10-13）的单一状态入口**，所有数字均来自本轮实际执行结果。
> 旧报告（含历史门禁数字）只作追溯，不作为本轮通过证据。
> 本轮只做核查、验收、分类、文档同步与最小必要提交，**未新增功能、未重构、未改冻结面**。

---

## 1. 当前版本

| 项 | 状态 |
|---|---|
| Released Backend | **1.0.2**（tag `v1.0.2`，发布已关闭；`src/core/constants.py::PRODUCT_VERSION`） |
| Flutter V1.1 | **实现已提交（`dde7bec`），测试未完成实跑，未发版** |
| Release Artifacts | **哈希三方一致**（实测值见 §5）；manifest 的 `git_commit_backend` 与实际产物有偏差（已记录） |
| OCR 真实准确率 | **NOT ESTABLISHED**（见 §6） |

---

## 2. 双仓库状态

### 后端 `D:\campus-autologin\campus-autologin`

| 项 | 值 |
|---|---|
| HEAD | `f010362`（2026-10-08 21:59；`docs(release): sync v1.0.2 installer hash`） |
| 分支 | `master` |
| 未提交（修改） | **11 项**：源码 **0** · 机器产物 **10** · 用户运行数据 **1**（`data/last_rejected_captcha.jpg`）· `.gitignore` 伪修改 1（内容零差异，见下） |
| 新增未跟踪 | **0**（本轮临时目录 `tests/_scratch/` 已加忽略规则） |
| 已暂存未提交 | 0 |
| 工作区结论 | **无源码改动、无丢失风险内容** |

* 机器产物 10 项 = `evidence/gate-results.json` · `unit-results.json/.md` · `static-audit.json/.txt` ·
  `readonly-probe.json/.txt` · `discovery-stability/{discovery-smoke.json, rows.jsonl}`
  —— 全部由本轮 `gate.py --full --discovery`（09:38–09:56）重新生成，**不是源码修改**，本轮保持未提交（与本仓既有习惯一致）。
* `.gitignore` 显示 `M` 但 `git diff --raw` 为空、HEAD blob 与工作区文件 MD5 相同（`78ac7562…`）
  ⇒ 属索引/行尾标记导致的**伪修改**，本轮除新增一条忽略规则外未改其内容。
* `data/` 中 `campus.db` / `state.json` / `autologin.log` 等已被 `.gitignore` 覆盖；被版本库跟踪的只有
  `last_rejected_captcha.jpg`、`python_path.txt`、`config.json.bak-20261004-120253`（后两者见 §6 风险登记）。

### Flutter `D:\campus-autologin\ui 1\campus_net_flutter`

| 项 | 值 |
|---|---|
| HEAD | `dde7bec`（2026-10-08 10:30；`feat(status): expose existing network detail fields`） |
| 分支 | `master` |
| 未提交（修改） | **6 项**：测试 4 · 工具脚本 2（`tool/discovery_probe.dart`、`tool/installer_smoke.py`） |
| 新增未跟踪 | **1 项**：`test/api_post_body_framing_test.dart`（141 行，新增回归测试） |
| 已暂存未提交 | 0 |
| 工作区结论 | **无未提交的生产代码改动**（`lib/` 干净） |

未提交改动的**归属判定**（逐文件核对结果）：

| 文件 | 归属 | 判断 |
|---|---|---|
| `test/devices_history_api_test.dart` · `devices_history_ui_test.dart` · `login_api_test.dart` · `login_ui_test.dart` | **10-06 discovery 加固（`c91a069`）的测试侧后续**，不是 V1.1 | 生产侧握手（`ensureConnected` → `GET /api/`）已随 `c91a069` 提交，而 4 个测试桩当时未补 `/api/` 应答 ⇒ **这些改动是测试能通过所必需**，与正式提交不重复 |
| `test/api_post_body_framing_test.dart`（新增） | 同上，POST 请求体定长帧的回归测试 | 对应生产实现 `api_client.dart:245 request.contentLength = bytes.length` **已提交**（`c91a069`） |
| `tool/installer_smoke.py` | 版本对齐 `1.0.1 → 1.0.2` | 与已发布的 1.0.2 一致，属正确性修正 |
| `tool/discovery_probe.dart` | 用法注释折行 + `as bool` → `!= true` 类型修正 | 安全，无行为变化 |

---

## 3. V1.1 功能（GAP-01/02/03/04/05/06/12）

> 四种状态**不混用**：IMPLEMENTED（代码存在）/ TESTED（本轮实跑通过）/ COMMITTED（已提交）/ RELEASED（已发版）。

| GAP | 内容 | 实现位置（已核对） | 对应测试文件 | IMPLEMENTED | TESTED | COMMITTED | RELEASED |
|---|---|---|---|---|---|---|---|
| GAP-01 | 自动连接开关真正控制守望 | `lib/core/services/auto_connect_control_service.dart` · `lib/data/services/real_auto_connect_control_service.dart` | `test/auto_connect_control_test.dart` | ✅ | **NOT RUN** | ✅ `4beac0f` | ❌ |
| GAP-02 | 停止自动连接入口 | 同上（复用后端 `--watch` / `--watch-stop` CLI） | 同上 | ✅ | **NOT RUN** | ✅ `4beac0f` | ❌ |
| GAP-03 | 状态与守望相位同步 | `backend_snapshot.dart::watchPhase` · `login_result_dto.dart::watchPhase` | `test/backend_status_sync_test.dart` | ✅ | **NOT RUN** | ✅ `113e634` | ❌ |
| GAP-04 | 改账号不复用旧口令 | `lib/data/services/`（凭据提交路径） | `test/credential_account_change_test.dart` | ✅ | **NOT RUN** | ✅ `7e855c4` | ❌ |
| GAP-05 | 开机启动 UI 控制 | `lib/data/services/real_autostart_service.dart`（替代 mock） | `test/autostart_control_test.dart` | ✅ | **NOT RUN** | ✅ `3eb8bf2` | ❌ |
| GAP-06 | 显示当前生效账号 | `lib/`（凭据状态呈现，`f93ea7e`） | `test/account_display_test.dart` | ✅ | **NOT RUN** | ✅ `f93ea7e` | ❌ |
| GAP-12 | 契约补登记真实字段（wifi/gateway/detail） | 后端 `src/ui/contract.py`（`93fcc95`）+ UI `dde7bec` | `test/network_detail_fields_test.dart` + 后端 `flutter_contract` 步 | ✅ | ✅ 后端门禁 20/20（静态契约检查） | ✅ `93fcc95` / `dde7bec` | ❌ |

**结论**：V1.1 七项**均已实现且已提交**，但**没有一项在本轮被实跑证明通过**（Flutter 测试在本环境无法执行，见 §4），
且**均未发版** ⇒ V1.1 状态 = **VALIDATION REQUIRED**。

---

## 4. 测试状态（本轮实际执行）

### 后端门禁（已实跑）

```
命令：.venv\Scripts\python.exe -B tests\harness\gate.py --full --discovery
时间：2026-10-13 09:38 → 09:56（约 18 分钟）
结果：**13/14 步通过**；失败步 = readonly_probe（rc=1）
明细：evidence/gate-results.json（本轮重写）
```

| 步骤 | 结果 | 用时 |
|---|---|---|
| unit_core | 140/140 | 26.3s |
| watch_unit | 46/46 | 15.8s |
| db_unit | 144/144 | 34.4s |
| service_unit | 72/72 | 7.5s |
| health_unit | 34/34 | 4.2s |
| static_audit | 34/34 | 61.7s |
| **readonly_probe** | **9 项：通过 6 / 失败 1 / 环境不适用 2 → rc=1** | 4.9s |
| status_unit | 26/26 | 0.9s |
| settings_unit | 69/69 | 14.8s |
| live_verify_unit | 26/26 | 1.0s |
| api_unit | 85/85 | 14.4s |
| **flutter_contract** | **20/20**（契约路径 111 · 读取调用 117 · 未决 0） | 0.7s |
| atomic_repro | OK（输出含 Windows 文件共享冲突重试噪声，rc=0） | 5.3s |
| discovery_smoke | T4 Duplicate n=60 pass=60（n=60 全通过） | 914.8s |

`readonly_probe` 失败项的**归因（已核实，属环境不是缺陷）**：
`selftest.py` 第 4 项「计划任务」报「找不到任务 CampusNet-AutoLogin」—— 实测
`C:\Windows\System32\Tasks\` 下无 `CampusNet-AutoLogin` / `CampusLink` 条目（本机未安装自启任务）；
同时当前 SSID 为 `CMCC-HOME-5G`（非校园网）⇒ 门户参数与认证链路两项按设计跳过。
两项「环境不适用」属预期。**修复办法是安装自启（需用户双击 `scripts\安装.bat`），不是改代码；本轮未动系统配置。**

### Flutter 测试（本轮**未执行**）

| 项 | 结果 | 原因 |
|---|---|---|
| `flutter test` | **NOT RUN** | Flutter 工具在本 AI 环境下**无法创建子进程**：`ProcessException: 所有的管道范例都在使用中（CreateFile failed 231）`，卡在 `checkFlutterVersionFreshness`（`git.exe log` 子进程）即崩溃。证据留档：`evidence/flutter-tool-env-block-2026-10-13.txt` |
| `flutter analyze` / `dart analyze` | **NOT RUN** | 同一原因：`dart analyze` 需拉起 `dartaotruntime.exe`（分析服务器子进程）→ 同样 231 失败。证据留档：同上 |
| `flutter_contract`（项目既有机制） | ✅ **20/20**（跑在后端门禁内，纯静态，不需要拉起 Dart 进程） | — |

用户在自己终端复跑（AI 环境跑不了，但本机可以）：

```powershell
cd "D:\campus-autologin\ui 1\campus_net_flutter"
flutter test
flutter analyze
```

---

## 5. 发布状态（V1.0.2）

| 产物 | 实测 SHA256（本轮重算） | sidecar | manifest |
|---|---|---|---|
| `release/CampusLink-1.0.2-Setup.exe` | `874b66c4f00335ef036b504fa4351bb240671571a1af21a36631bb6f0b08e3f4` | 一致 | — |
| `release/CampusLink-1.0.2.zip` | `b792736f8a63caa3fc4a94cfa1da83f7146f22735b5c6442158f9487ddf0afc3` | 一致 | 一致（`artifact_sha256`） |
| `release/CampusLink-1.0.2/`（绿色目录） | tree_sha256 `e0b8a86c…`（manifest 值，本轮未重算） | — | 一致 |

* 安装器修复 `499a894`（陈 `api.json` 导致覆盖安装假通过 + `schtasks /Run` 前先探测守望互斥体）与
  发布记录同步 `f010362` **均在历史中**，已核对。
* ⚠ **一致性偏差（登记，不修）**：`RELEASE_MANIFEST.json.git_commit_backend = 93fcc95`，
  但产物内实际含 `scripts/installer/check_watch_mutex.py`（来自其后的 `499a894`）⇒
  manifest 的 commit 指针**不能直接复现 Setup.exe**。产物功能正确（修复确实在包里），
  仅可追溯性有缺口。修它需要重出产物并覆盖正式发布物 —— **超出本轮范围，未做**。
* 冒烟变体 `CampusLink-1.0.2-Setup-smoke.exe` 是**首发（10-07）**构建，未随 10-08 重出；
  80/80 冒烟结果记录的是首发版本（发布留档中有说明）。

---

## 6. 未闭合问题（真实且值得继续关注）

1. **V1.1 未验收、未发版**：7 项已实现已提交，但 `flutter test` / `flutter analyze` 在本轮**未执行**；
   Flutter 仓还有 5 改 + 1 新增未提交（属 10-06 discovery 的测试侧后续，非 V1.1）。
2. **OCR 真实准确率 = NOT ESTABLISHED**（独立冻结，不与 V1.1 互相阻塞）：
   * 200 张 final 集的 99.0% 是**自指**（GT ≈ 模型输出），**不能**当真实准确率；
   * 50 张双 AI 复核的 60.0% exact（CI [46.2%, 72.4%]）只能作参考，**无真人签字**；
   * **200 张真人盲读终检未完成**（`scripts\人工终检.bat --blind`）；
   * 本轮未改 OCR 管线、未重新采集验证码、未生成任何 ground truth。
3. **断线恢复的真机测试未做**：`state.json` 停在 2026-10-06 16:28，守望当前**未运行**；
   本机不在校园网（SSID `CMCC-HOME-5G`），无法构造未认证起点。
4. **风险登记（本轮发现，不处理）**：`data/config.json.bak-20261004-120253` 与 `data/python_path.txt`
   **已被 Git 跟踪**；前者含真实账号 `138****8000` 与 DPAPI 口令密文，后者含开发机绝对路径。
   由于禁止 `git rm --cached` 与历史改写，本轮**保持原样**；若要彻底清除需另开一轮并评估历史改写。
5. `readonly_probe` 在本机因"未装自启任务 + 不在校园网"失败（环境，非缺陷）。

---

## 7. 本轮动作清单

| 动作 | 内容 |
|---|---|
| 清理 | 删除本轮由 AI 运行产生的 Flutter 崩溃日志 `flutter_02~05.log`（进回收站）；**保留** 10-06 的 `flutter_01.log` |
| 保留 | `evidence/`（含 48MB OCR 样本与全部指标）、`data/`（数据库/配置/日志/被拒验证码图）、`release/`（V1.0.2 三件套）**一律未删未移** |
| `.gitignore` | 仅新增一条：`tests/_scratch/`（已用 `git check-ignore` 验证只作用于该临时目录，不隐藏任何源码/用例/证据） |
| 提交 | 后端 2 笔（本文件 + `.gitignore`）；Flutter **NOT COMMITTED**（测试未实跑，见 §8） |
| 未做 | 未执行 `git reset/clean/checkout/restore`；未 `git rm --cached`；未改计划任务/服务/进程；未重建或覆盖发布产物 |

---

## 8. 从哪里继续（下一步）

1. **先补 V1.1 验收**：在普通终端跑 `flutter test`（Flutter 仓），全绿后把那 5 改 + 1 新增一起提交
   （它们是 `c91a069` 的测试侧后续，与 V1.1 分开提交更清晰）。
2. 再决定 V1.1 是否发版（需新增 `docs/releases/v1.1.0-*.md` 与产物哈希，**不在本轮**）。
3. OCR 想对外宣称准确率 → 先做 200 张真人终检。
4. 想让本机 `readonly_probe` 转绿 → 双击 `scripts\安装.bat` 装自启，并回到校园网 SSID。
