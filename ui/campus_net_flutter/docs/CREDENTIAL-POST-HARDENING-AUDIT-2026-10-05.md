# CREDENTIAL POST-HARDENING AUDIT（2026-10-05）

> **性质**：**验证 + 审计**轮。目标是钉死两个问题：① Service 身份到底能不能拿到凭据；
> ② 未来的"清除凭据"究竟应该清除什么。
> **生产代码只改了两处已实测确认的 correctness 缺陷**（任务书 §十九 的例外），
> **没有**新增凭据 API、**没有**实现 Delete UI、**没有**删除 `password_dpapi`、
> **没有**改 service identity / LocalSystem scope / 认证算法。
> **没有任何真实校园认证**（全程只用 stub 与本地凭据读取检查）。
>
> 上游：`docs/CREDENTIAL-WRITE-SECURITY-REVIEW-2026-10-05.md`（评审 + 硬化）

---

## 1. 结论速览（任务书 §五 / §十八 1–3）

| 身份 | Credential Manager | 实际有效来源 | 判定 |
|---|---|---|---|
| **A. 当前交互用户** | 可读 ✓ | **凭据管理器**（压过 config 里的两份密文） | **VERIFIED** |
| **B. Task Scheduler（同用户交互令牌）** | 可读 ✓ | **凭据管理器**（与 UI 写入的是**同一条目**） | **VERIFIED** |
| **C. Service / LocalSystem** | **不可读** ✗ | user-scope 密文：**拿不到**（GAP）· machine-scope 密文：**DPAPI 回退可用** ✓ | **VERIFIED** |

补充：**`--account user` 服务（会话 0、同账户）** —— 本轮**未安装真实服务**去实测
（安装会写 LSA 机密并常驻服务，任务书 §四 禁止留临时服务）。
该形态下的凭据可用性 = **NOT VERIFIED**（见 §6 的处置）。

---

## 2. 实测矩阵（§二 / §五 / §九）

**实验设计**：三个来源放**三个不同的口令**，于是 `get_credentials()` 回来的那一个
自己就说明了"当时用的是哪个来源"（报告只印标签，不印值）：

```text
CM            = AuditPassword-FROM-CM
user-scope    = AuditPassword-FROM-DPAPI
machine-scope = AuditPassword-FROM-DPAPI-MACHINE
```

`config` 只有账号（无任何密文）的第三组用来验证**状态诚实性**。
测试凭据条目 `CampusLink/login` 测试前**不存在**，测试后已恢复为不存在；
临时计划任务与临时根目录全部删除（脚本自检：`残留=False`）。

```text
identity            root      wincred  有效来源          status.configured  status.detail
current             cmonly    ✓        CM               True   已配置（口令来自 Windows 凭据管理器）
current             useronly  ✓        CM               True   同上
current             machine   ✓        CM               True   同上
task_user           cmonly    ✓        CM               True   同上           ← 同一条目
task_user           useronly  ✓        CM               True   同上
task_user           machine   ✓        CM               True   同上
SYSTEM              cmonly    ✗        none             False  有账号但没有口令，请重新录入
SYSTEM              useronly  ✗        none             False  口令取不到（…凭据库不可读）
SYSTEM              machine   ✗        DPAPI-MACHINE    True   已配置（口令来自后端 DPAPI 密文）
current（CM 已删）  cmonly    ✗        none             False  有账号但没有口令，请重新录入
current（CM 已删）  useronly  ✗        DPAPI            True   已配置（口令来自后端 DPAPI 密文）  ← 假删除
current（CM 已删）  machine   ✗        DPAPI-MACHINE    True   已配置（口令来自后端 DPAPI 密文）  ← 假删除
```

三条判读：

1. **同用户（交互 / 计划任务）**：凭据管理器**确实**压过 config 里的两份密文 → 主来源成立；
2. **LocalSystem**：读不到用户凭据库（不同身份，符合既有注释）→
   `EXPECTED_COMPATIBILITY_BEHAVIOR` = **回退到机器作用域密文**（实测 ✓）；
   若只有 user-scope 密文 → **`SERVICE_CREDENTIAL_GAP`**：拿不到凭据（守望会按既有
   逻辑跳过认证并写一行日志，不崩、不猜）；
3. **删掉凭据库条目 ≠ 没凭据**：config 里的旧密文照样能用（user-scope 与 machine-scope 都算）。
   这就是"假删除"的实证 —— 见 §5。

---

## 3. 本轮修掉的两处 correctness 缺陷（§十三 / §八）

### 3.1 状态接口在"只用过界面"的现场谎报未配置

`credentials_status()` 原来**只看 config.json**。而硬化之后凭据管理器是**主来源、且不在 config 里** ——
于是最正常的现场（用户在界面里填了账号口令、从没跑过 `--set-password`）会出现：

```text
认证：能成功（get_credentials() 从凭据库读到口令）
状态：configured=False + "有账号但没有口令密文，请重新录入"   ← 谎报
```

**修法**（`application/log_manager.py`）：状态改走**与认证同一条缝** ——
一次 `read_wincred()`（主来源）+ 必要时才问 `get_credentials()`（回退），
`detail` 如实点出来源。**只读一次**凭据库（该接口被 5 秒轮询调用，不重复读）。

`dpapi_ok` 的含义随之从"DPAPI 能解开"扩为"**凭据可用**（能取到口令）"——
UI 侧标签同步改为「凭据可用」（`credential_status_group.dart`）。

### 3.2 `--purge-credentials` 不清凭据管理器条目

`purge_credentials()` 原来只清 config.json/.bak + DB 的 config 表。硬化之后
**认证明明还有一份可用凭据**（凭据库条目），而命令、卸载链路、以及 CLI 的
"✓ 已彻底清除"都在说反话。

**修法**（`database/purge.py`）：

- 新增第 3 步：删 `CampusLink/login` 条目；**删不掉不算成功** —— 原因写进 `leftover`
  （`ok` 因此为 False），绝不回一句"已清除"；
- 自检 `_verify()` 把凭据管理器当作**第三条读路径**（原来只查 config 两条）；
- `preview()` 与 CLI 输出都列出"系统凭据库条目"，让用户在确认前看得到要清什么。

> 两处都属于 §十九 允许的"明确 correctness bug"；都**没有**改变凭据的存储位置、
> 作用域或认证算法。

---

## 4. Credential Source Matrix（§十八 4）

| identity | primary source | fallback | effective result |
|---|---|---|---|
| 交互用户 / 计划任务（同用户） | **Windows 凭据管理器**（`CampusLink/login`） | config 的 user-scope → machine-scope DPAPI | 凭据库那条（实测压过两份密文） |
| 交互用户（凭据库条目缺失） | —— | **user-scope DPAPI** | 旧口令仍可用（**假删除**风险源） |
| Service（`--account user`，会话 0） | ？ | user-scope DPAPI | **NOT VERIFIED**（未实测） |
| **LocalSystem**（有 machine-scope 密文） | ✗ 不可读 | **machine-scope DPAPI** | 可用（实测 ✓） |
| **LocalSystem**（只有 user-scope 密文） | ✗ | user-scope 解不开 | **拿不到**（GAP，不崩） |

---

## 5. Delete Semantics（§十八 5）→ `DELETE_SEMANTICS_READY`

**"清除凭据" 必须清掉"后端仍然能用"的所有来源**，否则就是假删除：

```text
必须清除：
  ① Windows 凭据管理器条目 CampusLink/login      ← 主来源
  ② config.json 的 username / password / password_dpapi / password_dpapi_machine
     （= 现有 purge 的 CREDENTIAL_KEYS；含 .bak 与 DB 的 config 表镜像）
可选（产品决策，现有实现已支持）：
  ③ 事件流水 events（--keep-events 决定保留与否）—— 与"凭据"无关，默认清
明确不做：
  ④ 不自动停止守望、不自动触发/撤销认证（守望属冻结区；删完它自己会跳过认证并写日志）
  ⑤ 不"顺手"只删 ① 就报成功（见 G5.1 / G7.1 的机器化钉死）
```

**UI 语义（下一轮实现时）**：

```text
Clear credentials
  ↓ 二次确认（沿用 CLI 的字面量 PURGE 语义或等价强确认，并列出"将要清哪些来源"）
  ↓ 清除 ①②
  ↓ **以后端 `/api/config` 的真值为准刷新界面**（不得本地自嗨）
  ↓ 若仍显示 configured=True（例如某个来源没清掉）→ 如实显示为失败，不许说"已清除"
  ↓ 不自动登录（保存/清除都不隐式认证）
```

**未来实现的测试清单（§十四，均可复用现有断言）**

```text
1. 删已存在的主来源        → ② 仍在时 configured 必须仍为 True（G5.1 语义）
2. 删不存在的条目          → 幂等成功（wincred=True，不报错）
3. 删除失败                → ok=False + 残留点名（G7.1）
4. 删除后的 status         → 与"实际还能不能取到口令"一致（G1/G3）
5. fallback 行为           → 只删 ① 时 same-user 仍取到旧口令（G5.1）
6. 无明文泄漏              → 任何日志/响应/文件都不含口令（F6.1 / UI 泄露审计）
7. 不误删 DPAPI            → 只删 ① 的动作**不得**连带清 ②（G5.1 断言 DPAPI 仍可用）
8. 不自动登录              → 删除路径不触发任何认证（G6.2 断言不动流水）
9. 服务身份行为            → SYSTEM 下只删 ① 无影响（machine-scope 仍在 → 仍可用）
10. UI 刷新                → 界面的"已清除"必须来自后端真值（下一轮实现时补 widget 测试）
```

---

## 6. Migration Semantics（§十八 6）→ **KEEP FALLBACK**

**什么时候可以删 `password_dpapi`？现在不行，而且没有"自动"的一天。** 依据：

| 场景 | 是否仍依赖 config 里的 DPAPI | 本轮证据 |
|---|---|---|
| 同用户，但**凭据库条目缺失/被清** | **是** | §2 的 "CM 已删 + useronly" 行：旧口令仍可用 |
| **LocalSystem** 服务 | **是**（machine-scope） | §2 的 "SYSTEM + machine" 行：唯一可用来源 |
| LocalSystem 但只有 user-scope 密文 | 否（根本解不开） | §2 的 "SYSTEM + useronly" 行 |
| `--account user` 服务（会话 0） | **未知** | **NOT VERIFIED**（未实测） |
| CLI / 界面读取路径 | 兜底 | `get_credentials` 的两级回退 |

**结论**：

```text
KEEP FALLBACK —— 不自动删除任何 DPAPI 密文。
只有"用户显式清除凭据"（第 5 节的动作）才会清 ②；
在 `--account user` 服务形态被实测之前，任何"迁移清理"都不许做。
```

---

## 7. Security Risks（§十八 7，只列真实存在的）

| # | 风险 | 现状 | 处置 |
|---|---|---|---|
| 1 | **假删除**：只清主来源却告诉用户"已清除" | 已被 §3.2 的 `leftover` 自检挡住；G5.1/G7.1 钉死 | 已修 + 测试 |
| 2 | **服务形态凭据缺口**：LocalSystem + 无 machine-scope → 拿不到凭据 | 属既有设计（文档早写明"SYSTEM 解不开用户作用域"），不崩、不猜 | 文档化（本轮） |
| 3 | **`--account user` 服务未实测** | 可能同样拿不到（会话 0 的用户配置单元未加载） | 标 `NOT VERIFIED`；要实测需安装真实服务（本轮不做） |
| 4 | 卸载/清除残留 | `--purge-credentials`（卸载链路共用）原来不清凭据库条目 | 已修 + 测试 |
| 5 | 状态与真源不一致导致误判 | 已修（§3.1）；M-D0 变异可打红 | 已修 + 测试 |

---

## 8. Tests（§十八 8，实际执行结果）

```text
Backend : gate 11/11 步通过（rc=0）
          db_unit 72 → 93/93（F 组 13 项 + **G 组 9 项**）
            G1.1 只用过界面（口令在凭据库）→ configured=True 且点出凭据管理器
            G2.1 只有 DPAPI 密文 → configured=True 且点出 DPAPI
            G3.1 两边都没有 → configured=False
            G4.1 凭据库读取抛异常 → 状态回退 config 且不向外抛
            G5.1 **假删除取证**：只删凭据库条目 → 仍能从 DPAPI 取到旧口令、状态仍 True
            G6.1 purge 会删凭据库条目并自检通过（wincred=True · ok=True）
            G6.2 purge 不动事件流水、不触发任何登录
            G7.1 凭据库条目删不掉 → ok=False 且残留点名（不许报"已清除"）
          unit_core 135/135 · watch_unit 46/46 · api_unit 75/75 · service_unit 67/67
          static_audit OK · readonly_probe 7/0（2 环境不适用）
          unit_core 的 DPAPI/凭据用例（E1.2 等）全部保持通过 → 回退路径未动
UI      : 本轮只改 1 行标签（`凭据可用`），不重跑全量套件（任务书 §十七）
          改动的文件：`credential_status_group.dart`（标签 + 注释）
```

**Mutation（§十六）**

| 变异 | 结果 |
|---|---|
| **M-D0** 状态退回"只看 config" | `G1.1` **FAIL**（`configured=False / 有账号但没有口令`）= 修复前的症状 ✓ |
| **M-D1** 跳过 DPAPI 回退 | **9 条红**：`E1.2` · `F2.1` · `F2.2` · `F2.3`（机器作用域）· `F3.1` · `F4.1` · `G2.1` · `G4.1` · `G5.1` ✓ |
| ~~M-D2~~（"删了却报成功"） | **不需要再造变异**：它已经是机器化检查点 —— `G5.1`（删主来源后旧口令仍可用）+ `G7.1`（删不掉必须 ok=False）在实现该 UI 前就已存在 ✓ |

---

## 9. Frozen Scope（§十八 9）

```text
login_manager : unchanged        watch_manager : unchanged
domain/backoff: unchanged        portal/probe  : unchanged
OCR           : unchanged        retry policy  : unchanged
WATCH_INTERVAL / 60s health cadence / BACKOFF_STEPS / next_attempt_at : unchanged
/api/login · /api/status · /api/logs · /api/config · /api/history      : unchanged
```

本轮后端改动仅：`src/application/log_manager.py`（状态诚实性）·
`src/database/{config,purge,repository}.py`（公开只读读取 + purge 清凭据库 + 网关登记）·
`src/cli/main.py`（purge 输出多两行）· `tests/harness/db_unit.py`（G 组）· 文档。

---

## 10. Final Decision（§十八 10）

```text
SERVICE_CREDENTIAL_VERIFIED
DELETE_SEMANTICS_READY
```

- **Service 身份**：三个身份全部实测；LocalSystem 的行为 = "读不到凭据库 → 回退 machine-scope 密文"
  （有机器作用域密文则可用，否则明确拿不到）——**不再是 NOT VERIFIED**；
  唯一遗留未测的是 **`--account user` 服务形态**（需安装真实服务，已如实标注）。
- **Delete 语义**：策略已由实测推导完毕（清 ①②、以后端真值刷新、禁止假删除、
  三条机器化检查点已在测试里），**下一轮可以直接实现 Delete UI**。
