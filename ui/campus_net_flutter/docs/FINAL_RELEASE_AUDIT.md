# FINAL RELEASE AUDIT（2026-10-05 · 发布候选）

> **性质**：只读审计 + 最小修复 + 隔离 Smoke。判断"是否可交付给另一个用户
> （安装/运行/升级/卸载/回滚/验证）"。每项只用五个词：PASS / PARTIAL / BLOCKED /
> NOT VERIFIED / N/A。结论只来自**代码 · 测试 · 真实隔离运行**。
> 基线：backend `47d0103`（+ 本轮 2 处脱敏）· UI `7ec50c3`（+ 本轮发布修复）。

---

## 0. 结论速览

```text
RELEASE_READY_WITH_NOTES  →  2026-10-05 发布收口后更新为 RELEASE_READY（见文末"发布收口"节）
```

能交付：后端是"拷目录 + 双击 安装.bat"的绿色部署，幂等、不写死路径、不破坏数据；
UI 是 `flutter build windows --release` 的绿色目录（exe+dll+data/）。
本轮修掉两个会挡交付的真问题：① UI 生产无参构造导致"同目录兜底"失效（交付出去只能靠
环境变量找后端）；② 仓库 README / mask.py 文档里**提交了真实手机号**。
Smoke（隔离目录 + 隔离 APPDATA + 临时计划任务名）18/18 全过，含"打包 exe 不设环境变量
即发现后端 + 重启换端口自动重连"。
NOTES（非阻塞，见 §8）：无脚本化安装器/打包脚本 · 后端无产品版本常量 · 无依赖清单 ·
`service --account user` 未验证 · 真实校园认证未在发布轮执行（按 §13 只用离线）。

---

## 1. RELEASE AUDIT 全表

| 环节 | 判定 | 依据（代码/脚本/实测） |
|---|---|---|
| Build | PASS | UI `flutter build windows --release` → `build/windows/x64/runner/Release/`（campus_net.exe 420.5 KB + 4 dll + data/）；backend `打包服务.bat` → `dist/CampusAutoLoginService/`（onedir，~118 MB，仅服务形态） |
| Install | PARTIAL | 后端：拷目录 + `scripts\安装.bat`（ROOT=`%~dp0..`，幂等 `/F`，只写 `data/python_path.txt`，无死路径）；UI：**无安装器**（仅绿色目录） |
| First Run | PASS | Smoke：隔离根 + `--api` → `data/` 建、`api.json` 出现、port 动态分配（127.0.0.1）；UI exe 启动（窗口标题 `Campus Link` + 托盘图标），写隔离 APPDATA |
| Backend Startup | PASS | 同上（`--check` 离线自检 rc=0；`--api` 启动写 `api.json`） |
| UI Startup | PASS | Smoke：发布 exe 存活、标题 `Campus Link`、托盘图标落盘 |
| API Discovery | PASS | **本轮修复**：生产改传 `extraRoots=defaultBackendRootCandidates()`；Smoke 证明**不设环境变量**、仅靠 exe 目录/上一级命中（后端日志出现 api 请求） |
| Credential Setup | PASS | 既有 E 组 13 项 + 上轮真实 e2e 16/16 覆盖；发布轮未重复（无凭据 Smoke） |
| Credential Delete | PASS | 既有 G/D8/D10 + 11 项 UI 测试 + 上轮真实 e2e；本轮未重复 |
| Watchdog | PASS | 冻结；`watch_unit 46/46`；Smoke 不触发真实认证（无凭据根） |
| Autostart | PASS | 真实形态=计划任务 ONLOGON；Smoke 用**隔离任务名**复现 `schtasks /Create`（LogonTrigger + 动作指向发布根 + `--watch`）并删除 |
| Logs | PASS | 后端逐请求 debug 日志 + 轮转；UI 日志页 `GET /api/logs`；"清空=视图"（上轮已定） |
| History | PASS | `GET /api/history` 台账；`api_unit A7` + history 集成测试 |
| Settings | PASS | UI `%APPDATA%\CampusLink\settings.json`（可注入）；`settings_ui`/`settings_api` |
| Tray | PASS | `AppTray`（tray_manager）；Smoke 托盘图标落盘 |
| Upgrade | PARTIAL | 覆盖式重装**保留数据**（Smoke 实测 config.json 字节不变、events 行数不变）；但无版本比对 / schema 迁移守卫 / 自更新 |
| Uninstall | PASS | `卸载.bat`：删任务 + `--watch-stop` + 删 `python_path.txt`；Smoke 实测 data/config.json 保留、凭据不清（默认 N） |
| Data Preservation | PASS | Smoke：升级后 config.json 指纹不变、events 行数不变 |
| Data Cleanup | PARTIAL | 卸载默认**保留** data/ 与凭据（符合设计）；UI 的 `%APPDATA%\CampusLink` **无卸载器**（文档注明需手动删） |
| Rollback | PARTIAL | 坏库"隔离 + 从 state.json 重建"，但事件缩水（≤20 条，代码自认）；无版本化回滚 |
| Security | PASS | 只回环 + Origin/CORS 边界未动；Smoke 敏感扫描：包内无真实账号、无 DPAPI 密文；凭据不进 argv/env/logs/HTTP |
| Versioning | PARTIAL | UI `1.0.0`（pubspec/AppInfo/Runner.rc 一致）；后端**无产品版本常量**；"v2.6.3" 是设计基线标签（易误读）；提出最小版本规范（见 §7） |
| Release Artifact | PARTIAL | 发布布局已定义并**手工组装+扫描**通过（见 §6）；但无脚本化组装器 |

---

## 2. 安装（§三）逐问

```text
1. 用户拿到包第一步？        → 解压/拷贝目录，双击 scripts\安装.bat（需管理员：注册任务）
2. backend 如何装？          → 纯 Python（标准库 + 可选 .venv）；无 exe 安装器
3. UI 如何装？               → 绿色目录（campus_net.exe + dll + data/），无安装器
4. Python/venv？             → resolve_python.bat 优先级 .venv → data/python_path.txt → 系统 py -3；
                              .venv 由 安装验证码识别.bat 现装（需联网，无 requirements.txt）
5. data 在哪？               → <安装根>\data（ROOT_DIR 可被 CAMPUS_AUTOLOGIN_ROOT 重定向）
6. config 在哪？             → data\config.json（含账号明文 + DPAPI 密文）
7. 日志在哪？                → data\autologin.log / data\service.log（按字节轮转）
8. api.json 在哪？           → data\api.json（后端 --api 启动时原子写；含 pid/port/address/prefix）
9. 计划任务如何建立？        → schtasks /Create /TN "CampusNet-AutoLogin" /SC ONLOGON /F
10. 卸载删什么？             → 计划任务 + 后台守望 + data\python_path.txt；data/ 与凭据保留（默认 N）
```

**无开发机路径**：安装脚本全用 `%~dp0` 推导（`static_audit::no_hardcoded_drive_letters` 钉住）。

---

## 3. 自启动（§四）

```text
Current Production Autostart = Task Scheduler（ONLOGON，登录后启动、不需存密码）
Service = available mechanism / optional（--account system 需 --allow-machine-scope；--account user 需该账户登录密码）
Smoke：隔离任务名复现创建 + XML 核验 LogonTrigger/动作路径 + 删除；生产任务未被触碰（前后核验）
```

---

## 4. 首启 / UI↔后端 / 动态端口（§五/§六）

Smoke 实测（隔离根 + 隔离 APPDATA + debug 日志做确定性证据）：

```text
backend --api（不设环境变量）→ data/api.json 出现（port 动态）
打包 exe（不设 CAMPUS_AUTOLOGIN_ROOT）→ 后端 autologin.log 出现 api 请求（7→10）   ← fix 生效
重启后端到**不同端口**（2704→3704）→ api.json 更新 → UI 自动重连（10→13）          ← 不沿用旧端口
```

修复：`ApiClient` 生产无参 → 改传 `extraRoots: defaultBackendRootCandidates()`（exe 目录 + 上一级）；
`RealCredentialPurgeService` 的根候选与地址发现**同源**。新增回归 `test/api_endpoints_test.dart`。

---

## 5. Credential（§七）

只验证现有安全模型，**零改动**。发布 Smoke 用无凭据根（不触发认证）；凭据链路靠既有
`E/F/G/D8/D10` 组 + 上轮真实 e2e 16/16 覆盖。五条泄露红线仍由测试钉住（argv/env/logs/HTTP/UI 长期状态均无口令）。

---

## 6. Release Artifact（§十）

```text
发布布局（手工组装于 Smoke，未脚本化）：
  <root>\src\           后端源码（**排除 __pycache__ / *.pyc**）
  <root>\scripts\       安装/卸载/服务脚本
  <root>\README.md
  <root>\ui\            UI 绿色目录（campus_net.exe + 4 dll + data/）
排除：data/ tests/ evidence/ docs/ tools/ .venv build/ archive/ dist/ .git
敏感扫描：真实账号 0 命中 · DPAPI 密文魔数（非源码文件）0 命中
SHA-256 / 大小：见本轮报告（Smoke 每次组装即算）
```

**真实发现并已修**：`README.md`（日志样例、账号示例）与 `src/core/mask.py`（文档示例）
**提交了真实手机号** `13800138000` → 已脱敏为 `13800000000` / `138****0000`。

---

## 7. 版本号（§十一，最小规范，仅提议不实施）

```text
现状：UI 1.0.0（pubspec / AppInfo / Runner.rc 一致）；后端无产品版本常量；
     "v2.6.3" 是 UI 设计基线标签、"V3/V4/Phase" 是功能阶段标签（易误读）。
提议（最小）：后端加 PRODUCT_VERSION（如 core/constants.py）+ 发布时与 UI 对齐；
     发布文件名带版本（如 CampusLink-1.0.0.zip）；README 记录"此版本 = 后端 x / UI y"。
本轮不做（避免为版本而版本），已写进 NOTES。
```

---

## 8. Remaining Risks / NOTES

```text
N1 无脚本化安装器/组装器：发布靠"手工组装绿色目录 + 双击安装.bat"，流程已实测，但未固化成一条命令
N2 后端无产品版本常量：版本规范见 §7（仅提议）
N3 无依赖清单（requirements.txt）：.venv 靠脚本联网装 ddddocr（~150MB，离线首启 OCR 不可用，认证仍可跑——有验证码时需要 OCR）
N4 service --account user = NOT VERIFIED：装它必须提供该账户 Windows 登录密码；当前部署形态是计划任务（已实测）
N5 真实校园认证未在发布轮执行：按 §13 只用离线/mock；login 链路 = 既有测试 + 历史真实验收
N6 UI 的 %APPDATA%\CampusLink 无卸载器（绿色目录删除不自动清它）：文档注明
N7 升级无版本比对/自更新：覆盖式重装保留数据（已实测），但"升到旧版/跨大版本"没有守卫
```

---

## 9. Release Decision

```text
RELEASE_READY_WITH_NOTES  （初评）
→ 发布收口后：RELEASE_READY（见下）
```

理由：核心交付条件全部实测通过（安装等价 / 首启 / 发现 / 动态端口 / 重启重连 / 升级保留 / 卸载保留 /
洁净无秘密 / 无冻结区漂移 / 双仓库干净）；NOTES 均为"未脚本化/未版本化/未验证的**可选项**"，非功能缺陷。
未为得到 READY 而修改任何验收标准或弱化断言。

---

## 10. 2026-10-05 发布收口（NOTES 处理结果）

| NOTE | 处理 | 证据 |
|---|---|---|
| N1 无脚本化安装器/组装器 | **已收口**：`scripts/pack_release.ps1`（版本一致性核对 → 组装 → 洁净/敏感扫描 → RELEASE_MANIFEST.json → zip + SHA256 sidecar）；`tool/release_smoke.py` 把全链冒烟固化成一条命令 | Smoke 21/21 |
| N2 后端无产品版本常量 | **已收口**：`core/constants.py::PRODUCT_VERSION = "1.0.0"`（后端唯一来源）+ `--version`（裸版本号，供脚本取值）；打包脚本强制与 UI pubspec 一致，不一致拒绝打包 | Smoke「升级：版本识别」 |
| N3 无依赖清单 | **已收口**：`requirements-release.txt`（运行时第三方 = ddddocr==1.6.1，验证码识别；认证主体纯标准库）+ `README_RELEASE.md` 准确写明联网/离线边界 | 文档 + 打包含入 |
| N6 %APPDATA% 无卸载清理 | **已收口**：`卸载.bat` 新增**独立**询问（默认 N）"界面设置与背景图缓存"；与凭据清除**永远分开确认**，无"一键删全部" | Smoke「卸载：界面设置清理动作」+「卸载脚本：分开询问」 |
| N7 升级无版本识别 | **已收口（最小实现）**：`--version` + 安装时读写 `data/version.txt`；same/版本变化提示 + 降级注意事项；**不做**在线自更新（§十七 允许绿色目录为正式形态） | Smoke「升级：版本识别」+「升级：数据保留」 |
| N4 `service --account user` | **保留 NOT VERIFIED**：测试范围限制（需该账户登录密码），不是产品功能故障 | Known Limitations |
| N5 真实校园认证 | **保留 NOT VERIFIED**：本轮明确不做（离线/mock 已覆盖） | Known Limitations |

**Release Artifact（最终）**：`release/CampusLink-1.0.0.zip` + 布局 `release/CampusLink-1.0.0/`
（内含 `RELEASE_MANIFEST.json`：product/version/build_time/双仓 commit/artifact/tree_sha256/size/file_count）。

**最终回归**：发布冒烟 **21/21** · backend gate **11/11** · UI flutter test **189/189** · analyze **0** ·
release build PASS · NO DRIFT · 冻结区 diff 空 · 双仓库工作区干净。

---

## 11. 2026-10-05 补遗：发布启动链修复（「Backend unavailable」真实缺陷）

**Root cause**：生产形态（`安装.bat` 的 ONLOGON 任务）只跑 `--watch`，而 API 只有
**手动**入口 `--api` ⇒ 生产链路上**没有任何东西写过 `data/api.json`**，用户双击
界面必然 Backend unavailable。

**为什么发布冒烟没抓到**：冒烟是"先手动 `--api` 再开 UI"，隐含了"后端已在跑"的
假设 —— 正是本缺陷的盲区。冒烟已重构为**真实用户顺序**（UI 先行）。

**Fix（方案 A：修启动链，不让 UI 乱找 Python / 不新增 API）**：
`--watch` 以**后台线程**承载同一个 `api.server.serve_forever`（复用现有 server，
不加端点、不改 localhost/Origin 安全边界、防重复仍由 `claim_discovery` 把守；
`--no-api` 可关）。顺带修掉一个**既有挂死缺陷**：claim 拒绝路径调用 `shutdown()`
死等一个从未启动的 serve 循环 → "第二个 `--api` 永不退出"（改为 `close()`）。

**Startup chain（用户视角）**：`安装.bat` → 计划任务 ONLOGON（装完立即 `/Run` 一次）
→ 守望进程 = watchdog + localhost API（动态端口写 `data/api.json`）→ 双击 UI →
发现 → Connected；后端未起时 UI 诚实显示 unavailable 并按 15/30/60s 退避**自动重连**。

**Tests**：`api_unit` A8.1–A8.4（79/79，真 socket + 真发现文件）；release smoke
重构为用户顺序 **25/25**（Case B 双击先行 / Case A 任务形态 / 不重启恢复 / 防重复 /
动态端口）。**边界**：开发机上 Case A 实跑被生产守望的**机器级单实例互斥**挡住
（单实例语义正确，用户机不受影响），任务形态的 API 承载由 A8 组钉死；服务形态
（`--account`）入口未接入承载（其 UI 连接行为与此前一致）。
