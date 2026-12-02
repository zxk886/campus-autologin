> ⚠️ **历史档案（2026-10-03 归档）**：本文记录的是**写成当日**的状态与决策，**不再维护**，后续代码已多次变更。
> 现行文档与完整索引见 [`docs/README.md`](../README.md)。
> 文中若出现 `ui.py`、`验收证据/harness/`、`src/ui_contract.py` 等路径，属搬移前的旧布局。

# 代码质量审查报告

> 日期：2026-10-02
> 范围：`src/` 全 46 个 `.py`（9567 行 / 含 `__init__` 与 `__pycache__` 外的全部文件），重点 `service/` `cli/` `database/`
> 方法：AST 实测（import 图 / 归一化 token 比对 / 控制流与全局状态扫描），
> **不使用主观判断代替数据**。四个分析脚本跑在系统临时目录，未进项目。
> 结论口径：🔴 建议本轮处理 · 🟡 建议排期 · 🟢 记录即可 · ✅ 已达标
>
> **本报告只提方案，未修改任何代码。**

---

## 摘要

| # | 维度 | 结论 | 最该处理的一件事 |
|---|---|---|---|
| 1 | 循环依赖 | 🟡 **1 处真实环**，被延迟导入掩盖 | `database/purge.py` 反向依赖 `service` |
| 2 | 大文件 | 🟡 **3 个 >500 行**；另有 3 个单函数 >120 行 | `servicectl.py` 831 行（5 类职责） |
| 3 | 重复代码 | 🔴 **378 个未使用 import**、221 行复制样板 | 删未使用 import（零风险、立刻见效） |
| 4 | 隐式依赖 | 🟡 22 处函数内 import、2 处 `sys.path` 突变 | `sys.path.insert` 在库代码里 |
| 5 | 全局变量 | 🟡 103 处模块级非常量、4 处 `global` | `core/constants` 的路径常量可变 |

**总体判断：分层架构本身是健康的**（无模块级真环、依赖方向单调、9 个包边界清晰），
问题集中在**重构遗留的机械产物**与**少数几个"God 模块"**上，
不是需要推倒重来的结构性问题。

按投入产出比，**第 3 项（删未使用 import）是唯一"零风险、立即见效"的动作**：
378 个 import、约 220 行，删完不影响任何行为，且能顺带让 IDE 的跳转与"查找引用"变准。

---

## 1. 循环依赖

### 1.1 实测结果

**包级依赖矩阵**（只算模块级 import，函数内延迟导入单列）：

```
core           （无）
network        core
database       core、network
portal         core、database、network
service        application、core、database
application    core、database、network、portal、service
api            application、core
cli            application、core、database、network、portal、service
ui             （无）
```

**模块级 import 环：✅ 无。** 这很重要 —— 意味着任何模块都能被单独 import，
不存在"改一个文件导致另一个 import 失败"的风险。

### 1.2 唯一一处真实环：`database ⇄ service`

```
🔴 service ⇄ database
   service 模块级依赖 database（service/watch.py → database/repository.py）
   但 database 用函数内导入回指 service：
     database/purge.py:64   from service.watch import watch_status
     database/purge.py:71   from service import servicectl as SC
```

**成因**：`purge.running_writers()` 要判断"有没有别的进程正在用凭据"，
于是它去问守望和服务控制模块。这个依赖方向在语义上是**对的**
（"谁在用凭据"确实只有 service 层知道），但它让 `database` 不再是纯下层。

**为什么现在没炸**：`purge` 只在 `--purge-credentials` 与卸载链路里用，
而那两条路径都是 CLI 后期才导入的，环被推迟到运行时。
**风险**：将来若有人在模块级 import `database.purge`，立刻 ImportError。

#### 方案（三选一，推荐 A）

**A. 上提依赖（推荐）**
把"谁在用凭据"抽成 `core/proc.py` 的一个纯函数（如 `running_writers_of(project_root)`），
`service` 与 `database` 都调它 —— 环变成两条单向边，`core` 是共同的下沉点。

- 改动：`core/proc.py` 加一个函数；`purge.py` 改调它；`service` 侧改调它
- 工作量：约 40 行
- 风险：低（纯提取，不改行为）
- 收益：`database` 恢复为纯下层，环彻底消失

**B. `purge` 整体上移到 `application`**
理由是它确实属于"跨层编排"而非"数据访问"。
但会动 `--purge-credentials` 全链路与 3 个验收套件，改动面大。

- 工作量：约 150 行 + 3 个 harness
- 风险：中（要重新核对属性广播的桩）
- 收益：语义最干净，但性价比不如 A

**C. 保持现状，只加注释与门禁**
在 `purge.py` 那两行加注释说明"这是被推迟的环，不要改成模块级 import"，
并给 `static_audit` 加一条断言：禁止 `database/` 出现**模块级** import `service`。

- 工作量：约 15 行
- 风险：极低
- 收益：把"靠人记住"变成"靠机器守住"，但环还在

> **建议**：先做 C（15 分钟，立刻消除"将来某次改动炸掉"的风险），
> 再排 A。不建议 B —— 收益与改动面不成比例。

### 1.3 其他分层观察（✅ 已达标，不建议动）

- `core` 与 `ui` **零内部依赖** —— 基础层与契约层是干净的叶子
- `api` 只依赖 `application` + `core` —— Phase 4 的红线守住了
- `application → service` 是**唯一**的反向边（`status_manager` 取守望/自启状态），
  已有门禁 `application_no_presentation_import` 守着

---

## 2. 大文件（>500 行）

### 2.1 实测清单

```
🔴 ui/contract.py            1115 行   27 函数   （纯声明，不含实现）
🔴 service/servicectl.py      831 行   22 函数   最长 install() 127 行
🔴 database/sqlite_store.py   588 行   17 函数   最长 load_state_db() 58 行
🟡 core/settings.py           465 行   30 函数
🟡 service/winservice.py      429 行   15 函数
🟡 cli/main.py                425 行    9 函数   最长 main() 124 行
🟡 database/store.py          415 行   17 函数
```

全仓 35 个**业务模块**（不含 `__init__.py` 与门面/自检）合计约 9.4k 行；
>500 行的 3 个文件合计 2531 行（**26.4%**）。

### 2.2 分类：不是所有"大文件"都是问题

| 文件 | 判定 | 理由 |
|---|---|---|
| `ui/contract.py` 1115 | 🟢 **不算问题** | 纯声明（dataclass + 字面量 + 表），每个字段都带解释它的 docstring。**拆开反而更糟** —— 契约的价值就在于一处可查 |
| `database/sqlite_store.py` 588 | 🟡 轻度 | 17 个函数、最长 58 行，**结构其实很干净**。偏大只是因为 SQL 建表语句占了 30 行。降到 500 以下意义不大 |
| `service/servicectl.py` 831 | 🔴 **真问题** | 见下 |

### 2.3 `service/servicectl.py` 831 行 —— 5 类职责挤在一个模块

实测它的顶层函数有 20 个，分属五个明显不同的关注点：

| 职责 | 函数 | 行数估计 |
|---|---|---|
| SCM 句柄与 ctypes 声明 | `_open_scm` `_open_service` `is_admin` … | ~150 |
| 状态查询 | `status` `task_status` `autostart_status` | ~120 |
| 凭据迁移 | `migrate_credential_to_machine_scope` `drop_machine_scope_credential` | ~70 |
| 计划任务 | `_try_remove_task` `_task_script_target` | ~60 |
| 启停与安装 | `install` `uninstall` `start` `stop` `restart` | ~380 |

**`install()` 单函数 127 行**是全仓第二长。它把
「配置闸门 → 管理员检查 → 已存在检查 → 二进制解析 → 账户模式分支 →
密码获取 → 任务注销 → CreateServiceW → 启动 → 回滚」十件事串在一个函数里，
中间有 6 个提前 return 和 3 层嵌套。

#### 方案

**第一步（低风险，先做）：`install()` 拆成 4 个私有小函数**
不动任何逻辑，只把四个自然段抽出来：

```
install()
  ├─ _check_install_allowed()      # service.enabled 闸门 + is_admin
  ├─ _resolve_install_binary()     # binary/resolve_binary + 存在性检查
  ├─ _resolve_account()            # --account 分支 + 密码获取
  └─ _do_create_service()          # CreateServiceW + StartService
```

- 工作量：约 100 行（纯搬移 + 现有注释跟着走）
- 风险：低（`service_unit` 有 50 项用例兜底，且 `binary` 测试缝会验证全链路）
- 收益：127 行 → 约 35 行，可读性质变

**第二步：按职责拆模块（可选）**
`servicectl.py` → 三个：
- `service/scm.py`（SCM/ctypes 声明，~200 行）
- `service/autostart.py`（状态查询 + 计划任务，~180 行）
- `service/servicectl.py`（只剩启停安装，~400 行）

- 工作量：约 200 行搬移 + 门禁要加"拆出的模块也归 service 包"
- 风险：中（`static_audit` 的 `no_env_read_outside_settings` 等门禁要跟着核对）
- 收益：**建议先不做** —— 第一步做完，831 行降到约 700，
  已经不再是"读不进"的级别。拆模块的收益不如拆函数。

### 2.4 另外三个超长单函数（跨文件）

| 函数 | 行数 | 位置 | 判定 |
|---|---|---|---|
| `ensure_login()` | **191** | `application/login_manager.py` | 🔴 全仓最长 |
| `run_watch_loop()` | 143 | `application/watch_manager.py` | 🟡 |
| `main()` | 124 | `cli/main.py` | 🟢 参数分派，可接受 |

**`ensure_login()` 191 行实测骨架**（12 个顶层分支）：

```
自举（sweep_stale_tmp + ensure_ready）
→ 校园网护栏（SSID 判定）
→ 已在线短路
→ 凭据检查
→ 失败退避检查
→ 等网络参数（while 循环，最多 90 秒）
→ 未知网络不猜
→ 离线复查（指数退避）
→ 全局互斥（LOGIN_MUTEX）
→ 认证重试（3 次 + 换网核对）
→ 收尾（takeover/stuck/失败三分类）
```

**判定：🟡 不建议拆，但建议加"阶段"注释与看门狗。**

理由：这个函数长但**线性、无深嵌套**，每一段都有明确的注释与独立的早退出口。
拆成 6 个函数会引入"这 6 个之间要传 8 个参数"的新问题 —— 那比现在更难读。

**但它有一个真实风险**（记忆里记了两次实测事故）：
守望进程曾因"写盘被拒"导致整个进程退出。如果把 `ensure_login` 拆细，
异常边界会变多，**"异常必须被吃掉"这条铁律的覆盖面就更容易漏**。

因此建议：
1. **保持不拆**（现状是对的）
2. 补一条门禁：`ensure_login` 的函数体里**不允许**出现裸 `raise`
   （异常必须走 `finish(...)` 收尾）—— 把"异常不许逃出"变成机器守着的
3. 在函数顶部加一段"阶段清单"注释，与骨架一一对应，方便新人接手

---

## 3. 重复代码

### 3.1 核心发现：378 个未使用 import，221 行复制样板

**这是全仓最实在、且唯一零风险的改进点。**

2026-10-01 分层重构时，工具给**每个模块**都复制了同一份 17 行 stdlib import 样板：

```python
import base64, ctypes, ctypes.wintypes as wt, http.client as _httpclient,
       http.cookiejar as _cookiejar, json, os, random, re, shutil,
       socket, sys, threading, time, urllib.error, urllib.parse, urllib.request
```

13 个模块各带一份，合计 **221 行**，而其中**绝大多数根本用不到**。

| 模块 | 样板行 | 未使用 import |
|---|---|---|
| `autologin.py`（兼容门面） | 17 | **260** |
| `core/proc.py` | 17 | 13 |
| `core/campus.py` | 17 | 13 |
| `portal/probe.py` | 17 | 11 |
| `network/http.py` | 17 | 11 |
| `network/iface.py` | 17 | 10 |
| `core/logio.py` | 17 | 10 |
| `core/crypto.py` | 17 | 10 |
| `database/config.py` | 17 | 9 |
| `core/constants.py` | 17 | 9 |
| `portal/login.py` | 17 | 8 |
| `portal/captcha.py` | 17 | 7 |
| `database/store.py` | 17 | 7 |
| **合计** | **221** | **378** |

> `autologin.py` 那 260 个要**单独对待** —— 它是兼容门面，
> 未使用 import 少一个是**会破坏兼容**的（门面的 `__setattr__` 广播依赖
> 它拥有那些名字）。见方案。

**为什么这是真问题（不是洁癖）**：
1. **378 个名字参与属性广播判定**。`autologin.py::_FacadeModule.__setattr__`
   靠"模块字典里有没有这个名字"决定是否广播。样板 import 让**所有模块**
   都拥有 `json` / `re` / `socket` 等名字 —— 意味着给 `A.json = x` 会
   **写进 30 多个无关模块**。这是纯粹的噪音，还让"打桩为什么没生效"变得难查。
2. **IDE 跳转失效**：满屏 import 让人误以为这个模块依赖那么多东西。
3. **掩盖真依赖**：新增一个 import 时，因为反正已经有 17 行样板，
   人不会去想"这个模块到底该依赖什么"。

#### 方案

**第一步：`autologin.py` 之外的全部清理（零风险，强烈建议）**

对除 `autologin.py` 外的 12 个模块，删掉未使用的 import。判定规则要保守：

- 只删**未使用**的（用 AST 确认名字在文件内零引用）
- **保留** `time` / `os` / `sys` 这类"可能在异常路径上用到"的
- **`winservice.py` 全部保留** —— 它的模块级只有标准库，
  且服务宿主有"必须在 import core 之前做完初始化"的硬约定

- 工作量：约 2 小时（含跑验收）
- 风险：**极低**。改完必须跑完整 `gate.py --full`（11 步）确认 11/11
- 收益：删约 110 行；属性广播的噪音面从"全仓 35 个模块"降到"少数几个"

**第二步：`autologin.py` 单独处理（需谨慎）**

门面的再导出是**有意的**（兼容旧调用方），不能简单删。
建议：
1. 保留 `__all__` 之外**确实被旧脚本/harness 用到**的名字
2. 删掉纯 stdlib 里**确定没有任何调用方**的（逐个 grep 确认）
3. 加一条门禁：门面必须保留 `static_audit.CONTRACT_METHOD_MAP` 与
   `ui/contract.py::Backend` 声明的每个名字（已有部分覆盖，补齐即可）

- 工作量：约 2 小时
- 风险：**中**。删错会让某个旧调用方 AttributeError
- 收益：260 → 估计 30-50

**第三步：防复发（必做）**
给 `static_audit` 加一条 `no_unused_imports`：AST 找出「顶层 import 但文件内零引用」的名字，
报出**清单**。⚠ **不要**做成"有未使用 import 就退出码 1"——
`autologin.py` 这种豁免场景会很难表达。改成**记录 + 排除白名单**，
让新增的样板 import 一眼可见就够了。

### 3.2 业务逻辑重复：✅ 无

实测两条：

- **函数级完全重复**：✅ 无（归一化 token 序列一致的函数：0 对）
- **跨文件高度相似**（Jaccard ≥ 0.72）：✅ 无

逐行重复块只找到 import 样板那 221 行，**没有第二处**。
这说明 Phase 1-5 的重构（尤其是 Phase 1 把登录编排从 `cli/main.py` 提到
`application/`）确实做到了"消除第二份实现"。

> 这条要在报告里写清楚：**没有业务重复不是运气，是前面几层的裁定生效了**
> （repository 网关、application 编排层、settings 唯一中枢）。

---

## 4. 隐式依赖

### 4.1 函数内 import：22 处（模块图上看不见的边）

| 模块 | 处数 | 位置 | 是否合理 |
|---|---|---|---|
| `api.routes` | 4 | `router.py:54-57` `build_routes()` | ✅ **合理**：惰性装配，避免包间循环 |
| `database.config` | 3 | `purge.py:159` / `servicectl.py:403,423` | 🟡 多数是性能考虑 |
| `service` | 2 | `cli/main.py:164` / `purge.py:71` | ⚠ `purge.py:71` 是 §1.2 那处环 |
| `database.repository` | 2 | `cli/main.py:190` / `servicectl.py:783` | ✅ 合理：purge 只在清除时用，模块级导入会拖慢每次启动 |
| `service.watch` | 2 | `purge.py:64` / `winservice.py:185` | ⚠ `purge.py:64` 是 §1.2 的环 |
| `core.logio` | 2 | `servicectl.py:158` / `winservice.py:271` | ✅ 合理：避免循环 |
| 其余 7 个模块各 1 处 | | | ✅ 多为循环规避或启动顺序 |

**判定：🟡 整体健康。** 逐条看下来，**绝大多数函数内 import 有明确且正确的理由**
（循环规避、启动顺序、启动性能）。唯一需要动的是 §1.2 那两处。

⚠ 但有一个**必须保持的纪律**（项目记忆里的铁律）：
> 函数内 import 会让验收桩打不到 —— `A.xxx = 桩` 只写进模块字典里
> 已有该名字的模块。所以**任何要被 harness 打桩的名字必须模块级 import**。

这条目前靠人记。**建议加门禁**：对验收 harness 里出现过的桩名
（`tests/harness/*.py` 里的 `A.<name> = ` / `SM.<name> = `），
检查它在被测模块里是不是模块级绑定 —— 这条能自动挡住"改着改着把桩打丢了"。

### 4.2 `sys.path` 突变：2 处（🟡 值得处理）

```
🟡 service/servicectl.py:40    sys.path.insert(0, …)
🟡 service/winservice.py:171   sys.path.insert(0, …)
```

两处都有**正当且必要**的理由：
- `servicectl.py` 被直接执行时（`python src/service/servicectl.py`），
  `sys.path[0]` 是 `src/service`，import 不到兄弟包
- `winservice.py` 是服务宿主，必须在 import 任何 `core.*` 之前
  把 `--root` 写进 `CAMPUS_AUTOLOGIN_ROOT` 并把 `src` 加进 path

**但库代码里改 `sys.path` 是明确的坏味道** —— 它影响整个进程，
且在被打包成 exe（PyInstaller `--onefile`）时行为可能不同。

#### 方案

把两处收敛到**一个公开函数**，并在 `static_audit` 加门禁：
"`sys.path` 改动只允许出现在这一个函数里"。

```python
# core/bootstrap.py（新建，纯标准库，不 import 任何项目模块）
def ensure_importable(root=None):
    """把 <root>/src 放进 sys.path。**幂等**。"""
```

- 工作量：约 40 行
- 风险：低
- 收益：`sys.path` 改动收敛到**一个可审计的点**；
  顺带解决"exe 打包后行为不同"的排查困难

### 4.3 运行期改 `os.environ`：2 处

```
🟡 core/settings.py:419        os.environ["CAMPUS_AUTOLOGIN_ROOT"] = …
🟡 service/winservice.py:165   os.environ["CAMPUS_AUTOLOGIN_ROOT"] = …
```

两处写的是**同一个变量**、同一个目的（服务宿主在 import core 之前定位 `data/`）。
`settings.set_root_env()` 是 Phase 3 专门为"env 收口"加的封装，
但 `winservice` 仍在直接写 `os.environ` —— 收口**漏了一个调用点**。

**方案**：`winservice.py:165` 改用 `core.settings.set_root_env()`
（但注意：**那一刻 `core.settings` 能不能 import 是关键**）。

实测：`winservice._prepare_paths()` 在 import 任何 `core.*` 之前跑，
此时 import `core.settings` 会触发 `core.constants` 的模块级执行
（它要读 `CAMPUS_AUTOLOGIN_ROOT` 来定 `BASE_DIR`）——
**顺序上形成鸡生蛋**。所以这处**不能**简单改调 `set_root_env`。

- 判定：**保持现状**，但要在 `winservice.py:165` 加注释说明
  "为什么这里绕过 `core.settings.set_root_env`" —— 现在那行只有
  "必须在 import core 之前"一句，读者容易以为是可以统一的重复代码。
- 工作量：5 行注释
- 收益：避免下一个人"顺手统一"导致服务启动失败

### 4.4 `getattr` 动态派发

实测 `static_audit.DYN_DISPATCH_RE` 目前只匹配到 `getattr(self, "X" + …)`
一种形态，**生产代码里没有动态派发**。✅ 无问题。

---

## 5. 全局变量

### 5.1 模块级「非常量」赋值：103 处

绝大多数是**合理的**（`__all__` 列表、正则编译结果、只读映射表），
真正值得关注的是下面几类：

#### A. `core/constants.py` 的路径常量（🔴 重点）

```
core/constants.py:114  BASE_DIR          = os.path.join(…)   [可变]
core/constants.py:117  CONF_PATH         = …                   [可变]
core/constants.py:118  LOG_PATH          = …                   [可变]
core/constants.py:121  SERVICE_LOG_PATH  = …                   [可变]
core/constants.py:122  STATE_PATH        = …                   [可变]
```

**这是全项目的地基，却全是可变的。** 任何模块 `import CONST_PATH` 之后
拿到的是**当时的快照**；而验收网（`sandbox_util.load()`）靠
`A.BASE_DIR = 沙箱` 改它们，于是不同模块看到不同的值 ——
**这正是项目记忆里那条"属性写入广播"存在的根本原因**。

**判定：🟡 保留现状。** 改造成不可变（`frozenset` / 塞进 `__all__` 并重命名）
会**直接破坏全部 11 个验收套件**。这个"缺陷"是验收基础设施的代价，
而且已经被 `_FacadeModule.__setattr__` 系统性解决了。

**建议**：
1. 在 `constants.py` 顶部加一段注释，说明**这些常量故意保持可写**，
   以及为什么（验收沙箱要重定向数据目录）
2. 门禁保持 `static_audit` 现有的"常量必须是 `X = 字面量` 形式"断言

#### B. 真正的跨调用状态：`global` 语句 4 处

| 位置 | 全局变量 | 风险 |
|---|---|---|
| `core/logio.py:39` `set_manual_tag()` | `MANUAL_TAG` | 🟢 低：进程级日志标签，UI 用完要复位 |
| `core/settings.py:369` `_instance()` | `SETTINGS` | 🟡 中：配置单例的惰性初始化 |
| `portal/captcha.py:207` `ocr_captcha()` | `_ocr_engine`, `_ocr_failed_at` | 🟡 中：**跨调用累积**，含失败时间戳 |

`portal/captcha.py` 那两处最值得看：OCR 引擎是**懒加载并缓存**的，
`_ocr_failed_at` 记失败时刻用于冷却判定。这类"用模块级变量记住上次结果"
的写法在多线程下有隐患（两个线程同时初始化引擎会起两个进程）。

**方案**（可选，属优化不是修 bug）：

- `_ocr_engine` 的初始化加锁 + 双检（`_OCR_INIT_LOCK`）
- 或者改成一个 `_OcrCache` 小类，把状态收进实例
- 工作量：约 30 行
- 风险：中（OCR 是 P0 链路，出错就是"验证码功能整体失效"）
- 收益：消除理论上的竞态。**除非实测到"偶发 OCR 引擎起两个"否则不建议动**

#### C. 单例与句柄（🟢 可接受）

```
database/repository.py:325   REPO = StateRepository()
network/health.py:118         _DNS_GUARD = Lock()
network/http.py:44            _OPENER_LOCK = Lock()
service/servicectl.py:83      _adv = WinDLL("advapi32")
service/servicectl.py:142     _k32 = WinDLL("kernel32")
service/winservice.py:124     _HANDLER_EX = WINFUNCTYPE(…)
```

这些是**进程级单例**（数据网关、线程锁、Windows DLL 句柄、ctypes 函数原型）。
它们不可变（绑好就不换），且都有对应的资源管理约定。

**判定：✅ 商业软件里这是标准做法**（`logging` 也有 `mainLogger` 之类的模块级单例）。
建议在每个单例旁加一行注释说明「初始化时机 + 线程安全性 + 谁负责关闭」，
让接手的人不必反推。

#### D. 门面的 `__setattr__` 广播（🟡 但已解决）

`autologin.py::_FacadeModule.__setattr__` 是最特殊的"隐式依赖"：
它让 `A.xxx = v` 写进**所有拥有 xxx 名字的模块**。

- **收益**：96+ 验收用例靠它打桩，是当前验收体系的地基
- **代价**：任何模块多一个同名 import，广播面就大一分（§3.1 那个 378 未使用 import
  正是代价的具体表现）

**方案**：
1. 短期：§3.1 的 import 清理会把广播面显著缩小
2. 长期（**不建议现在做**）：改用显式补丁接口
   `patch("CONF_PATH", v)`，删掉整个 `_FacadeModule`
   —— 但要改 11 个 harness 里几百处打桩点，工作量以周计，
   且**收益仅是"代码更规范"**。项目记忆里写得很清楚：
   「移除条件：验收网改用显式补丁接口之后」—— 那个条件还没到。

---

## 6. 汇总：按投入产出排序的方案清单

| 优先 | 方案 | 工作量 | 风险 | 收益 |
|---|---|---|---|---|
| **P0** | 删 12 个模块的未使用 import（约 110 行） | 2h | 极低 | 属性广播噪音面大减 · 约 110 行 |
| **P0** | 加 `no_unused_imports` 门禁（**记录式，不阻断**） | 30min | 无 | 防复发 |
| **P1** | `purge.py` 两处函数内 import 加注释 + 门禁禁止 `database/` 模块级 import `service` | 15min | 极低 | 消除"将来炸掉"的风险 |
| **P1** | `servicectl.install()` 拆成 4 个私有函数 | 100行 | 低 | 127 行 → 35 行 |
| **P2** | `sys.path` 改动收敛到 `core/bootstrap.py` + 门禁 | 40行 | 低 | 收敛到可审计的一个点 |
| **P2** | `autologin.py` 逐个确认后删未使用 import | 2h | 中 | 260 → ~40 |
| **P2** | 加"桩名必须模块级 import"门禁 | 1h | 低 | 自动挡住"桩打丢" |
| **P3** | `ensure_login` 加"阶段清单"注释 + 禁裸 `raise` 门禁 | 40行 | 低 | 强化已有铁律 |
| **P3** | `constants.py` 路径常量加"故意可写"注释 | 20行 | 无 | 免得下一个人"修"掉它 |
| **P3** | `winservice.py:165` 加"为何绕过 set_root_env"注释 | 5行 | 无 | 防"顺手统一"事故 |
| **P4** | `purge` 依赖上提到 `core/proc.py`（消除环本体） | 40行 | 低 | 分层彻底干净 |
| **P4** | `servicectl` 按职责拆 3 个模块 | 200行 | 中 | **建议先不做**（拆函数已够） |
| **P4** | OCR 引擎初始化加锁 | 30行 | 中 | **建议先不做**（无实测证据） |

### 明确**不建议**做的（避免常见的"质量洁癖"陷阱）

| 方案 | 为什么不建议 |
|---|---|
| 拆 `ui/contract.py`（1115 行） | 纯声明文件，**每个字段都有解释它的 docstring**。拆开让契约分散，正是要避免的 |
| 拆 `ensure_login()`（191 行） | 线性无深嵌套，拆完要传 8 个参数。**且异常边界变多会削弱"异常不许逃出"的防线**（记忆里有两次实测事故） |
| 降低 `sqlite_store.py`（588 行） | 17 个函数、最长 58 行，结构干净。30 行是 SQL 建表语句，拆它没有收益 |
| 删除门面的 `__setattr__` 广播 | 要改 11 个 harness 几百处打桩点，工作量以周计，收益仅"更规范" |
| 给未使用 import 做"阻断式"门禁 | 门面的存在让这条无法良表达；改成"记录式"才有可操作性 |

---

## 7. 与"商业软件维护标准"的差距

诚实地说，本项目在几个维度**已经达标或超过**：

- ✅ 分层边界清晰且**有机器守卫**（7 条分层门禁，不是靠约定）
- ✅ **零模块级 import 环**（实测）
- ✅ 零业务逻辑重复（实测）
- ✅ 验收体系完整（11 套件 / 387 项断言 / 34 分钟内跑完）
- ✅ 每个反直觉的设计都写了"为什么"（注释里全是实测踩坑的记录）

距"商业标准"主要差三样，按重要性：

1. **工具强制 vs 靠人记**。不少约定（`X = 字面量` 形状、模块级 import 才能打桩、
   `sys.path` 只在两处）目前靠注释提醒。建议**逐条转成门禁断言** ——
   本报告 §6 的 P0/P1/P2 里有 4 条都是这个性质，改动极小。

2. **超大模块的拆分**。`servicectl.py` 831 行在商业项目里通常会触发
   lint 规则（`max-module-lines`）。P1 的 `install()` 拆分是性价比最高的一步。

3. **死代码清理的历史债**。378 个未使用 import 不只是难看 ——
   它实际放大了属性广播的噪音面（§3.1），**是会影响验收正确性的**，
   只是目前没暴露。

---

## 附：审查方法与可复现性

四个脚本跑在 `%TEMP%\ca-review\`，**不进项目**（不进版本库、不被 gate 扫到）：

| 脚本 | 查什么 | 关键手法 |
|---|---|---|
| `q1_deps_size.py` | 循环依赖 + 大文件 | AST 遍历区分**模块级 vs 函数内** import；Tarjan 简化 DFS 找回边；`end_lineno` 算最长函数 |
| `q2_dup.py` | 重复代码 | 归一化 token（字面量→`C`、去 docstring）+ 22-token 滑窗集合求交；另做逐行块比对 |
| `q3_imports.py` | 未使用 import | 顶部样板行计数 + 每个绑定名在文件内的正则出现次数 |
| `q4_implicit.py` | 隐式依赖 + 全局 | `global` 语句 / 模块级赋值分类 / `os.environ` 写 / `sys.path` 变更 / 单例识别 |

> **一个方法论上的提醒**：第一版 `q2_dup.py` 用了 `ast.unparse` 重新构造源码再解析，
> 结果 docstring 被拼成畸形字符串导致 `SyntaxError`。改成**直接对原 AST 取 token**
> 才正确。**"看起来等价"的两个 AST 操作未必等价** —— 这条对将来写验收工具同样适用。

**复现命令**（在项目根）：
```bat
.venv\Scripts\python.exe -B "%TEMP%\ca-review\q1_deps_size.py"
```
