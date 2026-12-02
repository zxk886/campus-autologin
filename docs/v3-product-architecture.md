# v3 产品架构评估与演进方案

> 日期：2026-10-02
> 定位：把 campus-autologin 从「一个能用的脚本项目」变成「长期维护的软件产品」
> 方法：**全部结论由实测得出**（服务状态、DPAPI 落盘形态、覆盖扫描、跨平台依赖分布），
> 不含凭印象判断。审查脚本跑在 `%TEMP%\ca-review\`，未进项目。
> **本文件只提方案，未修改任何代码。**

---

## 目标架构 vs 现状

```
目标（6 层）                          现状（实测）                        判定
─────────────────────────────────────────────────────────────────────────
Flutter UI                    ✗ 不存在（桌面界面 2026-10-01 已整体移除）   🔴 缺
    ↓ HTTP
localhost API                 ✅ src/api/ 8 文件 825 行 · 只绑 127.0.0.1   🟢 有
    ↓
Application Layer            ✅ src/application/ 5 模块               🟢 有
    ↓
Domain Logic                  ⚠ 部分散在 core/campus.py + portal/login.py  🟡 半
    ↓
Infrastructure               ✅ core / database / network / portal       🟢 有
    ↓
Windows Service              ⚠ 代码完整且已装 FailureActions，但**没装上**  🔴 断
```

**一句话结论**：中间四层（API / Application / 部分 Domain / Infrastructure）
在 Phase 1-5 已经建起来了，而且质量比预期好；
**两头是断的** —— 上游没有 UI，下游服务没真正装上导致**开机不自动认证**。

---

## 一、架构完整性

### 1.1 已经达标的（不该动的部分）

| 层 | 证据 |
|---|---|
| **localhost API** | 8 文件 825 行；只监听 `127.0.0.1`（`ApiServer` 传别的 host 直接 `ValueError`）；端口自动选；`Origin`/`Sec-Fetch-Site` 校验；**响应体永不含凭据**（3 重门禁） |
| **Application Layer** | 5 模块，依赖方向单调；`api → application → (core/database/network/portal)` 无反向边；7 条分层门禁守着 |
| **Infrastructure** | 存储经唯一网关 `repository.py`；写路径单一真源（先 SQLite 后 JSON 镜像）；坏库自动隔离重建；**任何 SQLite 异常降级纯 JSON，绝不让库坏了登不上网** |
| **契约** | `ui/contract.py` 1114 行纯声明；`contract_check.py` 21 项双向核对；**已实测注入漂移证明门禁有效** |

这套底座**不需要为 v3 重建**。v3 的工作是往上接 UI、往下把服务真正装上。

### 1.2 Domain Logic 层：名不副实，需要一次显式提炼

**实测**：当前没有独立的 Domain 层。业务规则散在两处：

| 现在的位置 | 装的规则 | 问题 |
|---|---|---|
| `core/campus.py` | SSID 前缀判定、IP 段判定 | ✅ 纯逻辑无 IO，**是 Domain** |
| `core/constants.py` | `BACKOFF_STEPS` / `CAMPUS_SSID_PREFIXES` / `DETERMINISTIC_FAIL_HINTS` 等 | ⚠ 规则以**常量**形式散落 |
| `portal/login.py` | 「什么响应算确定性失败」「什么算需接管」「什么算卡住」 | 🔴 **判定规则与 HTTP 调用混在一起** |
| `application/login_manager.py` | 失败退避策略、复查预算、护栏顺序 | 🔴 **编排与策略混在一起**（191 行） |

**具体例子**（`portal/login.py`）：

```
_TAKEOVER_MARKERS / _MSG_RE / needs_takeover() / extract_msg()
    ↓ 判定"这次失败算哪一类" —— 纯规则
    ↓ 却和 _submit_login()（真发 HTTP）住在同一个模块
```

**方案：抽 `domain/` 包（只做一次，不动逻辑）**

```
src/domain/                     ← 纯逻辑，零 IO，零 ctypes，零网络
  policy.py       认证结果分类（确定性失败/需接管/卡住/重试）
  backoff.py      退避策略（BACKOFF_STEPS / next_backoff / 复查预算）
  guard.py        校园网护栏（SSID 前缀 + IP 段判定，从 core/campus.py 搬）
  results.py      RESULT_* 词表与 RC_TEXT 表（从 core/constants.py 搬）
```

**硬约束**：`domain/` **不许 import 任何东西**（连标准库都尽量少）。
门禁 `domain_is_pure`：扫 `domain/` 全部模块，出现 `ctypes` / `os.environ` /
`urllib` / `import socket` / 项目内其他包 → 报红。

- 工作量：约 300 行搬移 + 门禁 40 行
- 风险：**中**。搬移时要保证「可打桩的名字仍能被打到」（模块级 import）
- 收益：① Android 扩展时 `domain/` 整包可原样复用（纯逻辑不依赖平台）
  ② 业务规则终于有个明确归属，不再散在"常量"和"调用"之间
- **时机建议**：**在接 UI 之前做**。理由：UI 一旦接上，接口形状就固化了；
  先把规则归位，将来 Android 复用时不用二次拆解。

### 1.3 Windows Service 层：代码完整但**没装上**（P0）

**实测**（`autostart_status()` 真跑）：

```json
{"mode": "task", "ok": false,
 "text": "计划任务指向的脚本不存在（D:\\campus-autologin\\campus-autologin\\autologin.py）
          —— 开机不会自动认证；以管理员重跑 scripts\\安装.bat，或改装 Windows 服务",
 "service": {"installed": false, "name": "CampusAutoLoginService", "error": 1060},
 "task": {"installed": true,
          "script": "D:\\campus-autologin\\campus-autologin\\autologin.py",
          "script_exists": false, "target_missing": true}}
```

三件事同时成立：
1. 计划任务**注册着**（`C:\Windows\System32\Tasks\CampusNet-AutoLogin`，3510 字节）
2. 它指向的 `autologin.py` **已删除**（2026-10-01 目录重组时搬到了 `src/autologin.py`）
3. Windows 服务**没装**（error 1060 = 服务不存在）

**⇒ 现在开机不会自动认证。这是产品级 P0，不是"配置没跟上"。**

**方案（2026-10-02 按需求重排：先问「要不要**未登录**也认证」，再选机制）**

⚠ 原文把「改装 Windows 服务」直接写成推荐，是个**误导**：那会把用户推到
"要向我要 Windows 登录密码"那条岔路上，而多数人真正要的只是「登录后认证」。

| 需求 | 方案 | 要 Windows 登录密码吗 |
|---|---|---|
| **「用户登录后开始认证」**（默认需求） | **A. 重跑 `scripts\安装.bat`** | **不要**。`InteractiveToken` 不存凭据；**账户没设密码也照样能用** |
| 「**没登录**也认证」（半夜断线自己恢复） | B. 装 Windows 服务 | 要。空密码账户会被 `LimitBlankPasswordUse=1` 拒（**本机实测 = 1**） |
| 不想给密码、又要未登录也认证 | C. 服务以 `LocalSystem` 跑 | 不要，但口令必须改机器作用域，**本机任何进程都能解开** |

**A（默认，双击即可）**
```bat
:: 管理员身份
scripts\安装.bat
```
- 现有任务的 `<Arguments>` 指向 `<root>\autologin.py`（已搬进 `src/`）→
  `target_missing=True`，这就是"开机不认证"的根因。
- `安装.bat` 注册时写的就是 `%ROOT%src\autologin.py`，**跑一次即修好**。
- 它保留 `LogonTrigger` + `InteractiveToken` + `LeastPrivilege`：登录后起、
  不存任何密码、不需要常驻管理员权限。
- 代价要说清：注销 / 重启后**尚未登录**的那段时间里没有认证。

**B（只在明确需要"未登录也认证"时）**
```bat
scripts\安装服务.bat          :: 默认 --account user，会提示输入该账户的登录密码
```
- 装完会**注销旧计划任务**（`_try_remove_task`）—— 两者抢同一个 `WATCH_MUTEX`，
  留一个必有一个静默退出。
- ⚠ 账户**没设密码** → 这条路走不通。这不是代码问题，是 Windows 的
  `LimitBlankPasswordUse` 默认策略在拒绝空密码的非控制台登录。

**C** —— 同上，显式加 `--account system --allow-machine-scope`（见下面那张作用域表）。

⚠ 装服务前必须确认一件事：**DPAPI 作用域**。
`core/crypto.py` 实测有两条路径：

| 作用域 | 谁能解 | 保护强度 |
|---|---|---|
| 用户（`dwFlags=0`） | 仅当前 Windows 用户 | 高 ✅ |
| 机器（`CRYPTPROTECT_LOCAL_MACHINE`） | 本机任何进程 | 低 ⚠ |

服务若以 `LocalSystem` 运行，**解不开用户作用域密文**。
所以安装时**必须**选 `--account user`（默认），或显式加
`--allow-machine-scope` 承担保护强度下降。**绝不能默默降级** ——
现有代码已经这样设计了（缺参数就报错并说明原因）。

---

## 二、安全性

### 2.1 凭据保存：实测结论 🟢 设计正确

```
data/config.json → {"username": "138****8000"（实测值已脱敏）,
                    "password_dpapi": "AQAAANCMnd8B…",
                    "source_ip": ""}
```

✅ **无明文口令**（`database/config.py::save_conf` 无条件 `pop("password")`）
✅ **原子写**（临时文件 + `os.replace`，不会写出半截 JSON）
✅ **写前留 `.bak`**，且备份的是**清理后的内容**（2026-01 修过一个 P0：
历史版本的明文口令会永久留在 `.bak` 里，而 `load_conf` 的回退链会去读它）
✅ **`--purge-credentials` 双向自检**：清完再读一遍两条读路径，
任一还能读到口令就报"没清干净"并列出残留

⚠ 一个实测观察：**当前 `data/config.json.bak` 不存在**。
不是 bug（备份只在 `save_conf` 时产生，而这个配置从 10-01 后没改过），
但意味着**从未验证过备份恢复路径**。见 §4.1 建议补一条用例。

### 2.2 API 暴露面：实测 🟢 四道防线

| 防线 | 实测证据 |
|---|---|
| 只绑回环 | `ApiServer(host="0.0.0.0")` → `ValueError`；门禁 `api_security_boundary` |
| 端口自动选 | 内核分配；指定被占**明确报错不静默换** |
| 跨站拒绝 | `Origin`/`Sec-Fetch-Site` 校验；`OPTIONS` 返 405 **不发 CORS 头** |
| 凭据零外传 | 3 重门禁：逐字扫响应体、无敏感键名、只回布尔 |

**残余风险（如实记录）**：同机任意进程仍可调用 API。
但那些事本来就有等价 CLI 入口（`--status` / `--force` / 读日志文件），
**API 没给新能力**。真要跨机访问，**必须先加认证，不能只改 `LOOPBACK`**。

### 2.3 日志脱敏：实测 🟢 双层

- **兜底层**：`core/logio.py::_format_line` 对整行做一次手机号掩码 ——
  放在"两条日志通道的共同咽喉"，一处覆盖全部，**不依赖调用方自觉**
- **门禁层**：`static_audit` 的 `account_masked_at_log_points` 核对所有
  "账号 %s" 日志点都过了 `mask_account()`
- 验收 `readonly_probe` 实测输出：`账号 138****8000，密码可解密（DPAPI），长度 6 → ******`

### 2.4 v3 需要补的两条

**A. API 无认证机制**
现在靠"回环 + Origin"。若 UI 用 WebView2 且将来考虑远程访问，
必须先加认证（token / mTLS），**且要重新审视 `Origin` 校验对 WebSocket 的适用性**。

**B. `service.enabled` 是一道闸门，不是一套权限**
它只拦"是否允许注册服务"，拦不住同机进程调 API。
真正的权限模型目前是"操作系统用户边界" —— 这是合理的（单机产品），
但要**写进文档**，避免将来有人误以为 API 有鉴权。

---

## 三、稳定性

### 3.1 崩溃恢复：代码已有，**未验证** 🟡

**实测找到了恢复配置**（`service/servicectl.py:552-555`）：

```python
actions[i].Type = WS.SC_ACTION_RESTART          # 崩溃后自动重启
actions[i].Delay = 10000                         # 每次重启前等 10 秒
fa = WS.SERVICE_FAILURE_ACTIONSW(86400, None, None, 3, actions)   # 24h 内 3 次
_adv.ChangeServiceConfig2W(h, WS.SERVICE_CONFIG_FAILURE_ACTIONS, ...)
```

**⇒ 崩溃自动恢复的能力已经实现**：进程崩溃后等 10 秒自动重启，
24 小时内最多 3 次，超限后不再重试以免无限重启。
代码注释写明了这层兜的是"进程级崩溃"，而守望本身已吃掉绝大多数异常。

⚠ 但两个前提没满足：
1. **服务没装**（§1.3）⇒ 这段代码从未在本机执行过
2. **验收覆盖为零**：实测 `SERVICE_FAILURE_ACTIONS` 与 `SC_ACTION_RESTART`
   在 11 个 harness 源码里**一次都没出现**（§4.2）

**方案**：装服务后加一条 `service_unit` 用例，验证
`ChangeServiceConfig2W` 写进去的 `SERVICE_FAILURE_ACTIONSW` 结构体字段正确
（`dwResetPeriod=86400` / `dwRebootCount=3` / `dwCommand=SERVICE_CONFIG_FAILURE_ACTIONS`）。
工作量约 40 行，风险低。

### 3.2 守望崩溃：**有实测事故，防线未定位** 🔴

项目记忆里有明确记录：**守望进程曾两次因"写盘被拒"整体退出**，
日志停在心跳、留下泄漏的 `.tmp`，恢复要手工双击 `启动守望.bat`。

⚠ **更值得警惕的是：验收环境里复现不出来。**
`atomic_repro` 每次都注入写冲突，但它只验"原子写不出半截 JSON"，
**不验"守望进程在异常后还活着"**。

**方案（三层，从便宜到彻底）**

**A. Windows 服务托管（唯一能做"进程级复活"的一层）**
服务形态下 SCM 会在进程退出后按 `FailureActions` 拉起。
**这是最省事也最可靠的一层**，但它的前提是"你已经为了「未登录也认证」装了服务" ——
所以它是**装服务时的附赠好处**，不是"为了它就该去装服务"。计划任务形态没有这个能力。

**B. 守望内部异常防线补齐（R2 未定位项）**
定位那两次死亡的具体触发点（建议加一条"写盘连续失败 N 次就降级只读运行"的兜底）。
2026-10-02 已补上"跨轮次异常不逃逸"的验收（`service_unit` W2.1/W2.2：
让 `local_ip` 每轮必抛，断言仍跑满且返回 `RC_OK`、每轮留痕），并做了变异验证。
§4.2 原本把它列为"零覆盖"，现已消掉。

**C. 心跳看门狗（长期）**
状态里 `watch.last_tick` 已有停滞判据（`watch_stale`）。
UI 侧读到 `stale=true` 就提示"守望可能卡死"，并提供"重启守望"按钮。
**这一条与你的"UI 实时显示状态"需求天然合流** —— 见 §5。

### 3.3 其他实测到的稳定性事实

| 事实 | 状态 |
|---|---|
| 任何 SQLite 异常 | ✅ 降级纯 JSON，绝不抛出到认证流程 |
| 坏库 | ✅ 自动隔离成 `.corrupt-<时间戳>` 并从 JSON 重建 |
| 认证全局互斥 | ✅ `LOGIN_MUTEX`，守望/UI/CLI 三路同一时刻只允许一个 |
| 守望单实例 | ✅ 命名互斥体 + `watch.pid` 双校验（防 PID 回收误判） |
| 配置写盘失败 | ✅ 原子写，不会留半截文件 |
| 轮次内异常 | ✅ 吃掉继续守（设计如此） |
| **跨轮次异常逃出** | 🔴 **实测发生过两次**（见 3.2） |

---

## 四、测试覆盖

### 4.1 现状：11 套件 / 387 项断言 / 门禁 23 条

```
unit_core 80 · watch_unit 22 · db_unit 54 · service_unit 50 · health_unit 34
static_audit 23 组断言 · readonly_probe 9 · status_unit 20 · settings_unit 52
api_unit 53 · contract_check 21 · atomic_repro（--full）
```

实测**静态引用覆盖率**（harness 源码引用了各模块多少顶层符号）：

| 包 | 模块 | 符号被引 | 覆盖率 |
|---|---|---|---|
| network | 3 | 21/31 | 67.7% |
| portal | 3 | 18/27 | 66.7% |
| cli | 2 | 5/9 | 55.6% |
| core | 7 | 69/133 | 51.9% |
| database | 5 | 29/58 | 50.0% |
| api | 6 | 15/31 | 48.4% |
| service | 3 | 40/87 | 46.0% |
| application | 4 | 15/33 | 45.5% |
| ui | 1 | 18/44 | 40.9% |

⚠ **这个数字必须正确解读**：它是**下界**（静态引用 ≠ 实际执行）。
`api_unit` 会真起 HTTP 服务打真请求，那次执行覆盖了 `api/routes/*` 全部模块 ——
但它们在 harness 源码里**一次都没被 import 过**（走的是 `router` 间接调用）。
所以真实覆盖率**高于**这张表，这张表只能用来找"可能没人管的角落"。

**🔴 真正零引用的模块（3 个）**：

| 模块 | 顶层符号 | 说明 |
|---|---|---|
| `api/routes/config.py` | 2 | 通过 `router` 间接测（A4.8-A4.11 覆盖了） |
| `api/routes/login.py` | 1 | 同上（A4.22-A4.27） |
| `api/routes/logs.py` | 3 | 同上（A4.12-A4.16） |

⇒ **实际是"间接覆盖良好"**，但 harness 里没有**直接**引用它们。
风险：将来有人改 `router` 的装配逻辑，可能绕开这些端点而测试仍然绿。
**建议**：在 `api_unit` 里加一条断言"`router.ROUTE_TABLE` 的每个处理函数
所属模块都被真调过一次"。

### 4.2 覆盖盲区（关键能力维度）

| 能力 | 状态 | 缺什么 |
|---|---|---|
| 开机自启（安装/卸载） | 🟢 `service_unit` 专项 | — |
| **崩溃恢复（FailureActions）** | 🟢 **已覆盖（2026-10-02）** | `service_unit` I2.1~I2.5：替身 SCM 截参数，断言 3 次/10s/86400 复位 |
| **未登录运行（会话 0）** | 🟢 **已覆盖（2026-10-02）** | `service_unit` S1.5 + I1.2：注册与上报两处都断言 WIN32_OWN_PROCESS |
| **认证全链路（真提交）** | 🟢 **已真验通过（2026-10-02 22:47）** | 见 `evidence/live-auth-2026-10-02.md` |
| 凭据加密（DPAPI） | 🟢 覆盖 | `config.json.bak` 恢复路径**已补**（2026-10-02，db_unit E 组） |
| 凭据清除（purge） | 🟡 | `CREDENTIAL_KEYS` 无直接断言 |
| OCR | 🟢 覆盖 | — |
| 日志脱敏 | 🟢 覆盖 | — |
| 配置四层优先级 | 🟢 专项 | — |
| API 越权防护 | 🟢 专项 | — |
| 契约一致性 | 🟢 专项 | — |
| **守望崩溃恢复** | 🟢 **已覆盖（2026-10-02）** | `service_unit` W2.1/W2.2：每轮必抛仍跑满且留痕 |

**✅ 已解决（2026-10-02 22:47）：认证全链路真实验收通过**

原文这段的结论是「认证全链路从未在校园网真实验证过 —— 这是产品化最大的风险」。
**现已验过，而且是守望自动跑通的**（不是手工跑 CLI）：

```
[22:47:06] [守望] IP 192.168.1.50 → 10.184.188.81（SSID 太谷农大-cucc-19343-5G）→ 开始自动认证
[22:47:19] 第 1 次验证码识别结果：4412          ← 一次就对，没重试、没降级弹浏览器
[22:47:20] 门户返回：中国联通校园宽带业务 …
[22:47:23] 登录成功，网络已恢复 ✓
[22:47:27] [守望] 阶段 AUTHENTICATING → SUCCESS：认证结果 login-ok
```

`state.json`：`last_result=login-ok`、**`login_count` 11 → 12**、阶段机完整走完
`AUTHENTICATING → SUCCESS → ONLINE`。判据与耗时分解见
`evidence/live-auth-2026-10-02.md`。

（`--live-verify` 工具仍在（它做逐环节断言 + 写证据），只是这次**没走它** ——
守望在真实触发场景里跑通，比工具自报"全过"更有说服力。）

**遗留的小事（不是风险，是体验）**：确认"未认证"那段探测最坏 3×6 = 18 秒
（三个地址串行 + 各 6 秒超时），本次实测 13 秒。认证本身只花 4 秒。
已记入阶段 3（稳定性收尾），**改之前要先建可复现的耗时基线**。

---

## 五、目标六层的落地方案

### 5.1 Flutter UI ↔ localhost API

**好消息**：Phase 5 已经把这件事的地基铺好了。

| 已具备 | 说明 |
|---|---|
| `ApiContract` Protocol | 6 个方法，前端照着实现 `ApiClient` |
| `StatusDTO` 等 11 个 DTO | 字段形状写死，`contract_check` 21 项双向核对 |
| 三个封闭词表 | `LOG_LEVEL` / `API_ERROR_CODES` / `SETTINGS_SOURCES` |
| `API_CONTRACT_VERSION` | 破坏性变更才 +1 |

**接 UI 时要做的三件事**：

1. **定端口**（别让前端猜）
   - 建议：UI 启动时先读 `data/autologin.log` 第一行拿地址；
     或约定一个固定端口 `8788`（`--api-port`）并让服务**自动拉起** API 进程
   - ⚠ 后者更好：UI 不该负责"启动后端"这件事，那是安装器的职责

2. **状态推送方式**（对应你的"UI 实时显示状态"）
   - 现状：前端轮询 `GET /api/status?deep=0`（<30ms，很轻）
   - 建议：**轮询 + 可见性驱动**（窗口聚焦时立即拉一次，隐藏时降频）
   - 不建议现在上 WebSocket/SSE：① 长连接握手头与 `Origin` 校验的交互要重新审视
     ② 轮询成本已经很低 ③ 少一个协议少一份风险

3. **凭据输入界面**
   - ⚠ **UI 拿不到现有口令**（设计上不可能）。让用户重新输入一次是可以的
     （`--set-password` 走 DPAPI 加密），但**读回**做不到
   - 若要支持"改密码"，需要新增一个**受口令保护的写端点** ——
     **这需要单独做安全评估**，不能顺手加（详见 §7 风险登记）

### 5.2 Domain 层（见 §1.2）

`domain/` 纯逻辑包，Android 复用时整包带走。

### 5.3 Windows Service 层（见 §1.3、§3.1）

装服务 + 验证 FailureActions + **会话 0 断言已补**（`service_unit` S1.5/I1.2，2026-10-02）。
⚠ 顺序已改：先做 0.2a（修计划任务，零密码）让产品可用；只有需求升级到
「未登录也认证」时才做装服务那一步。

### 5.4 Android / 跨平台扩展的现实评估

**实测的 Windows 依赖分布**（14 个文件命中）：

| 依赖 | 文件数 | 跨平台难度 | 说明 |
|---|---|---|---|
| `ctypes` / `WinDLL` | 6 | 🔴 需重写 | `servicectl`（SCM API）、`winservice`、`iface`（IPhlpapi 取网关） |
| `netsh` / `powershell` | 4 | 🔴 需替换 | SSID 查询、命令行核对 |
| `DPAPI` | 1 | 🟡 需换实现 | Android 用 Keystore，iOS 用 Keychain |
| 门户/网络探测 | 2 | 🟢 **可保留** | `urllib` 纯标准库 |
| 业务规则 | — | 🟢 **可保留** | 认证参数、RSA、OCR 流程 |

**结论：跨平台不是"重写"，而是"替换 Infrastructure"**。

```
可保留（80%）：domain/ + portal/ + application/ + api/
需替换（20%）：core/crypto（DPAPI→Keystore）
              network/iface（netsh→WifiManager）
              service/*（SCM→JobScheduler/WorkManager）
              core/constants（路径→Android 的 app data dir）
```

**建议的抽象点**（现在就做，成本低；将来不做也不亏）：

```python
# core/platform.py —— 平台能力接口（纯声明 + 工厂）
class Platform(Protocol):
    def config_dir(self) -> Path: ...
    def encrypt_secret(self, plain: bytes) -> bytes: ...
    def current_ssid(self) -> str: ...
    def default_gateway(self) -> str: ...
    def register_autostart(self) -> bool: ...
    def network_identity(self) -> tuple: ...
```

Windows 与 Android 各一个实现，`Settings` 与 `status_manager` 依赖接口而非平台函数。

⚠ **但不要现在就做 Android 实现**。理由：
本产品是"校园网自动登录"，而**目标校园网用的是 Windows + 门户 AILK**。
Android 上要么手机连 WiFi 后用同样的门户协议（可行），
要么根本不需要（很多 Android 应用自己带 VPN/认证 SDK）。
**先在 Windows 上把产品做完整，抽象点留着，Android 实现等有真实需求再做。**

---

## 六、分阶段路线图

### 阶段 0：把产品"能交付"（1-2 天）

| # | 事项 | 为什么第一 | 状态 |
|---|---|---|---|
| 0.1 | **连回校园网跑一次真实验收**（含 `--live-verify` 模式） | 🔴 六次改造后认证主链路从未真验 —— **最大风险** | ✅ **2026-10-02 22:47 守望自动跑通**（`login_count` 11→12，见 `evidence/live-auth-2026-10-02.md`） |
| 0.2a | **重跑 `scripts\安装.bat`** 修正计划任务指向 | 🔴 现在开机不认证（任务指着已删的 `<root>\autologin.py`） | ⏳ **待用户双击**（`schtasks.exe` 被本机安全策略黑名单，AI 侧改不了） |
| 0.2b | （可选）装 Windows 服务 | 仅当需要「**没登录**也认证」时 | ⏸ 仅在需求升级时做；要账户登录密码，空密码账户走不通 |
| 0.3 | 验证 `FailureActions` 写进 SCM（3 次/24h） | 崩溃恢复的代码从未执行过（用例已补齐） | ⏸ 依赖 0.2b |
| 0.4 | 修 `watch.pid` 残留（现状：会污染状态页） | 影响 UI 首次显示 | ✅ 2026-10-02 完成 |

**阶段 0 完成后产品才"能用"**。UI 之前必须做。

⚠ **0.2a 才是默认该做的那件**（2026-10-02 按需求重排）。原表把"装 Windows 服务"
列为 0.2，会把人引到"要向我要登录密码"的岔路上 —— 而默认需求
（「用户登录后开始认证」）用计划任务就够，且**不需要任何密码**、空密码账户也能用。
详见 §1.3 的三方案对照表。

### 阶段 1：Domain 层提炼（2-3 天）

- ✅ **抽 `domain/{policy,backoff,guard,results}.py`**（纯搬移 + 门禁）
  —— 2026-10-02 完成。旧位置（`core/constants.py` / `core/campus.py` /
  `portal/login.py` / `database/store.py`）保留**再导出**，调用点零改动；
  新增门禁 `domain_is_pure`（白名单只有标准库 `re`）+ `domain_modules_present`
  防"真空通过"。`domain` 已登记进三处清单（`static_audit.PKG_DIRS` /
  `sandbox_util.COPY_TREES` / `autologin._PROJECT_PKGS`）。
  详见 `history/domain-layer-extraction.md`。
- ✅ 补 §4.2 的三条零覆盖用例（FailureActions / 会话 0 / 守望异常不退出）
  —— 2026-10-02 完成，service_unit 50 → 62 项（S1.5 + I1.1~I2.5 + W2.1/W2.2），
  三条都做了变异验证（改坏生产代码即转红）。
- ✅ 补 `config.json.bak` 恢复路径用例 —— 2026-10-02 完成，
  db_unit 54 → 62 项（E1.0~E1.7），含"半截 JSON 回退"「回退只读」「优先级不许调换」
  「两个都坏走 SQLite」；同样做了两条变异验证。

### 阶段 2：Flutter UI 接入（1-2 周，主要在 Dart 侧）

- 实现 `ApiClient`（照 `ApiContract`）
- 端口发现机制（建议由安装器拉起 API，UI 只管连）
- 状态页 / 日志页 / 设置页 / 关于页
- **轮询 + 可见性驱动**的刷新策略

### 阶段 3：稳定性收尾（3-5 天）

- 定位 R2（守望写盘异常逃逸）—— 跨轮次异常的**用例**已补（W2.1/W2.2），
  但"那两次写盘被拒"的**具体触发点**仍未定位
- **认证耗时优化：✅ 已落地（2026-10-02）**
  `check_online()` 从「三个地址**串行**试、各等满 `PROBE_TIMEOUT=6` 秒」改为
  **三探针并发 + 分级 deadline 收口**。实测（同一 `http()` 层、真实网络）：

  | 场景 | Before | After |
  |---|---|---|
  | 在线（204 立即命中） | 0.133 s | **0.110 s** |
  | **未认证（三地址全黑洞）** | **18.02 s** | **1.204 s** |
  | 半通（弱证据 + 黑洞） | 6.1 s+ | **3.001 s** |
  | DNS 全部解析失败 | ~0.2 s | **0.069 s** |

  收口分两级：`PROBE_FAST_DEADLINE=1.2`（强证据/门户证据窗口；一个真实响应都没有
  就在此收口）/ `PROBE_TOTAL_DEADLINE=3.0`（已拿到弱证据时才等满）。
  **判定语义一字未改**（仍只有 200/204 算在线）—— 刻意不放宽，因为放宽会导致
  **静默漏认证**。原计划的"先建基线再改"这一步也真的做了（见证据文件）。
  证据与实现细节：`evidence/probe-timing-2026-10-02.md`。
- 心跳看门狗 + UI 提示（与"实时状态"合流）
- 看门狗：守望 `stale` 时 UI 提示并提供"重启守望"

### 阶段 4：跨平台抽象（按需，**不承诺时间**）

- `core/platform.py` 接口抽出（成本低，先做）
- Android 实现：等有真实需求

---

## 七、风险登记

| 级别 | 风险 | 影响 | 缓解 |
|---|---|---|---|
| **P0** | 开机不自动认证（计划任务指向已删文件） | **产品不可用** | 阶段 **0.2a** 重跑 `scripts\安装.bat`（零密码、双击即修） |
| ~~**P0**~~ | ~~认证主链路六次改造后从未真验~~ | **已解除** | ✅ 2026-10-02 22:47 守望自动跑通，`login_count` 11→12 |
| ~~R3~~ | ~~「确认未认证」的探测最坏 3×6=18 秒（三地址串行 + 各 6 秒超时）~~ | **已解除** | ✅ 2026-10-02 改为并发 + deadline，实测 18.02 s → **1.204 s** |
| ~~R3~~ | ~~守望心跳周期与卡死阈值**余量为负**（心跳按轮数≈31 s、阈值按墙钟 30 s）~~ | **已解除** | ✅ 2026-10-03 心跳改墙钟每 15 s + 阈值提到 `max(6×interval, 60)`，实测余量 −1 → **+40 s** |
| R2 | 守望跨轮次异常逃逸（实测两次） | 静默失去自动认证 | 用例已补（W2.1/W2.2 变异验证通过）；服务 FailureActions 仍需装服务才生效 |
| R2 | 崩溃恢复代码从未在本机执行 | "以为有" | 阶段 0.3 验证 |
| R2 | 计划任务与服务抢 `WATCH_MUTEX` | 装服务后若忘注销计划任务，必有一个静默退出 | 安装脚本已内置注销，**装完要验证** |
| R3 | `watch.pid` 残留污染状态页 | UI 首屏显示错 | 阶段 0.4 |
| R3 | API 无认证 | 同机任意进程可调 | 写进文档；若要远程必须先加认证 |
| R3 | 契约只核到二级键 | 三级结构漂移不会报红 | 真出现三层时扩 `STATUS_DTO_PATHS` |
| R3 | `entries[]` 无分页 | 日志量大时响应体很大 | 需要时设计游标协议 |
| R3 | `settings` 无写入口 | 用户改配置要手敲 JSON | 加写端点前**先做安全评估** |

---

## 八、与"商业软件标准"的差距（诚实清单）

**已达标**：

- ✅ 分层边界清晰且**有 7 条机器门禁**（不是靠约定）
- ✅ **零模块级 import 环**
- ✅ 存储层写路径单一真源、坏库自愈、异常降级
- ✅ 凭据 DPAPI 加密 + 原子写 + 双向清除自检 + 备份无明文
- ✅ API 只绑回环 + 跨站拒绝 + 凭据零外传
- ✅ 日志双层脱敏（兜底 + 门禁）
- ✅ 崩溃恢复配置已实现（3 次/24h）
- ✅ 11 套件 / 387 项断言 / 34 分钟内跑完
- ✅ 契约双向核对且**已实测注入漂移证明有效**

**差三样**：

| 差距 | 现状 | 达标要做什么 |
|---|---|---|
| **1. 产品可交付性** | 开机不认证、认证主链路未真验 | **阶段 0**（1-2 天） |
| ~~**2. 关键路径的验收覆盖**~~ | ✅ **已达标（2026-10-02）** | 阶段 1 已补 3 条用例（+ `config.json.bak` 恢复路径），全部做过变异验证 |
| ~~**3. Domain 层缺失**~~ | ✅ **已达标（2026-10-02）** | 阶段 1 已抽 `domain/` 四模块 + `domain_is_pure` 门禁 |

**"长期维护"的额外准备**（建议但不阻塞）：

- 每次改动的回归成本已可接受（34 分钟），但**新增一个包要登记三处**
  （`static_audit.PKG_DIRS` / `sandbox_util.COPY_TREES` / `_PROJECT_PKGS`）——
  这条已经踩坑三次，建议加门禁或写进 `CONTRIBUTING`
- 378 个未使用 import 建议清理（见代码质量报告 P0）——
  它实际放大了属性广播的噪音面

---

## 附：本文所有实测数字的来源

| 结论 | 怎么测的 |
|---|---|
| 开机自启失效 | 真跑 `autostart_status()`，返回 JSON 见 §1.3 原文 |
| 计划任务存在但目标缺失 | `ls C:\Windows\System32\Tasks\CampusNet-AutoLogin`（3510 字节）+ XML 解析 |
| 凭据无明文 | 读 `data/config.json` 实际内容（值已脱敏） |
| DPAPI 双作用域 | 读 `core/crypto.py::_dpapi` / `dpapi_protect_machine` |
| 崩溃恢复已实现 | 定位 `service/servicectl.py:552-555` 的 `ChangeServiceConfig2W` |
| 认证未真验 | 读 `evidence/readonly-probe.txt` 原文（"当前不在校园网"） |
| 覆盖统计 | AST 扫 harness 源码对各模块顶层符号的引用（静态下界） |
| 崩溃恢复零覆盖 | 在 11 个 harness 源码里搜 `SERVICE_FAILURE_ACTIONS` / `SC_ACTION_RESTART`，**零命中** |
| Windows 依赖分布 | Grep 扫 `WinDLL|windll|CryptProtectData|netsh|powershell|advapi32|kernel32`，14 文件命中 |

**复现**：
```bat
.venv\Scripts\python.exe -B -c "import sys;sys.path.insert(0,'src');from service.servicectl import autostart_status;print(autostart_status())"
.venv\Scripts\python.exe -B "%TEMP%\ca-review\q5_coverage.py"
```
