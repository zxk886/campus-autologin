# BACKEND CONTRACT —— `GET /api/history`（连接事件台账，只读）

> **状态：已实现**（V4 唯一新增能力）。
> 实现：`src/api/routes/history.py`（薄路由）→ `src/application/history_manager.py`（出口）
> → `src/database/repository.py::{read_event_page,count_events}`（网关）
> → `src/database/sqlite_store.py::{read_event_page,count_events}`（只读分页/计数）。
> 契约登记：`src/ui/contract.py::{HistoryDTO,HistoryItemDTO,HISTORY_*_FIELDS,HISTORY_DTO_PATHS,API_ENDPOINTS,API_RESPONSE_TYPES}`。
> 验收：`tests/harness/api_unit.py` 的 **A7** 组（17 项）+ `tests/harness/contract_check.py` 的
> `api_contract_history_*`（3 项）。
> 本轮**未改**：`/api/status` · `/api/login` · `/api/logs` · `/api/config`，以及
> `login_manager` / `watch_manager` / `domain/backoff` / `portal/probe` / OCR / retry / watchdog。

---

## 1. Endpoint / Method

```text
GET /api/history          # 唯一方法。POST / PATCH / HEAD / OPTIONS → 405（框架层拒绝）
```

注册：`src/api/router.py::build_routes()` 的路由表加一行
`("GET", "/api/history"): (_history.get_history, "连接事件台账（只读，最新在前）")`；
路径**精确匹配**（沿用既有约定）。

## 2. Request

```text
GET /api/history?limit=50
GET /api/history?limit=50&before_id=812      # 翻页（游标）
```

无请求体（GET 不读 body）。

## 3. Query Parameters / Defaults / Limits

| 参数 | 类型 | 默认 | 合法范围 | 越界行为 |
|---|---|---|---|---|
| `limit` | int | **50** | 1 … **500** | **夹取/回落，不报错**：`<=0` / 非数字 / 缺失 → 50；`>500` → 500（与 `/api/logs` 同一风格） |
| `before_id` | int | 无 | ≥1 | 非数字/缺失 → 视为首页（**不是错误**） |

**不做**（本轮明确不加）：`offset`、日期范围、`ssid`/`result` 搜索、排序参数、导出、
`limit=None` 全量。**禁止无限返回全部台账**（`limit` 硬顶 500）。

## 4. Response

沿用既有 `{"ok": true, …}` envelope：

```jsonc
{
  "ok": true,
  "order": "newest_first",      // 固定值：排序由后端定，调用方不得重排
  "total": 40,                  // 台账总行数（与 limit 无关）
  "limit": 50,                  // 本次生效的 limit（夹取后的真实值）
  "returned": 40,               // items 长度
  "has_more": false,            // 是否还有更旧的行（用"多取一行"精确判定）
  "next_before_id": 1,          // 本页最小 id（空页为 0）；翻页时回传
  "items": [
    {
      "id": 40,
      "ts": "2026-10-05 14:34:57",     // 本地时间，固定 "YYYY-MM-DD HH:MM:SS"
      "network_state": "campus",       // ⚠ **自由字符串**（实测 campus / not-campus），不是封闭词表
      "ssid": "CMCC-HOME-5G",
      "ip": "192.168.1.50",
      "result": "login-ok",            // RunResult 六词表之一
      "result_text": "脚本自动认证成功", // 后端 RESULT_TEXT 原文（同 /api/login 的 rc_text 做法）
      "reason": "not-campus"           // 细分原因词，可为空串
    }
  ]
}
```

**字段类型**：`id` int · `ts`/`network_state`/`ssid`/`ip`/`result`/`result_text`/`reason` 全为 str，
**无多态**、无嵌套。`items[]` 的键集**恰好**是
`HISTORY_ITEM_FIELDS = (id, ts, network_state, ssid, ip, result, result_text, reason)` ——
多一个键（= 有人把 `extra` 摊进来）即违约，`contract_check` 会判红。

**刻意不返回**：`events.extra` 整列（含 `drift` / `error` / `was` / `now`）；
`reason_text` 本轮**不做**（后端没有该词表，留作独立演进）。

## 5. Ordering

```text
最新在前：ORDER BY id DESC，响应里 "order": "newest_first"（契约写死，UI 不得重排）
```

**为什么用 `id` 而不是 `ts`**：`events` 有 `CREATE UNIQUE INDEX idx_events_key ON events (ts, result)`
（F12 修掉的正是"重复插入把旧事件顶到高 id"），修好后 id 顺序 == 写入顺序 == 时间顺序；
`ts` 不是主键且同秒可有多条不同 result。实测（40 条真实数据）：按 `id ASC` 的 `ts` 逆序对 = 0。

## 6. Pagination

**`id` 游标**（`before_id`，左开右闭）：

```sql
SELECT id, ts, network_state, ssid, ip, result, reason
  FROM events [WHERE id < :before_id] ORDER BY id DESC LIMIT :limit
```

- **不用 `offset`**：台账持续增长，翻页期间插入会让 offset 页错位（重复/漏行）；
- **不用 `ts` 游标**：同秒可多条（唯一键是 `(ts, result)`，不是 `ts`）；
- `has_more` 由"多取一行"精确判定（不多做查询）；`next_before_id` = 本页最小 id；
- 首屏建议 `limit=50`（实测 ≈14 KB / 3 ms）。

## 7. Error Model

```jsonc
{ "ok": false, "code": "...", "message": "..." }     // 沿用既有 envelope 与既有 code
```

| 情形 | 行为 |
|---|---|
| `limit`/`before_id` 非法或越界 | **200 + ok:true**（夹取/回落），**不报错**、不新增错误码 |
| 非 GET（含 `OPTIONS`） | **405** `method-not-allowed` / `cors-not-allowed`（服务器/路由层，不进入 handler） |
| 非回环来源 / 跨站 Origin | **403** `non-loopback` / `origin-rejected`（服务器层） |
| **数据库文件不存在** | **200 + ok:true + items:[] + total:0**；且**绝不建库**（实测：库文件不会因此出现） |
| 数据库损坏 / 读失败 | **不抛**：返回已取到的部分并写一行日志（沿用 `read_events` 既有 read semantics，本端点**不新增**恢复机制）；库健康由 `GET /api/status` 的 `db_ok`/`db_text` 呈现 |
| 未预期异常 | 500 `internal`，不回显细节（服务器既有兜底） |

## 8. Security

```text
localhost : YES（只绑 127.0.0.1 —— src/api/server.py:69 LOOPBACK / :322 非回环 403）
CORS      : UNCHANGED（不发任何 Access-Control-* 头；OPTIONS → 405 cors-not-allowed，server.py:311）
Origin    : UNCHANGED（check_origin server.py:99-122：Sec-Fetch-Site 跨站 → 403；Origin 必须本机；CLI 无头放行）
write side effect : NONE
```

**只读保证**（逐条可验）

| 要求 | 证据 |
|---|---|
| 不写库 / 不建库 / 不改 state / 不改 events | `A7.17`：请求前后沙箱 `campus.db` 的 sha256 指纹**一字未变**；`A7.11`：库不存在时返回空且**文件仍不在** |
| 不刷新 login / 不启动 watchdog / 不触发网络探测 | handler → application 出口 → repository → sqlite_store，这条链上没有任何 login/watch/probe 调用 |
| **不绕过 repository** | `api/` 层**不得** import `database`（`static_audit::api_no_low_level_import`）；数据只经 `application/history_manager.py` → `database/repository.py` |
| **不返回 `extra`** | 数据层 SQL 的白名单列里**根本没有 extra**（不读就不可能漏），出口再逐字段重建一次 —— **两道独立防线** |
| 不新增认证机制 | 沿用既有 localhost API 边界；台账对本机进程本就可读（`data/state.json` 的 20 条窗口 + `data/campus.db` 文件），API 只是把读法规范化 |

## 9. Performance（实测，与 `read_events` 逐字相同的 SQL + 序列化）

| 场景 | 返回行 | 查询+序列化 | 响应体 |
|---|---|---|---|
| 真实库 limit=10 | 10 | 0.32 ms | 1.14 KB |
| 真实库 limit=500（实际 40 行） | 40 | 0.15 ms | 3.50 KB |
| 镜像库 limit=100 | 100 | 0.59 ms | 13.95 KB |
| **镜像库 limit=500** | 500 | **3.01 ms** | **69.5 KB** |
| 镜像库 limit=5000 | 5000 | 29.15 ms | 695 KB |

线性 ≈ **5.8 µs/行、140 B/行** → `limit=500` 约 3 ms / 70 KB。
**结论：`NO CACHE REQUIRED`**（不加缓存，缓存反会引入"看到旧历史"）；**不改 SQLite schema**。

## 10. Backward Compatibility

- **纯新增** GET 端点 → 非破坏性变更（`docs/history/flutter-integration.md` §六）→
  **不升** `API_CONTRACT_VERSION`；
- 既有四个端点的行为、错误码、词表、安全边界**全部不变**（`EXPECTED_ROUTES` 只是加了第五条）；
- 契约同步点（已在本次实现中做完）：`src/ui/contract.py` 的 DTO / 字段表 / 路径表 /
  `API_ENDPOINTS` / `API_RESPONSE_TYPES`（`contract_check` 做**双向**核对：少给多给都报红）。

## 11. 测试覆盖

`tests/harness/api_unit.py::A7`（17 项，套件分母 58 → 75）：

| 用例 | 钉住的行为 |
|---|---|
| A7.1 | 默认 limit=50；八个顶层字段齐全且 `returned==len(items)`、`total==returned`、`order` 固定值 |
| A7.2 / A7.3 / A7.4 / A7.5 | limit=1 · limit=500 · `>500` 夹到 500 · `<=0` 回落 50 |
| A7.6 | `before_id` **排他**（第二页整体 < 游标，游标那条不重复出现） |
| A7.7 / A7.8 / A7.9 | 连续翻页**不重复** · **不漏行**（累计 == total） · 最新在前（id 严格递减、时间不递增） |
| A7.10 / A7.11 | 空表 → `items=[] total=0 has_more=False next=0`；**库不存在** → 空且**不建库** |
| A7.12 | 畸形参数不报错（`limit=abc` → 50；`before_id=abc` → 首页） |
| A7.13 | **`extra` 绝不外泄**：每条恰好白名单 8 键；响应体无 `extra`/`drift`/`password`/`token`/`SHOULD-NOT-LEAK` 任何字样 |
| A7.14 | `result_text` 与契约词表逐字一致；协议外的 result **原样回传不伪装** |
| A7.15 / A7.16 | POST → 405；PATCH/HEAD → 405 |
| A7.17 | 只读：全部请求前后沙箱 `campus.db` 指纹一致 |

`tests/harness/contract_check.py`：`api_contract_history_fields`（顶层 8 项）、
`api_contract_history_items`（**键集恰好等于白名单**）、`api_contract_history_result_text`。

**Mutation 验证（测试真的会咬人）**

| 变异 | 结果 |
|---|---|
| **M-H1'**：数据层 `SELECT` 加 `extra` **且**出口改成整行透传 | `A7.13` **FAIL**（细节列出泄漏的 `SHOULD-NOT-LEAK`/`password`/`token`/`drift`）；`contract_check` → `api_contract_history_items` **FAIL** |
| **M-H2**：绕过 `before_id`（永远返回首页） | `A7.6`/`A7.7`/`A7.8`/`A7.9` **FAIL**（"51 页共 153 条，去重后 3 条"） |
| 只删数据层那一道（保留出口白名单） | **仍然绿** —— 因为白名单是**两道**独立防线；要泄露必须同时拆掉两道（M-H1' 就是这么做才打红的） |

## 12. 数据来源与语义

- 表：`events(id, ts, network_state, ssid, ip, result, reason, extra)`（`sqlite_store.SCHEMA_SQL`）；
- 一行 = **一次认证/连接决策**：何时（`ts`）、在哪个网络（`ssid`/`ip`/`network_state`）、
  结果（`result` 六词）、为什么（`reason`）。去重规则：同结果只留一条，但
  `login-ok`/`failed`/`takeover-need` 每次都记（"确实发生了动作"）；
- `network_state` 由写入当刻的 SSID 派生（`_campus_state_of`）→ 实测 `campus` / `not-campus`；
- `state.json` 的 `history[]` 是**最近 20 条滚动窗口**（**按时间正序追加**，`hist[-1]` 最新），
  与本端点的全量台账**不是一回事**：本端点只认 SQLite（`id` 只存在于表里）。

## 13. UI 侧消费

见 `docs/history/flutter-integration.md` 与 UI 仓库的 History 页实现：时间 ← `ts`；
结果（图标 + 文案）← `result` + `result_text`；原因 ← `reason`（原名，暂不做中文）；
网络名 ← `ssid`；IP ← `ip`；网络状态 ← `network_state`（**自由值，禁止穷尽 switch**）；
游标 ← `id`（不显示）。UI **不重排、不合并、不补造行、不在本地累积全量历史**。
