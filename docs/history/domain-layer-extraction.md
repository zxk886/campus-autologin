> ⚠️ **历史档案（2026-10-03 归档）**：本文记录的是**写成当日**的状态与决策，**不再维护**，后续代码已多次变更。
> 现行文档与完整索引见 [`docs/README.md`](../README.md)。
> 文中若出现 `ui.py`、`验收证据/harness/`、`src/ui_contract.py` 等路径，属搬移前的旧布局。

# 阶段 1：`domain/` 纯业务规则层提炼（2026-10-02）

> 对应 `docs/v3-product-architecture.md` §1.2 的「抽 domain/ 包（只做一次，不动逻辑）」
> 与 §六 阶段 1。本文记录**实际做了什么、怎么验的、哪几条是"以为做了其实没做"**。

## 一、为什么做（问题不是"洁癖"，是三件具体的事）

规则原先散在四个**不该有规则**的地方，共同点是"这条规则和一堆 IO 住同一个文件"：

| 规则 | 原住址 | 和谁住在一起（问题） |
|---|---|---|
| 结果词表 / 退出码 | `core/constants.py` | 路径、端口、超时、互斥体名 —— 想确认"一共几种结果"要在一屏 IO 常量里翻 |
| 校园网判定 | `core/campus.py` | `ctypes` / `socket` / `cookiejar` —— 基础层的 IO 依赖 |
| 门户回执判定 | `portal/login.py` | `_submit_login()`（**真发 HTTP**）—— 想单独验规则得先把 HTTP 栈搬进测试 |
| 退避曲线 | `database/store.py` | SQLite 写盘 |

后果是三条具体的：

1. **没有边界强度**。往"纯判定"里加一次 `os.getenv()` 或一次网络探测，
   没有任何东西会拦 —— 靠 code review 自觉，而这个项目已经证明自觉会失效。
2. **搬不动**。v3 文档 §5 规划 Android 端复用同一套判定，但判定和 DPAPI /
   netsvc / SCM 混在一起，整体搬不走，只能二次拆解。
3. **规则没有明确归属**。改一条业务规则，diff 会混进 IO 代码，review 分不清
   "这是业务决策还是实现细节"。

## 二、搬了什么（**纯搬移，逻辑一个字没改**）

```
src/domain/                 ← 零 IO / 零 ctypes / 零网络 / 零项目内依赖
  __init__.py               归属判据 + 硬约束（就是一份写给人看的说明）
  results.py   RC_OK…RC_SKIPPED · RC_TEXT · RESULT_ONLINE…RESULT_SKIPPED
               RESULT_TEXT · RESULT_TO_RC · RESULT_ALWAYS_RECORD
               来源：core/constants.py
  backoff.py   BACKOFF_STEPS · TAKEOVER_BACKOFF · next_backoff()
               OFFLINE_CONFIRM_TRIES/_STEP/_BUDGET
               来源：core/constants.py + database/store.py（函数本体）
  guard.py     CAMPUS_SSID_PREFIXES · CAMPUS_IP_HINTS · CAMPUS_ON/OFF/UNKNOWN
               campus_ssid_state() · campus_ssid_ok() · campus_ip_hint()
               来源：core/constants.py + core/campus.py（函数本体）
  policy.py    extract_msg() · needs_takeover() · DETERMINISTIC_FAIL_HINTS
               （含 _MSG_RE / _TAG_RE / _TAKEOVER_MARKERS）
               来源：portal/login.py + core/constants.py
```

`policy.py` 是本包唯一有 import 的模块（`re`，正则无法避免且本身是纯的）。

## 三、怎么做到"调用点零改动"（可打桩性没丢）

**旧位置全部保留再导出**，不是"删掉重建"：

```python
# core/constants.py（文件上方）
from domain.results import (RC_FAILED, …, RESULT_UNCONFIRMED)
from domain.backoff import (BACKOFF_STEPS, …, TAKEOVER_BACKOFF)
from domain.guard  import (CAMPUS_IP_HINTS, …, CAMPUS_UNKNOWN)
from domain.policy import DETERMINISTIC_FAIL_HINTS
```

这一步是本任务唯一的技术陷阱：验收沙箱的打桩机制（`autologin` 门面的
`_FacadeModule.__setattr__`）判据是「该名字在目标模块的 `__dict__` 里」。
`from domain.x import Y` **同样满足**这个判据（Y 进了 `__dict__`），
所以 `A.RESULT_TEXT = …` / `A.campus_ssid_ok = …` / `A.next_backoff = …`
这些桩一个都没失效 —— 11 套 harness 里所有相关断言**一条都没改**。

若当时写成 `import domain.results as _r` + 属性访问，打桩会静默失效：
桩打不到，用例读的还是真实现，表面全绿。这是本项目历史上已经踩过一次的坑
（见 `portal/login.py` 里关于 `from core import settings as _S` 的注释）。

## 四、新增门禁：`domain_is_pure`（白名单式，和别的门禁不一样）

`static_audit.py` 里已有的四条分层门禁都是**黑名单**（禁越层、禁绕网关、
禁越界读环境变量）—— 它们拦的是"已知的坏方向"。

`domain/` 用的是**白名单**：

```python
DOMAIN_ALLOWED_STDLIB = ("re",)
```

理由：黑名单只能拦已知坏东西，而 `domain/` 的存在意义就是**一条绝对的边界**
（"给同样输入永远给同样输出"）。白名单下，将来任何人往纯规则里加
`import json` / `import time` / `import os` 都会当场红，而不是等 Android 侧
整包搬走时才发现搬不动。

配套加了 `domain_modules_present`：**防"真空通过"** ——
`domain/` 被删光或改名时，`domain_is_pure` 会一个文件都扫不到而恒绿。
两条门禁必须成对，否则删掉整个包反而"验收通过了"。

## 五、新包要登记的**四处**（这条已经踩过三次）

| # | 位置 | 漏了会怎样 |
|---|---|---|
| ① | `tests/harness/sandbox_util.py::COPY_TREES` | 沙箱里 import 不到，**所有**套件在 import 期挂 |
| ② | `tests/harness/static_audit.py::PKG_DIRS` | 该包**不被任何静态门禁覆盖**（Phase 1 漏 `application` 时它一年没被检查过） |
| ③ | `src/autologin.py::_PROJECT_PKGS` | 打桩广播打不到该包，用例"红了看不出为什么" |
| ④ | `scripts/打包服务.bat` 的 `--hidden-import` | 打包出的服务 exe 运行时 import 失败 |

四处都已登记，并在前两处的注释里写明了这张表。

## 六、验收证据

### 全量网关（`gate.py`，2026-10-02 实测）

```
网关小结：11/11 步通过
  unit_core        OK  15.4s  合计 80 项，通过 80，失败 0
  watch_unit       OK   4.1s  合计 29 项，通过 29，失败 0
  db_unit          OK  10.2s  合计 62 项，通过 62，失败 0
  service_unit     OK   5.3s  合计 62 项，通过 62，失败 0
  health_unit      OK   2.7s  合计 34 项，通过 34，失败 0
  static_audit     OK  50.0s  断言 25/25 通过（新增 2 条）
  readonly_probe   OK   5.5s  9 项，通过 7，环境不适用 2；生产文件差异：无
  status_unit      OK   0.7s  20/20
  settings_unit    OK   3.3s  52/52
  live_verify_unit OK   0.7s  23/23
  api_unit         OK   4.2s  53/53
```

**契约核对尤其关键**：`ui/contract.py` 有一份 `RUN_RESULT_TEXT` /
`RESULT_ALWAYS_RECORD` / `RESULT_TO_EXIT` 的**声明副本**，static_audit
逐值核对 36 项 + Phase 5 的 21 项 —— 全部一致。这证明搬移没有改到任何一个
结果词或退出码（否则界面文案与命令行会开始对不上）。

### 反向验证（门禁不是恒真）

| 变异 | 结果 |
|---|---|
| 往 `domain/guard.py` 加 `import os` / `time` / `json` | `domain_is_pure` 红，**并精确报出三行位置**：`domain/guard.py:25 → os \| :26 → time \| :27 → json` |

（顺带发现：若往 `domain/` 里加 `from core.constants import X`，会形成
`core.constants ↔ domain` 的**循环 import**，症状是整个项目 import 失败。
`domain_is_pure` 白名单同时把这类依赖拦在门外，所以这个坑只会出现在"变异测试"里，
不会出现在生产路径上。）

## 七、留给下一步的

- **未做**：378 个未使用 import 还没清（代码质量报告 P0）。本任务刻意**没有**
  顺手清理 `core/campus.py` 顶部那 19 个 stdlib import —— 那是独立变更，
  混进"纯搬移"的 commit 会让 review 分不清"哪些行是移动、哪些行是删除"。
- **未做**：`API 无认证`（R3）与 `settings 无写入口`（R3）仍在风险登记表里。
- **下一步**：阶段 2 接 UI（Flutter），端口发现建议由安装器拉起 API。
- **仍需你本人做**：阶段 0.2 装 Windows 服务（要本机登录密码）、0.3 验
  `FailureActions`。
