# CREDENTIAL WRITE —— 安全评审（2026-10-05）

> ## ✅ 已实施（同日，CREDENTIAL SECURITY HARDENING）
>
> 本轮按 §14 的 1–4 项做了**最小硬化**（**没有**新增任何凭据 API、**没有**扩大凭据范围、
> **没有**自动删除旧密文）。凭据来源的**诚实表述**如下（§十五 要求，不得写成"唯一真源"）：
>
> ```text
> PRIMARY CREDENTIAL SOURCE:
>   Windows Credential Manager for same-user interactive/task execution
>
> COMPATIBILITY FALLBACK:
>   existing DPAPI password_dpapi for service/system contexts
> ```
>
> | 项 | 落地 |
> |---|---|
> | 后端凭据缝 | `database/config.py::get_credentials` = **凭据管理器优先**（`CampusLink/login`）→ 读不到/读取失败回退既有 DPAPI 链路（用户 → 机器作用域，**逻辑逐字未改**）；来源变化时记一行 `Credential source: Windows Credential Manager / DPAPI fallback / none` |
> | 凭据管理器访问 | `core/wincred.py`（ctypes `CredReadW`/`CredWriteW`/`CredDeleteW`，无新依赖；认证链只读；**不抛异常**；UTF-8 解码与 UI 的 `utf8.encode` 逐字对齐） |
> | CLI | `--set-password` 口令改 `getpass.getpass`（**不回显**）；参数名 / 退出码 / 安装流程不变；新增一行 `Credentials updated` 固定审计文案 |
> | UI 顺序 | **先写凭据库，再认证**：写失败 → **不发起认证**，`Unable to save credentials — …`；认证失败**保留**刚保存的凭据（§六/§七） |
> | UI 明文生命周期 | 提交后立刻 `_pwdCtrl.clear()`；长期状态只留账号/学校（`_credential` 的口令置空，§八）；`CredentialStore.save` 改为**如实回报是否写入** |
> | 迁移 | **不自动删除** `password_dpapi`（§十四）；仅在显式动作里才清 |
> | 测试 | 后端 `db_unit` +12（72→84）：优先级 / 回退 / 读失败回退 / none / **真实 Win32 往返** / 明文不落任何文件 / 不自动删旧密文 / CLI 走 getpass；UI `credential_hardening_test.dart` 8 项：写→认证顺序 / 写失败即停 / 失败保留 / 清空输入框 / 无第二存储 / 泄露审计 / 真实往返 |
> | Mutation | **M-C1**（缝里去掉凭据管理器读取）→ `F1.1/F1.2` 红；**M-C3**（CLI 退回 `input()`）→ `F7.1` 红；**M-C2**（UI 跳过认证前写凭据）→ 顺序用例红（`Actual: ['login']`） |
> | 验证 | 后端 `gate 11/11`（db_unit 84/84 · unit_core 135/135 · watch_unit 46/46 · static_audit OK）；UI `analyze 0` · `test 165/165` · `build PASS` · `NO DRIFT` |
>
> ### 后续（同日 POST-HARDENING AUDIT，见 `CREDENTIAL-POST-HARDENING-AUDIT-2026-10-05.md`）
>
> - **服务身份已实测**（不再是 `NOT VERIFIED`）：交互用户与计划任务（同用户，交互令牌）
>   都从 **Windows 凭据管理器**取凭据（压过 config 里的密文）；**LocalSystem 读不到用户凭据库**，
>   回退到 **machine-scope DPAPI**（有该密文则可用，只有 user-scope 则明确拿不到）。
>   仍**未实测**的只剩 `--account user` 服务形态（需安装真实服务）。
> - **修掉两处 correctness 缺陷**：① 状态接口在"只用过界面"的现场**谎报未配置**（它原来只看 config）；
>   ② `--purge-credentials`（卸载链路共用）**不清凭据库条目**，于是"已彻底清除"是假话。
> - **Delete 语义已钉死**（`DELETE_SEMANTICS_READY`）："清除凭据"必须清掉凭据库条目 + config 的
>   四个口令键，且界面的"已清除"**以后端 `/api/config` 真值为准**；只删主来源不得报成功。
> - **`password_dpapi` 结论：KEEP FALLBACK**（不自动删除）—— 凭据库条目缺失的同用户现场、
>   `--account user` 服务形态、以及 LocalSystem 的 machine-scope 都还依赖 DPAPI。

> **性质**：**安全评估，不是 CRUD 实现**。本轮**不改任何生产代码**、**不加 endpoint**、**不改 UI 功能**。
> **结论**：`CREDENTIAL_WRITE_NEEDS_SECURITY_HARDENING` —— 安全边界**尚未**完全明确，下一轮**不允许**直接实现；
> 本文给出最小硬化清单与推荐架构（**不用**任何凭据写 API）。
> **实现落地时的位置**：后端侧设计在下一轮实施时移入 `campus-autologin/docs/`（与 `BACKEND-CONTRACT-history-*` 同规）。

---

## 1. Current Credential Flow（当前真实现状）

```text
① 用户录入（两条互不相干的入口）
   UI  连接页表单  ──► Credential(account, password) ──► AppController.connect()
                                                        └─ 成功后 _persistCredential()
                                                            └─► Windows 凭据管理器
                                                                target = "CampusLink/login"
                                                                （单条 entry：UserName=account, Blob=password）
   CLI --set-password ──► input() 明文 ──► DPAPI(user scope) ──► data/config.json: password_dpapi
                                                        └─► SQLite config 表（镜像）

② 认证（只有后端会用口令）
   /api/login → login_manager.ensure_login() → get_credentials(conf)（DPAPI 解密）
              → do_login(..., user, pwd, ...) → RSA 加密 → 门户

③ UI 侧那份口令**没有任何生产消费者**：
   Credential.password 只被 connect() 原样带着走；真实路径 login() 只发 {"force": bool}
   （Mock 路径才用 password 选场景，仅测试/预览）
```

关键事实（均逐字核对过）：

| 事实 | 证据 |
|---|---|
| UI 写凭据：**单条 entry、一次 `CredWriteW`**（username + password 同一 entry）→ **原子** | `windows_credential_store.dart:124-144`（`cred.type=1`、`persist=2`、`credWrite(structPtr, 0)`） |
| UI 只在**认证成功**后保存 | `app_controller.dart:461` / `:525` → `_persistCredential`（`:1183-1196`） |
| UI 启动时把口令**读回内存** | `main.dart:71-84` → `initialCredential` → `app_controller.dart:99` `_credential` |
| 后端凭据：`username` + `password_dpapi`（DPAPI **用户作用域** `dwFlags=0`） | `core/crypto.py:79/81`；`cli/main.py:93-94` |
| 明文键 `password` 永不落盘 | `database/config.py:61` `conf.pop("password", None)` |
| `login_manager` 取凭据的**唯一缝** | `login_manager.py:45` import、`:98` `get_credentials(conf)` → `:229 do_login(..., user, pwd, ...)` |
| `POST /api/login` **不含任何凭据** | `real_connection_service.dart:51-54` `{'force': force}`；测试断言 `bodies.single.keys == ['force']` 且 body 不含 password/账号（`login_api_test.dart:285-299`） |
| 后端**完全不读** Windows 凭据管理器 | 全仓 `CredRead/CredWrite/win32cred/cmdkey/CRED_TYPE` → **0 命中** |
| `--set-password` 用 `input()`（**回显**），无 argv/env 传口令路径 | `cli/main.py:86-87`；全仓无宽带口令的 `--password`/env 入口 |
| API 层**没有任何** token/nonce/同用户校验 | `src/api/` grep `token|nonce|Authorization|SO_PEERCRED|GetExtendedTcpTable` → 仅注释命中 |

---

## 2. Source of Truth（结论：**当前有两个**）

| 真源 | 位置 | 作用域 | 谁在用 |
|---|---|---|---|
| **A. Windows 凭据管理器** | target `CampusLink/login` | 当前用户的凭据库 | 只在 UI 启动/保存；**真实认证不用它** |
| **B. 后端 `data/config.json`**（+ SQLite `config` 表镜像） | `password_dpapi` | DPAPI **用户作用域** | **唯一真正认证的那一份**（`get_credentials`） |

**这是本轮最重要的发现**：同一口令被存了**两份**，其中 UI 那份在真实后端下**没有任何消费者**
（`Credential.password` 被 `login()` 忽略；只有 Mock 场景用它选分支）。
两份还会**各自陈旧**（§八-10 的 stale credential 风险今天就成立：改后端密码不会更新 UI 那份，反之亦然）。

**推荐的真源（下一轮目标）**：

```text
Windows 凭据管理器（当前用户作用域，单条原子 entry）= 唯一真源
        ↑ 写入：UI（已有实现）        ↓ 读取：后端（新增能力）
后端 config.json 的 password_dpapi 在迁移完成后**清除**（保留 username —— 非机密）
```

理由：**无需任何密码跨进程传递**，无需新端点的认证边界，且 `get_credentials()` 是现成的缝。

---

## 3. Identity / Scope（谁以什么身份运行）

| 形态 | 进程 | 身份 | 与 UI 同用户？ | 能读用户作用域密文？ |
|---|---|---|---|---|
| UI | `campus_net.exe` | 交互登录用户 | —— | ✅（它自己写的） |
| API | `autologin.py --api`（**手敲**，无自启） | 交互登录用户 | ✅ | ✅ |
| 守望（默认自启形态） | 计划任务 `CampusNet-AutoLogin`，`schtasks /SC ONLOGON`（**无 `/RU`**、不存密码） | 交互令牌 = 同一用户 | ✅ | ✅ |
| 守望（可选服务） | `CampusAutoLoginService`，会话 0 | `--account user`：同一账户但**会话 0**；`--account system`：**LocalSystem** | ⚠ / ❌ | ⚠ 不保证 / ❌ 不能 |
| CLI `--set-password` | 用户终端 | 交互用户 | ✅ | ✅（它自己加密的） |

**判据**：`servicectl.py:559-593`（`start_name = ".\<当前用户>"` 或 `None` + `CreateServiceW`）、`安装.bat:70`、`api` 无自启（`docs/v3-next-phase-planning-2026-10-05.md:45`）。
**结论**：默认（task）形态下 UI / API / 守望**同一用户** → "UI 写凭据库、后端直接读"**成立**；
服务形态下**不保证**（这正是既有 DPAPI 用户作用域失效、需要机器作用域的场景，见 §4）。

---

## 4. Secret Exposure Matrix

| Location | Current | Risk | Future Allowed |
|---|---|---|---|
| 内存（后端） | DPAPI 解出后为 Python `str`，随调用链到 `do_login` 再 RSA；**无清零** | **RISK**（Python 无法可靠擦除；进程内可见） | YES（不可避免，限生命周期） |
| 内存（UI） | `AppController._credential` 持明文**整个进程生命周期**（启动读回）；连接页 `_pwdCtrl` 提交后**不清空** | **RISK**（可缓解） | 只允许"写入期间短暂持有" |
| 进程参数 argv | **无**（宽带口令不走 argv；服务账户密码走 `CreateServiceW` 是另一件事） | SAFE | **NO** |
| 环境变量 | **无** | SAFE | **NO** |
| `config.json` | `password_dpapi`（DPAPI 用户作用域）；明文键被 `pop` | **MITIGATED**（原子写 + `.bak` 清理后内容） | 仅**密文**，且推荐**逐步退役** |
| SQLite `events` / `state` | 不含口令（`CREDENTIAL_KEYS` 与 purge 自检覆盖） | SAFE | **NO** |
| 日志（后端 / UI） | 后端：`--set-password` 只打印固定文案；UI：`debugPrint` 只打异常类型/错误码，`_notifyLog` 只带 `school` | **MITIGATED** | 只允许 `Credentials updated/removed` + 账号脱敏 |
| localhost API | `/api/login` body 只有 `{"force":…}`；**无凭据字段** | SAFE（现状） | **仅在有同用户边界时**才允许（见 §6） |
| Windows 凭据管理器 | UI 已写（`CRED_TYPE_GENERIC` + `CRED_PERSIST_LOCAL_MACHINE`，用户凭据库） | **MITIGATED**（OS 存储、单条原子） | **YES（推荐作为唯一真源）** |
| 临时文件 / crash dump | 未发现写口令的路径；DPAPI 密文可能进 `.bak`（已明确不留明文） | SAFE | **NO**（明文临时文件一律禁止） |
| 异常信息 | UI：`ApiHttpError/ApiDecodeError/ApiContractError` 只带状态码/字段名，不带 body；后端：不把口令写进异常 | SAFE | **NO**（异常不得含口令） |
| 截图 / 诊断输出 | `--set-password` 的 `input()` **回显口令到终端** ✗（可被截图/录屏） | **RISK** | **NO**（应改 `getpass`） |
| 陈旧凭据 | **两份真源各自陈旧**（今天已成立） | **RISK** | 单一真源 + 迁移时清除旧密文 |

---

## 5. Threat Model

| 攻击面 | 今天能做什么 | 加"凭据写端点"后的变化 | 判定 |
|---|---|---|---|
| 恶意网页（浏览器） | `Origin`/`Sec-Fetch-Site` 拒 403；`OPTIONS` 405 且**不发 CORS 头**；无 CORS 即无预检通行 → 诱导失败 | 同左（表单型 POST 也带 `Origin` → 403） | **MITIGATED**（浏览器侧） |
| 同用户本地进程 | 能读 `/api/logs`、`/api/config`、能触发 `/api/login`（后端注释：这些**本就有 CLI 等价入口**，不算新能力） | **能覆盖已保存的凭据**（把账号指向攻击者 / 写成垃圾锁死用户）= **新能力** | **BLOCKER**（这就是不能直接加写端点的原因） |
| 其他用户本地进程 | 回环可达（`is_loopback_peer` 只判地址、不判用户） | 同上 | **BLOCKER** |
| 服务 / LocalSystem（可选形态） | 读不到用户作用域密文（需机器作用域，会降低保护强度） | 同上 + 身份更杂 | **RISK**（保持现状，不扩散） |
| 用户误操作 | 无（无写入口） | 打错账号/口令会覆盖旧凭据 → 需要确认 + 可回滚 | **RISK**（设计可解） |
| 凭据陈旧 | 两份真源各自陈旧 | —— | **RISK**（单一真源可解） |

**核心判断**：后端自己在 `routes/login.py:18-26` 给出的"API 没有给它任何新能力"这条论据，
对 `/api/logs`、`/api/config`、`/api/login` **成立**，但**对凭据写不成立** —— 覆盖凭据是本机任意进程
今天做不到的事。因此**在引入同用户边界之前，不得新增任何凭据写端点**。

---

## 6. Endpoint Recommendation（结论：**不加**）

```text
POST /api/credentials      ❌ 不推荐（本轮明确否决）
PUT  /api/credentials      ❌ 同上
```

否决理由（逐条对应任务书 §12/§13）：

1. **没有同用户边界**：API 只判"对端是回环 + Origin 合法"，**不判调用者是哪个用户/哪个进程**（§3、§5）；
2. **会把口令放上 localhost socket**：明文（哪怕 TLS-less 回环）经过进程边界，属于 §六优先级里**最末**的选项；
3. **收益为负**：UI 已经有"写进 Windows 凭据管理器"的能力，后端只要**读**同一目标即可完成闭环 —— 写端点没解决任何问题，只多一个攻击面；
4. 若**将来**确实需要（例如以后前端换成浏览器/WebView2、不能再直连凭据库），**前置条件**是：
   在**用户 ACL 保护的目录**（如 `%APPDATA%\CampusLink\`）放一次性能力令牌，UI 首启读取并随写请求带上；
   令牌随进程轮换、写端点只接受带令牌的请求（`server.py` 前置检查里加一条）。
   —— 这是**独立的硬化项**，本轮只登记设计，不实施。

**推荐架构（无 API）**：

```text
UI：用户输入账号+密码 → 写入 Windows 凭据管理器（已有；单条 entry、原子）
                          （UI 不再保存第二份；不需要预填表单）
Backend：get_credentials(conf)
          ① 先读 Windows 凭据管理器（同用户作用域；ctypes CredReadW，无新依赖）
          ② 读不到 → 回退现有 config.json 的 password_dpapi（向后兼容）
          ③ 迁移成功后清除 password_dpapi（保留 username）
login_manager：**一行不改**（它就是调 get_credentials 的那个缝）
```

服务/LocalSystem 形态读不到用户凭据库时，**保持现有 DPAPI 路径**（不扩大到机器作用域）。

---

## 7. Atomicity

| 层 | 现状 | 结论 |
|---|---|---|
| UI 凭据管理器 | username 与 password 在**同一条 entry**，由**一次** `CredWriteW` 写入（`windows_credential_store.dart:124-144`） | **原子** ✅（`CredWrite` 对同 target 是替换语义 → 失败时旧值不变） ✅ |
| 后端 `save_conf` | 临时文件 + `os.replace`（`config.py:70-74`），`username` 与 `password_dpapi` 在**同一次** dict 写入 | 后端内部**原子** ✅ |
| **跨两处存储** | UI 一份 + 后端一份 | **不原子** ✗ → 半更新（新账号 + 旧口令）今天就可能出现 |

**推荐架构把"跨存储更新"消掉**（只有一处写、一处读），因此**不需要**两阶段提交。

---

## 8. Failure Recovery

- 凭据管理器：`CredWriteW` 失败 → **旧 entry 保持原样** → 无需 rollback（记录并提示即可）；
- 后端（若将来仍写 `config.json`）：一次 `save_conf` 失败 → 磁盘仍是旧 JSON（原子替换）→ 无需 rollback；
- 迁移（读凭据库成功 → 清 `password_dpapi`）：**先确认新源可读再清旧密文**，顺序为
  `读新源成功 → 记一行日志 → 清 password_dpapi`（任一步失败 → 保留旧密文，行为不变）。

---

## 9. Delete Semantics

- **已有**：CLI `--purge-credentials`（要求输入字面量 `PURGE`，两条读路径自检 —— `cli/main.py:175-195,267`；`purge.py:80-154`）；UI 侧 `CredentialStore.delete` 已实现但**未暴露**；
- **建议**（下一轮，非本轮）：设置页加"清除凭据"，沿用同一确认语义（字面量 `PURGE` 或等价二次确认），并**明确**：
  删除后**不自动停止守望**（守望属于冻结区）：`login_manager` 会因 `get_credentials` 为空而跳过认证并写日志
  （`login_manager.py:100` 的既有行为）—— UI 只需**如实显示**"未配置账号"；
- 保留"保留事件流水"的既有选项语义（`--keep-events`）。

---

## 10. Audit Logging

```text
允许： "Credentials updated" / "Credentials removed"（固定文案）+ 账号**脱敏**（沿用 mask.py：138****8000）
禁止： 口令、密文、DPAPI blob、请求体、argv、环境变量、异常里的值
```
- 后端已有脱敏工具（`core/mask.py`）与"绝不回显口令"的既有口径（`credentials_status` 只回布尔）；
- UI 侧日志是内存日志（`LogEntry`），新增凭据操作只允许写固定文案；
- ⚠ 现有 `--set-password` 的 `input()` **回显**属于"用户可见但不进日志"，仍应改 `getpass`。

---

## 11. Test Plan（下一轮实施时必须全绿）

```text
功能： write success · write failure · read after write · overwrite（改账号+口令）· delete
      · 读不到（未配置）· 迁移（凭据库优先 / config.json 回退）
边界： 后端重启 · UI 重启 · 守望重启 · 服务形态（会话 0 / LocalSystem）→ 回退路径生效
安全： permission mismatch（服务读不到用户凭据库 → 明确回退，不静默失败）
      · same-user context（task 形态）· different-user context（不生效且不冒充成功）
      · **password not logged**（逐条日志断言）
      · **password not persisted outside secure store**（settings.json / SQLite / 临时文件）
      · **request body audit**：`POST /api/login` 仍只有 `{"force":…}`；新增任何端点都必须断言 body 无凭据
      · 配置审计：`config.json` 在迁移后不含 `password_dpapi`
原子性： 失败注入（CredWrite 失败）→ 旧凭据仍可用
```

## 12. Mutation / Security Regression（本轮只设计）

| 变异 | 必须变红的测试 |
|---|---|
| 把 `pwd` 拼进任何 `log(...)` / `debugPrint` | `password not logged` |
| 把凭据写进 `state.json` / `events` 表 / `settings.json` | `password not persisted outside secure store` |
| 让 `POST /api/login` 的 body 带上 username/password | `request body audit`（`login_api_test.dart` 的 `keys == ['force']`） |
| 迁移后仍保留 `password_dpapi` | 配置审计断言 |
| 服务读不到凭据库时**假装成功** | different-user context 用例 |

---

## 13. Frozen Backend Impact

```text
retry:     unchanged        watchdog:  unchanged        OCR: unchanged        login: unchanged
本轮：后端 0 行改动（HEAD 13cb897 未变）
下一轮实施（推荐架构）预计只碰：
  · src/database/config.py::get_credentials 内部（**它是缝**，login_manager 不动）
  · 新增 DPAPI 旁边的 ctypes 小模块读取 Windows 凭据管理器（与 core/crypto.py 同风格，无新依赖）
  · 不再触碰：login_manager / watch_manager / domain/backoff / portal/probe / OCR / 五个端点
```

---

## 14. Final Decision

```text
CREDENTIAL_WRITE_NEEDS_SECURITY_HARDENING
```

**必须先解决的最小硬化项（按优先级）**

| # | 风险 | 为什么现有架构无法安全支持 | 最小安全修改 | 涉及进程 | 触碰冻结区 |
|---|---|---|---|---|---|
| 1 | **两份凭据真源**（UI 凭据库 + 后端 `password_dpapi`），且 UI 那份无消费者 | 跨存储更新不原子、会各自陈旧；"谁是真源"没有答案 | 定为**唯一真源 = Windows 凭据管理器**；后端 `get_credentials` 先读它、再回退旧密文；迁移后清除 `password_dpapi` | 后端（读）+ CLI（迁移） | ❌ 不触碰（只改 `database/config.py` 内部） |
| 2 | **API 无同用户边界** → 本机任意进程可覆盖凭据（若加写端点） | 覆盖凭据是**今天不存在的新能力** | **不加任何凭据写端点**；继续走"UI 写凭据库 / 后端读" | 无 | ❌ |
| 3 | `--set-password` 用 `input()` **回显口令** | 口令出现在屏幕（截图/录屏/肩窥） | 改用 `getpass.getpass`（服务安装路径已是这么做的） | CLI | ❌ |
| 4 | UI 明文口令驻留整个进程生命周期 + 表单提交后不清空 | 与"最小暴露"原则冲突 | 提交后清 `_pwdCtrl`；单一真源落地后 `AppController` 不再持口令（只留 account/school 非机密） | UI | ❌ |
| 5 | 服务/LocalSystem 形态读不到用户凭据库 | DPAPI 用户作用域对 SYSTEM 无效（既有约束） | **不扩散**：保持现有回退路径；如需服务形态，文档明确"凭据需重新录入/迁移" | 后端 | ❌ |

**在以上 1–5 完成之前**：`Credentials Write` 在 UI 中保持 **`Not supported — Credential changes require a separate security review`**（当前状态正确，不动）。
