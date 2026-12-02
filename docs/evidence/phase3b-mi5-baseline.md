# Phase 3-B · MI-5 最终行为同步 + 发布前审计

```text
生成时间:   2026-10-07
性质:       Step 0 基线冻结 + 文档一致性审计 + 发布前审计。**本轮不新增功能、不改行为**。
⚠ 执行时不得引用本文的历史值代替实测（同 MI-2/3/4A/4B 基线约定）。
```

---

## 1. Step 0 基线冻结

| 项 | 值 |
|---|---|
| Backend HEAD | `c6a4137` fix(config): add atomic config mutation path |
| 已完成 MI | MI-4A ✅ · MI-1 ✅ · MI-2 A/B/C ✅ · MI-3 A/B/C ✅ · MI-4B ✅ |
| `src/api` / `src/ui` | `git diff --stat HEAD` = **空** ✓ |
| `API_CONTRACT_VERSION` | `1`（未变）✓ |
| UI HEAD | `c91a069 fix(discovery): …` · `git diff --stat -- lib` = **空**（Flutter `lib/` 零变化）✓ |

**gate 基线（`--full --discovery`）**

```text
命令: .venv\Scripts\python.exe -B tests\harness\gate.py --full --discovery
结果: 网关小结 14/14 步通过   rc=0   2026-10-07 11:57:36
重点: unit_core 137/137 · db_unit 144/144 · service_unit 67/67 · api_unit 85/85 ·
      settings_unit 69/69 · static_audit 29/29 · flutter_contract 20/20 · discovery_smoke OK
      （readonly_probe：7 通过 + 2「环境不适用」= R3.1/R3.2 验证码取图 0 字节，网络环境相关）
```

**冻结面（本轮不得改）**：`Flutter lib/**` · `src/api/**` · `src/ui/contract.py` ·
`API_CONTRACT_VERSION` · 表结构/字段/索引 · `login_manager` / `watch_manager` / `portal` /
OCR / retry-backoff / health cadence。

---

## 2. 文档一致性审计（发现 → 处置）

| # | 位置 | 过时描述（旧） | 同步为（新） | 依据 |
|---|---|---|---|---|
| 1 | `docs/manual.md` 数据文件表 `config.json` | 「2026-10-05 起：凭据读取以 **Windows 凭据管理器**为准」 | config DPAPI 权威（用户作用域 → 机器作用域）→ 最后回退 WinCred；明文 password 不参与认证 | MI-2 Commit B/C |
| 2 | `docs/代码库全览.md` 流程①第 6 步 | 「`get_credentials()`（**凭据管理器优先** → 回退 DPAPI）」 | config DPAPI 权威 → 机器作用域 → WinCred 回退 | MI-2 Commit B |
| 3 | `docs/代码库全览.md` §5.3 `config.py` 行 | 「`save_conf` 原子写…；`get_credentials` = **凭据管理器优先**」 | 补 `update_conf(mutator)` 事务化入口 + `save_conf(conf, lock=None)`；读序改正 | MI-4B / MI-2 |
| 4 | `docs/代码库全览.md` §5.3 `purge.py` | **重复两行**；只提「两条读路径」、未提 `.bak-*` | 合并一行；四条读路径 + `config.json.bak-*`（严格前缀 且 含凭据键，仅显式 purge） | MI-3 |
| 5 | `docs/代码库全览.md` §5.3 | 未记 config 表镜像语义 | 新增 `sqlite_store.py`（`config` 表）镜像语义一行 | MI-3 Commit A |
| 6 | `docs/代码库全览.md` §八 硬约束 | 只有 15 条，无锁序规则 | 追加 **第 16 条**：配置写入一律走 `update_conf()`；锁序规则 | MI-4A/4B |
| 7 | `docs/manual.md` 命令表 | **缺** `--set-setting` / `--unset-setting` | 补一行（多条一起写 / 全有或全无 / 凭据键拒绝） | MI-1 |
| 8 | `docs/manual.md` 清除凭据行 | 未提派生备份 | 补 `config.json.bak-*` 覆盖面与"仅显式 purge" | MI-3 Commit B |
| 9 | `docs/manual.md` 备份一节 | 未提并发模型与镜像 | 补"事务式写入 + 读也进锁"与"DB 镜像逐键一致" | MI-4B / MI-3 |
| 10 | `docs/manual.md` 「改账号」行 | 引用**不存在**的 `docs/CREDENTIAL-WRITE-SECURITY-REVIEW` | 去掉悬空引用，改为点名真实写入口 | 文档卫生 |
| 11 | `core/constants.py` 模块 docstring（= `--help`） | `--migrate-credential-authority`「不改**读取顺序**」 | 改为「不改运行时读序」并新增「凭据模型」「配置写入」两段 | MI-2 / MI-4B |
| 12 | `cli/main.py` 迁移命令注释 | 「凭据库优先（**这就是现状读序**）」 | 澄清：那是**本命令选迁移来源**的顺序，认证读序已是 config 权威 | MI-2 |
| 13 | `database/config.py` `get_credentials` 注释 | 「config 层（**明文** → 用户作用域 → 机器作用域）」 | 「用户作用域 → 机器作用域；legacy 明文自 Commit C 起**不读**」 | MI-2 Commit C |
| 14 | `cli/main.py` 迁移命令 docstring | 「（经 `save_conf`）」 | 「（经 `update_conf`）」 | MI-4B |

**边界裁定（本轮经用户确认）**

```text
① `--help` 的实际载体是 `src/core/constants.py` 的模块 docstring（`USAGE = __doc__`），
   不在 §一 允许清单里 —— 经用户确认**允许仅改文案**（不动任何常量/逻辑）。
② docs 同步范围 = **只同步现行/常青文档**（README、代码库全览、docs 索引）；
   带日期的计划/决策记录（phase3b-*、ADR-v1.1）**保留原样**（它们是时点记录）。
③ `database/config.py` 与 `cli/main.py` 的**纯注释**修正属 §八「检查过时代码注释…只改说明」。
```

---

## 3. 三段模型（同步后的口径）

**凭据模型（MI-2）**

```text
Credential Authority:
    config.json.password_dpapi            （用户作用域 · 权威）
        │  解不开 / 不存在
        ▼
    config.json.password_dpapi_machine    （机器作用域 · 服务以 LocalSystem 运行时需要）
        │  解不开 / 不存在
        ▼
    Windows Credential Manager            （CampusLink/login · 最后的兼容回退）

plaintext password : ignored（不参与认证；写盘时无条件清掉，字段本身不删）
```

**数据清理（MI-3）**

```text
DB mirror   : save_config_db() 与 config.json **逐键一致** —— conf 里没有的键 → DELETE
Backup      : 普通保存 → config.json.bak 保留（回滚点）；启动/保存**永不**自动删
              config.json.bak-* → 仅 --purge-credentials 下清，且只清「严格前缀 且 含凭据键」
```

**并发模型（MI-4）**

```text
update_conf(mutator)
    lock.acquire()
        load_conf()          ← ⚠ "读"必须在锁内，否则 save_conf 加锁也没用
        mutator(conf)        ← 返回 False ⇒ 本次无变更、不写盘
        save_conf(conf, lock=<同一把>)   ← 复用同一把锁，不依赖同线程可重入
    lock.release()           （finally）
```

> ❌ **不要**写成「`save_conf` 自动处理所有并发」——真正安全点是**读取也进入锁**。

---

## 4. 发布前审计

```text
Architecture
  UI      : Frozen   （Flutter lib/ 相对 c6a4137 零 diff；API_CONTRACT_VERSION = 1）
  API     : Frozen   （src/api、src/ui/contract.py 零 diff）
  Backend : Hardened （凭据权威/镜像/清理/事务化写入 四项收口）

Security
  plaintext credential : disabled   （不读、不落盘；save_conf 无条件 pop）
  credential authority : verified    （config DPAPI → machine DPAPI → WinCred，读序唯一可判定）
  backup cleanup       : explicit only（仅 --purge-credentials；启动/保存永不自动删）
  DB mirror            : synchronized（逐键一致，多余键 DELETE）

Reliability
  atomic write         : PASS  （tmp + fsync + os.replace；D11/D6 组）
  cross process lock   : PASS  （_NamedMutex 跨进程互斥；D11.3/B3 跨进程取证）
  lost update          : fixed （update_conf 读-改-写整段进锁；M4B-B2 六进程零丢更新）

Schema      : UNCHANGED（表结构/字段/索引一字未动）
```

---

## 5. 本轮**未**引入任何行为改动

所有改动均为**文案 / 注释 / 文档**；生产逻辑一行未变（`static_audit` + 14/14 门禁为证）。