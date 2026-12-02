# BACKEND CONTRACT GAP —— 连接历史（`events` 台账）

> **性质**：**只读缺口**（不是 UI bug，也不是后端 bug）。
> ## ✅ 已解决（V4，2026-10-05）
>
> 本文是 Phase 3 的**缺口审计（历史档案）**，其中建议的端点**已经实现并接入**：
> 正式契约在后端仓库 `docs/BACKEND-CONTRACT-history-2026-10-05.md`，UI 侧落地记录见
> `docs/UI设计报告.md` §45。**实际定名与本文建议的差异**：游标参数是 **`before_id`**
> （本文当时写的是 `before`），且**不做** `result=` 过滤（本轮只做 recent history）。
> 下文保留原样，作为"当时为什么不够、需要什么"的证据。
>
> **当时结论**：`HISTORY_BLOCKED` —— 后端**拥有**完整历史，但**没有把它暴露给界面的端点**。
> **当时动作**：**不改后端**；UI 只展示真实可得的汇总，完整历史明确 `Not available`。
> **Phase 3 决策**：`PHASE3_BACKEND_CONTRACT_REQUIRED`

---

## 1. 为什么现有 API 不够

| 端点 | 内容 | 能否当"连接历史" |
|---|---|---|
| `GET /api/status` | 汇总真值：`service.last_result` / `last_result_text` / `last_login_at` / `login_count` / `db_events` / `db_text` | ❌ 只有**最近一次**与**计数**，没有历史序列 |
| `GET /api/logs` | 运行日志**文件**末尾若干行（`entries[]`：`ts/level/tag/text/raw`） | ❌ **不是同一种语义**：里面有 API 启动行、守望碎碎念、UI 手动标记等；它是"日志"，不是"认证事件台账" |
| `GET /api/config` | 五项生效配置 | ❌ 与历史无关 |
| 路由表（`src/api/router.py:60-63`） | 仅 5 条（含自述 `/api/`） | —— **没有 events 端点** |

**结论**：把 `/api/logs` 当历史用，等于**伪造历史**（任务书 §8 明令禁止）。所以 UI 不这么做。

## 2. 数据其实已经存在，且已有安全的读取路径

- 表结构（`src/database/sqlite_store.py:60-69`）：
  ```sql
  CREATE TABLE IF NOT EXISTS events (
      id            INTEGER PRIMARY KEY AUTOINCREMENT,
      ts            TEXT NOT NULL,            -- "YYYY-MM-DD HH:MM:SS"
      network_state TEXT NOT NULL DEFAULT '', -- 校园网判定：on/off/unknown
      ssid          TEXT NOT NULL DEFAULT '',
      ip            TEXT NOT NULL DEFAULT '',
      result        TEXT NOT NULL,            -- RESULT_* 词表
      reason        TEXT NOT NULL DEFAULT '', -- not-campus / no-credential …
      extra         TEXT NOT NULL DEFAULT ''  -- 其余字段的 JSON（前向兼容）
  );
  ```
- **已有 repository 层读取**（不需要新写 SQL）：
  - `database/repository.get_history(limit=None)`（`src/database/repository.py:177-188`）
    → `sqlite_store.read_events(limit)`（`src/database/sqlite_store.py:487-524`）
  - 现有实现已带两条硬约束：**读操作绝不建库**（库不在就返回空）、**任何异常都返回已取到的部分**（数据库不是单点）。
  - 返回形状（现存内部形状）：`{"t": ts, "r": result, "ssid"?: …, "reason"?: …, …extra 展开}`，按时间**正序**。

> 也就是说：新增端点**不需要**碰 `events` 的写入路径、`watch_manager`、认证链路或任何冻结区 —— 它只是把已有的只读方法接到 HTTP 层。

## 3. 建议端点（**未实施，待安全评估**）

```text
GET /api/history?limit=<1..500>&before=<id|ts>&result=<online|login-ok|…>
```

- **语义**：只读、按时间**倒序**（新→旧）返回事件台账；`limit` 默认 50、硬顶 500。
- **权限**：与其它端点一致 —— 只绑 `127.0.0.1`、`check_origin` 拒绝跨站（浏览器 `Origin`）、精确路由（`OPTIONS` 仍 405、无 CORS 头）、JSON-only + `nosniff`。**不新增任何权限模型**。
- **凭据**：**不包含**。台账里本来就没有账号/口令（`extra` 也已脱敏），响应里也不得出现 —— 与 `CREDENTIALS_STATUS_FIELDS` 同样做"反向检查没有凭据键"。

### 建议响应（形状示意，字段名待与 `ui/contract.py` 对齐后再定）

```jsonc
{
  "ok": true,
  "total": 39,              // 台账总条数（= 现在 status.service.db_events）
  "limit": 50,
  "truncated": false,       // total > 返回条数
  "entries": [
    { "id": 412, "ts": "2026-10-04 12:04:37", "result": "skipped",
      "result_text": "本轮跳过（未满足认证条件）",
      "ssid": "CMCC-HOME-5G", "ip": "10.184.143.93",
      "network_state": "on", "reason": "not-needed" }
  ]
}
```

### 契约与门禁（必须一并做，否则等于绕过本项目既有纪律）

1. 在 `src/ui/contract.py` 加 `HistoryDTO` + `HISTORY_DTO_PATHS` + 端点登记；
2. `tests/harness/contract_check.py` 增加**双向核对**（后端少给 / 多给都要报红）；
3. `tests/harness/api_unit.py` 增加端点行为断言：只读（POST/PUT 一律拒）、`limit` 越界回落、凭据不泄漏、Origin 校验、异常 → 500 且不回显。

## 4. 性能 / 缓存 / 分页

| 维度 | 评估 |
|---|---|
| 数据量 | 实测本机 `db_events = 39`；台账只随认证次数增长（每天个位数），**十万级**才会成为问题 |
| 查询成本 | `ORDER BY id DESC LIMIT n` 走主键索引，**O(limit)**；全量 `limit=None` 仅在 `--history` 类 CLI 用 |
| 分页 | 建议 `before=<id>` 游标（比 offset 稳：新事件插入不会导致翻页重复/漏读）；`limit` 硬顶 500 |
| 缓存 | **不缓存**（台账小而查询便宜；缓存会引入"看到旧历史"的新问题） |

## 5. 安全影响（为什么必须单独评估，而不是顺手加）

- 现有立场是"**能被网页调用的端点不改配置、不泄漏凭据**"；本端点是**只读**且**不含凭据**，风险面明显小于设置写端点；
- 但它会把"**用户何时上网、上过哪个 SSID、哪个 IP**"这类**行为轨迹**暴露给"任何本机进程"（本机进程本来也能读日志，但台账更结构化、更好抓）；
- 因此建议：① 端点只读；② 不返回账号/口令/`extra` 里的敏感键（反向断言）；③ 保持只绑回环 + Origin 校验；④ 文档里明确"这是本机私有 API，不是局域网服务"。

## 6. 测试要求（实施该端点时必须包含）

```text
1. 正常：seed 若干 events → entries 倒序、字段齐全、total/truncated 正确
2. 边界：limit=0 / 负数 / >500 → 回落硬顶；before 游标翻页不重不漏
3. 只读：POST/PUT/PATCH/DELETE → 405；OPTIONS → 405（无 CORS）
4. 安全：响应无凭据键（反向检查）；跨站 Origin → 403；只绑 127.0.0.1
5. 降级：库不存在 → ok=true + entries=[]（**绝不建库**）；库损坏 → 已取到的部分 + 不抛
6. 契约：contract_check 双向核对通过；api_unit 端点行为断言通过
```

## 7. UI 侧（本轮的现状，作为端点就绪后的接入点）

- UI 已把**汇总真值**接上（`/api/status`）：`last_result` / `last_result_text` / `last_login_at` / `login_count` / `db_events`(原文 `db_text`)；
- 完整历史在界面上标记 **`Not available — 后端有台账但没有只读端点`**；
- 「本次会话」分组是 UI 自己观察到的事件（**明确标注、不持久化、不代表后端历史**），空状态文案为「本次会话暂无事件」；
- **UI 不读 SQLite、不生成示例记录、不把日志当历史**（由 `test/devices_history_ui_test.dart` 的断言钉住）。

端点就绪后，UI 侧只需新增一个 `HistoryApi` 窄接口 + 一张 DTO，替换现在 `Not available` 那一行，**不需要动 Devices / Settings / Login**。
