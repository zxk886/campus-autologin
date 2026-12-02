# Phase 2-B 状态真源收口：Connection History

> **阶段**：ADR v1.1 §7 的 **Phase 2-B**（状态真源收口第二阶段）
> **结论**：**Connection History 已满足 Backend authority** —— 读侧完整闭环、零 Mock、契约字段 8/8 双向一致。
> **本阶段性质**：**审计 + 归档**。`Code changes: NONE`（未改 Python / Dart / API / 数据库 / 契约）。
> **审计基准**：Backend `68c3ddb` · UI `c91a069`（视觉冻结 tag `v2.6.3-ui-frozen` = `87971a8`）

---

## 目标

**历史记录（连接事件台账）这一项业务状态，由后端的 `events` 真源提供。**

即确认 ADR v1.1 的两条既有决策在历史链路上**已经成立**：

| ADR 出处 | 要求 | 现状 |
|---|---|---|
| **D-2 / §2.2** | 历史记录归 **Backend Authority**（载体：`campus.db` 的 `events` 表 + `state.json.history`） | ✅ 成立 |
| **D-9 / §5.3** | 「历史记录」页面的数据源**只能**是 `GET /api/history`（**已有实现**） | ✅ 台账部分成立；同页另有一段"本次会话"临时列表（见 §Gap 的裁定项） |

**为什么这一项值得单独立阶段**：`latency`（Phase 2-A）与 `session history`（本阶段）是 ADR §1.2 G-1 里"仍由 Flutter 自持的 3 项状态"中的两项。本阶段确认：**第二项的真源早已是后端**，缺的只是"把结论登记下来"，**不需要任何开发**。

---

## 数据流

```text
连接事件
  （认证结果 / 本轮跳过 / 失败 / 已在线 —— 由 domain/results.py 的六个结果词表达）
        ↓
store.finish()                       src/database/store.py:383
  **所有状态写入的唯一收尾漏斗**（业务代码里禁止再出现
   `st = load_state(); st[...] = ...; save_state(st)` 这种写法）
        ├─ record_event(st, result, **ev)        store.py:462 → :232
        │     · 追加一条 {"t": 时间, "r": 结果, ...extra} 到 st["history"]
        │     · `del hist[:-20]` ⇒ **只留最近 20 条**
        │     · 账号类字段一律 mask_account 后才入流水（两个落点一起覆盖）
        │
        └─ update_state(...) → save_state(...)
              └─ sqlite_store._write_state_rows(conn, st)   sqlite_store.py:353
                    └─ INSERT OR IGNORE INTO events          sqlite_store.py:386
                         唯一键 idx_events_key (ts, result) ⇒ 同秒同结果幂等，不重复
        ↓
campus.db : events                   **真源**
        · 全量台账（**无保留上限**，不会被自动截断）
        · 列 = id / ts / network_state / ssid / ip / result / reason / extra
        · extra = 其余字段的自由 JSON（实测含 `drift` 一致性摘要），**不外传**
        ↓
repository.read_event_page / count_events        repository.py:355 / :360
        → sqlite_store.read_event_page              sqlite_store.py:544 / :592
        · 白名单列 _EVENT_PAGE_COLS                 sqlite_store.py:541
          = (id, ts, network_state, ssid, ip, result, reason) —— **连读都不读 extra**
        · ORDER BY id DESC（最新在前）；before_id 是**排他**游标
        · 读操作**绝不建库**；库不在 → 空列表（不抛）
        ↓
history_manager.read_history                     application/history_manager.py:40
        · 排序标记固定 ORDER_NEWEST_FIRST = "newest_first"    (同文件 :37)
        · limit 默认 50 / 硬顶 500 / 非法或 <=0 回落默认（夹取，不报错）
        · has_more 用"多取一行"精确判定；next_before_id = 本页最小 id
        · result_text 由**后端**给（与 /api/login 的 rc_text 同一做法）；
          未知值**不伪装**，原样回传
        ↓
GET /api/history                                 api/routes/history.py:23
        · 本层只做**参数解析 + 信封**（数据/文案/排序/分页判定都在 application）
        · 响应 {ok, order, total, limit, returned, has_more, next_before_id, items[]}
        · 契约已冻结：docs/BACKEND-CONTRACT-history-2026-10-05.md
        ↓
Flutter RealHistoryService                        lib/data/services/real_history_service.dart
        · refresh(limit=50)   首页（不带游标）            :48
        · loadMore()          用 next_before_id 翻页      :84
        → HistoryDto → HistoryRecord[] → 历史页「后端台账 · 最新在前」
```

> **`state.json.history` 只是 20 条镜像，不是真源。**
> 它是 `record_event()`（`store.py:232`）顺手维护的**滚动窗口**（`del hist[:-20]`），
> 用途是"离线/降级时仍能显示最近发生了什么"；**权威在 `campus.db:events` 表**。
> 两者本就是**不同窗口**（真源全量 vs 镜像 20 条），所以一致性比对
> **只比 `(t, r)` 序列**、不比全字段（`database/digest.py:79` 有明确记载）——
> 这一点是被实测误报教育过的（JSON 旧条目没有 `ssid`/`reason` 两个键）。

---

## Backend authority

| 项 | 结论 | 证据 |
|---|---|---|
| **唯一写入** | `store.finish()` —— **所有状态写入的唯一收尾漏斗**（`store.py:383`）；`record_event` 是它的子步骤 | `store.py:462` 是全仓唯一调用 `record_event(st, result, **ev)` 的地方 |
| **唯一 INSERT** | `sqlite_store._write_state_rows()`（`sqlite_store.py:353`）→ `INSERT OR IGNORE INTO events`（**`:386`，全仓唯一的事件插入语句**） | 全仓检索 `INSERT ... events` 只此一处 |
| **存储（真源）** | `campus.db : events` 表（唯一键 `(ts, result)`，全量台账，无保留上限） | DDL：`sqlite_store.py:61-81` |
| 其他 `DELETE FROM events` | 只有两处，**都不是**保留策略：① `purge.py:137`（`--purge-credentials` 的清除语义，默认删；`--keep-events` 保留）② `sqlite_store.py:188`（**一次性旧索引迁移去重**：旧的 `(ts,result,ssid,reason)` 键 → 新的 `(ts,result)` 键） | 见各自注释 |
| **单一写入者（D-1）** | ✅ 满足：事件行只能由 `finish()` 这条链产生；读取侧**只读** | `history_manager` 的四条纪律（不建库 / 不改 state / 不 record_event / 不触发认证）写在其模块 docstring |
| 读侧暴露面 | ✅ `extra` 列**被白名单挡在读取层**（连读都不读），不出现在 API 响应里 | `sqlite_store.py:541` |

**端口/路径面**：`GET /api/history` 是**既有端点**，本阶段**未新增任何 endpoint**、未改路径、未改方法面。

---

## Flutter

| 项 | 结论 | 证据 |
|---|---|---|
| **RealHistoryService** | 生产装配的就是它 | `lib/main.dart:112` `final BackendHistorySource historySource = RealHistoryService(apiClient);` → `:134` 注入 `AppController` |
| **BackendHistorySource** | 接口在 `core/services/backend_history_source.dart`（`records` / `hasMore` / `loadingMore` / `total` / `refresh` / `loadMore`） | `app_controller.dart:306-316` 全部经由它取数 |
| **无 Mock history** | ✅ **全仓零命中**（`grep -rn "MockHistory\|mock_history" lib/` = 0）—— 不存在"生产注入了 Mock"这种情形 | 对照：`mock_connection_service` / `mock_network_service` 等存在，但 **history 没有 Mock 实现** |
| 失败行为 | 显示 `Backend unavailable`，**不拿本地数据顶替**（无假数据） | `history_page.dart` 的错误分支 |
| DTO / 模型 | `data/api/dto/history_dto.dart`（`HistoryItemDto` 8 字段 + `HistoryDto` 信封）· `core/models/history_record.dart` | 8/8 与契约一致，见下节 |

### 页面存在「本次会话」，但它属于临时 UI feedback，**不是历史台账**

`history_page.dart` 有**两个独立分区**，来源与类型都不同：

| 分区标题 | 数据来源 | 类型 | 性质 |
|---|---|---|---|
| 「后端记录」（`/api/status` 汇总）· 「**后端台账 · 最新在前**」 | `historySource.records` ← **`GET /api/history`** | `HistoryRecord`（8 字段） | **业务状态（后端真源）** |
| 「**本次会话 · 今天 / 更早**」 | `app_controller._history` | `ConnectionEvent{time, kind, detail}` | **临时 UI feedback** |

`ConnectionEvent` 侧的硬事实（逐条可核）：

- 定义：`app_controller.dart:389` `final List<ConnectionEvent> _history = [];`，`:392` 以 `List.unmodifiable` 只读暴露；
- 上限：`_historyLimit = 50`（`:388`），超限 `removeLast()`（`:1188`）；
- 写入：只在 `:1184` `_history.insert(...)`（本进程内的交互反馈）；
- **零持久化**：`lib/data/` 与 `lib/core/services/` 下**没有任何**对 `_history` / `ConnectionEvent` 的读写
  ⇒ 重启即消失，**不承诺存在**；
- 结构上**不可能与后端台账混排**：两者是**不同的 Dart 类型**，且渲染在**不同分区标题**下；
- 失败时各自独立：后端台账报 `Backend unavailable`，**不会**用会话列表填充。

> 结论：它符合 ADR §5.3 对 `_history` 的定位（"UI 交互反馈的瞬时列表"——不与后端流水混排、
> 重启后不承诺存在、不得被当作历史页的数据源）。**但它是否构成"历史页的数据源"，见 §Gap 的裁定项。**

---

## Contract

| 方向 | 结果 | 依据 / 门禁 |
|---|---|---|
| **Backend ↔ contract** | **8/8 一致** | 契约 `HISTORY_ITEM_FIELDS`（`ui/contract.py:1065`）8 项 · `HISTORY_DTO_PATHS`（`:1094`）8 顶层 + `items[].×8`。**有机器门禁**：`tests/harness/contract_check.py`（并入 `static_audit` 的 `api_contract_matches_backend`）打桩后真调 `GET /api/history` 逐路径核对 |
| **Contract ↔ Flutter** | **8/8 一致** | 契约 8 项 vs `HistoryItemDto` 实际读取的 8 个键（`history_dto.dart:53-60`） |
| **机器门禁** | ⚠️ **缺失** | 契约↔Flutter 是**两份人工同步的列表**（后端 `contract.py` 的常量 vs Flutter 的 DTO 文件），**没有任何自动校验**。本轮的 8/8 是**脚本核对**的结论，**不是门禁**的结论 |

**双向核对实测输出**（本阶段实跑，供复核）：

```text
契约 HISTORY_ITEM_FIELDS : [id, ts, network_state, ssid, ip, result, result_text, reason]
契约 items[] 路径字段     : [id, ts, network_state, ssid, ip, result, result_text, reason]
Flutter DTO 读取的键     : [id, ip, network_state, reason, result, result_text, ssid, ts]

契约→Flutter 缺: 无            Flutter→契约 多: 无
```

其他一致性（同为"一致"，一并登记）：

| 项 | 契约 | 实现 | Flutter |
|---|---|---|---|
| 排序 | `order` 固定 `newest_first`（UI 不得重排） | `ORDER BY id DESC` + `ORDER_NEWEST_FIRST` | UI 不重排 |
| 分页 | `before_id` **排他**游标 + `next_before_id` | 同 | 用 `nextBeforeId` 翻页 |
| `limit` | 默认 50 / 硬顶 500 / 非法回落 | `_clamp_limit` 同值 | 首页请求 `limit=50` |
| `extra` 列 | **不在契约内** | 白名单列挡在读层 | 不读 |

**归 Phase 6 / Q-8**（ADR v1.1 §7.9 的"UI 侧验收对等门禁"）—— 与 §Gap 的 G-1 是**同一项**，见下方的指派冲突说明。

---

## Gap

> 编号按委员会给定口径。**两项都不改变本阶段结论**（Backend authority 已成立）。

| # | 缺口 | 说明 | 影响 |
|---|---|---|---|
| **G-1** | **契约 ↔ Flutter 自动校验缺失** | 后端↔契约有机器门禁（`contract_check`），契约↔Dart DTO 只有**人工两份列表**。字段漂移（例如后端给 DTO 加一个键而 Flutter 没读、或反之）**不会被任何套件发现** | 契约层可观测性缺口；**本次实测 8/8 一致**，所以当前无实际漂移 |
| **G-2** | **`lastConnectedAt` 双写窗口** | `app_controller.dart:583` `_lastConnectedAt = DateTime.now()`（**本地先写**）→ `:970-971` 被后端的 `s.lastLoginAt` **覆盖**。存在一个短暂的"UI 自持状态"窗口 | 属 **`lastConnectedAt`**（"最近连接时间"）这一项，**不是** `events` 台账的问题；ADR §5.1 已登记为 ⚠ 部分违规 |

**指派：G-1 / G-2 → Phase 2-C**（ADR v1.1 的 **Phase 2 第三个子阶段**）。

> ⚠️ **两处需要委员会留意（不擅自替委员会决定，只如实登记）**：
> 1. **同一项被指派到两个不同阶段**：G-1 在 §Contract 写"归 Phase 6 / Q-8"（与 ADR v1.1 §7.9 一致），
>    在 §Gap 写"归 Phase 2-C"。**两者是同一件事**，请择一。若取 Phase 2-C，建议下次 ADR 修订时
>    把该子阶段**登记进 §7 的 Phase 列表**（当前正文只有 Phase 0–6，没有 2-C 这个名字）。
> 2. **本阶段审计另有一条"表述边界"，不计入 G 编号**（它不是缺陷，是措辞需要裁定）：
>    ADR **D-9** 的字面表述是「「历史记录」页面的数据源**只能**是 `GET /api/history`」，
>    而历史页同屏还有一段「本次会话」（来源是内存 `ConnectionEvent`）。
>    它**符合 §5.3 对 `_history` 的定位**（不混排 / 不承诺持久 / 失败不顶替），
>    但"是否构成历史页的数据源"需要一句话裁定：
>    · 若认为**构成** ⇒ 最小改法是**文案 / 分区归属**（把该段移出历史页，或明确标注"本次会话（不持久化）"）；
>      改 UI 需**解冻**，属 ADR §7 之外的事项；
>    · 若认为**不构成** ⇒ 现状即合规，本条关闭。

---

## Verification

```text
Audit:
COMPLETE
  · 后端：写入者唯一（store.finish）· INSERT 唯一（sqlite_store._write_state_rows:386）
          · 真源 campus.db:events（全量，无保留上限）· state.json.history = 20 条镜像
          · 端点 GET /api/history 既有且契约已冻结
  · Flutter：RealHistoryService（main.dart:112 → :134）· 全仓无 Mock history
             · 「本次会话」= 内存 ConnectionEvent（上限 50、零持久化、独立分区）
  · 契约：Backend↔contract 8/8（有机器门禁）· Contract↔Flutter 8/8（人工核对）
  · 缺口：G-1 契约↔Flutter 无机器门禁 · G-2 lastConnectedAt 双写窗口 → Phase 2-C

Code changes:
NONE
  · Python：无
  · Dart  ：无
  · API   ：无新增/无改动
  · 数据库：无 schema/无数据改动
  · 契约  ：无改动（API_CONTRACT_VERSION 仍为 1）
```

**复核方式**（只读，可重复）：

```bash
cd <后端仓>
git log --oneline -1                      # 应为 68c3ddb（本归档文件另起一笔提交）
git status --short                        # 应只有 docs/ 变更

# 唯一写入点 / 唯一 INSERT（全仓检索）
grep -rn "record_event(" src/ | grep -v pyc
grep -rn "INSERT OR IGNORE INTO events" src/

# 契约 ↔ Flutter 8/8 双向核对（脚本化，非门禁）
python -c "import sys;sys.path.insert(0,'src');from ui import contract as C;print(C.HISTORY_ITEM_FIELDS)"
grep -n "readString(json, '\|readInt(json, '" "<UI 仓>/lib/data/api/dto/history_dto.dart"
```

---

## 一句话结论

> **Connection History 的 Backend authority 已经成立**：写入侧只有一个漏斗（`store.finish()`）、
> 落库只有一条 INSERT（`sqlite_store._write_state_rows`）、真源是 `campus.db:events`
> （`state.json.history` 只是 20 条镜像）；读取侧经唯一数据网关 → `application.history_manager`
> → 既有端点 `GET /api/history`（契约已冻结）→ Flutter `RealHistoryService`（**零 Mock**）。
> 契约字段 **8/8 双向一致**。页面上的「本次会话」是**内存临时 UI feedback**，与台账类型不同、分区不同。
> **本阶段无需开发**；遗留 G-1（契约↔Flutter 机器门禁）与 G-2（`lastConnectedAt` 双写窗口）**归 Phase 2-C**。
