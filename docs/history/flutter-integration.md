> ⚠️ **历史档案（2026-10-03 归档）**：本文记录的是**写成当日**的状态与决策，**不再维护**，后续代码已多次变更。
> 现行文档与完整索引见 [`docs/README.md`](../README.md)。
> 文中若出现 `ui.py`、`验收证据/harness/`、`src/ui_contract.py` 等路径，属搬移前的旧布局。

# Flutter Desktop 接入（Phase 5）

> 日期：2026-10-02
> 交付：`ui/contract.py` 第 7 节（API 契约，+553 行）+ `LogEntry` 结构化日志 + 21 项契约↔实现核对
> 门禁：`static_audit` 新增 `api_contract_matches_backend`（22 → 23 条断言）
> 结果：`gate.py --full` **11/11 步通过**（新增核对已并入 `static_audit`）
>
> **本文不含任何 Flutter 代码** —— 本阶段只准备后端接口。
> 第 8 节的 Dart 片段是**形状示意**，用来验证"这个契约在 Dart 侧能不能落地"，
> 不是可以直接复制进项目的实现。

---

## 一、动刀前的问题

Phase 4 交付了 localhost API，但**接口形状只存在于两处**：
`api/routes/*.py` 的返回值（Python 代码）与 `docs/local-api-design.md`（散文）。
前端要写代码，只能去读 Python 源码反推字段。

这对 Python 内部调用没问题（进程内、共享类型），对跨进程前端有三重风险：

1. **少一个键，前端那一格空白，且不报错**。JSON 解析不会因为缺字段而失败，
   `data['watch']['watch_phase']` 抛的是 `KeyError`，而如果写成
   `data['watch']['watch_phase'] ?? ''` 就静默变成空串 —— 你永远不知道后端改了。
2. **多一个键，前端静默丢弃**。后端加了字段而契约没更新，
   三个月后有人按旧文档写的前端就缺一块功能，没有任何测试会报红。
3. **枚举值扩散**。`log.level` 如果某天冒出一个词表外的值，
   Dart 的强类型 `switch` 会**直接编译失败** —— 这是好结果，
   但前提是前端真的有一份封闭词表可对照。

「字段稳定」这四个字写在文档里没用，**必须是可检出的**。

---

## 二、本阶段的交付：把形状变成可核对的声明

### `ui/contract.py` 第 7 节

| 声明 | 内容 |
|---|---|
| `StatusDTO` | `GET /api/status` 响应体：`ok` + `network` / `portal` / `service` / `watch` / `health` / `meta` |
| `LoginRequest` | `POST /api/login` 请求体（只有一个 `force`） |
| `LoginResponse` | 认证结果，`rc` / `rc_text` **复用 CLI 同一张 `RC_TEXT` 表** |
| `ConfigDTO` + `ConfigItemDTO` | 五项配置的值 + 来源（只读） |
| `LogsDTO` + `LogEntry` | 日志末尾 N 行，**结构化条目** + 整段原文 |
| `CredentialsStatus` | 凭据**是否可用**（只有布尔 + 一句说明） |
| `ApiContract` | `Protocol` —— 前端 `ApiClient` 要实现的六个方法 |
| `ApiEndpoint` | 端点描述（`GET /api/` 自述端点的返回项） |

**四个用户点名的 DTO 全部到位**，另加五个子结构 —— 因为
`StatusDTO` 若不拆开，前端就得自己按字符串去 `data['network']['wifi_text']` 里掏，
那等于把"契约"退化成"文档里的一段路径列表"。

### 关键设计：三个"封闭词表"

前端最容易在**枚举**上翻车（多一个值就崩 / 少一个值就显示错），所以三处显式定义：

| 词表 | 取值 | 用在哪 |
|---|---|---|
| `LOG_LEVEL` | `debug` / `info` / `warn` / `error` | `LogEntry.level` |
| `API_ERROR_CODES` | 7 个 code | 所有错误响应的 `code` |
| `SETTINGS_SOURCES`（Phase 3 已有） | `cli` / `env` / `config` / `default` | `ConfigItemDTO.source` |

门禁会核对「后端实际吐出的值是否都在词表内」——
后端哪天加了第五个级别而没同步词表，立刻报红。

### 关键设计：区分「缺键」与「值为 null」

核对逻辑用**独立的哨兵对象**而不是 `None`：

```python
_MISSING = _Missing()      # 不是 None
```

因为 `network.online` 在**浅探测下就是 `null`**（合法的"没测"三态）。
如果用 `None` 当哨兵，核对器就会把"后端给了合法的 null"误报成"后端漏了这个字段"，
而这类误报多了，**真漂移也会被淹没**（狼来了效应）。

---

## 三、`LogEntry`：把日志从文本变成数据

Phase 4 的 `/api/logs` 只返回 `text`（整段原文）。
若契约里声明 `LogEntry` 而接口不返回，那声明就是废纸。所以本阶段补上实现：

```python
# application/log_manager.py
parse_log_line(line)   → (ts, level, tag, text, raw)
parse_log_entries(text) → (entries[], omitted_lines)
```

`/api/logs` 现在同时返回 `entries`（结构化）与 `text`（原文）。

### 解析器是 `_format_line` 的镜像

日志格式由 `core/logio.py::_format_line` 产生：

```
[2026-10-02 19:51:44] [UI手动] 点了一下登录
[2026-10-02 19:51:44] 登录成功，网络已恢复
```

解析规则（`parse_log_line` 逐字镜像）：

| 字段 | 规则 |
|---|---|
| `ts` | 行首 `[YYYY-MM-DD HH:MM:SS]`；解析不出留空 |
| `tag` | 紧随其后的方括号（长度 ≤24）；没有则空 |
| `text` | 去掉时间戳与标签后的正文，**可直接显示** |
| `raw` | **原始整行，永远保留** |
| `level` | `LOG_LEVEL_TOKENS` 查表；**查不到一律 `info`** |

### 两个刻意的保守设计

1. **级别只认白名单，其余归 `info`。**
   宁可把一条 debug 显示成 info（只是配色差一点），
   也不要凭空造一个词表外的级别名 —— 那会让 Dart 的强类型 switch 编译失败。

2. **`raw` 永远保留。**
   将来解析器改进（比如支持新的日志格式）时，
   老前端靠 `raw` 仍能显示完整内容而不出错。

3. **省略提示不混进 `entries`。**
   `read_log_tail` 截断时加的 `…（已省略前 12 行…）` 那一行
   **不是日志**，混进列表前端就会把它当真实记录渲染。
   所以解析器把它摘出来，单独用 `omitted`（整数行数）返回。

实测：

```
输入：…（已省略前 12 行，完整日志见上面这个路径）
      [2026-10-02 10:00:00] 守望启动
      [2026-10-02 10:00:05] [守望] 跳过
输出：omitted=12
      {ts:'2026-10-02 10:00:00', level:'info', tag:'',      text:'守望启动', raw:'…'}
      {ts:'2026-10-02 10:00:05', level:'info', tag:'守望', text:'跳过',    raw:'…'}
```

---

## 四、字段稳定性怎么保证（可验证的部分）

### `*_FIELDS` / `*_PATHS` 表 = 必填字段的唯一真相

契约里每张表都被 `contract_check.py` **逐项核对**：

| 表 | 项数 | 核什么 |
|---|---|---|
| `STATUS_DTO_PATHS` | **46** | 点号路径全表（含二级键），一个都不能少 |
| `LOGIN_RESPONSE_PATHS` | 10 | 按**实现侧真实嵌套位置**（`status.watch.watch_running`） |
| `LOGS_DTO_FIELDS` / `LOG_ENTRY_FIELDS` | 8 / 5 | 顶层键 + 每条 entry 的五个键 |
| `CONFIG_DTO_FIELDS` / `CONFIG_ITEM_FIELDS` | 4 / 8 | 同上 |
| `CREDENTIALS_STATUS_FIELDS` | 6 | 且**反向检查没有凭据键** |

### 双向核对（关键）

漂移有两个方向，**只查一个等于没查**：

- **后端少给** → 契约里声明了、响应里没有 → 前端那一格空白
- **后端多给** → 响应里有、契约里没声明 → 前端静默丢弃

`contract_check.py` 两个方向都查
（`api_contract_status_paths` + `api_contract_status_no_extra`）。

### 门禁有效性已被证明

门禁本身也要能被信任 —— 所以**实际注入过一次漂移**验证：

```
# 往契约的 STATUS_DTO_PATHS 里加一个后端没有的字段
[FAIL] api_contract_status_paths
       必填路径 47 条，缺 1 条：network.drift_probe
contract_check 小结：20/21 通过
# 还原后
contract_check 小结：21/21 通过
```

**能精确点名缺哪个字段** —— 这才算"可检出的稳定"。

### `contract_check.py` 的 21 项

| 组 | 项 | 核什么 |
|---|---|---|
| status | 5 | 46 条路径全在 · 顶层无多余键 · `online` 是三态 · `bad_items` 是列表 |
| logs | 3 | 8 个顶层键 · 每条 entry 五个键 · **level 不出词表** |
| config | 6 | 4 个顶层键 · 每项八个键 · **恰好 5 项** · source 不出词表 · 凭据形状 · **无凭据泄漏** |
| login | 3 | 10 条路径 · `rc_text` 复用 CLI 表 · 无凭据 |
| 全局 | 4 | 端点清单一致 · DTO 名可解析 · host/prefix 与实现一致 · **错误码双向一致** |

其中「`POST /api/login` 不真调」—— 桩掉
`application.login.login` 后再调，既不联网也能拿到真实响应体核对形状。

---

## 五、给 Flutter 前端的接入要点

### 1. 拿地址

```dart
// 两种方式，二选一
// A) 固定端口（推荐前端侧可控）
//    启动：python src/autologin.py --api --api-port=8788
const base = 'http://127.0.0.1:8788';

// B) 自动分配 → 读 data/autologin.log 第一行
//    "[2026-10-02 19:51:44] 本地 API 已启动：http://127.0.0.1:1322/api/（端口自动分配）"
```

**必须带 `Content-Type` 解析 UTF-8** —— 日志与状态里全是中文，
按 GBK 解会乱码，而 Flutter 里表现为"一堆问号"，很难联想到编码。

### 2. 超时（最容易踩的坑）

| 端点 | 建议超时 | 原因 |
|---|---|---|
| `/api/login` | **120 秒** | 内部 `WAIT_NET_MAX=90` + 最多 3 次门户探测（各 6 秒） |
| `/api/status`（深探测） | **120 秒** | DNS+HTTPS+3 次门户探测，离线最坏 ~25 秒 |
| `/api/status?deep=0` | 10 秒 | 零网络请求，秒回 |
| `/api/logs` `/api/config` | 10 秒 | 纯本地读文件 |

**首屏正确姿势**：`?deep=0` 秒回先把界面画出来，
再在 isolate 里拉 `deep=1` 覆盖探测项。
深探测会阻塞，直接同步等会让界面卡住。

### 3. 别在浏览器/WebView 里直接 fetch

本 API **有意不发 CORS 头**（`OPTIONS` 返回 405），
`file://` 页面或任意网页对 `http://127.0.0.1` 的跨源请求会被挡。
这是**刻意的**：`Origin` 校验是"挡网页里的恶意脚本"的主力。

**Flutter Desktop 不受影响**（Dart `dart:io` 的 `HttpClient` 不是浏览器，
不受同源策略约束）。但如果你打算同时支持 WebView2，
那边必须走 **C# 侧 `HttpClient` 转发 + `postMessage`**，或注册自定义协议做同源。

### 4. 凭据永远拿不到（这是设计，不是缺陷）

```dart
// 想提示用户"还没配账号"：
final cred = config['credentials'] as Map;
if (cred['configured'] != true) {
  showBanner(cred['detail']);   // 「未配置账号（运行 --set-password 录入）」
}
```

**没有**任何端点返回用户名 / 口令 / DPAPI 密文。
连 `has_password` 这种也只是布尔（`credentials` 里没有这个键，
只有 `has_password`/`has_username`/`dpapi_ok` 三个布尔）。

### 5. 未知枚举值不要用 switch 的 default

```dart
// ❌ Dart 的强类型 switch 遇到词表外值会编译失败
Color levelColor(String lv) => switch (lv) {
      'debug' => Colors.grey,
      'info' => Colors.blue,
      'warn' => Colors.orange,
      'error' => Colors.red,
    };

// ✅ 用映射表，未知值统一按 info
const _colors = {'debug': Colors.grey, 'info': Colors.blue,
                 'warn': Colors.orange, 'error': Colors.red};
Color levelColor(String lv) => _colors[lv] ?? _colors['info']!;
```

后端加级别是很自然的事（而门禁会提醒同步词表，但前端升级可能滞后）。

### 6. 形状示意（非实现代码）

```dart
// 契约：StatusDTO —— 46 条必填路径，标 ★ 的是"少一个就空白"的关键项
class StatusDto {
  final bool ok;
  final NetworkDto network;   // ★ wifi_text ssid ip dns https gateway_text online verdict
  final PortalDto  portal;    // ★ portal portal_text portal_base portal_has_params
  final ServiceDto service;   // ★ db_* autostart_* last_login* ocr_*
  final WatchDto   watch;     // ★ watch_running watch_text watch_pid watch_phase …
  final HealthDto  health;    // ★ ok bad_items
  final MetaDto    meta;      // ★ deep generated_at source_ip
}
// 契约：LogEntry（五个键全必填，值可能为空串但键一定在）
class LogEntry {
  final String ts;      // "2026-10-02 19:51:44"，解析不出为 ""
  final String level;   // LOG_LEVEL 之一
  final String tag;     // "守望" / "UI手动" / ""
  final String text;    // 已去掉时间戳与标签，可直接显示
  final String raw;     // 原始整行，永远保留
}
```

---

## 六、破坏性变更规则（已写进契约 docstring）

| 变更 | 是否破坏性 | 该做什么 |
|---|---|---|
| 新增带默认值的字段 | ❌ 否 | 在 `*_PATHS` 加一行（旧前端忽略未知键） |
| 新增端点 | ❌ 否 | 加进 `API_ENDPOINTS` + `API_RESPONSE_TYPES` |
| **删除/改名某个字段** | ✅ 是 | 升 `API_CONTRACT_VERSION` |
| 改字段类型 | ✅ 是 | 升版本 |
| 改字段语义（如 `online` 从三态变二态） | ✅ 是 | 升版本 |
| **往词表加枚举值** | ✅ 是 | 升版本（Dart switch 会编译失败） |
| 改端点路径 | ✅ 是 | 升版本 |

`API_CONTRACT_VERSION` 现在是 **1**。
前端应**拒绝解析不匹配的版本**而不是猜。

---

## 七、本阶段改动清单

| 文件 | 改动 | 行数 |
|---|---|---|
| `src/ui/contract.py` | 新增第 7 节（`ApiContract` + 11 个 DTO + 词表 + 路径表） | 561 → 1114 |
| `src/application/log_manager.py` | 新增 `parse_log_line` / `parse_log_entries` / `LOG_LEVEL_TOKENS` | 133 → 207 |
| `src/api/routes/logs.py` | 返回 `entries[]` 与 `omitted`（原来只有 `text`） | +13 |
| `tests/harness/contract_check.py` | **新增**：契约↔实现双向核对（21 项） | 292 |
| `tests/harness/static_audit.py` | 新增断言 `api_contract_matches_backend` | +20 |

**`api/` 层本身没动**（除了 `/api/logs` 多返回两个键）——
这正是契约先行该有的样子：接口先有形状声明，再有实现细节。

---

## 八、遗留问题

| 级别 | 项 | 说明 |
|---|---|---|
| — | **`StatusDTO` 的六段各有一个 dataclass，但 `contract_check` 只核到二级键** | 三级及以上没核（目前也没有）。真出现三层结构时再扩 `STATUS_DTO_PATHS` |
| — | **`api/routes/logs.py` 的 `entries` 未做分页** | 一次最多 5000 条。日志量大时（几 MB）响应体会很大，需要分页时再设计游标协议 |
| — | **契约里没有"版本协商"端点** | 前端靠读 `API_CONTRACT_VERSION` 常量；但那要在编译期打进前端。运行期想要，得加 `GET /api/version` |
| R3 | `settings` 节无写入口 | Phase 3 遗留（`/api/config` 也**刻意**没有写端点） |
| R3 | `log.level=debug` 无调用点 | Phase 3 遗留（机制已就位） |
| R3 | `drift_status()` 未接状态面板；`export_state()` 未接 CLI | Phase 2 遗留 |
| **P0** | 计划任务指向已删除的 `autologin.py` | 开机不会自动认证，需管理员重装 |
| **P0/P2** | `watch.pid` 残留污染状态页 | — |

---

## 九、下一阶段（Phase 6）建议

1. **`GET /api/version`** —— 运行期版本协商。Flutter 可以启动时拉一次，
   版本不符就明确提示"后端太旧/太新，请升级"，而不是解析到一半崩。
2. **`POST /api/config`** —— 写配置入口。**但要先想清楚安全**：
   现在的立场是"能被网页调用的端点不改配置"（`Origin` 校验挡跨站，
   但同机进程仍可调）。加它意味着给"改配置"这件事开一个 HTTP 面，
   值得单独做一次安全评估而不是顺手加。
3. **日志分页** —— 日志量大时 `entries[]` 需要游标。
4. **心跳/推送** —— 现在是前端轮询。若要 WebSocket/SSE，
   要重新审视 `Origin` 校验（长连接的握手头与普通请求不同）。
