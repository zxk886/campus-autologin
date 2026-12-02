# FINAL CAPABILITY GAP AUDIT（2026-10-05）

> **性质**：只读审计 + 收口。**后端本轮 0 行改动**（`git diff` 对 `src/` 为空）；
> UI 只改两处"硬编码真值"的诚实性问题（见 §10）。
> **方法**：结论只来自**代码 · 测试 · 真实行为**三样 —— 不据 UI 文案推断能力是否存在。
> 基线：backend `47d0103` · UI `33ecf94`（+ 本轮修正）；backend gate 11/11 · UI flutter test 185/185。
> 上游：`CREDENTIAL-WRITE-SECURITY-REVIEW-2026-10-05.md` · `CREDENTIAL-POST-HARDENING-AUDIT-2026-10-05.md`

分类词表（本文件只用这七个）：

```text
REAL            真有实现、真被执行，且已接通到该它出现的地方
LOCAL           只在本机/本进程内完成（不涉及后端）
BACKEND_MANAGED 后端有真实行为，但**没有写入口**；UI 只能只读显示真值
READ_ONLY       有数据来源，但语义就是"看"，不可写
UNSUPPORTED     后端**没有**该语义（不是"还没做"，是"不存在"）
DEAD_CODE       生产对象图里没人调用（或只有测试用）
BLOCKED         有真实能力，但当前形态**无法安全接入/验证**
```

---

## 0. 四个重点的结论（先给答案）

| 重点 | 结论 | 一句话依据 |
|---|---|---|
| **A. Autostart** | `BACKEND_MANAGED` + `READ_ONLY` | 机制齐全（计划任务 / Windows 服务），但**创建**只在 `scripts\安装.bat`；Python 侧无程序化入口；`/api/status` 只报状态；**无任何写端点** |
| **B. Disconnect** | `UNSUPPORTED` | 全仓（`src/`）**不存在**任何门户下线实现；`POST /api/login` 只有正向认证；UI 已如实显示 `Not supported` 且**不发请求** |
| **C. Clear Logs** | `LOCAL`（只清视图）+ 后端能力 `BLOCKED` | `core/logio.py::clear_logs()` **真实存在**，但**没有 CLI、没有 API 入口**；加 HTTP 端点会新增破坏性写面 → 本轮不做 |
| **D. service `--account user`** | **NOT VERIFIED**（非阻塞） | 安装该形态**必须提供该账户的 Windows 登录密码**（`servicectl.py:574-579`，交互 `getpass`）→ 本机不做；**而当前真实自启形态是计划任务**（实测 `mode=task, ok=true`）且该形态**已实测**可用 |

---

## 1. 全能力事实表

| 能力 | 当前实现 | 真值来源 | UI 状态 | 后端状态 | 测试覆盖 | 分类 |
|---|---|---|---|---|---|---|
| 认证 | `POST /api/login` → `login_manager` | 后端 | 连接页按钮（有凭据时）/ 托盘 | **REAL**（冻结） | api_unit 75 · login_ui · capability_honesty | REAL |
| 状态读取 | `GET /api/status` | 后端 collect_status | Dashboard/Devices/History 汇总 | REAL（冻结） | status_unit 24 · api_unit | REAL |
| 日志读取 | `GET /api/logs?lines&which` | 后端 `read_log_tail` | Logs 页（含 service 日志切换） | REAL（冻结，只读、行数硬顶 5000） | api_unit · logs_page_integration | REAL |
| 配置读取 | `GET /api/config` | 后端五项 + 来源 | 设置页「后端生效配置（只读）」 | REAL（冻结，**无写端点且将来也不会有**） | settings_unit 52 · settings_api | READ_ONLY |
| 历史读取 | `GET /api/history`（游标） | SQLite events 台账 | History 页（真实台账 + 翻页） | REAL（冻结） | api_unit A7 · history_page_integration | REAL |
| 凭据：来源 | 凭据管理器优先 → DPAPI 回退 | 实测：同用户=CM；SYSTEM=machine-scope | 设置页「凭据状态（只读）」 | REAL（冻结） | db_unit F/G 组 · M-C/M-D 变异 | REAL |
| 凭据：写入 | UI 认证前写凭据库（+ 后端 `--set-password`） | 凭据库 / config | 连接页提交（无「编辑凭据」入口） | REAL（冻结） | E 组 · app_controller_settings | REAL |
| 凭据：清除 | `--purge-credentials`（UI 子进程调用） | 后端 purge + `/api/config` 复核 | 设置页「Clear credentials」（危险操作） | REAL | db_unit D8/D10/G · settings_clear_credentials 11 项 | REAL |
| **自启状态** | `autostart_status()` | **实测** `{"mode":"task","ok":true,"text":"计划任务（登录后启动；服务未安装）—— 不需密码"}` | 设置页「开机启动」（开关置灰，显示真值） | REAL（只读） | status_unit · settings_ui | BACKEND_MANAGED |
| **自启写入口** | 仅 `scripts\安装.bat` / `卸载.bat`（`schtasks`） | —— | **无控件**（不伪造） | 无 CLI/API | static_audit 脚本规则 | BACKEND_MANAGED |
| **断开/注销** | **不存在** | —— | 「断开连接」置灰 + `Not supported`，**不发请求** | 无 | capability_honesty | UNSUPPORTED |
| **清空日志（后端文件）** | `core/logio.py::clear_logs()`（改名备份 → 截断；可选清归档） | —— | 菜单/弹窗明确写「清空日志**视图**」，结果提示"后端文件未被修改" | **函数存在但无入口** | logs_page_integration（文案）、无入口测试 | BLOCKED |
| **清空日志（界面视图）** | `AppController.clearLogs()` → `LogService.clear()` | 前端内存 | 同上 | 不涉及 | logs_page_integration · real_services | LOCAL |
| 网络探测/延迟 | `GET /api/status?deep` + 客户端测往返 | 后端 + 客户端 | Dashboard 指标 | REAL | status_unit · real_services | REAL |
| 设备信息 | `GET /api/status` 的 `network.*` + `Platform.localHostname` | 后端 + 平台 | Devices 页（无值即「暂未获取」） | REAL（公网 IP / MAC **无数据源**） | devices_history_ui | READ_ONLY |
| 公网 IP / MAC | `RealNetworkService.getPublicIp() => ''`（明确不伪造） | 无 | 「暂未获取」+ 说明 | UNSUPPORTED | real_services | UNSUPPORTED |
| 外观 / 昵称 / 关闭行为 | `FileSettingsRepository`（`%APPDATA%`） | 本地文件 | 设置页可改 | 不涉及 | app_settings · settings_flush | LOCAL |
| 网络检测间隔 | 同上（**只影响 UI 轮询**，不改后端节奏） | 本地文件 | 设置页滑块可改 | 不涉及 | settings_ui | LOCAL |
| 系统托盘 | `AppTray`（`tray_manager`） | 前端 | 托盘菜单（连接/显示/退出） | 不涉及（动作转 AppController） | capability_honesty（纯函数） | LOCAL |
| 「自动连接」 | **守望**在跑 = 断线自愈 | `GET /api/status` 的 `watch.running` | 开关置灰 + 显示**守望真值**（本轮修正） | REAL（冻结） | capability_honesty（新） | BACKEND_MANAGED |
| 「失败重试」 | 退避 + watchdog（策略冻结） | 后端代码（非运行时状态） | 开关置灰 | REAL（冻结） | watch_unit 46 · unit_core 135 | BACKEND_MANAGED |
| 「保存日志」 | 后端自己写 `data/autologin.log`（按字节轮转） | 后端 | 开关置灰 | REAL（冻结） | static_audit · api_unit | BACKEND_MANAGED |
| 「连接模式」 | 后端无 mode 概念 | —— | 控件禁用 + `Not supported` | UNSUPPORTED | settings_ui（禁用断言） | UNSUPPORTED |
| 「启用代理」/ 高级网络 | 无实现 | —— | `_DisabledSwitch` + "接入真实网络服务后开放" | UNSUPPORTED | settings_ui | UNSUPPORTED |
| 日志保留期 | 后端按**字节**轮转，无保留期设置 | —— | 下拉禁用 + `Not supported` | UNSUPPORTED | settings_ui | UNSUPPORTED |
| `AutostartService` 抽象 | 生产**不注入**、全库无调用 | —— | 无 | —— | 仅 test/（MockAutostartService） | **DEAD_CODE** |

---

## 2. A. Autostart（§三）

**结论**：`BACKEND_MANAGED` + `READ_ONLY`。**不实现 UI 开关**。

事实（逐条）：

```text
创建计划任务     scripts\安装.bat:70
                 schtasks /Create /TN "CampusNet-AutoLogin"
                   /TR "\"!PYW!\" \"%ROOT%src\autologin.py\" --watch" /SC ONLOGON /F
                 → 同批 :77 schtasks /Run（装完立刻跑一次）
删除计划任务     scripts\卸载.bat:12（schtasks /Delete /TN ... /F）
                 Python 侧只有 servicectl._try_remove_task():492-512，
                 且**不是独立开关** —— 只在 install(..., remove_task=True) 内部调用
服务形态         scripts\安装服务.bat:60 → servicectl.py --install --root <root>
                 servicectl.install(account="user"|"system", ...):515-517
状态（只读）     api/routes/status.py:46-48  SERVICE_KEYS 含 autostart_mode/ok/text
                 application/status_manager.py:228-231 由 autostart_status() 填充
                 实测：{"mode":"task","ok":true,"text":"计划任务（登录后启动；服务未安装）—— 不需密码"}
写入口           api/router.py:60-66 只有 5 个端点（4 读 + POST /api/login）
                 注册表 Run 键：src/ 下 winreg/HKEY **零命中**
```

**处置**：保持只读 + 归属文案。**不新增 HTTP 端点、不新增 CLI 开关**（§三：只有"现有架构已提供安全、明确、可验证的写入口"才实现 UI 控制 —— 现在没有）。
**备注**：真实自启形态是**计划任务**，它"登录后启动、不需存密码"，正是最省事也最安全的形态；服务形态是给"没登录也要认证"准备的，属于可选部署。

---

## 3. B. Disconnect（§四）

**结论**：`UNSUPPORTED`。后端**没有**任何门户下线语义，`UI 必须继续显示 Not supported`（已经是了）。

```text
全仓搜索（src/）：logout / disconnect / logoff / 注销 / 下线 / portal_logout
  命中全部无关：network/health.py 的 WIFI_DISCONNECTED（网卡枚举）、
  servicectl/constants 的"注销计划任务"、status_manager 的网卡映射
最接近的东西（都不是注销）：
  probe_online / check_online  只探测在线，不改变门户会话
  portal.probe.portal_state()  只读探测门户可达性
  README.md:99 记录的门户登出接口 POST /portalLogout.wlan —— **纯逆向结论，代码里没有实现**
POST /api/login 附近的反向动作：无（api/routes/login.py:37-77 只有认证 + 回一份浅状态）
```

UI 现状（已诚实，**本轮不改**）：

```text
real_connection_service.dart:43   bool get disconnectSupported => false;
real_connection_service.dart:88-90 Future<void> disconnect() async { /* 后端无端点：不伪造 */ }
connection_page.dart:139/142      onPressed: null + Text(kNotSupportedLabel)
app_tray.dart:16-18               '断开连接（后端未支持）' + disabled: true
app_controller.dart:655-662       万一被调用：只写一行 warning 日志后 return（不发请求）
```

**若将来要实现**（必须先有后端契约）：验证清单已写明 —— 不得偷偷调 login、不得改 watchdog 重试策略、不得改 health cadence、不得破坏 single-instance；且需要新契约 + 新安全评审。

---

## 4. C. Clear Logs（§五）

**结论**：界面侧 = `LOCAL`（只清视图，文案已如实 ✓ 本轮再收紧一处）；后端侧 = 能力真实存在但 `BLOCKED`（无入口，且**不新增破坏性 HTTP 端点**）。

真实日志模型（三条，逐字来自代码）：

```text
写入    core/logio.py:40-54   open(path, "a") 追加；写前 rotate_log()
轮转    core/logio.py:97-130  超阈值 os.replace(path, path + ".old") → .old.1
        阈值：LOG_ROTATE_BYTES=512KB（autologin.log）/ SERVICE_LOG_ROTATE_BYTES=256KB（service.log）
清空    core/logio.py:131-158 clear_logs(include_archive=False)
        · 先把非空主日志 rename 成 autologin.log.ui-bak（**可恢复**）
        · 再开一份空文件
        · include_archive=True 时顺带删 .old / .old.1
两路日志 core/constants.py:142-145  LOG_PATH=autologin.log / SERVICE_LOG_PATH=service.log
```

入口现状：

```text
CLI   src/cli/main.py 的参数表里**没有** --clear-logs（全仓 grep 0 命中）
API   api/routes/logs.py:6-8 明确写着：清日志**不提供** HTTP 入口
      ——"那是有破坏性的动作，而 localhost API 的调用方画像是'一个刚打开的设置页'，
         不是'有意的运维操作'"
契约  ui/contract.py:461 声明 Backend.clear_logs 存在（旧 Tk 界面同进程可直接调）
应用层 application/log_manager.py:19-22 明确只读（"本模块没有任何写/清/轮转动作"）
```

**处置（按 §五 情况 1 + 情况 3 的组合）**：

1. 保持"只清界面视图"，**并把名字说清楚**：菜单项与弹窗标题由 `清空日志` 改为 `清空日志视图`
   （正文与结果提示本来就写明"`data/autologin.log` 不会被修改"）；
2. **不**为它新增 HTTP 端点（见 §8 的安全评估）；
3. 后端已有 `clear_logs()` 且实现是"改名备份 + 截断"（可恢复），将来若要接，**推荐 CLI 缝**
   （与 Clear credentials 同款：显式 `--clear-logs` + `--yes` + 复核），而不是拓宽 HTTP 写面。

---

## 5. D. Service identity / `--account user`（§六）

**结论**：**NOT VERIFIED**（不伪造 PASS），且**非阻塞**。理由是硬性的：

```text
servicectl.py:568-579   --account user（默认）分支：
    start_name = ".\<当前用户>"
    if not pwd: 交互 getpass 要"该账户的 Windows 登录密码"（SCM 存进 LSA 机密）
    空密码 → 直接取消
   → 本机做真实安装级验证**必须提供该账户密码**；我们既不收集也不假设它（不伪造 PASS）
servicectl.py:559-566   --account system 必须显式 --allow-machine-scope（改用机器作用域加密）
全仓无 LoadUserProfile / 用户配置单元处理（搜 profile 仅注释）
实测（只读）servicectl --status → "未安装（err=1060）"；--autostart-check → "当前自启形态：task"
```

**已实测的身份 × 凭据来源矩阵**（上一轮 §2，本轮复核仍成立）：

```text
交互用户                → 凭据管理器（可读，压过 config 里两份密文）        VERIFIED
Task Scheduler 同用户   → 凭据管理器（与 UI 写入的是同一条目）              VERIFIED  ← 真实部署形态
LocalSystem + machine-scope 密文 → 机器作用域 DPAPI 回退（可用）           VERIFIED
LocalSystem + 仅 user-scope 密文 → 拿不到凭据（不崩、不猜、跳过认证）       VERIFIED（= 文档化限制）
--account user 服务（会话 0）  → ？                                        **NOT VERIFIED**
```

**为什么非阻塞**：当前真实自启形态是**计划任务**（实测 `mode=task, ok=true`），它按"登录后启动"运行在**同用户交互令牌**下 —— 这一格**已实测**；`--account user` 服务只在"没登录也要认证"时才有意义，属于可选部署。
**将来要验的配方（留给有密码可用的场合）**：隔离环境 → `安装服务.bat --account user`（隔离 root + 测试凭据）→ 只查"凭据来源选择/失败回退"→ 完整 `卸载服务.bat` + 删测试数据。

---

## 6. 假开关与死代码（UI 侧）

**被禁用的 6 处"开关/下拉"（全部 `onChanged: null` / `enabled: false`，副标题写明归属）**：

```text
connection_settings_group.dart:45-50   自动连接      ← 本轮改为显示**守望真值**（原为硬编码 true）
connection_settings_group.dart:57-61   开机启动      ← 真值来自 /api/status（原本就对）
connection_settings_group.dart:66-70   失败重试      策略冻结
connection_settings_group.dart:77+     连接模式      后端无该概念 → Not supported
log_settings_group.dart:28-32          保存日志      后端自己写
log_settings_group.dart:43             保存时间      后端按字节轮转 → Not supported
advanced_settings_group.dart:85-89     启用代理      _DisabledSwitch
```

**DEAD_CODE**：

```text
lib/core/services/autostart_service.dart     抽象存在，但 main.dart:114-116 明确"生产不注入"，
                                             全库无任何调用点（AppController.autostartService 无人用）
lib/data/services/mock_autostart_service.dart 只在 test/ 被实例化（19 处）
lib/data/services/mock_*.dart（connection/network/log）、mock_scenario.dart
                                             生产不注入，仅测试/预览用
```

**处置**：本轮**不删**（§一：不为顺手优化做重构；删它会牵动 19 处测试引用）。已如实记为 DEAD_CODE，留给"清理轮"。

---

## 7. 端点面（写面）现状

```text
GET  /api/status · GET /api/logs · GET /api/config · GET /api/history   ← 只读
POST /api/login                                                        ← 唯一"触发动作"端点
OPTIONS → 405（CORS 不发头）；非回环 / 跨站源 → 403；只绑 127.0.0.1
UI 唯一的**破坏性**动作（凭据清除）走**子进程 CLI**，不占 HTTP 面
```

即：**UI 能碰到的写面 = 1 个触发端点 + 1 条受控子进程缝**。

---

## 8. 安全评估：若将来给"清空后端日志"加入口（§五 情况 3）

| 维度 | 加 `POST /api/logs/clear` | 加 CLI `--clear-logs`（推荐） |
|---|---|---|
| localhost 写面 | **扩大**（第 2 个写端点，且直接删/截断文件） | 不扩大（HTTP 面不变） |
| CSRF / Origin | 已回环 + Origin 校验，但浏览器里任意脚本仍能打回环端口 → 一次"点开恶意页"就可能清空日志 | 不存在网络面 |
| 破坏性语义 | 需要新的确认机制（HTTP 无 stdin）→ 只能靠"调用方自觉" | 与 purge 同款：字面量确认 / `--yes` + 复核 |
| 范围 | 必须回答"清 main? service? 归档?"（现实现有 `include_archive` 三态） | 同样，但可用开关表达 |
| 可恢复性 | `clear_logs()` 会留 `.ui-bak`，但 HTTP 调用方无法看到"备份在哪" | CLI 会打印摘要（与 purge 的"将要处理"同款） |
| 结论 | **不做** | 留待专门一轮（需契约声明 + 测试 + 安全评审） |

---

## 9. 本轮修改（与"0 后端"）

```text
后端：0 行（git diff -- src/ 为空；冻结区 diff 为空）
UI  ：2 处诚实性修正（不改任何数据来源，不新增能力）
  ① 自动连接：Switch(value: true) → **守望真值**（/api/status 的 watch.running）+
     后端不可用时说"未取到后端状态"，不谎称"开着"也不谎称"未运行"
  ② 「清空日志」菜单项与弹窗标题 → 「清空日志视图」（后端文件不会被删，名字里就说清）
  测试：+1 项（capability_honesty：守望真值三态 + 三个开关一律不可改）
```

---

## 10. 未完成能力 / 风险 / 发布阻塞项

```text
未完成（保持 honest unsupported，非缺陷）：
  · 自启开关（无安全写入口）           · 断开/注销（后端无该语义）
  · 端口/代理/DNS/MTU 等高级网络       · 日志保留期（后端按字节轮转）
  · 公网 IP / MAC（无数据来源）        · 凭据**编辑** UI（需单独安全评审）

验证缺口（NOT VERIFIED，非阻塞）：
  · service --account user 身份下的凭据可用性（需该账户 Windows 登录密码；当前部署形态是计划任务，已实测）

风险（真实存在，已量化）：
  R1 假删除/假清除 —— 已由 G5/G6/G7 + 11 项 UI 测试钉死（不是文案承诺）
  R2 服务形态凭据缺口 —— 文档化（不崩、不猜、跳过认证并写日志）
  R3 DEAD_CODE（AutostartService 等）—— 记为清理债，不影响行为
  R4 清空日志的接口缺口 —— 已用"视图"命名消除歧义；将来接入只走 CLI 缝

发布阻塞项：**无**（backend gate 11/11 · UI 185/185 + 本轮 1 项 · analyze 0 · build PASS
            · 无冻结区 diff · 无契约漂移 · 无凭据明文 · 无假能力 · 无未登记破坏性动作
            · 无隐藏登录 · 无临时残留 · 工作区干净）
```
