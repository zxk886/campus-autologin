# Phase 3-B Implementation Specification

> 本轮性质：**只生成本规格文档**。不修改任何 `.py` / `.dart` / API / contract / Flutter UI，不创建实现 commit。
> 输入：`docs/phase3-decision-record-2026-10-06.md`（Status: DECIDED）· `docs/ADR-v1.1.md`
> 基线：Backend HEAD `3527836` · UI HEAD `c91a069` · `API_CONTRACT_VERSION = 1` · gate `14/14 PASS`
>
> 本文不是新架构设计，只是把**已决定的架构**翻译成可逐项施工、可独立验证、可回滚的规格。

---

## 0. 全局约束（适用于 MI-1 ~ MI-5 全部条目）

```text
禁止：新增 HTTP 写端点（R-A / D-17）        禁止：Flutter 写后端配置（D-18 只允许 CLI 子进程）
禁止：修改 contract schema / 契约常量值      禁止：修改 Flutter（UI 冻结；任何 UI 侧动作只登记不解冻）
禁止：修改冻结区（login_manager / watch_manager / service/watch / domain / portal /
      OCR / retry-backoff / health cadence / WATCH_INTERVAL / next_attempt_at）
禁止：新增 Python 包（新增包要四处登记，见 docs/代码库全览.md §八）
禁止：无条件 purge / 自动删除用户数据        禁止：让 `--settings` 或 `/api/config` 的**字段集**变化
必须：任何写路径都经 `save_conf()`（单写函数） 必须：每个 MI 独立提交、独立验证、独立回滚点
必须：遵守既有门禁（static_audit 的 AST 规则、子进程必须带 timeout、.bat 保 CRLF 无 BOM）
```

### 执行顺序建议（与任务书"MI-1 → MI-5"的关系）

| 顺序 | 条目 | 理由 |
|---|---|---|
| **先** | **MI-4（跨进程锁）** | MI-1 会新增一条写路径，先加锁再开通道，避免"新通道一上线就在无锁窗口里跑" |
| 1 | MI-1 | 依赖 MI-4 的锁 |
| 2 | MI-2 | 只动读序，独立可回滚 |
| 3 | MI-3 | 依赖 MI-2 的读序结论（残留判定要看读序） |
| 4 | MI-5 | 纯文案/边界说明；与 MI-1 的 `--settings` 输出格式有交集，紧随 MI-1 更省事 |

> 若委员会坚持严格 MI-1→MI-5 顺序，则 **MI-1 验收里必须加一条**：
> "MI-4 落地前，不得向脚本/服务暴露并发写用法（文档只给单人手工操作路径）"。

### 改动面汇总（预判）

| MI | 生产代码 | 测试/harness | 文档 |
|---|---|---|---|
| MI-4 | `core\atomic.py`（抽出 `_NamedMutex`）、`database\store.py`（改 import）、`database\config.py`（锁 + `update_conf`）、`cli\main.py`、`service\servicectl.py`（3 调用点） | `db_unit.py`、`settings_unit.py` | `docs\代码库全览.md` §八 |
| MI-1 | `cli\main.py`（新命令）、`core\settings.py`（值校验复用）、`core\constants.py`（USAGE）、`autologin.py`（门面） | `settings_unit.py`（新组） | `docs/manual.md` |
| MI-2 | `database\config.py`（读序 + 明文读取移除）、`cli\main.py`（一次性迁移命令） | `unit_core.py`、`settings_unit.py` | `docs/manual.md`、`docs\CREDENTIAL-*` |
| MI-3 | `database\sqlite_store.py`（config 表删键）、`service\servicectl.py`（drop 二次清理）、`database\purge.py`（`bak-*` 覆盖面） | `db_unit.py`、`unit_core.py` | `docs\ADR-v1.1.md`（D-22 落地记录） |
| MI-5 | `core\settings.py`（doc/生效时机）、`cli\main.py`（`--settings`）、`service\servicectl.py`（误导文案）、`scripts\安装服务.bat`（注释/参数） | `settings_unit.py`（文案断言） | `docs/manual.md`、`docs\代码库全览.md` |

---

## MI-1 · 非交互 CLI 写通道（五项 settings 的持久化入口）

### Purpose

让五项目前**只能手改文件**的后端配置（`settings.portal.url` / `settings.watch.interval` /
`settings.log.level` / `settings.database.path` / `settings.service.enabled`）获得
**非交互、幂等、可脚本化**的持久化写通道 —— 这是"配置收口"的地基：没有它，
Phase 5 的 `connection.auto_connect` 以及任何"UI 想改后端设置"的诉求都无处安放。

### Current problem

| 事实 | 证据 |
|---|---|
| 五项 settings **零代码写入者**：全仓无 `conf["settings"] = …`；`docs\history\settings-system.md:280` 自认"本阶段只做读" | `docs\phase3-decision-record-2026-10-06.md`（G-3） |
| 五项只能在**运行期**被 CLI/env 覆盖（不落盘）：`_cli_overrides` 只认白名单里的五个 `--key=value` | `src\core\settings.py:166-177` |
| `--settings` 只读、恒 `RC_OK` | `src\cli\main.py:54-82` |
| 唯一能持久化改配置的 CLI 是 `--set-password`（写 `username`/`password_dpapi`） | `src\cli\main.py:84-104` |
| 本机实况：`data\config.json` 键 = `[password_dpapi, source_ip, username]`，**无 `settings` 节** | 实测 |
| 冻结的 `GET /api/config` 已能如实汇报五项的值与来源（`cli/env/config/default`），只缺"有人能写进去" | `src\api\routes\config.py:36-58`；`src\ui\contract.py:570-585` |

### Scope（允许改什么）

1. 新增**非交互写入命令**（建议形态）：
   ```text
   --set-setting <key>=<value>     # 可重复；幂等；值经与运行期覆盖**同一套**校验
   --unset-setting <key>           # 从 settings 节移除该键（回落 env/默认层）= 回滚入口
   ```
   - 只接受 `SETTINGS_KEYS` 五项（`src\core\settings.py:122`）；未知名 → 明确 rc + **不写文件**。
   - **load → mutate → save**：必须 `load_conf()` 后只改 `settings` 节，**绝不新建空 dict**
     （否则会丢掉 `username` / `password_dpapi` / `source_ip`）。
   - 写路径**只经** `save_conf()`（`src\database\config.py:53-87`）→ 自动获得 `.bak`、明文清理、DB 镜像。
   - 值校验复用 `core\settings.py` 的解析：`kind`（str/int/bool/level/path）与 `LOG_LEVELS` 白名单。
   - 统一写**扁平**写法（`settings["watch.interval"]`）：读取器嵌套/扁平都认（`settings.py:180-211`），
     写扁平可避免与手改的嵌套写法互相覆盖（load→mutate→save 只动目标键）。
2. `USAGE` 与 README 用法段登记新命令（`src\core\constants.py:11-83` 是 USAGE 来源，`:143 USAGE = __doc__`）。
3. `src\autologin.py` 门面再导出新增 `cmd_*`（门面清单 `src\autologin.py:182-184`）。
4. 测试：`tests\harness\settings_unit.py` 新增用例组（写 → `--settings` → `/api/config` 三处一致）。

### Non-goals（禁止改什么）

- ❌ 新增/修改任何 HTTP 端点（`POST /api/config` 必须**仍不存在**；`api_unit` A5.3 断言不许动）。
- ❌ Flutter 侧写后端配置（本轮零 Flutter 改动，UI 设置页保持只读展示）。
- ❌ 改五项的**语义/默认值/来源优先级**（CLI > env > config.json > 默认值 一字不改）。
- ❌ 改 `/api/config` 的**字段集**（`CONFIG_DTO_FIELDS` / `SETTINGS_FIELDS` 不许增删）。
- ❌ 把写命令做成"万能配置编辑器"（只碰 `settings` 节；`username` 等仍归 `--set-password`）。
- ❌ 交互式提示（必须可脚本化；禁止 `input()`）。

### Files expected

```text
src\cli\main.py                新增 if "--set-setting"/"--unset-setting" 分支 + cmd_set_setting(argv)
src\core\settings.py           新增值校验入口（复用 _KEYS.kind / LOG_LEVELS；不新增键表）
src\core\constants.py          USAGE 用法清单 + 五项配置表补一行（写通道）
src\autologin.py               门面再导出
tests\harness\settings_unit.py 新增 T7.x：合法写 / 非法值不写 / 未知键不写 / 幂等 / unset 回落 / 与 /api/config 一致
README.md                      用法段
（不动：src\ui\contract.py、src\api\**、src\database\config.py 的既有行为）
```

### Verification

```bash
# 1) 合法写 + 三处一致（值 / 来源 / 默认值出处）
.venv\Scripts\python.exe -B src\autologin.py --set-setting watch.interval=8 ; echo rc=$?
.venv\Scripts\python.exe -B src\autologin.py --settings | Select-String "watch.interval" -Context 0,3
#   期望：watch.interval = 8 · 来源：config.json
# 2) /api/config 一致（harness 内直调 router，无需真起服务）
.venv\Scripts\python.exe -B tests\harness\api_unit.py          # 85/85 不许退
.venv\Scripts\python.exe -B tests\harness\settings_unit.py     # 新用例全绿
# 3) 非法值 / 未知键：不写文件、非零 rc、文案可读
.venv\Scripts\python.exe -B src\autologin.py --set-setting log.level=loud ; echo rc=$?   # 期望非 0
.venv\Scripts\python.exe -B src\autologin.py --set-setting nope.key=1     ; echo rc=$?   # 期望非 0
# 4) 幂等 + 不丢键（关键回归：写后 config.json 仍须保留 username/password_dpapi）
.venv\Scripts\python.exe -B src\autologin.py --set-setting watch.interval=8
.venv\Scripts\python.exe -B -c "import json;d=json.load(open(r'data\config.json',encoding='utf-8'));print(sorted(d))"
#   期望：['password_dpapi','settings','source_ip','username']
# 5) 回滚入口
.venv\Scripts\python.exe -B src\autologin.py --unset-setting watch.interval ; echo rc=$?
#   期望：settings 节不再含该键；--settings 显示来源回到 default
# 6) 全量回归
.venv\Scripts\python.exe -B tests\harness\gate.py --full --discovery    # 14/14
```

### Rollback

1. `--unset-setting <key>`（首选；误写即回退到 env/默认层）。
2. `data\config.json.bak` 手工恢复（`save_conf` 每次写前留档；`load_conf` 回退链 JSON→.bak→DB 也认它）。
3. 代码回滚 = 单提交 revert（新命令只增不改既有分支；无 schema/contract 影响）。

### Risk

| 等级 | 风险 | 缓解 |
|---|---|---|
| 中 | `database.path` 的**鸡生蛋**：写入时 DB 镜像落进**当前生效库**；新路径下次启动才生效且不迁移旧库 | 命令输出明说"下次启动生效、不迁移数据"；README 同步（与 MI-5 一致） |
| 中 | 新通道扩大 `save_conf` 的并发面 | **MI-4 先行**；文档只给单人手工用法 |
| 中 | 手改的嵌套写法与命令写的扁平写法并存 | 读取器两种都认（已存在）；命令只改目标键 |
| 低 | `portal.url` 被写入非门户地址 | 本机 CLI 需用户显式执行；写入后 `--settings`/`/api/config` 如实显示来源=config.json |
| 低 | `log.level=debug` 让日志暴涨 | 既有 doc 已提示；`--settings` 显示来源便于回退 |

---

## MI-2 · Credential authority 收口

### Purpose

把认证的**读取权威**收敛成 `config.json + DPAPI`（用户作用域 → 机器作用域回退），
消除"CLI 改了密码却不生效"的读序倒挂，并移除遗留明文口令的读取路径 ——
**不动 Flutter、不删任何旧数据**。

### Current problem

| 事实 | 证据 |
|---|---|
| 当前读序：**WinCred → DPAPI(用户) → DPAPI(机器)** | `src\database\config.py:113-158`（`get_credentials` → `read_wincred` 命中即返回 `:127-131`） |
| DPAPI 链内**明文 `password` 优先级最高** | `src\database\config.py:139` `pwd = conf.get("password") or ""` |
| UI 的保存路径**只写 WinCred**；`--set-password` 写 `config.json` | `docs\ADR-v1.1.md` §3.1；UI 侧 `windows_credential_store.dart`（冻结，本轮不动） |
| ⇒ 后果：UI 存过密码后，`--set-password` 改的密文**不是实际生效那份** | Phase 3 Audit W1（P1） |
| `purge` 已能清三处并有双向自检 | `src\database\purge.py:112-158,192-220` |

### Scope（三个阶段，按序，各自独立可回滚）

**阶段 1 —— 一次性、幂等的凭据迁移（新增 CLI，非交互）**

```text
--migrate-credential-authority [--yes]
  行为：读 WinCred(CampusLink/login) → 若 config.json **没有** password_dpapi 而 WinCred 有口令
        → 用 DPAPI(用户作用域) 加密写回 config.json（经 save_conf，保留其余键）
  约束：不删 WinCred；非交互（`--yes` 显式确认）；幂等（已迁移则 no-op + rc=0）
  输出：只报"做了什么/没做什么"，**绝不回显账号或口令**
```

- 目的：让"把 WinCred 降级"**不会丢能力** —— 迁移后 `config.json` 已是最新可知的口令。
- 若 `config.json` **已有** `password_dpapi`：默认不覆盖（可能来自 CLI，是人有意设置），
  打印"检测到两份来源，保留 config.json 的（如需凭据管理器版本，请用 --set-password 重录）"。

**阶段 2 —— 读序收口**

```text
get_credentials(conf) 新读序：
  ① _credentials_from_dpapi(conf)   # 用户作用域 → 机器作用域（既有逻辑逐字保留）
  ② 仅当 ① 拿不到口令时 → read_wincred()   # **最后兜底**；保留既有 `Credential source:` 观测行
注：WinCred 命中且 config 也有 → 以 config 为准（这正是不再"改了不生效"的关键）；
    两条都拿不到 → (user, "")，与今天"未配置"语义一致。
```

**阶段 3 —— 移除遗留明文读取**

- 删除 `src\database\config.py:139` 的明文读取，改为 `pwd = ""` 起手，只走 DPAPI。
- 保留"写时无条件 `pop("password")`"（`:73`）与 `.bak` 清理顺序（`:74-79`）——**只删读，不删清**。
- 保留 `purge` 对 `password` 的清理（`purge.py:35` 的 `CREDENTIAL_KEYS` 不动）。

### Non-goals（禁止改什么）

- ❌ 不删除 WinCred 条目、不改 target 名（`WINCRED_TARGET` 与 UI 侧逐字对齐，改一处断两侧）。
- ❌ 不改 UI：UI 仍写 WinCred（冻结期）⇒ **不能**把 WinCred 从读取链去掉，只降级为最后兜底。
- ❌ 不改 DPAPI 语义（作用域、密文格式、`password_dpapi_machine` 的生成/使用时机）。
- ❌ 不改 `--set-password` 的交互语义与 rc（`RC_OK` / `RC_NO_CREDENTIAL`）。
- ❌ 不改 `credentials_status()` 的对外字段（`configured/has_username/has_password/dpapi_ok/source_ip/detail`）。
- ⚠ **实现前必须先确认**：`src\application\log_manager.py:164-229` 的 `has_password` 判定是否引用遗留
  `password` 键；若引用，阶段 3 必须同步（否则状态与实读不一致）。

### Files expected

```text
src\database\config.py          get_credentials 读序重排；_credentials_from_dpapi 删明文读取；新增 _wincred_fallback
src\cli\main.py                 新增 --migrate-credential-authority 分支 + cmd_migrate_credential_authority()
src\autologin.py                门面再导出
src\core\constants.py           USAGE 增一行
tests\harness\unit_core.py      读序用例（三条：仅 config / 仅 WinCred / 两者都有→以 config 为准）
tests\harness\settings_unit.py  或 unit_core：迁移命令幂等 + 不清 WinCred + 不写明文
README.md / docs\CREDENTIAL-*.md    迁移与回滚说明
（不动：src\ui\contract.py、src\application\login_manager.py、src\portal\**）
```

### Verification

```bash
# 1) 迁移幂等：第二次跑 rc=0 且不改文件（比对内容哈希）
python -B src\autologin.py --migrate-credential-authority --yes ; echo rc=$?
python -B src\autologin.py --migrate-credential-authority --yes ; echo rc=$?
# 2) **核心验收（任务书要求）**：CLI 改密码后，认证读取一致
python -B src\autologin.py --set-password            # 录入一份与 WinCred 不同的口令
python -B -c "import sys;sys.path.insert(0,'src');from database.config import load_conf,get_credentials;u,p=get_credentials(load_conf());print('取到口令:',bool(p),'长度',len(p))"
#   期望：取到的是**刚用 CLI 写的那份**（只断言非空/长度/指纹，不打印明文）
# 3) 明文读取已移除：塞入 canary 明文后不应被使用
python -B -c "import json;p=r'data\config.json';d=json.load(open(p,encoding='utf-8'));d['password']='PLAINTEXT-CANARY';json.dump(d,open(p,'w',encoding='utf-8'),ensure_ascii=False)"
python -B -c "…get_credentials…"   # 期望：返回值 != canary，且日志无 canary
# 4) 状态一致 + purge 仍可用
python -B -c "…log_manager.credentials_status()…"       # configured/has_password 与实读一致
python -B src\autologin.py --purge-credentials --yes --keep-events ; python -B src\autologin.py --is-configured ; echo rc=$?
# 5) 全量
python -B tests\harness\gate.py --full --discovery   # 14/14
```

### Rollback

1. 读序回滚 = 单函数 revert（恢复 WinCred 优先）；WinCred 与 `config.json` **都没被删** ⇒ 无数据损失。
2. 迁移回滚 = `data\config.json.bak` 恢复（迁移前自动留档）；WinCred 未动 ⇒ 原状态可复现。
3. 明文读取移除回滚 = revert 该两行（风险面回到今日状态，仍可用 purge 清理）。

### Risk

| 等级 | 风险 | 缓解 |
|---|---|---|
| **高** | 读序反转后，**只用 UI 存过密码且 config.json 里是旧口令**的用户会认证失败 | 阶段 1 迁移先行、阶段 2 才切序；迁移时打印"两份来源并存"提示；README 给 `--set-password` 重录指引 |
| 中 | `password_dpapi_machine`（LocalSystem 服务）在迁移后仍可能成为第二真源 | 保持既有"仅当用户作用域解不开才用机器作用域"的条件不变（`:150`） |
| 中 | 明文读取移除导致依赖手改明文的历史用户"突然失败" | 迁移前 `--is-configured` 自检 + 版本说明标注（安全收口的接受代价） |
| 低 | `credentials_status()` 与实读不一致 | "实现前必查"项 + 新增断言用例 |

---

## MI-3 · 残留清理（`drop-machine-scope` / DB config mirror / `config.json.bak`）

### Purpose

把"撤销/清除凭据"从**看起来清了**变成**确实清了**：一处显式操作留下的密文副本，
不该在 `.bak` 与 `campus.db:config` 里继续存活。

### Current problem

| 事实 | 证据 |
|---|---|
| `drop_machine_scope_credential()` 只做 `pop` + `save_conf` | `src\service\servicectl.py:474-486` |
| `save_config_db()` 是**逐键 upsert、从不删键** | `src\database\sqlite_store.py:620-637`（对比 state 表有删键语义 `:355-360`） |
| ⇒ drop 后 DB `config` 表**仍留** `password_dpapi_machine` 密文；它是 `load_conf()` 的第三道回退（`config.py:45-51`）⇒ 两个 JSON 丢时"复活"它 | 同上 |
| `save_conf` 的 `.bak` 取自**磁盘旧内容** ⇒ drop 后 `.bak` 仍含该密文 | `src\database\config.py:74-79` |
| `config.json.bak-<日期>` 类文件**无生产者、无清理者**，实测残留且含凭据键 | `docs\ADR-v1.1.md:147,152-158`；`src` 内 `bak-` 0 命中 |
| `purge` 只按**固定名**删 `config.json` / `config.json.bak` | `src\database\purge.py:112-117` |

### Scope ——「什么可以删除 / 什么必须保留 / 什么时候删除」

| 对象 | 判定 | 时机 | 依据 |
|---|---|---|---|
| `campus.db:config` 里**已不在 config.json 的键**（尤其 `password_dpapi_machine`） | **可以删除** | MI-3 落地后 `save_config_db()` 改为**镜像语义**：dict 里没有的键就 DELETE（对齐 state 表 `:355-360`） | 让镜像不再成为"复活源" |
| `config.json.bak` 里**刚被显式 drop 掉的键** | **可以删除** | 仅在 `--drop-machine-scope` 路径内：`pop` → `save_conf` → **再把 `.bak` 重写为不含该键的内容**（一次性"安全擦除"） | 该指令语义就是"撤销机器作用域"，留副本自相矛盾；密文可重装再生 ⇒ 无数据损失 |
| `config.json.bak`（一般情况） | **必须保留** | 永远 | `load_conf()` 第二道回退（`config.py:41-44`）+ 所有写操作的回滚点 |
| `config.json`、`campus.db`（除 purge 语义）、`state.json`(+`.bak`)、`python_path.txt`、日志 | **必须保留** | 永远 | `purge.py:14-16` 边界表；`state.json.bak` 是运行状态不是凭据 |
| `config.json.bak-<日期>` 类残留（严格匹配 `config.json.bak-*`） | **可以删除**，但**只能显式删** | 仅挂在既有 `--purge-credentials`（字面量 `PURGE` 确认 / `--yes`）之下 | "禁止无条件 purge"：不得在启动/定时/隐式路径里删 |
| WinCred 条目 | **不删除**（MI-2 只降级读序） | 由 `--purge-credentials` 或后续退役步骤处理 | MI-2 Non-goals |

### Non-goals（禁止改什么）

- ❌ 不加任何"自动清理"（启动扫描、定时任务、失败重试即删）。
- ❌ 不动 `events` 表与日志的既有 purge 语义（`--keep-events` 行为不变）。
- ❌ 不扩大 purge 的**触发面**（仍是显式命令 + 安装器的用户确认）。
- ❌ 不改 `load_conf()` 的回退链顺序（JSON → .bak → DB 不变；MI-3 只让 DB 更干净）。
- ❌ 不删 `state.json.bak`（运行状态）。

### Files expected

```text
src\database\sqlite_store.py   save_config_db 加"删掉 dict 中不存在的键"（与 state 表同一模式）
src\service\servicectl.py      drop_machine_scope_credential：save 后二次重写 .bak（不含该键）
src\database\purge.py          新增 `config.json.bak-*`（严格 glob）清理项 + 自检覆盖
tests\harness\db_unit.py       config 表镜像/删键用例
tests\harness\unit_core.py     drop 后三处 0 命中断言
docs\ADR-v1.1.md               追加 D-22 落地记录（实现后）
```

### Verification

```bash
# 1) config 表镜像语义（删键）
python -B tests\harness\db_unit.py            # 新增用例：写 A+B → 写 A → 表里 B 必须消失
# 2) drop 之后三处 0 命中（只数命中，不打印密文）
python -B src\autologin.py --drop-machine-scope 2>$null ; echo rc=$?
python -B -c "import json;print('cfg:', 'password_dpapi_machine' in json.load(open(r'data\config.json',encoding='utf-8')))"
python -B -c "import json;print('bak:', 'password_dpapi_machine' in json.load(open(r'data\config.json.bak',encoding='utf-8')))"
python -B -c "import sys;sys.path.insert(0,'src');from database import sqlite_store as s;print('db:', 'password_dpapi_machine' in (s.load_config_db() or {}))"
#   期望：三行全 False
# 3) `.bak-*` 只在 purge 下清理（幂等）
python -B src\autologin.py --purge-credentials --yes --keep-events ; echo rc=$?
python -B src\autologin.py --purge-credentials --yes --keep-events ; echo rc=$?
#   期望：两次 rc=0，且 data\ 下不再有 config.json.bak-*
# 4) 回退链不破（config.json 缺失时仍能回退 .bak / DB）——现有用例覆盖
python -B tests\harness\unit_core.py
# 5) 全量
python -B tests\harness\gate.py --full --discovery   # 14/14
```

### Rollback

1. 删键语义回滚 = revert `save_config_db`（恢复"只增不删"）；已删的行会在**下一次** `save_conf` 时写回
   （只要 config.json 里仍有该键，它就是 dict 的一员）。
2. drop 的 `.bak` 二次重写回滚 = revert 该段；`.bak` 旧内容可从系统备份取得
   （**局部不可逆点**已在 Scope 表说明：该操作本质是"擦除"，且密文可再生）。
3. `bak-*` 清理回滚 = 该文件本就无生产者，删除不影响任何代码路径。

### Risk

| 等级 | 风险 | 缓解 |
|---|---|---|
| 中 | 镜像删键后，`load_conf()` 第三道回退能力**变弱** | **有意**：DB 不该比真源"多出"凭据；`.bak` 这道回退仍在 |
| 中 | drop 的 `.bak` 擦除**局部不可逆** | 只对显式安全操作生效；密文可 `--allow-machine-scope` 重装再生；文档明示 |
| 低 | `bak-*` glob 误伤 | 严格前缀匹配；只在 purge 下执行；执行前列出将删清单 |

---

## MI-4 · `save_conf` 跨进程锁

### Purpose

让 `config.json` 的"读-改-写 + .bak + DB 镜像"成为一个**互斥事务**，
避免 CLI 修改与服务迁移/新写通道并发时互相覆盖（P1 级 W3）。

### Current problem

| 事实 | 证据 |
|---|---|
| `save_conf()` **无任何锁**：读旧值 → 写 .bak → 写 config.json → 写 DB 镜像 | `src\database\config.py:72-87` |
| 三个调用点全都不持锁 | `src\cli\main.py:100`、`src\service\servicectl.py:467`、`:482` |
| state 侧**有**锁可参照：`_NamedMutex` + `STATE_LOCK_TIMEOUT=2.0`，最多重试 3 次后放弃 | `src\database\store.py:265-332,333-354`；`src\core\constants.py:252,254` |
| ⚠ `STATE_MUTEX` 是**固定字面量**，与数据根无关 ⇒ 并行沙箱争用同名对象 | `src\core\constants.py:252`；`store.py:295` 原样传名；`tests` 内 0 处改写 |
| 三个调用点都是 **load → mutate → save** ⇒ 即使在 `save_conf` 内加锁，"读"仍在锁外（丢失更新窗口） | `cli\main.py:499`→`:100`；`servicectl.py:458`→`:467`、`:478`→`:482` |

### Scope（锁粒度 / 异常恢复 / 死锁风险 / Windows 兼容）

**锁粒度（两层，建议同批）**

```text
L1 写侧互斥：把 _NamedMutex 抽到 core\atomic.py（纯搬移，行为不变），在 save_conf() 内部包住
             「读旧值 → 写 .bak → 写 config.json → 写 DB 镜像」整段 ⇒ 所有现有调用点自动获得保护
             （含 MI-1 的新命令）。
L2 事务化入口：新增 core\database\config.py::update_conf(mutator)
             = 加锁 → load_conf() → mutator(conf) → save_conf()（同锁复用）→ 释放
             三个调用点改用它，消除"load 在锁外"的丢失更新窗口。
```

**锁的名字（关键设计点）**

```text
新锁名必须**含数据根判别**：CONF_MUTEX = "CampusNetAutoLogin-Config-<sha1(normcase(abspath(BASE_DIR)))[:8]>"
理由（实证）：
  · STATE_MUTEX / WATCH_MUTEX 是固定字面量、与根目录无关（constants.py:224,252；store.py:295 原样传名）
  · 因此并行沙箱会争用同一命名对象 —— 本项目已因"并行 harness 共享资源"出过假失败
  · 配置锁保护的是**某个 data/ 下的那个 config.json**，跨根争用纯属误伤
反例（不该改）：LOGIN_MUTEX 必须保持全局（跨进程仲裁"同一时刻只允许一次认证"）—— 它是**有意**全局的。
两种名字策略的差别必须写进注释。
```

**异常恢复**

```text
· 拿锁超时（新常量 CONF_LOCK_TIMEOUT，量级沿用 STATE_LOCK_TIMEOUT=2.0s）：save_conf **抛 OSError**
  （与 _atomic_write_json 既有"失败即抛"契约一致；cmd_set_password / MI-1 写命令据此返回非 0 rc；
   服务迁移路径已 try/except ⇒ 报"删除失败：…"）
· WAIT_ABANDONED（持锁进程崩溃）：视为**已获得**（沿用 store.py:303-305 的既有判据）
· ctypes/CreateMutexW 不可用：degraded=True → 记一行日志后**不加锁继续**（与 state 侧同构，CI 不会因锁变红）
· 释放：with 语义 + CloseHandle；异常路径也要释放（finally）
```

**死锁风险**

```text
· 锁序规则（写进注释与 docs\代码库全览.md §八）：**不得在持 STATE_MUTEX 时调用 save_conf/update_conf**，
  反之亦然。现状核查：update_state 持锁期间只走 save_state→save_state_db，不碰 config（store.py:345-360）；
  save_conf 不调用 update_state（config.py:53-87）⇒ 当前无嵌套、无环。
· 锁内不做慢操作：不发网络、不 import 重模块、不调用 servicectl。
· 同进程重入：update_conf 内的 save_conf 必须复用**同一把锁**（save_conf 接受可选 lock 参数）→ 避免自锁死。
```

**Windows 兼容**：沿用 `CreateMutexW` + `WaitForSingleObject` + `ReleaseMutex` + `CloseHandle`
（`store.py:286-320` 已实测）；根判别用 `os.path.normcase(os.path.abspath(BASE_DIR))` 再哈希，
保证大小写/相对路径下同根得到同一把锁。

### Non-goals（禁止改什么）

- ❌ 不改 `STATE_MUTEX` / `WATCH_MUTEX` / `LOGIN_MUTEX` 的名字与语义（"根相关化"留给后续独立条目）。
- ❌ 不改 `update_state` 的重试/放弃语义（state 的既有契约）。
- ❌ 不引入第三方依赖（如 `filelock`）。
- ❌ 不把锁暴露成 CLI 参数/新可视面。
- ❌ 不改 `save_conf` 的对外语义（仍返回 `None`/抛 `OSError`；`.bak` 与明文清理行为不变）。

### Files expected

```text
src\core\atomic.py            抽出/新增 _NamedMutex（从 store.py 原样搬移）+ CONF_MUTEX 名生成
src\database\store.py         改为 import core.atomic 的 _NamedMutex（删本地副本，行为不变）
src\database\config.py        save_conf 加锁（可选 lock 参数）+ 新增 update_conf(mutator)
src\cli\main.py               cmd_set_password 改用 update_conf
src\service\servicectl.py     migrate / drop 两处改用 update_conf
src\core\constants.py         CONF_LOCK_TIMEOUT（新）
tests\harness\db_unit.py      并发写用例（多进程 × 多键；断言无丢键、无半截 JSON）
tests\harness\settings_unit.py 锁名含根判别（断言两个不同根的锁名不同）
docs\代码库全览.md §八        追加"锁序规则"一条
```

### Verification

```bash
# 1) 并发写不丢键（核心验收）：N=8 子进程 × M=5 轮，各自 update_conf 写自己的键；
#    最后断言 config.json 合法且 8 个键全在（.bak 亦为合法 JSON）
python -B tests\harness\db_unit.py          # 新增并发用例
# 2) 锁名与数据根绑定（不误伤并行沙箱）
python -B tests\harness\settings_unit.py    # name(root A) != name(root B)；同根稳定
# 3) 超时不挂死：人为持锁 → 另一进程写必须在 ~2s 内失败退出（非阻塞）
# 4) 既有回归：state 侧行为不变（锁搬移后）
python -B tests\harness\watch_unit.py ; python -B tests\harness\unit_core.py
# 5) 全量
python -B tests\harness\gate.py --full --discovery   # 14/14
```

### Rollback

1. 代码回滚 = revert（去掉加锁、删 `update_conf`、调用点回退）——**无数据格式变化**，随时可退。
2. 若出现"配置写入偶发失败"（锁竞争/超时）：临时调大 `CONF_LOCK_TIMEOUT`，或回滚加锁层
   （数据一致性回到今日水平，不会更差）。
3. `_NamedMutex` 搬移若引发 import 环：应急回滚为"store.py 保留本地副本 + config.py 自带一份"（不推荐）。

### Risk

| 等级 | 风险 | 缓解 |
|---|---|---|
| 中 | 加锁后**写失败率上升**（2s 超时在极端并发下可能不够） | 与 state 同量级；失败**抛错而非静默**；必要时调常量 |
| 中 | 自锁死（update_conf 内再取同一把锁） | `save_conf(lock=...)` 显式复用；用例覆盖嵌套调用 |
| 中 | 抽类搬移引入回归（store.py 是热路径） | 先做**纯搬移**提交（零行为变化）→ 再加 config 锁，两次独立提交 |
| 低 | 锁名哈希依赖 `BASE_DIR` 规范化 | 用 `normcase(abspath(...))`；用例断言同根稳定、异根不同 |
| 低 | 非 Windows / 受限环境锁不可用 | degraded 模式（记日志继续），与 state 侧一致 |

---

## MI-5 · 生效边界与误导修正（三项，逐项给「文档 / 代码 / 两者」）

### Purpose

把"照文档/提示做了但不生效"的**信任损耗**清掉。

### Current problem（逐项取证）

| # | 问题 | 事实与证据 |
|---|---|---|
| 1 | `watch.interval` 改了不生效（运行中的守望） | 只在**进程启动**读一次：`cli\main.py:487` → `service\watch.py:115` → `watch_manager.py:342,346`（循环用参数）；服务形态 `winservice.py:186`。而 `--settings` 输出（`cli\main.py:63-81`）与项的 doc（`settings.py:109-118`）**无任何生效时机说明** |
| 2 | `service.enabled` 的提示指向**不存在的通道** | `servicectl.py:529-533` 让用户"显式加 `--service=1` 覆盖"，但 `servicectl.cli()`（`:816-829`）**不调用 `settings.apply_cli()`**，单例惰性构造（argv=None，`settings.py:231`）⇒ 该进程里 `--service=1` 被忽略；全仓 `apply_cli` 真调用仅 `cli\main.py:433` |
| 2b | （附带发现）`安装服务.bat` 传的 `--root "%ROOT%"` 被忽略 | `scripts\安装服务.bat:60` 传 `--install --root "%ROOT%" %*`，而 `servicectl.cli()` 只解析 `--account/--user/--password`；实际 root 由 `winservice._derive_root()`（`:143-149`）推导。当前能工作，但命令行**读起来像**支持 `--root` |
| 3 | `source_ip` 对**守望触发的认证**不生效 | CLI 路径：`cli\main.py:501` 取 `conf["source_ip"]` → `:568 ensure_login(conf, force=force, src=src)`；守望 worker：`watch_manager.py:196 self.rc = ensure_login()`（无参）⇒ 多网卡用户"配了出口 IP 仍走错出口" |

### Scope —— 逐项判定

| # | 判定 | 具体动作 |
|---|---|---|
| **1** | **两者** | **代码**：给五项加"生效时机"信息（`_Key` 增 `apply` 元数据或 doc 追加固定短句），由 `--settings` 逐行打印：`watch.interval`→"**启动时读取一次**（改后需重启守望/服务）"；`log.level`→"每条日志现取（改 config.json 即时生效）"；`database.path`→"每次库访问现取（换库不迁移数据）"；`portal.url`→"每次认证兜底解析（仅在探测不到门户时使用）"；`service.enabled`→"仅服务安装时读取一次"。**只增 doc 文本，不加字段**（避免 `/api/config` 字段集变化）。<br>**文档**：README 用法段 + `docs\代码库全览.md` 同步"生效时机"表。 |
| **2** | **代码（文案修正）** | 把 `servicectl.py:530-533` 的提示改成**真实可用**的通道：`CAMPUS_SERVICE_ENABLED=1` 或 `data\config.json` 的 `settings.service.enabled`，并说明"服务安装进程不解析 CLI 覆盖"。可选增强（登记下一批）：让 `servicectl.cli()` 真正支持 `--service=`（要在该进程内调 `apply_cli`，属行为新增，**不在本轮**）。 |
| **2b** | **代码（文案/帮助修正）** | 在 `安装服务.bat` 注释或 `servicectl.cli()` 帮助里说明"`--root` 当前不生效（root 由 `_derive_root()` 推导）"；或从 `.bat` 移除该参数（**更诚实**，需先确认无其它消费者）。**不改** `_derive_root()` 行为。 |
| **3** | **文档（本轮）+ 代码（登记 Phase 5）** | 本轮：README 的 `source_ip` 说明明确"**只对 CLI 路径生效；守望触发的认证不使用它**"，并撤掉任何暗示它是通用出口绑定的措辞。<br>登记（MI-5-3b，Phase 5，需 **Q-1 解冻**）：让 worker 调 `ensure_login(src=conf["source_ip"])`（一处调用点 `watch_manager.py:196`），使两条触发路径一致。 |

### Non-goals（禁止改什么）

- ❌ 不把 `watch.interval` 改成"热生效"（**行为变更**，会动冻结的守望节奏语义）。
- ❌ 不给 `servicectl` 增参数的行为实现（只改提示；增强登记）。
- ❌ 本轮不改 `watch_manager.py`（冻结区，Q-1 未解冻）。
- ❌ 不改 `SETTINGS_FIELDS` / `CONFIG_DTO_FIELDS`（不加字段、不改字段集）。
- ❌ 不改五项的值优先级与默认值。

### Files expected

```text
src\core\settings.py        五项 doc 追加"生效时机"（或新增 apply 元数据并在 explain() 输出）
src\cli\main.py             --settings 打印生效时机行（只**新增行**，不动既有行）
src\service\servicectl.py   修正 service.enabled 提示文案
scripts\安装服务.bat         注释说明 --root 现状（或移除该参数，需先确认无消费者）
tests\harness\settings_unit.py   断言五项各自带生效时机文本（防回退）
README.md / docs\代码库全览.md    同一张"生效时机"表 + source_ip 边界说明
（登记不在本轮：watch_manager 传 source_ip；servicectl 支持 --service=）
```

### Verification

```bash
# 1) 五项都带生效时机说明
python -B src\autologin.py --settings
python -B tests\harness\settings_unit.py     # 新增文案断言全绿
# 2) 提示可用性：按新提示操作**真的**能生效
set CAMPUS_SERVICE_ENABLED=0 && python -B src\service\servicectl.py --install ; echo rc=$?   # 期望被拒绝且文案指向正确通道
# 3) source_ip 边界说明存在且与结论一致
Select-String -Path README.md -Pattern "source_ip" -Context 2,2
# 4) 契约未动（字段集不变）+ 契约↔DTO 门禁仍绿
python -B tests\harness\api_unit.py ; python -B tests\harness\flutter_contract_check.py
# 5) 全量
python -B tests\harness\gate.py --full --discovery   # 14/14
```

### Rollback

1. 文案类改动回滚 = revert（零行为影响）。
2. `--settings` 输出：只**新增行**、不动既有行 ⇒ 回滚不影响任何解析方（该输出目前只给人看）。
3. `.bat` 参数移除（若做）回滚 = 恢复该参数（`_derive_root()` 未改，行为无关）。

### Risk

| 等级 | 风险 | 缓解 |
|---|---|---|
| 低 | doc 文本进入 `/api/config.items[].doc`，被冻结 UI 原样显示 | 只追加中文短句、不换行、不改类型；`contract_check` 不校验 doc 文本 |
| 低 | 新提示与别处旧文档不一致 | 同步更新 README 与代码库全览；验收里检索 `--service=1` 残留 |
| 低 | `--settings` 输出变长影响人工阅读 | 每项固定 1 行、格式统一 |

---

## 依赖与顺序（汇总）

```text
MI-4 ──► MI-1                 （先有锁，再开新写通道）
MI-2 ──► MI-3                 （先定读序，再判残留）
MI-1 ──► MI-5-1               （--settings 输出格式一次做对，避免两轮改同一处）
MI-5-3b / servicectl--service  → 登记到 Phase 5（需 Q-1 解冻 / 属行为新增）
UI 侧全部条目                  → 登记到"UI 解冻批次"（MI-8/9/10，见决策记录）
```

## 执行时的统一验收门禁（每个 MI 完成后都要过）

```text
1) .venv\Scripts\python.exe -B tests\harness\gate.py --full --discovery   → 14/14（不许降断言）
2) .venv\Scripts\python.exe -B tests\harness\flutter_contract_check.py    → PASS（契约字段集未动）
3) git status：只含本 MI 预期的文件；无证据文件被误改（evidence/ 只随 gate 产出）
4) 每个 MI 一个独立提交；提交信息写明：做了什么 / 回滚方式 / 哪些 Non-goals 未被触碰
5) 全部完成后更新 docs\ADR-v1.1.md 的落地状态（D-17/D-18/D-22 与 §4.3 R-C 复验记录）
```

---

## 结论

```text
Phase 3-B Specification:
  Status:  READY_FOR_IMPLEMENTATION
  Implementation: NOT STARTED
  Code changes:   NONE（本轮只产出本文件）
  Blocked:        NONE（范围内无阻塞；两处"需要解冻/属行为新增"的条目已明确登记，
                        不在 3-B 范围：MI-5-3b、servicectl 的 --service 增强）
  Next:           Execute MI-1 → MI-5 sequentially
                  （工程建议：把 MI-4 与 MI-1 同批或先行 —— 理由见 §0）
```
