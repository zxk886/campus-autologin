> ⚠️ **历史档案（2026-10-03 归档）**：本文记录的是**写成当日**的状态与决策，**不再维护**，后续代码已多次变更。
> 现行文档与完整索引见 [`docs/README.md`](../README.md)。
> 文中若出现 `ui.py`、`验收证据/harness/`、`src/ui_contract.py` 等路径，属搬移前的旧布局。

# Phase 2 · 数据层升级（repository 统一网关）

> 日期：2026-10-02
> 目标：消除 `state.json` + `campus.db` 双真源
> 结论：**完成，gate 9/9 全绿（283 项断言），CLI 行为零变化**

---

## 1. 问题重新定性

原始需求写的是"消除 JSON + SQLite 双真源"。动手前先做了一次调用关系普查，
结论是：**"双真源"不是"两个文件"的问题，是"两个都能被独立写"的问题。**

普查结果（迁移前，上层共 9 处直连存储模块）：

| 文件 | 直连对象 | 用途 |
|---|---|---|
| `application/login_manager.py` | `sqlite_store` + `store` | `ensure_ready` / `load_state` / `finish` / `sweep_stale_tmp` |
| `application/watch_manager.py` | `store` | `load_state` / `update_state` / `_watch_health` |
| `application/status_manager.py` | `sqlite_store` + `store` | `db_status` / `load_state` |
| `service/watch.py` | `store` | `load_state`（watch_status） |
| `service/servicectl.py` | `database.purge`（函数内延迟导入） | 卸载链路凭据清除 |
| `cli/main.py` | `store` + 内联 `sqlite_store` + `database.purge` | `sweep_stale_tmp` / `ensure_ready` / 清除命令 |
| `portal/login.py` | `store` | `update_state` |

也就是说：**任何上层模块都能绕过一切约束直接往 `state.json` / `campus.db` 上写。**
两个落点各自都能被独立写，这才是漂移的根因。加一个 `repository.py` 而不改调用方，
等于什么都没做。

---

## 2. 架构裁定

### 2.1 三条硬约束（决定了实现形态，不是先写代码再找理由）

1. **写路径单一真源 = SQLite。** 所有状态写入经 `repository.save_state()` 一处落地：
   先写 `campus.db`（权威、事务化），再写 `state.json`（导出镜像）。
   漂移窗口从"任意上层各自写"收敛成"一次调用内的两步"。
2. **读路径保持 JSON 优先 —— 这是硬约束，不是偷懒。**
   全仓 20+ 处（验收 harness 的 `_reset_state()`、运维手工修状态）**直接播种
   `state.json`**。若改成字面意义的"SQLite 优先"，库里残留的旧值会盖过刚写进去的
   JSON → 状态在用例之间串味。这不是假设：2026-10-01 存储升级时已经实测踩过，
   `unit_core` 的 B6.24 因此由成功变成 rc=4。
   **真源性由"写路径单一"保证，不靠改读顺序。**
3. **旧文件一个都不删。** `store.py` / `sqlite_store.py` / `config.py` / `purge.py`
   全部保留，实体仍在原处；`repository.py` 是**网关**不是**搬家**。

### 2.2 JSON 的三种正式职责

| 职责 | 落地 |
|---|---|
| 导出 | 每次 `save_state()` 写一份镜像；人能直接看/改，`SB.read_state()` 之类工具照常工作 |
| 备份 | 坏库自愈时用它把数据灌回 SQLite（`sqlite_store.migrate_from_json`） |
| 用户迁移 | 外部工具改完 state.json，`get_state()` 照样认；`import_state()` 是正式回灌入口 |

---

## 3. 交付物

### 3.1 `src/database/repository.py`（新增，唯一数据网关）

**规范四方法**（`StateRepository` 类上，模块级同名函数各一份）：

| 方法 | 语义 |
|---|---|
| `get_state()` | 读状态。JSON 优先、缺失/损坏才回退 SQLite。**顺序与升级前逐字一致** |
| `save_state(st)` | 唯一写入口。DB 权威 + JSON 镜像；DB 失败不影响镜像 |
| `record_event(st, result, **extra)` | 与迁移前语义完全一致：只改传入 dict、不落盘、截断 20 条、账号脱敏 |
| `get_history(limit=None)` | **走 SQLite 全量台账**（`limit=None` 取全量）。这是"唯一真源"最直接的收益 |

**运维/诊断**：`ensure_ready()` / `db_status()` / `drift_status()` /
`export_state()` / `import_state()` / `backup_state()` / `canonical_digest()`。

**兼容层**：`load_state` / `save_state` / `update_state` / `finish` / `record_event` /
`next_backoff` / `_watch_health` / `_NamedMutex` / `sweep_stale_tmp` / `_atomic_write_json` /
`_load_json` / `_read_state_json` / `STALE_TMP_AGE` / `TMP_NAME_RE` /
`load_conf` / `save_conf` / `get_credentials` / `preview` / `running_writers` /
`purge_credentials` / `CREDENTIAL_KEYS` —— **名字与迁移前逐字相同**，旧调用方一行未改。

### 3.2 `sqlite_store.py` 新增 `read_events(limit=None)`

`get_history()` 的底层实现。与 `load_state_db()` 的差别：那里固定只取最近 20 条
（JSON 的历史上限），这里是**全量台账**。沿用同一条硬约束：**读操作绝不建库**。

### 3.3 上层迁移（7 个文件）

全部改为 `from database.repository import ...`，**导入的名字逐字不变**。

### 3.4 门禁与验收

- `static_audit`：`PKG_DIRS` 补上 `application`（**既有缺陷**：Phase 1 新增该包时
  忘了加进扫描清单，导致 `application/` 三个模块从未被编译检查、死代码分析、
  契约核对覆盖过，Phase 1 的分层断言也一直是空转）。
- 新增断言 `no_storage_bypass_in_upper_layers`：
  AST 扫 `service/cli/application/portal`，禁止 `database.store` /
  `database.sqlite_store` / `from database import (store|sqlite_store|purge)`。
- 新增断言 `repository_gateway_complete`：四个规范方法在类上与模块级各齐一份。
- `db_unit` 新增 **D9 组 13 项**（41 → 54 项）。

---

## 4. 过程中修掉的三个真实缺陷

| # | 缺陷 | 根因 | 修法 |
|---|---|---|---|
| 1 | 漂移检测**误报生产数据不一致** | 逐字段比对时 `history[].ssid` 必然不同：`events` 表把 `ssid`/`reason` 提成独立列、读回时无条件补齐，而 `state.json` 旧条目压根没这两个键 | `_canonical()` 归一化时 `history` 只保留 `(t, r)` 序列。history 的权威在 `events` 表，JSON 侧本就是 20 条有损镜像，拿它做全字段比对必然误报 |
| 2 | service_unit U1 组 3 项失败 | 打桩打在 `database.purge.purge_credentials`，而 servicectl 改从 `repository` 取 —— 中间隔了一层转发，桩打不到，卸载链路被误判成"没调用 purge" | 转发层改成**调用时解析** `purge.purge_credentials`，不绑函数对象。这与"可打桩名字必须模块级 import"是同一条原则的反面：**转发层必须动态解析** |
| 3 | static_audit 从未扫过 `application/` | Phase 1 加了包但没加进 `PKG_DIRS` | 补上，并顺手确认新分层断言不再空转 |

第 2 条值得单独强调：这是**网关化改造的通用陷阱**。每加一层转发，
就会有一批"打在最里层模块上的桩"失效。处理原则是：
**凡是被验收网打过桩的名字，转发层一律动态解析，不用 `from ... import` 绑定。**

---

## 5. 验证证据

### 5.1 验收网关 `gate.py --full` —— 9/9

```
unit_core      OK  14.0s  80/80    watch_unit     OK   4.1s  22/22
db_unit        OK   9.8s  54/54    service_unit   OK   5.3s  50/50
health_unit    OK   2.6s  34/34    static_audit   OK  38.5s  18/18 断言
readonly_probe OK   4.8s   7 通过 / 0 失败 / 2 环境不适用
status_unit    OK   0.7s  20/20    atomic_repro  OK   3.8s
```

合计 **283 项断言全通过**（迁移前 258 项，新增 13 项 D9 + 2 项门禁，其余为
static_audit 因 `application/` 入扫而重新覆盖的项）。

### 5.2 真机只读验证（CLI 行为未变）

```
--check            → 网络状态：已联网            rc=0
--is-configured    →                            rc=0
--status           → 三组十项完整渲染            rc=3
```

`--status` 的 `rc=3` 来自两项**迁移前既已存在**的异常（P0 计划任务指向已删除的
`autologin.py`；守望 `watch.pid` 残留），不是本次引入 —— 迁移前真机同样是 rc=3。

### 5.3 漂移检测器在生产数据上的表现

```json
{"ok": true, "consistent": true, "source": "json",
 "json_digest": "ba4dc29dc331a2b2", "db_digest": "ba4dc29dc331a2b2", "db_rows": 10}
```

生产目录两个落点**一致**，检测器不误报。

---

## 6. 遗留与后续

| 项 | 说明 |
|---|---|
| **P0 计划任务** | 指向已删除的 `D:\campus-autologin\campus-autologin\autologin.py`，开机不会自动认证。需以管理员重跑 `scripts\安装.bat`，或改装 Windows 服务。**与本次改造无关，但仍未解决** |
| **R2 守望写盘异常** | `os.replace` 连续 PermissionError 会 `raise` 到 `do_watch` 致整个守望进程退出，防线缺口未定位 |
| `drift_status()` 尚未接入状态面板 | 「数据库状态」目前只显示 `db_status()`。接入后 UI 可直接看到"两个落点是否一致"，需改 `status_manager._collect_service` + `ui/contract.py` |
| `export_state()` 未接 CLI | 目前只能 Python 侧调用。若要 `--export-state` 开关，需在 `cli/main.py` 加参数并同步 `USAGE` |
| 认证全链路未在校园网真验 | 本次全程离线/只读，未提交认证 |
