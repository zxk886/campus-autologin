# Phase 3-B · MI-4B 基线 + 配置调用点审计（Before MI-4B）

```text
生成时间:   2026-10-07（MI-4B Step 0，动 update_conf 代码之前）
性质:       冻结检查记录 + 调用点审计 + 实现落点。**Step 0 阶段未修改任何代码**。
⚠ 执行时不得引用本文的历史值代替实测（同 MI-4A / MI-2 / MI-3 基线约定）。
```

---

## 1. Step 0 冻结检查

| 项 | 值 |
|---|---|
| Backend HEAD | `a53d0ac` fix(config): erase revoked machine-scope credential from backup |
| 上一个 MI | MI-3 Commit A/B/C（`e3c4138` / `8ab1311` / `a53d0ac`）均已完成 |
| `src/api` / `src/ui` | `git diff --stat HEAD` = **空**（API / 契约零变化）✓ |
| `API_CONTRACT_VERSION` | `1`（未变）✓ |
| UI HEAD | `c91a069 fix(discovery): …` · `git diff --stat -- lib` = **空**（Flutter `lib/` 零变化）✓ |
| 并行改动 | 工作区另有 `tests/harness/gate.py`(M) 与 `tests/harness/flutter_contract_check.py`(??) —— 属 Phase 2-C 既有未提交改动，**与 MI-4B 无关** |

**gate 基线（`--full --discovery`）**

```text
命令: .venv\Scripts\python.exe -B tests\harness\gate.py --full --discovery
结果: 网关小结 14/14 步通过   rc=0   2026-10-07 11:16:35
重点: unit_core 137/137 · db_unit 139/139 · service_unit 67/67 · api_unit 85/85 ·
      settings_unit 69/69 · static_audit 29/29 · discovery_smoke OK
      （readonly_probe：7 通过 + 2「环境不适用」= R3.1/R3.2 验证码取图 0 字节，网络环境相关）
```

---

## 2. 配置修改调用点审计（`load_conf() → 改 dict → save_conf()`）

| # | file:line | 命令 / 函数 | current | risk |
|---|---|---|---|---|
| 1 | `src\cli\main.py:192` → `:205` | `cmd_set_setting`（`--set-setting` / `--unset-setting`，MI-1） | load → 只改 `settings` 节 → save | lost update window（读在锁外） |
| 2 | `src\cli\main.py:247` → `:297` | `cmd_migrate_credential_authority`（MI-2 Commit A） | load → 写 `username` + `password_dpapi` → save；**含"已是目标状态不写盘"幂等早返回** | lost update window |
| 3 | `src\cli\main.py:317` → `:332` | `cmd_set_password`（`--set-password`） | load → 写 `username` + `password_dpapi` → save | lost update window |
| 4 | `src\service\servicectl.py:458` → `:467` | `migrate_machine_scope_credential` | load → 写 `password_dpapi_machine` → save | lost update window |
| 5 | `src\service\servicectl.py:478` → `:482` | `drop_machine_scope_credential` | load → `pop` machine → save；**含"本来就没有"幂等早返回** | lost update window |

**只读调用点（无需迁移）**：`selftest.py:55/322`、`application/live_verify.py:197`、
`application/log_manager.py:187`、`application/login_manager.py:74`、
`application/watch_manager.py:391`、`database/purge.py:255`（自检）—— 均只读不写。

> 结论：**5 个**（不是规格里说的 3 个）调用点都是"读在 `save_conf` 锁外"，
> 两个进程并发时会各自读到同一份旧副本、后写者覆盖前者的新键 —— 与当年 `state.json`
> 丢 `last_ok` 是**同一形状**。MI-4A 只把"写"关进锁内，"读-改-写"整体仍是裸的。

**锁内/锁外边界（动机）**

```text
现状（MI-4A 之后）:  load_conf()  ──①锁外──▶  改内存  ──▶  save_conf() ──②锁内──▶ 落盘
                              ↑ 两个进程可在此拿到同一份旧值 ⇒ 后写覆盖（lost update）

目标（MI-4B）:       update_conf(mutator)
                         锁内: load_conf() → mutator(conf) → save_conf(lock=同一把) → 释放
```

---

## 3. MI-4B 落点与状态

| 子项 | 目标 | 落点（允许修改的文件） | 状态 |
|---|---|---|---|
| **L2 事务化入口** | `update_conf(mutator)`：加锁 → load → mutator → `save_conf(lock=同一把)` → 释放 | `src\database\config.py` | 本提交实现 |
| **锁复用** | `save_conf(conf, lock=None)`：own 时自取锁；被传入时复用（避免同线程二次取锁） | `src\database\config.py` | 本提交实现 |
| **调用点迁移** | 5 个调用点改 `update_conf`（读进锁内） | `src\cli\main.py`(×3) · `src\service\servicectl.py`(×2) | 本提交实现 |
| **幂等不落盘** | `mutator` 返回 **`False`** ⇒ 本次无变更 ⇒ 不写盘（不碰 .bak / DB） | `src\database\config.py` | 本提交实现 |

**边界裁定（本轮经用户确认）**

```text
① 5 个调用点在 cli\main.py / servicectl.py —— 本轮"允许修改清单"未列，
   但项目既有计划（phase3b-execution-plan Step 5）要求迁移；经用户确认**允许**本轮修改这两个文件。
② `--migrate-credential-authority` 的"已是目标状态不写盘"用 `mutator 返回 False` 表达
   —— 保持幂等行为逐字不变（经用户确认）。
```

**Non-goals（禁止改什么）**

- ❌ 不改 `STATE_MUTEX` / `WATCH_MUTEX` / `LOGIN_MUTEX` 的名字与语义。
- ❌ 不改 `update_state` 的重试/放弃语义。
- ❌ 不改 `save_conf` 的对外语义（仍 `None`/抛 `OSError`；`.bak` 与明文清理行为不变）。
- ❌ 不新增配置项 / API / 字段 / 表结构；不动认证逻辑（login_manager / watch / portal / OCR / backoff / health）。
- ❌ 锁序规则：**不得在持 `STATE_MUTEX` 时调用 `save_conf` / `update_conf`**（反之亦然）。

---

## 4. 验收结果（实现后回填 · 2026-10-07）

```text
新增用例（db_unit D14 组，139 → 144）
  M4B-B1 update_conf 单次 ≡ load→改→save：changed=True、JSON 与 DB 逐值一致、原键不丢   PASS
  M4B-B2 并发零丢更新：6 子进程 × 3 轮各自 update_conf 写自己的键 → 6 个键**全在**、JSON≡DB  PASS
  M4B-B3 mutator 抛异常：config 一字节不变、锁已释放（另一进程立刻可拿）、再更新成功        PASS
  M4B-B4 旧接口兼容：save_conf() 原子写 + .bak + DB 镜像；load_conf() 读回一致            PASS
  M4B-B5 静态：update_conf 的锁**覆盖整段**（acquire < load_conf < mutator < save < release）PASS

既有用例适配（判据强度不变，非削弱）
  db_unit H9.1  迁移命令"写盘只经配置写入口"由 `save_conf(` 改认 `update_conf(`
  unit_core B6.28 的 save_conf 桩补 `lock=None`（桩必须接受生产真正传的新关键字）

Mutation（临时改 → 必红 → 逐字还原 → 复绿）
  M1 调用点回退成 load→mutate→save（子写者）  → M4B-B2 红（缺 5/6 键：w0..w4）✓ 已还原
  M2 update_conf 把 load 移到锁外            → M4B-B2 + M4B-B5 双红 ✓ 已还原
  还原后 db_unit 144/144（mutation PASS）

门禁  gate.py --full --discovery → 14/14 PASS（rc=0，2026-10-07 11:38:06）
      unit_core 137/137 · db_unit 144/144 · service_unit 67/67 · api_unit 85/85 ·
      settings_unit 69/69 · static_audit 29/29 · discovery_smoke OK

冻结面  相对 HEAD a53d0ac：src/api 空 · src/ui 空 · Flutter lib/ 空 · API_CONTRACT_VERSION 仍 = 1
```

---

## 5. 本文件的生成**未**引入任何代码改动