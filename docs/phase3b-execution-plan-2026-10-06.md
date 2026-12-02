# Phase 3-B Execution Plan

> 本轮性质：**只生成本执行计划**。不进入编码，不修改任何 `.py` / `.dart` / API / `contract.py` / Flutter UI，不提交代码，不创建实现 commit，不改变仓库状态（本文件本身除外）。
>
> 上游文档：`docs/phase3b-implementation-spec-2026-10-06.md`（READY_FOR_IMPLEMENTATION）· `docs/phase3-decision-record-2026-10-06.md`（DECIDED）· `docs/ADR-v1.1.md`
> 基线（执行时必须**重新复验**，不得引用本文快照）：Backend HEAD `3527836` · UI HEAD `c91a069` · `API_CONTRACT_VERSION = 1`
>
> 本文把 MI-1 ~ MI-5 的**施工规格**转换成**严格执行顺序 + 每步的门禁与回滚点**。

---

# 第一部分 · 调整后的实施顺序

```text
Step 0   Freeze checkpoint                 冻结检查点（零代码改动）
Step 1   MI-4A   Config atomic save foundation   配置写锁地基（行为恒定）
Step 2   MI-1    Non-interactive setting writer  非交互设置写通道
Step 3   MI-2    Credential authority migration  凭据权威迁移（A→B→C 三段）
Step 4   MI-3    Residual cleanup                残留清理
Step 5   MI-4B   update_conf migration           事务化入口迁移（3 个调用点）
Step 6   MI-5    Boundary / document correction  生效边界与误导修正
```

## 为什么 MI-4A 必须先于 MI-1

| 理由 | 依据 |
|---|---|
| MI-1 会**新增一条 config.json 写路径**（`--set-setting`），而 `save_conf()` 当前是**无锁的读-改-写**（读旧值 → 写 `.bak` → 写 `config.json` → 写 DB 镜像）⇒ 新通道一上线就落进既有的并发覆盖窗口（W3） | `src\database\config.py:72-87`（无锁）；`src\cli\main.py:100` / `servicectl.py:467` / `:482`（三个调用点均不持锁） |
| 先加锁再开通道 = "先把门装好，再开新的入口"；反过来则要在实现 MI-1 时**同时**证明"锁没破坏现有行为"与"新通道正确"，两件事纠缠在一个提交里，回滚粒度会变粗 | 见 Part 2 Step 1 的验收设计 |
| MI-4A 是**行为恒定**改造，可用最强的既有证据独立验收（全量 gate + 行为对照）；MI-1 是**新增能力**，需要自己的验收面。两者分开提交，任一失败可单独回滚 | Part 4 特别说明 |

## 为什么 MI-2 必须先于 MI-3

| 理由 | 依据 |
|---|---|
| MI-3 的核心动作是"判定谁是**残留**"（DB 镜像里的 `password_dpapi_machine`、`.bak` 里的旧键）——这个判定**依赖读取权威**：只有当 MI-2 把 `config.json + DPAPI` 确立为唯一读权威后，DB 镜像那一行才是"多余的副本"；在旧读序（WinCred 优先、DB 是第三道回退）下删它，等于**削弱一条仍在生效的回退链** | `src\database\config.py:33-52`（JSON→.bak→DB 回退链）；`:113-158`（旧读序） |
| MI-2 Phase C 会移除明文读取，此后"purge 要覆盖的面"才稳定 —— MI-3 的 purge 覆盖面（`.bak-*`）与自检清单必须按**最终读序**写，否则会出现"清完了但还有一条能读的路径" | Part 6 / Part 7 |
| 顺序反过来（先清残留）会造成时序危险：MI-3 删掉 DB 行 → 此时 MI-2 尚未切换读序 → 若两个 JSON 都被误删，旧读序会走到空的 DB 回退 ⇒ 凭据"消失" | 同上 |

## 为什么 MI-5 最后

| 理由 | 依据 |
|---|---|
| MI-5 要改的**共享文本面**（`--settings` 输出、五项 doc 文案、`servicectl` 提示）与 **MI-1 改的是同一批行**（`cmd_settings` 的输出格式、`settings.py` 的 `_Key.doc`）⇒ 先做 MI-5 会在 MI-1 时产生重复改写/冲突，白做一遍 | `src\cli\main.py:54-82`（`--settings` 输出）与 MI-1 的输出登记是同一函数；`src\core\settings.py:109-118`（doc 文本） |
| MI-5 必须描述**最终行为**：`watch.interval` 的"启动读一次"、`database.path` 的"换库不迁移"、以及 MI-1 之后才存在的"写通道"——这些在 MI-1~MI-3 落地前写都是猜测 | Part 8 |
| MI-5 是**零行为变更**（文案/文档）且**无下游依赖**：它最后做，风险最低、也不阻塞任何东西 | 同上 |

## 为什么把 MI-4 拆成 4A / 4B

| 段 | 内容 | 为什么分开 |
|---|---|---|
| **4A** | `_NamedMutex` 抽取 + `save_conf` 加锁（**行为恒定**，只为跨进程互斥） | 纯地基：可用"旧路径行为完全一致"作为验收，独立提交、独立回滚，且 MI-1 能立刻受益 |
| **4B** | 新增 `update_conf(mutator)` 并把 3 个调用点（`--set-password` / 服务迁移 / drop）迁过去 | 它改的是**调用点语义**（把 load 移进锁内），属"消除丢失更新窗口"的语义变更，风险高于 4A，需要单独评审与单独回归；不应阻塞 MI-1 |

---

# 第二部分 · 每一步的执行内容

> **风险分级定义**（本计划统一使用）：
> `P0` = 会导致凭据丢失 / 认证失败 / 数据损坏；`P1` = 会导致状态谎报或写入静默失败；`P2` = 行为或文案不一致（用户可感知但不致命）；`P3` = 文档/可读性。
> **每步通用门禁**（Step 0 之后每一步都必须过）：
> `gate.py --full --discovery` = 14/14 · `flutter_contract_check.py` = PASS · `git status` 只含本步预期文件 · **一步一个提交**（提交信息写明"做了什么 / 回滚方式 / 未触碰的 Non-goals"）。

---

## Step 0 · Freeze checkpoint（冻结检查点）

### Purpose
在动任何生产代码之前，把"现在是什么状态"钉死：HEAD、工作区脏项、门禁与测试基线。
后续每一步的"只改了什么"都要与这份快照做差集 —— 没有它，实现阶段的改动无法与既有未提交项区分。

### Scope
- **只做记录**：把下列内容写入执行记录（可复用本文件附录 A 或另建 `docs/phase3b-baseline-<date>.md`）。
- 复验并记录：
  ```text
  Backend HEAD / git status --short（含未提交与未跟踪项）
  UI      HEAD / git status --short
  gate.py --full --discovery  → 步数/通过数 + evidence/gate-results.json 的 mtime
  UI: flutter test（期望 191/191）+ flutter analyze（期望 0）
  API_CONTRACT_VERSION 的值
  data/config.json 的键集合（**不记录值**）与 credman 条目是否存在（只记"有/没有"）
  ```
- 声明冻结面：本阶段**禁止**触碰 `src/api/**`、`src/ui/contract.py`、`src/application/login_manager.py`、
  `src/application/watch_manager.py`、`src/service/watch.py`、`src/domain/**`、`src/portal/**`、
  OCR 流水线、retry/backoff、health cadence、`WATCH_INTERVAL`、`next_attempt_at`、UI 仓全部。

### Non-goals
- 不修改任何文件（本步骤产物只是**记录**）。
- 不"顺手修复"检查点里发现的既有脏项（如 `data/last_rejected_captcha.jpg` 被 git 跟踪）——另行登记。

### Expected files
```text
（无生产文件改动）
记录载体：本文件附录 A 或 docs/phase3b-baseline-2026-10-06.md   ← TO VERIFY：由委员会指定其一
```

### Implementation boundary
```text
允许：读 git 状态、跑只读检查、跑 gate（gate 会重写 evidence/，这是它的既有行为）
禁止：任何 src/ 与 UI 仓写入；禁止提交
```

### Verification
| 项 | 命令 | 成功标准 |
|---|---|---|
| 后端门禁 | `.venv\Scripts\python.exe -B tests\harness\gate.py --full --discovery` | 14/14，rc=0 |
| 契约↔DTO | `.venv\Scripts\python.exe -B tests\harness\flutter_contract_check.py` | `Contract Flutter Check PASS` |
| UI 测试 | `cd <UI>; flutter test --timeout 90s` | 191/191 |
| UI 静态 | `cd <UI>; flutter analyze` | 0 issue |
| 快照一致性 | `git status --short`（两仓） | 与记录逐项一致 |

### Rollback
无需回滚（零改动）。若 gate 跑红：**停止推进**，先把它当作既有缺陷登记（不得在 Step 1 里夹带修复）。

### Risk
`P3` —— 唯一风险是"检查点没记全"，导致后续无法证明改动面。

---

## Step 1 · MI-4A · Config atomic save foundation

### Purpose
给 `save_conf()` 的"读-改-写 + `.bak` + DB 镜像"整段加**跨进程互斥**，为 MI-1 的新写通道提供地基；
本步**只做地基**，不改任何调用点语义、不改配置格式。

### Scope
1. `_NamedMutex` 从 `src\database\store.py`（现为私有实现，`store.py:265-332`）**原样搬移**到 `src\core\atomic.py`；
   `store.py` 改为 import（删本地副本）。**逐字保留**：`CreateMutexW` / `WAIT_OBJECT_0|WAIT_ABANDONED` 判据 /
   `degraded`（创建失败即不加锁继续）/ 超时语义 / 日志文案。
2. `save_conf()`（`src\database\config.py:53-87`）在**读旧值 → 写 .bak → 写 config.json → 写 DB 镜像**外侧加锁。
3. 新锁名 **必须含数据根判别**（实证：既有 `STATE_MUTEX`/`WATCH_MUTEX` 是固定字面量、与根目录无关，并行沙箱会互相争用）：
   `CONF_MUTEX = "CampusNetAutoLogin-Config-<sha1(normcase(abspath(BASE_DIR)))[:8]>"`。
4. 新常量 `CONF_LOCK_TIMEOUT`（量级沿用 `STATE_LOCK_TIMEOUT = 2.0`）。
5. 拿锁失败：**抛 `OSError`**（与 `_atomic_write_json` 既有"失败即抛"契约一致）；`degraded` 时不抛、记一行日志继续。
6. 新增两条聚焦测试（见 Verification）：锁名派生、并发写不丢键。

### Non-goals
- ❌ 不新增 `update_conf`（那是 Step 5 / MI-4B）。
- ❌ 不改任何 CLI（不加参数、不改命令行为）。
- ❌ 不改配置格式/键名/`.bak` 语义/明文清理行为/DB 镜像内容。
- ❌ 不动凭据迁移（`migrate` / `drop` 逻辑留在原处，只享受自动获得的锁）。
- ❌ 不改 `STATE_MUTEX` / `WATCH_MUTEX` / `LOGIN_MUTEX` 的名字与语义。

### Expected files
```text
src\core\atomic.py          _NamedMutex 搬入 + CONF_MUTEX 名派生（纯新增）
src\database\store.py       删本地 _NamedMutex，改 import（行为不变）
src\database\config.py      save_conf 加锁（行为不变，除并发互斥）
src\core\constants.py       CONF_LOCK_TIMEOUT（+ 注释写明"根判别"理由）
tests\harness\db_unit.py    或 tests\harness\settings_unit.py：锁名派生 + 并发写用例
docs\代码库全览.md §八       追加"锁序规则"一条（不得在持 STATE_MUTEX 时调 save_conf，反之亦然）
```

### Implementation boundary
```text
允许：抽取/搬移私有类；在 save_conf 内包锁；新增常量与测试；注释说明锁序规则
禁止：改 save_conf 的对外签名与返回语义；改 .bak/明文清理/DB 镜像的顺序与内容；
      改 store.py 的 update_state 重试语义；引入第三方依赖；新建 Python 包
```

### Verification
| 项 | 命令 | 成功标准 |
|---|---|---|
| **行为恒等（关键）** | 对同一组写场景（首次写 / 覆盖写 / 明文键存在 / config.json 损坏 / 无旧文件）跑前/后两版，比对三处产物 | `config.json`、`config.json.bak`（逐字节）、DB `config` 表行（键值集合）**完全一致** |
| 既有回归 | `gate.py --full --discovery` | 14/14（**不许降断言**） |
| 锁名派生 | `settings_unit.py` 新用例 | 同根稳定；两个不同数据根 → 锁名不同 |
| 并发写 | `db_unit.py` 新用例：N=8 子进程 × M=5 轮各写自己的键 | 最终 `config.json` 合法且 8 键全在；`.bak` 亦为合法 JSON |
| 超时不挂死 | 人为持锁 + 另一进程写 | ≈`CONF_LOCK_TIMEOUT` 内以 `OSError` 退出（**非阻塞、非静默**） |
| 契约未动 | `flutter_contract_check.py` | PASS |

### Rollback
- 代码回滚 = revert 本提交（**无数据格式变化**，随时可退）。
- 若线上出现"配置写偶发失败"：临时调大 `CONF_LOCK_TIMEOUT`；必要时回滚加锁层（一致性回到今日水平，不会更差）。

### Risk
```text
P1  自锁死：若 save_conf 在已持同一把锁的路径里被调用（Step 5 之后才会出现），会死等 → 本步以"锁内不调用 save_conf"的注释约束 + 用例覆盖
P1  抽类搬移引发 store.py 热路径回归 → 拆成两个提交：先"纯搬移"（零行为变化），再加 config 锁
P2  锁名哈希在大小写/相对路径下不稳定 → 强制 normcase(abspath(...))，并用例断言
P2  非 Windows / 受限环境锁不可用 → degraded 模式（记日志继续），与 state 侧一致
P3  锁序规则只写在注释里没进门禁 → 登记后续可加入 static_audit（不在本步）
```

---

## Step 2 · MI-1 · Non-interactive setting writer

### Purpose
为五项 settings（`portal.url` / `watch.interval` / `log.level` / `database.path` / `service.enabled`）
提供**非交互、幂等、可脚本化**的持久化写通道 —— 当前它们**只能手改文件**（零代码写入者）。
本步依赖 Step 1 的锁：新通道不得成为第二个无锁写入者。

### Scope
```text
新增 CLI：
  --set-setting <key>=<value>     # 可重复；幂等；值经与运行期覆盖**同一套**校验
  --unset-setting <key>           # 从 settings 节移除该键（回落 env/默认层）= 回滚入口
```
- 只接受 `SETTINGS_KEYS` 五项（`src\core\settings.py:122`）；未知键 → 明确 rc + **不写文件**。
- **load → mutate → save**：只改 `settings` 节，**不得新建空 dict**（否则丢掉 `username` / `password_dpapi` / `source_ip`）。
- 统一写**扁平**键（`settings["watch.interval"]`；读取器嵌套/扁平都认，`settings.py:180-211`）。
- 值校验复用 `_Key.kind`（str/int/bool/level/path）与 `LOG_LEVELS` 白名单。
- 登记到 `USAGE`（`src\core\constants.py:11-83`，`:143 USAGE = __doc__`）与 README 用法段。
- `src\autologin.py` 门面再导出新 `cmd_*`（门面清单 `autologin.py:182-184`）。

### Non-goals
- ❌ 不新增/修改 HTTP 端点（`POST /api/config` 必须**仍不存在**）。
- ❌ Flutter 不参与写后端配置。
- ❌ 不改五项语义/默认值/优先级；不改 `/api/config` 字段集。
- ❌ 不做"万能配置编辑器"：**不得触碰** `username`、`password_dpapi`、`password_dpapi_machine`、`source_ip`、`password`。
- ❌ 禁止交互式输入（不得 `input()`）。

### Expected files
```text
src\cli\main.py                新分支 + cmd_set_setting(argv)（放在 ensure_ready() 之后，与 --set-password 同级）
src\core\settings.py           值校验入口（复用 kind 表）
src\core\constants.py          USAGE 用法清单 + 五项配置表补一行
src\autologin.py               门面再导出
tests\harness\settings_unit.py 新 T7 组：合法写 / 非法值不写 / 未知键不写 / 幂等 / unset 回落 / 不污染凭据
README.md                      用法段
```

### Implementation boundary
```text
允许：新增 CLI 分支与校验函数；写 settings 节；登记用法文本
禁止：改 save_conf；改其它 CLI 的既有语义；动 /api/**、contract.py、Flutter；
      写除 settings 节以外的任何 config 键
```

### Verification
| 项 | 命令 | 成功标准 |
|---|---|---|
| 合法写 | `python -B src\autologin.py --set-setting watch.interval=8` 后 `--settings` | 值=8，来源=`config.json` |
| 三处一致 | `/api/config`（harness 直调 router） | value=8、source=`config` |
| 非法值 | `--set-setting log.level=loud` | 非 0 rc、**文件未改** |
| 未知键 | `--set-setting nope.key=1` | 非 0 rc、**文件未改** |
| 幂等 | 同命令连跑两次 | 第二次 rc=0、文件内容不变 |
| **不污染凭据** | 写前/写后比对 `username` / `password_dpapi` 的**字节值**，并调 `get_credentials()` | 两者逐字节相同；`get_credentials()` 结果不变 |
| 回滚入口 | `--unset-setting watch.interval` 后 `--settings` | 来源回到 `default`；其它键不变 |
| 契约未动 | `flutter_contract_check.py` + `api_unit.py` | PASS / 85/85 |
| 全量 | `gate.py --full --discovery` | 14/14 |

### Rollback
1. `--unset-setting <key>`（首选，语义就是回滚）。
2. `data\config.json.bak` 手工恢复（`save_conf` 每次写前留档）。
3. 代码回滚 = revert 本提交（新命令只增不改既有分支）。

### Risk
```text
P0  误写凭据类键（把 username/password_dpapi 写坏）→ 白名单只认 SETTINGS_KEYS + 验收里的"字节级不污染"断言
P1  database.path 的鸡生蛋：DB 镜像落进**当前生效库**，新路径下次启动才生效且不迁移数据 → 命令输出必须明说
P2  手改的嵌套写法与命令写的扁平写法并存 → 读取器两种都认；命令只改目标键
P2  新通道扩大写面 → Step 1 的锁已在位；文档只给单人手工用法
P3  USAGE/README 漏登记 → 验收里检索新参数名
```

---

## Step 3 · MI-2 · Credential authority migration

### Purpose
把认证的**读取权威**收敛为 `config.json + DPAPI`（用户作用域 → 机器作用域回退），
消除"CLI 改了密码却不生效"的读序倒挂，并移除遗留明文口令的可用性 —— **不动 Flutter、不删任何旧数据**。

### Scope（三段独立提交，A → B → C）

| 段 | 内容 | 是否改读序 |
|---|---|---|
| **Phase A** | 一次性、幂等的迁移命令 `--migrate-credential-authority [--yes]`：读 WinCred → 若 `config.json` **无** `password_dpapi` 而 WinCred 有口令 → 用 DPAPI(用户作用域) 加密写回（`save_conf`，保留其余键）；**不删 WinCred**；已迁移则 no-op + rc=0；只报"做了什么"，**绝不回显账号/口令** | 否 |
| **Phase B** | `get_credentials()` 读序反转为 `DPAPI(用户) → DPAPI(机器) → WinCred(最后兜底)`；保留既有 `Credential source:` 观测行 | **是** |
| **Phase C** | 移除遗留明文 `password` 的**可用性**（两个站点，见下） | 否 |

**Phase C 的两个站点（本轮已核实，不是猜测）**：
```text
① src\database\config.py:139    pwd = conf.get("password") or ""      → 改为 pwd = "" 起手，只走 DPAPI
② src\application\log_manager.py:200
   blob_from_conf = bool(conf.get("password") or conf.get("password_dpapi") or conf.get("password_dpapi_machine"))
   → 必须同时去掉 conf.get("password")：否则"认证已不再使用明文"而状态仍报 has_password=True（**状态谎报**）
保留：写时无条件 pop("password")（config.py:73）、.bak 清理顺序（:74-79）、purge 的 CREDENTIAL_KEYS（purge.py:35）
```

### Non-goals
- ❌ **不删除 WinCred 条目**、不改 target 名（`CampusLink/login` 与 UI 侧逐字对齐；见下文"为什么不能立即删"）。
- ❌ 不改 UI（UI 冻结，仍写 WinCred）。
- ❌ 不改 DPAPI 语义（作用域 / 密文格式 / 机器作用域生成时机）。
- ❌ 不改 `--set-password` 的交互与 rc；不改 `credentials_status()` 的**对外字段**（只改其取值来源）。
- ❌ 不改回退链顺序（JSON → .bak → DB 保持）。

### Expected files
```text
src\database\config.py            Phase A 迁移函数所需支持；Phase B 读序重排；Phase C 站点①
src\application\log_manager.py    Phase C 站点②（**本轮新确认，写入 expected files**）
src\cli\main.py                   Phase A：--migrate-credential-authority 分支 + cmd_*
src\autologin.py                  门面再导出
src\core\constants.py             USAGE 增一行
tests\harness\unit_core.py        读序三条：仅 config / 仅 WinCred / 两者都有 → 以 config 为准
tests\harness\settings_unit.py    迁移幂等 + 不清 WinCred + 不写明文 + canary 忽略
README.md / docs\CREDENTIAL-*.md  迁移与回滚说明
```

### Implementation boundary
```text
允许：改 get_credentials / _credentials_from_dpapi 的**顺序**与明文读取；新增一次性迁移命令；
      改 log_manager 里"口令从哪来"的判定
禁止：删除任何用户数据（WinCred 条目、config.json 键、DB 行）；改 DPAPI 加密；
      改认证主链路（login_manager / portal 层）；动 UI 仓
```

### Verification
| 项 | 命令 | 成功标准 |
|---|---|---|
| 迁移幂等 | 连跑两次 `--migrate-credential-authority --yes` | 第二次 rc=0 且文件内容哈希不变 |
| **核心验收** | `--set-password` 录一份与 WinCred **不同**的口令 → `get_credentials()` | 取到的是**刚写的那份**（只断言非空/长度/指纹，不打印明文） |
| 明文失效 | 注入 `password="PLAINTEXT-CANARY"` → `get_credentials()` / `credentials_status()` | 认证值 ≠ canary；`has_password` 不再因明文为真；日志无 canary |
| 状态一致 | `credentials_status()` | `configured/has_password/dpapi_ok` 与实读一致（含"只有 WinCred 时"这一态） |
| 未删数据 | 迁移与 Phase B 之后 | WinCred 条目仍在（可读回）；`config.json` 原有键一字不少 |
| 全量 | `gate.py --full --discovery` | 14/14 |

### Rollback
- Phase A 回滚：`data\config.json.bak` 恢复（迁移前自动留档）；WinCred 未动 ⇒ 原状态可复现。
- Phase B 回滚：单函数 revert（恢复 WinCred 优先）；两份数据都还在 ⇒ 无损失。
- Phase C 回滚：revert 两处改动（风险面回到今日，仍可用 purge 清理）。

### Risk
```text
P0  读序反转后，"只用 UI 存过密码且 config.json 里是旧口令"的用户会认证失败
    → 缓解：Phase A 迁移先行；迁移时打印"两份来源并存"提示；README 给 --set-password 重录指引；
      分三段独立提交，出问题可只回滚 Phase B
P1  Phase C 若漏改站点② → 状态谎报"已配置"（已列入 expected files 与验收）
P1  机器作用域（LocalSystem 服务）在迁移后仍可能成为第二真源 → 保持"仅当用户作用域解不开才用"的既有条件
P2  依赖手改明文的历史用户"突然失败" → 属安全收口的接受代价，版本说明标注
P3  README/凭据文档未同步 → 验收里检索旧读序措辞
```

---

## Step 4 · MI-3 · Residual cleanup

### Purpose
把"撤销/清除凭据"从**看起来清了**变成**确实清了**：显式操作留下的密文副本不该在 `.bak` 与
`campus.db:config` 里继续存活（它还是 `load_conf()` 的第三道回退，两个 JSON 丢时会"复活"它）。

### Scope（删除策略三分法 —— 见第七部分）
1. `save_config_db()` 改为**镜像语义**：dict 里没有的键就 DELETE（对齐 state 表既有模式 `sqlite_store.py:355-360`）。
2. `drop_machine_scope_credential()`：`pop` → `save_conf` → **再把 `.bak` 重写为不含该键的内容**（一次性安全擦除）。
3. `purge_credentials()`：新增对 `config.json.bak-*`（**严格前缀**）的清理项 + 自检覆盖。

### Non-goals
- ❌ 不加任何"自动清理"（启动扫描 / 定时 / 失败重试即删）。
- ❌ 不动 `events` 表与日志的既有 purge 语义（`--keep-events` 不变）；不扩大 purge 的**触发面**。
- ❌ 不改 `load_conf()` 的回退链顺序；不删 `state.json` / `state.json.bak`（运行状态）。
- ❌ 不删 WinCred 条目（归 purge / 后续退役步骤）。

### Expected files
```text
src\database\sqlite_store.py    save_config_db 加删键（与 state 表同模式）
src\service\servicectl.py       drop 路径的 .bak 二次重写
src\database\purge.py           `config.json.bak-*` 严格 glob 清理 + 自检
tests\harness\db_unit.py        镜像/删键用例
tests\harness\unit_core.py      drop 后三处 0 命中断言
docs\ADR-v1.1.md                D-22 落地记录（实现后）
```

### Implementation boundary
```text
允许：给 config 表加"删掉 dict 中不存在的键"；在 drop 这一条显式路径内擦除对应 .bak 键；
      在 purge 内新增严格前缀匹配的清理项
禁止：任何隐式删除；删 events/日志/state；改 purge 的确认语义（字面量 PURGE / --yes 不变）
```

### Verification
| 项 | 命令 | 成功标准 |
|---|---|---|
| 镜像删键 | `python -B tests\harness\db_unit.py` | 写 A+B → 写 A → 表里 B 消失 |
| drop 后 0 命中 | `--drop-machine-scope` 后查三处 | `config.json` / `.bak` / DB 行**全 False**（只数命中，不打印密文） |
| purge 覆盖 | `--purge-credentials --yes --keep-events`（连跑两次） | 两次 rc=0；`data\` 下无 `config.json.bak-*` |
| 回退链不破 | `unit_core.py` 既有用例 | 全绿（缺 config.json 时仍能回退 .bak / DB） |
| 全量 | `gate.py --full --discovery` | 14/14 |

### Rollback
- 删键语义回滚 = revert（已删行会在下一次 `save_conf` 时写回，因为 config.json 里仍有该键）。
- drop 的 `.bak` 擦除 = **局部不可逆**（已在前置文档登记；密文可由 `--allow-machine-scope` 重装再生）。
- `bak-*` 清理回滚 = 该文件无生产者，删除不影响任何代码路径。

### Risk
```text
P1  镜像删键后第三道回退能力变弱 → 有意为之（DB 不该比真源多出凭据）；.bak 这道回退仍在
P1  drop 的 .bak 擦除局部不可逆 → 只对显式安全操作生效；文档明示
P2  glob 误伤 → 严格前缀 `config.json.bak-` + 仅在 purge 下 + 执行前列清单
P3  ADR D-22 未回填 → 实现后补记
```

---

## Step 5 · MI-4B · update_conf migration

### Purpose
消除 4A 遗留的**丢失更新窗口**：三个调用点都是 `load_conf()` → 改内存 → `save_conf()`，
"读"在锁外 ⇒ 两个进程可能各自读到同一份旧值、后写者覆盖前者的键。
新增 `update_conf(mutator)`（加锁 → load → mutator → save → 释放）并把三个调用点迁过去。

### Scope
1. `src\database\config.py::update_conf(mutator)`：加锁 → `load_conf()` → `mutator(conf)` → `save_conf(lock=<已持有>)` → 释放；
   同进程**复用同一把锁**（`save_conf` 增加可选 `lock=None` 参数），避免自锁死。
2. 迁移三个调用点：`src\cli\main.py:100`（`--set-password`）、`src\service\servicectl.py:467`（机器作用域迁移）、`:482`（drop）。
3. 新增并发用例：**不同键**并发写不丢键（区别于 4A 的"同键不撕裂"）。

### Non-goals
- ❌ 不改 `save_conf` 的对外语义（仍 `None`/抛 `OSError`；`.bak`/明文清理/DB 镜像顺序不变）。
- ❌ 不改 `update_state` / `STATE_MUTEX` / `LOGIN_MUTEX`。
- ❌ 不改三个调用点的**业务语义**（迁移内容、rc、提示文案）。
- ❌ 不引入第三方依赖。

### Expected files
```text
src\database\config.py      update_conf(mutator) + save_conf(lock=None)
src\cli\main.py             cmd_set_password 改用 update_conf
src\service\servicectl.py   migrate / drop 两处改用 update_conf
tests\harness\db_unit.py    不同键并发写用例
docs\代码库全览.md §八      锁序规则补"update_conf 是唯一事务化入口"
```

### Implementation boundary
```text
允许：新增事务化入口；把三个调用点的 load+save 合并为一次 update_conf
禁止：改调用点的业务逻辑与文案；改 save_conf 的文件行为；把锁暴露成 CLI 参数
```

### Verification
| 项 | 命令 | 成功标准 |
|---|---|---|
| 不同键并发 | `db_unit.py` 新用例：8 进程各写**不同**键 | 8 个键全在（证明丢失更新窗口已关） |
| 嵌套不自锁 | 用例：`update_conf` 内调用 `save_conf` | 不超时、正常完成 |
| 行为不变 | 三个命令的 rc 与文案 | 与迁移前逐字一致（除内部实现） |
| 全量 | `gate.py --full --discovery` | 14/14 |

### Rollback
代码回滚 = revert（三个调用点回到 load+save；一致性回到 4A 水平，无数据格式变化）。

### Risk
```text
P1  自锁死 → 同锁复用（可选 lock 参数）+ 嵌套用例
P1  调用点迁移改变业务语义（例如迁移中途失败的回滚路径）→ 逐点比对新旧 rc 与提示文案
P2  锁持有时长变长（load 也在锁内）→ 锁内不做慢操作；超时仍 2s 量级
P3  文档未同步 → 补 §八
```

---

## Step 6 · MI-5 · Boundary / document correction

### Purpose
清掉"照文档/提示做了但不生效"的**信任损耗**：三项边界说明 + 一项提示修正。
本步**零行为变更**（不改任何阈值/流程/触发条件）。

### Scope（分类见第八部分）
1. `watch.interval` 生效时机 → **代码 + 文档**（五项各打印一行"生效时机"）。
2. `service.enabled` 的 `--service=1` 提示 → **代码（只改文案）**。
3. `source_ip` 对守望认证不生效 → **文档**（+ 登记 Phase 5 待解冻项）。
4. `--root` 参数现状 → **代码（注释/帮助文案）**（已核实的真实语义见第八部分）。

### Non-goals
- ❌ 不改 `watch.interval` 为热生效；❌ 不改 `watch_manager.py`（冻结区）。
- ❌ 不给 `servicectl` 增 `--service`/`--root` 的**行为**（只改文案）。
- ❌ 不改 `SETTINGS_FIELDS` / `CONFIG_DTO_FIELDS`（不加字段、不改字段集）。
- ❌ 不改五项优先级与默认值。

### Expected files
```text
src\core\settings.py       五项 doc 追加"生效时机"（或新增 apply 元数据并在 explain() 输出）
src\cli\main.py            --settings 打印生效时机行（只**新增行**，不动既有行）
src\service\servicectl.py  修正 service.enabled 提示文案（指向 env / config.json）
scripts\安装服务.bat        注释说明 --root 现状（或移除该参数）  ← TO VERIFY：见第八部分
tests\harness\settings_unit.py  文案断言（防回退）
README.md / docs\代码库全览.md    同一张"生效时机"表 + source_ip 边界说明
```

### Implementation boundary
```text
允许：改 doc/文案/注释；在 --settings 输出新增行
禁止：改任何阈值、流程、触发条件；改 .bat 的调用结构（除注释/参数）；解冻任何冻结区
```

### Verification
| 项 | 命令 | 成功标准 |
|---|---|---|
| 五项带生效时机 | `python -B src\autologin.py --settings` | 五项各有一行生效时机说明 |
| 文案断言 | `settings_unit.py` | 全绿（含"不得再出现 --service=1 提示"的断言） |
| 提示可用 | `set CAMPUS_SERVICE_ENABLED=0 && servicectl.py --install` | 被拒绝，且文案指向**真实可用**通道 |
| source_ip 边界 | 检索 README | 明确"只对 CLI 路径生效" |
| 契约未动 | `api_unit.py` + `flutter_contract_check.py` | 85/85 + PASS |
| 全量 | `gate.py --full --discovery` | 14/14 |

### Rollback
文案类改动回滚 = revert（零行为影响）；`--settings` 只新增行 ⇒ 回滚不影响任何解析方。

### Risk
```text
P2  doc 文本进入 /api/config.items[].doc（冻结 UI 原样显示）→ 只追加中文短句、不换行、不改类型
P2  新提示与别处旧文档不一致 → 同步 README 与代码库全览 + 验收检索
P3  --settings 输出变长 → 每项固定 1 行
```

---

# 第三部分 · Implementation Contract（固定约束，实现阶段全程生效）

```text
Implementation Contract
=======================

Allowed:
  Backend core:
    src/core/atomic.py            （Step 1 起：_NamedMutex 搬入 + CONF_MUTEX 名派生）
    src/core/settings.py          （Step 2 / 6：值校验复用；doc 生效时机）
    src/core/constants.py         （Step 1 / 2 / 3：新常量、USAGE 登记）
    src/database/config.py        （Step 1 / 2 依赖 / 3 / 4 / 5：锁、迁移、读序、事务化入口）
    src/database/sqlite_store.py  （Step 4：config 表镜像删键语义）
    src/database/purge.py         （Step 4：bak-* 覆盖面）
    src/database/store.py         （Step 1：仅"删本地 _NamedMutex、改 import"）
    src/application/log_manager.py（Step 3 Phase C 站点②：口令来源判定）
    src/cli/main.py               （Step 2 / 3 / 6：新命令、迁移命令、--settings 输出）
    src/service/servicectl.py     （Step 4 / 5 / 6：drop 清理、调用点迁移、提示文案）
    src/autologin.py              （门面再导出新 cmd_*，仅追加名字）
    scripts/安装服务.bat          （Step 6：仅注释/参数说明，必须保持 CRLF、无 BOM）
  Tests / harness:
    tests/harness/*.py            （只允许**新增**用例与断言；禁止削弱/删除既有断言）
  Docs:
    docs/*.md · README.md         （可改）

Forbidden:
  Flutter:
    lib/**                        （UI 仓全部源码）
  UI:
    all dart                      （含 test/** 与 tool/**；本阶段不得解冻）
  API:
    src/ui/contract.py            （契约 schema 与常量值）
    API_CONTRACT_VERSION          （保持 1）
    src/api/**                    （server / router / routes 全部）
    任何新增 HTTP 端点或字段
  Database schema:
    不新增表/列/索引；config 表主键与列不变；state/events 表结构不变；
    不改 load_conf 的回退链顺序
  Frozen zones:
    src/application/login_manager.py · src/application/watch_manager.py ·
    src/service/watch.py · src/domain/** · src/portal/** ·
    OCR 流水线 · retry/backoff 曲线 · health cadence · WATCH_INTERVAL ·
    next_attempt_at 闸门
  Data:
    不删除用户凭据（WinCred 条目 / config.json 键 / DB 行），purge 除外；
    不在任何隐式路径里删除文件
  Hygiene:
    不引入第三方依赖；不新增 Python 包（新增包须四处登记，见 docs/代码库全览.md §八）

Purpose:
  防止实现阶段误修改冻结面：把"允许/禁止"写成一张随每个提交可核对的清单，
  评审时逐条勾选；任何越界即视为流程失败（无论功能是否正常）。
```

---

# 第四部分 · MI-4A 特别说明（地基，不是完整 MI-4）

```text
MI-4A 只包含三件事：
  ① _NamedMutex 抽取（core/atomic.py）
  ② save_conf 加锁（读→.bak→写→DB镜像 整段互斥）
  ③ 行为恒定（除"跨进程互斥"这一预期变化外，单进程可观察行为一字不变）

MI-4A 明确禁止：
  ✗ 新增 update_conf            （那是 Step 5 / MI-4B）
  ✗ 改任何 CLI                  （不加参数、不改输出、不改 rc）
  ✗ 配置格式变化                （键名、嵌套/扁平、.bak 语义、明文清理顺序全部不变）
  ✗ credential migration        （migrate/drop 逻辑原样保留，只是自动获得锁）
  ✗ 改 STATE_MUTEX/WATCH_MUTEX/LOGIN_MUTEX

验收（关键）：证明**旧路径行为完全一致**
  1) 产物恒等对照：同一组写场景（首次写 / 覆盖写 / 含明文键 / config.json 损坏 / 无旧文件）
     在新旧两版上各跑一次，逐字节比对 config.json 与 config.json.bak，并比对 DB config 表键值集合。
  2) 全量门禁：gate.py --full --discovery → 14/14（既有断言一条不降）。
  3) 契约未动：flutter_contract_check.py → PASS。
  4) 唯一预期差异 + 其证明：并发写从"可能互相覆盖"变为"互斥" → 由并发用例正向证明。
  5) 降级路径不变：锁不可用时（degraded）仍能写成功并留一行日志（与 state 侧同构）。
```

---

# 第五部分 · MI-1 特别说明

```text
依赖关系：
  MI-1 **依赖 Step 1（MI-4A）**：没有锁，新写通道会让"并发写 config.json"从 2 条路径变成 3 条；
  且 MI-1 的验收里必须包含"新通道走的是同一把锁"（可在用例里断言持锁期间的互斥行为）。

新增命令（唯一新增面）：
  --set-setting key=value
  --unset-setting key

硬限制：
  只能写 settings 节 —— 白名单 = SETTINGS_KEYS 五项（portal.url / watch.interval / log.level /
  database.path / service.enabled）。其它任何键都不认识、不写、报错。

明确禁止（验收里逐条证明）：
  ✗ 修改 username
  ✗ 修改 password_dpapi / password_dpapi_machine
  ✗ 触碰 credential（WinCred 条目、source_ip、password 遗留键）
  ✗ 新建空 dict 覆盖式写文件（会丢掉上述键）
  ✗ 交互式输入

验收（要点）：
  · 新 CLI 可以写：五项各写一次 → --settings 与 /api/config 三处一致（值 + 来源=config.json）
  · **不能污染 credential**：写前/写后 username 与 password_dpapi 逐字节相同；
    写后 get_credentials() 结果不变；config.json 的键集合只多出 settings 节
  · 幂等与回滚：同命令连跑两次内容不变；--unset-setting 后来源回到 default
```

---

# 第六部分 · MI-2 特别说明（三段迁移 + 为什么不能立即删 WinCred）

```text
Phase A — migration only（不改读序）
  目的：让"把 WinCred 降级"不丢能力 —— 迁移后 config.json 已是最新可知口令。
  幂等、非交互（--yes）、不删 WinCred、只报做了什么；已迁移则 no-op；两份来源并存时**不覆盖**并提示。

Phase B — read order change（唯一改行为的段）
  新读序：DPAPI(用户) → DPAPI(机器) → WinCred(最后兜底)
  关键：WinCred 命中且 config 也有 ⇒ 以 config 为准（这正是不再"改了不生效"的关键）
  保留：既有 Credential source: 观测行；credentials_status() 的对外字段不变

Phase C — remove plaintext password（两个站点，均已核实）
  ① src/database/config.py:139   pwd = conf.get("password") or ""  → "" 起手，只走 DPAPI
  ② src/application/log_manager.py:200  blob_from_conf 里的 conf.get("password") 必须同时去掉
    （否则认证已不用明文、状态却仍报 has_password=True —— 状态谎报）
  保留：写时 pop("password")、.bak 清理顺序、purge 的 CREDENTIAL_KEYS

为什么不能立即删除 WinCred（四条硬理由）
  1) UI 处于冻结状态，而 UI 的保存路径**只写 WinCred**（CampusLink/login）。后端若移除读取，
     "刚在界面存过密码、config.json 里还是旧值/没有值"的用户会**立刻认证失败**。
  2) WinCred 是状态判定的一部分：credentials_status() 以它为主来源（log_manager.py:188-207），
     移除读取会让"明明配好了"的用户被报成"未配置"—— 项目里已有明确注释记着这个坑
     （config.py:96-110 记录过一次"谎报未配置"的实测）。
  3) 删除不可逆，而唯一被批准的删除通道是 --purge-credentials（带字面量 PURGE 确认）。
  4) 是否"彻底移除 vs 降级为仅账号显示缓存"仍是 ADR 待决项（Q-5），未拍板前不得单方面删除。
```

---

# 第七部分 · MI-3 特别说明（删除策略三分法）

```text
允许删除（唯一自动面）：
  · drop-machine-scope 之后，campus.db:config 表里**已不在 config.json 的键**
    （尤其 password_dpapi_machine 那一行）
    机制：save_config_db 改为镜像语义（dict 里没有的键就 DELETE，与 state 表既有模式一致）
    为什么可以删：MI-2 之后 config.json+DPAPI 是唯一读权威，DB 只是副本；
                 留着它会让"两个 JSON 都丢时凭据复活"

必须保留：
  · config.json.bak（普通备份）—— 所有写操作的回滚点，也是 load_conf 的第二道回退
  · state.json / state.json.bak（运行状态备份）—— 不是凭据，purge 边界表明确不碰
  · config.json、campus.db（除 purge 语义）、python_path.txt、日志

条件删除（只在显式命令下）：
  · config.json.bak-*（严格前缀匹配）
  · **只有 --purge-credentials 才执行**（字面量 PURGE 交互确认，或 --yes 非交互）
  · 不允许出现在启动 / 定时 / 失败重试等任何隐式路径
  · 执行前先列出将删清单

额外一条（drop 路径的安全擦除）：
  · drop-machine-scope 在 save_conf 之后**再把 .bak 重写为不含该键的内容**
  · 这是一次性、局部不可逆操作，属"撤销机器作用域"语义的自然延伸；密文可由重装服务再生
```

---

# 第八部分 · MI-5 特别说明（分类 + 四项处理）

| 项 | 代码修改 | 文档修改 | 仅说明 | 处置 |
|---|---|---|---|---|
| **`watch.interval`** | ✅ 五项各加"生效时机"并在 `--settings` 打印 | ✅ README + 代码库全览同表 | — | 只在**文本**层：不改热生效、不动守望循环 |
| **`service.enabled`** | ✅ **仅提示文案**（改为 `CAMPUS_SERVICE_ENABLED=1` / config.json；说明安装进程不解析 CLI 覆盖） | ✅ README 同步 | — | 不实现 `--service` 支持（属行为新增，登记下一批） |
| **`source_ip`** | ❌ | ✅ README 明确"只对 CLI 路径生效；守望触发的认证不使用它" | ✅ 登记 Phase 5 待解冻项（让 worker 传 `src=`） | 本轮**文档 only** |
| **`--root`** | ✅ **注释/帮助文案** | ✅ | ✅ 现状说明 | 见下方核实结论 |

**`--root` 的核实结论（本轮已查清，不留 TO VERIFY）**：
```text
· winservice.py:160-162   解析 `--root <路径>` / `--root=<路径>`（服务宿主，真实消费者）
· servicectl.py:557       把 `--root <root>` 写进服务的 binpath（真实消费者）
· servicectl.py:816-829   servicectl.cli() **不解析** `--root`（只认 --account/--user/--password）
· scripts\安装服务.bat:60 传 `--install --root "%ROOT%"` ⇒ 该参数**对安装路径是惰性的**
                          （root 实际由 winservice._derive_root() 推导）
⇒ 处置：改注释/帮助文案说明现状（**不新增解析行为**）；
   是否从 .bat 移除该参数由委员会选其一（移除更诚实，但需确认无其它消费者 —— 上面已确认没有）
```

**禁止**：
```text
✗ 解冻 src/application/watch_manager.py（source_ip 那条只登记）
✗ 新增任何行为（不加热生效、不给 servicectl 加 --service/--root 解析、不改阈值与触发条件）
✗ 改 SETTINGS_FIELDS / CONFIG_DTO_FIELDS 的字段集
```

---

# 第九部分 · 最终输出

```text
Phase 3-B Execution Plan

Status:
READY_FOR_IMPLEMENTATION

Code changes:
NONE

Recommended order:
MI-4A → MI-1 → MI-2 → MI-3 → MI-4B → MI-5

Next action:
Execute MI-4A

Risk:
LOW
```

> **Risk: LOW 的成立条件**（不是无条件）：
> ① 每步独立提交、独立回滚；② MI-2 分 A/B/C 三段、读序变更单独一段；
> ③ 全程零 UI 改动、零 API/契约改动、零 schema 改动；
> ④ 三步之内唯一的"不可逆点"（MI-3 的 `.bak` 安全擦除）只挂在显式命令下。
> 若任一条件被打破（例如把 MI-2 三段压成一个提交、或在 MI-4A 里夹带 update_conf），
> 风险等级须重新评估为 **MEDIUM**。

---

## 附录 A · Step 0 冻结检查点记录表（执行时填写，不得引用本文件的历史快照）

| 项 | 值（执行时填写） |
|---|---|
| Backend HEAD | |
| Backend `git status --short` 全文 | |
| UI HEAD | |
| UI `git status --short` 全文 | |
| `gate.py --full --discovery` | __/__ 步通过，rc=__ |
| `evidence/gate-results.json` mtime | |
| `flutter test`（UI） | __/191 |
| `flutter analyze`（UI） | __ issue |
| `API_CONTRACT_VERSION` | |
| `data/config.json` 键集合（**不记值**） | |
| WinCred `CampusLink/login` 是否存在 | 有 / 没有 |
| 冻结面确认（逐条勾选） | ☐ API ☐ contract.py ☐ login_manager ☐ watch_manager ☐ service/watch ☐ domain ☐ portal ☐ OCR ☐ retry/backoff ☐ health cadence ☐ UI 仓 |
