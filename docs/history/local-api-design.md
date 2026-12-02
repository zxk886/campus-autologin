> ⚠️ **历史档案（2026-10-03 归档）**：本文记录的是**写成当日**的状态与决策，**不再维护**，后续代码已多次变更。
> 现行文档与完整索引见 [`docs/README.md`](../README.md)。
> 文中若出现 `ui.py`、`验收证据/harness/`、`src/ui_contract.py` 等路径，属搬移前的旧布局。

# localhost API 设计（Phase 4）

> 日期：2026-10-02
> 新增：`src/api/`（8 文件 825 行）+ `src/application/log_manager.py`（133 行）
> 新增验收：`tests/harness/api_unit.py`（53 项）
> 门禁：`static_audit` 新增 2 条断言（20 → 22），并把扫描改为递归（覆盖 `api/routes/` 子包）
> 结果：`gate.py --full` **11/11 步通过，387 项断言全绿**

---

## 一、动刀前的问题

Phase 1 建 `application` 层的初衷写得很清楚：**编排只有一处**，
CLI / 守望 / 未来的 UI 都只认 `application` 的入口。

但界面的技术选型（WebView2 + C#）意味着它需要一个**网络可达**的接口。
如果没有 API，界面只有三条路：

1. 界面起子进程调 `autologin.py --status` —— 每次读状态付一次进程启动 + Python 冷启；
2. 界面直连 `database` / `network` / `portal` —— **直接推翻 Phase 1 的裁定**；
3. 把 `autologin.py` 改造成常驻服务 —— 一个进程同时干守望和 HTTP，
   于是"停 API"会误伤守望、`--watch` 与 `--api` 互相干扰。

所以 API 是必需的，而**它必须在 application 层之上**。

---

## 二、分层裁定：API 只许依赖 application

用户规格明确「只允许访问 application 层」。这不是风格偏好，理由有三个：

1. **API 一旦 import `portal` / `database` / `network`，就成了第二个业务编排者。**
   改一处认证逻辑要同时改 `application` 和 `api` 两边，而 `api` 那边的改动
   **没有验收覆盖**（测试都走 `application` 的入口）—— 变成"改了但没人发现跑偏"。
2. **application 层的接口是稳定的**（`collect_status` / `login` / `read_log_tail`），
   底层的 `sqlite_store` / `portal.probe` 不是。API 依赖前者，将来换实现不用动 API。
3. **这正是 Phase 1 值的钱**：把编排从 `cli/main.py` 提到 `application`，
   就是为了让"换个前端"这件事不需要碰业务。现在它真的派上用场了。

### 依赖方向

```
    api/  ──→  application/  ──→  core · database · network · portal
    （HTTP）    （编排）              （实现，api 不得直接触碰）
```

门禁 `api_no_low_level_import` 用 AST 扫 `api/` 全部模块，
出现 `portal` / `database` / `network` 任一 import 即报红。

### 补齐 application 层的两个缺口

API 需要的两件事 application 层原本没有，只能由 application 提供
（否则 API 就得自己 import `core.logio` / `database.config`，分层当场破掉）：

新增 `src/application/log_manager.py`：

- `read_log_tail(max_lines, which)` — 读日志末尾 N 行
- `log_path()` / `log_paths()` — 日志路径
- `credentials_status(conf)` — **只回"配没配"的布尔值 + 一句说明**

`credentials_status` 顺带补上了 `ui/contract.py` 早就声明、后端一直没实现的
`read_log_tail`（契约里标的是「派生」）。

---

## 三、目录结构与职责

| 文件 | 行数 | 职责 |
|---|---|---|
| `api/__init__.py` | 31 | 包说明 + 安全边界清单 |
| `api/server.py` | 359 | `http.server` 宿主：绑定 · 端口 · Origin 校验 · 请求体上限 · 生命周期 |
| `api/router.py` | 150 | 路由表 · 精确匹配 · JSON 编码 · 统一错误体 |
| `api/routes/status.py` | 95 | `GET /api/status` |
| `api/routes/login.py` | 77 | `POST /api/login` |
| `api/routes/logs.py` | 47 | `GET /api/logs` |
| `api/routes/config.py` | 58 | `GET /api/config` |
| `api/routes/__init__.py` | 8 | 端点处理函数的签名约定 |

处理函数签名统一为 `(query=None, body=None, client=None)`，
由 `router.build_routes()` 在导入后惰性装配（避免包间循环导入）。

---

## 四、安全设计（本章的核心）

一个能触发校园网认证、能读日志的 HTTP 服务，
"绑 127.0.0.1 就安全了"这个想当然**会在第一次浏览器测试时被打脸**。

### 1. 只监听 127.0.0.1

```python
LOOPBACK = "127.0.0.1"          # 不是默认值，是唯一值

class ApiServer:
    def __init__(self, port=0, host=LOOPBACK):
        if host != LOOPBACK:
            raise ValueError("本 API 只允许监听 127.0.0.1，不接受其它地址")
```

- 没有 `0.0.0.0`、不读环境变量、没有"允许局域网访问"开关；
- 绑到 `0.0.0.0` 等于把认证接口暴露给同网段所有人 —— 本机 API **没有认证机制**
  （见第 3 条），暴露出去就是"任何人能让你重新认证"；
- 门禁 `api_security_boundary` 断言 `LOOPBACK == "127.0.0.1"` 且
  `ApiServer(host="0.0.0.0")` 抛 `ValueError`。

### 2. 端口自动选择

```python
pick_port(0)   → bind 端口 0，让内核分配
pick_port(N)   → 真实 bind 试探；被占则报错，不静默换
```

- 固定端口有��类问题：撞端口起不来；**固定端口可被预测**，恶意脚本能直接找到它；
- 用**真实 bind 试探**而不是"检查端口是否被占用" —— 后者有 TOCTOU 竞态
  （查完到用之间端口可能被别人抢走），实测中经常发生；
- 用户显式指定了端口却被占时**明确报错**，而不是静默换一个 ——
  否则"我明明指定了 8788 却连不上"会变成玄学。

实测真机启动：

```
[2026-10-02 19:51:44] 本地 API 已启动：http://127.0.0.1:1322/api/（端口自动分配）
[2026-10-02 19:51:44]   · GET  /api/config —— 五项配置的值与来源
[2026-10-02 19:51:44]   · POST /api/login —— 触发一次认证
[2026-10-02 19:51:44]   · GET  /api/logs —— 日志末尾若干行
[2026-10-02 19:51:44]   · GET  /api/status —— 运行状态（网络/门户/服务/守望）
```

### 3. 不设访问口�� —— 改用来源校验

教科书式的做法是加 API key。但本机程序读自己的密钥文件与恶意程序读它是
**同一件事**（同一用户权限）：防不住真正的攻击者，只增加使用负担。

真正能区分"本机界面"和"网页里的恶意脚本"的是 **`Origin` / `Sec-Fetch-Site`**：

| 判据（按可靠性排序） | 处理 |
|---|---|
| `Sec-Fetch-Site` 存在 | 直接看它。现代浏览器的强制头，页面脚本伪造不了 |
| 有 `Origin` | 必须等于本机 loopback origin，否则 403 |
| 两者都没有 | 放行（等价于"不是浏览器发起的"= 命令行客户端） |
| 对端不是回环地址 | 403（防御纵深：即使 bind 写错也拒） |

放行集合：`none` / `same-origin` / `loopback`。
拒绝集合：`cross-site` / `same-site` / 任何外站 `Origin`。

`OPTIONS` 明确返回 **405 而非 CORS 头** —— 回 CORS 头等于宣告"任何网页都能调我"，
那正是要防的事。

**残余风险（如实说明）**：同机任意进程仍可调用本 API。
但那类调用方能做的事，本来就有 `autologin.py` 的等价命令行入口
（`--status` / `--force` / 看日志文件），**API 没有给它任何新能力**。

### 4. 响应体永远不出现凭据

`/api/config` 只回 `credentials_status()` 的结果：

```json
{"configured": true, "has_username": true, "has_password": true,
 "dpapi_ok": true, "source_ip": "", "detail": "已配置"}
```

**"有没有"可以外传，"是什么"绝不外传。**
即便口令是 DPAPI 密文，把密文发出去也等于"把钥匙插在门上"；
要拿到明文就得调 `get_credentials` 解密，而那一步没有任何正当理由
发生在一个 HTTP 处理函数里。

验收 `A4.10` / `A4.11` / `A4.25` 三重把守：逐字扫响应体里有���出现
真实的 username / password / password_dpapi 值，且响应里**没有任何敏感键名**。

### 5. 其它工程约束

| 约束 | 理由 |
|---|---|
| 无第三方依赖（`http.server` + `socketserver`） | 与"后端纯标准库"定位一致 |
| `ThreadingHTTPServer`（每请求一线程） | `/api/login` 认证最坏 90 秒，单线程会把 `/api/status` 一起堵住 |
| 请求体上限 4096 字节 | 不限大小的 body 会被一条 `{}` 塞满内存 —— 本地服务也该有 |
| 日志行数硬顶 5000 | 日志有 512KB 轮转，一次全量返回对内存和带宽都没意义 |
| 错误体**不回显异常文本** | 它可能带路径、配置片段甚至口令片段；详情只进 `data/autologin.log` |
| 路径**精确匹配** | 前缀匹配 + 归一化（`..`、重复斜杠、尾斜号）合起来是一整类路径穿越 |
| 未注册路径 404 / 方法错 405 | 405 让调用方能区分"地址错了"和"方法错了" |

---

## 五、四个端点

### `GET /api/status`

用户规格要求返回 `network` / `portal` / `service` / `watch` 四段。

而 `collect_status()` 返回的是三段 `network` / `auth` / `service`。
**直接转发会把内部结构泄漏成接口契约** —— `auth` 回答的是"认证"，
用户要的是"门户"；将来 `status_manager` 怎么分组是它自己的事，
不该逼着 API 契约跟着变。

所以做一次**显式重排**：

| 输出段 | 来源 | 键 |
|---|---|---|
| `network` | `report["network"]` 原样 | WiFi / SSID / IP / DNS / HTTPS / 网关 |
| `portal` | 从 `auth` 抽出 | portal / portal_text / portal_base / portal_has_params |
| `watch` | 从 `service` 抽出 | watch_running / text / pid / phase / last_tick / stale |
| `service` | `service` 剩余 + `auth` 的认证侧 | db_* / autostart_* / last_login* / login_count / ocr_* |
| `health` | `status_health(report)` | `{ok, bad_items}` |
| `meta` | `report` 顶层 | deep / generated_at / source_ip |

`meta` 不能丢：丢掉的话调用方不知道这份快照是深探测还是浅探测、
什么时候生成的 —— 而"数据有多旧"是状态接口最容易被误用的地方。

`?deep=0` 走浅探测（零网络请求、零 netsh/PowerShell），界面首屏用；
默认深探测会阻塞数秒，**调用方必须放后台**。

`health` 单独给出来：那些异常项是调用方最需要立刻知道的，
不该自己去 diff 四段数据。

### `POST /api/login`

**同步阻塞**，这是最诚实的实现 —— 客户端拿到一个**确定的答案**
（成功 / 失败 / 需接管 / 已有认证在跑），而不是"已受理，去轮询状态吧"的假成功。

```json
{"ok": true, "rc": 0, "rc_text": "完成", "force": true,
 "credentials": {"configured": true, "detail": "已配置"},
 "status": {"watch": {...}, "last_login": "...", "last_result": "online"}}
```

- `rc` / `rc_text` 复用 `core/constants.py` 的 `RC_TEXT` 表，与 CLI **同一张表**；
- 认证全程有 `LOGIN_MUTEX` 保护，并发的两次请求里后者拿 rc=4 而不是排队重复提交；
- 默认就是 `force`（调用方按下这个接口想要的正是"立刻认证一次"）；
- 认证后**顺带**回一份状态，省掉界面再发一次 `/api/status`。

### `GET /api/logs`

`?lines=N`（1..5000，硬顶）· `?which=main|service`。
**只提供读** —— 清日志（`clear_logs`）**不设 HTTP 入口**：
那是有破坏性的动作，而 localhost API 的调用方画像是"一个刚打开的设置页"，
不是"有意的运维操作"。

### `GET /api/config`

五项配置的值 + 来源（`cli` / `env` / `config` / `default`）+ 中文标签。
界面要**同时显示值和来源** —— 只显示值的话，用户改了配置却不生效、
界面上还写着旧值，根本看不出是哪一层压住了哪一层。

**不设写入口**（`POST /api/config` 不在路由表里）：写配置要走 `save_conf()`
（原子写 + 备份 + DPAPI 处理），不该由一个"能被网页调用的端点"来触发。

---

## 六、过程中修掉的四个真实缺陷

### 缺陷① 生产代码给 `login()` 传了不存在的参数（真 bug）

```python
rc = LM.login(force=True) if force else LM.ensure_login()
#                    ^^^^^^^^^^ TypeError: login() got an unexpected keyword argument
```

`login()` 的语义本身就是"强制提交一次"（内部直接调 `ensure_login(force=True)`），
它**没有** `force` 参数。

**为什么没被立刻发现**：验收桩写成了 `lambda conf=None, src=None`，
比真函数少一个 `force` 却**照样能收下** —— 桩比真函数宽松，
把调用方式错了这件事盖住了。而 `dispatch` 又按设计**不回显异常细节**，
于是表现是"服务内部错误"五个字，排查时完全看不出是哪一行。

修法两处：生产代码不传参；**桩签名照抄真函数**。

> 教训：**桩的签名必须与真函数一致**。宽松的桩不是安全的桩，是掩盖错误的桩。

### 缺陷② `_parse()` 的返回约定不一致（一有请求就断连）

成功路径返回 `(path, query, (None, None))`，而调用点按 `(path, query, err)` 解包 ——
类型完全对不上，一有请求就 `TypeError`，表现为"连上就断"。

修法：失败一律用**异常**（`ValueError((413, "…"))`），
成功返回三元组。异常把两种情况分得干干净净。

### 缺陷③ `sandbox_util.COPY_TREES` 漏了 `api`（最具迷惑性的一条）

症状：沙箱照样能跑（`api` 模块从**生产** `src` 被 import 进来），
但凡是要给 application 打桩再验证 api 行为的用例，桩就是打不到 ——
打在了沙箱那份，生产 api 读的是生产那份 —— 而表现是
**"用例红了但看不出为什么"**。

这已是**同一个错误第三次发作**（Phase 1 漏 `application` 于 `PKG_DIRS`、
Phase 3 门禁白名单按行号、这次漏 `COPY_TREES`）。已在三处都留下醒目注释。

顺带把 `static_audit._discover_prod_py()` 从**一层扫描改为递归** ——
`api/routes/` 是子包，一层扫不到，与"漏登记"是同一类问题。

### 缺陷④ 测试里 `sys.path` 顺序把沙箱盖住

purge 掉 `api` 模块后 `importlib.import_module` 仍从生产目录拿文件
（因为本文件顶部 `sys.path.insert(0, PROD/src)` 排在 `SB.load()` 插入的沙箱之前）。
必须 purge 后**把沙箱重新提到最前面**。

---

## 七、验收：api_unit 53 项

| 组 | 项数 | 验什么 |
|---|---|---|
| **A1 路由表** | 6 | 四端点齐 · 每条有中文说明 · **精确匹配**（尾斜杠/大小写/子路径/`../`/`//` 五种都不命中）· 404 不回显请求内容 · 405 带 allowed · DELETE → 405 |
| **A2 分层红线** | 4 | AST 扫 `api/` 全模块无 portal/database/network import · application 三能力齐 · `credentials_status` 只回布尔 |
| **A3 安全边界** | 10 | `LOOPBACK` 值 · **4 个非回环 host 全被拒** · 端口自动选（两次不同）· 被占端口明确报错 · Origin 放行 5 种 / 拒绝 3 种 · IPv4+IPv6+mapped 回环识别 · 请求体上限 |
| **A4 端点行为** | 28 | 真起 `ThreadingHTTPServer` 打真请求：自述端点 · `/api/status` 四段 + meta + health + 重排正确 · `/api/config` **三重不泄凭据** · `/api/logs` 行数硬顶/非法回落/切通道/POST 拒 · 404/403/413 · `/api/login` 编排与 rc 语义 |
| **A5 兼容性** | 5 | `cmd_api` 不引用守望单实例（AST 看**真正引用的名字**，不看 docstring）· `--api` 写进 USAGE · 无 `POST /api/config` · 处理函数抛异常 → 500 且不回显 |
| **A6 零副作用** | 1 | 全程未写生产 `data/` |

验收里 `A4.0` 专门断言"api 模块确实从沙箱副本导入"——
把缺陷③ 那类问题从" mysteriously 红"变成"明确地红并说明原因"。

---

## 八、验证证据

### gate 全套

```
网关小结：11/11 步通过
  unit_core      OK   80 项    watch_unit     OK  22 项
  db_unit        OK   54 项    service_unit   OK  50 项
  health_unit    OK   34 项    static_audit   OK  22/22 断言
  readonly_probe OK   7 通过 0 失败 2 环境不适用（生产文件差异：无）
  status_unit    OK   20 项    settings_unit  OK  52 项
  api_unit       OK   53 项    atomic_repro   OK
```

合计 **387 项断言**（Phase 3 为 334，+53）。

### 真机端到端

```
$ python src/autologin.py --api
[19:51:44] 本地 API 已启动：http://127.0.0.1:1322/api/（端口自动分配）
[19:51:44]   · GET  /api/config —— 五项配置的值与来源
[19:51:44]   · POST /api/login —— 触发一次认证
[19:51:44]   · GET  /api/logs —— 日志末尾若干行
[19:51:44]   · GET  /api/status —— 运行状态（网络/门户/服务/守望）

GET /api/        → 200  四端点清单
GET /api/config  → 200  五项 + credentials.configured=True「已配置」
GET /api/logs    → 200  lines=3 truncated=True
GET /api/status  → 200  {network, portal, service, watch, health, meta}
```

---

## 九、与既有组件的关系

| 组件 | 关系 |
|---|---|
| `--api` 与 `--watch` | **互不影响**。`--api` 不进守望循环、不抢 `WATCH_MUTEX`，可与守望并存（`A5.1` 断言） |
| 认证互斥 | `/api/login` 走 `LOGIN_MUTEX`，与守望共用同一把锁 —— 不会并发提交 |
| 契约 | 新界面可以继续按 `ui/contract.py` 写进程内界面；API 是**另一种**前端形态，两者不冲突 |
| `credentials_status` | 与 `api/routes/config.py`、`login.py` 共用，**唯一**的凭据暴露口 |

---

## 十、遗留问题

| 级别 | 项 | 说明 |
|---|---|---|
| — | **API 无认证机制** | 靠 loopback + Origin 校验（已如实说明残余风险）。若将来要跨机访问，**必须**先加认证，不要只改 `LOOPBACK` |
| — | `/api/login` 同步阻塞最坏 90 秒 | 调用方必须设超时（`curl --max-time 120` / fetch timeout）。改成异步 + 轮询需要新的状态查询契约 |
| — | 无 CORS | 有意为之。要支持 WebView2 跨源需另做方案（建议走 `file://` 或自定义协议） |
| R3 | `drift_status()` 未接状态面板；`export_state()` 未接 CLI | Phase 2 遗留 |
| R3 | `settings` 节无写入口 | Phase 3 遗留 |
| R3 | `log.level=debug` 无调用点 | Phase 3 遗留（机制已就位） |
| **P0** | 计划任务指向已删除的 `autologin.py` | 开机不会自动认证，需管理员重装 |
| **P0/P2** | `watch.pid` 残留污染状态页 | — |

---

## 十一、给 WebView2 前端的接入建议

1. **启动**：先读 `data/autologin.log` 第一行拿地址
   （`本地 API 已启动：http://127.0.0.1:<port>/api/`），
   或固定 `--api-port=8788` 后自己拼。
2. **首屏**：`GET /api/status?deep=0`（浅探测，不阻塞），渲染完再后台拉一次 `deep=1`。
3. **不要**在浏览器里直接 `fetch` —— `file://` 页面对 `http://127.0.0.1` 的
   跨源请求会被 CORS 挡（本 API 有意不发 CORS 头）。推荐
   **C# 侧做一层 HTTP 转发**（`HttpClient` → 前端 `postMessage`），
   或用自定义协议注册为同源。
4. **登录按钮**：`POST /api/login`，**务必设 120 秒超时**。
5. **凭据**：前端**永远拿不到**用户名口令，这是设计。需要提示用户时读
   `credentials.configured` 与 `credentials.detail`。
