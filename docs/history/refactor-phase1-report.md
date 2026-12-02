> ⚠️ **历史档案（2026-10-03 归档）**：本文记录的是**写成当日**的状态与决策，**不再维护**，后续代码已多次变更。
> 现行文档与完整索引见 [`docs/README.md`](../README.md)。
> 文中若出现 `ui.py`、`验收证据/harness/`、`src/ui_contract.py` 等路径，属搬移前的旧布局。

# Phase 1 重构报告 — 新增 Application 层（2026-10-02）

> 目标：隔离 CLI、Watch、UI 与底层实现；消灭"业务逻辑分散"。
> 铁律：不破坏现有功能 / 不大规模重写 / 旧 API 全保留 / 测试全绿。
> 结果：**达成** —— `gate.py --full` **9/9 全绿**，B6.x 登录场景用例**零改动**通过。
> 基线：动刀前分析见 `docs/architecture-analysis-current.md`；git 提交于本报告当日。

---

## 1. 迁移前的调用关系（问题实证）

| 问题 | 证据 | 危害 |
|---|---|---|
| 登录编排住在 CLI 层 | `cli/main.py:316-498`（护栏→凭据→等网→提交→收尾共 183 行） | UI/serve 接入将诞生第三个调 main() 的客户端 |
| service→cli 隐藏反向边 | `service/watch.py:180` 函数内 `from cli.main import main` | 分层倒挂；main() 任何演进直接打到守望 |
| portal 反向写持久层 | `portal/login.py` 模块级 import `database.store` | 协议层兼职记账 |
| watch 直接处理业务 | watch.py 609 行里混着判定矩阵/阶段机/体检触发/基准结算 | 常驻骨架与业务策略无法独立演进 |
| 状态取数住在 CLI | `cli/status.py` 实现+真相表混在入口层 | 未来 UI 无处可调 |

## 2. 变更清单

### 2.1 新增 `src/application/`（883 行）

| 模块 | 行数 | 对外 API | 迁入内容（来源） |
|---|---|---|---|
| `login_manager.py` | 256 | **仅** `login()` / `ensure_login()` | main() 登录段逐字移植（护栏/凭据/退避/等网/复查/互斥/提交/收尾）；自带 `sweep_stale_tmp()+ensure_ready()` 自举（worker/serve 不再经 main） |
| `watch_manager.py` | 350 | `run_watch_loop`（+迁移名单再导出） | `watch_should_login` 判定矩阵、`_watch_phase`/`_log_phase` 阶段机、`_watch_settle_ip` 基准结算（§31）、`_PHASE_BY_RESULT`、`_login_worker_thread` 线程缝、`_LoginWorker`（`_run` 改呼 `ensure_login()`）、`run_watch_loop`（原循环体逐字移植） |
| `status_manager.py` | 264 | `collect_status`/`render_status_text`/`status_health`/`STATUS_ITEMS`/`WIFI_TEXT` | cli/status.py 实现整体迁入 |

`__init__.py` 仅 docstring（13 行），导入顺序由门面显式控制。

### 2.2 旧文件 → 兼容包装（未删除任何函数）

| 文件 | 变化 | 行数 |
|---|---|---|
| `cli/main.py` | 登录段 → `return ensure_login(conf, force, src)`；`--check` 留在入口；导入区精简（17 项迁出经核查零残留） | 518 → **333** |
| `service/watch.py` | do_watch = 单实例 + pid 原子抢占 + 委托 `run_watch_loop` + finally 摘 pid；迁移名单**兼容再导出**（`from application.watch_manager import parse_ts, …`），门面 `from service.watch import …` 一行未改 | 609 → **326** |
| `cli/status.py` | 纯再导出（20 行）；`--status` 分支、契约核对零改动 | 272 → **20** |

### 2.3 配套（不改行为，只为让新层"被看见、被打桩、被打包"）

- **门面** `_PROJECT_PKGS` 注册 `application` + 再导出 `ensure_login/login/run_watch_loop`
  —— 广播打桩语义自动覆盖新模块（`A.xxx = 桩` 写进一切拥有该名字的项目模块）。
- **sandbox_util** `COPY_TREES` 收 `application`（否则沙箱缺包、全部套件即挂）。
- **打包服务.bat** `--hidden-import` 补 application 三模块。
- **static_audit**：① 新增 `application_no_presentation_import` 断言（编排层永不依赖
  cli/ui，AST 级检查）；② `account_masked_at_log_points` 扫描面扩到 login_manager
  （"账号 %s" 日志点随迁，脱敏覆盖不出现盲区）。

## 3. 关键裁定（为什么这样做）

1. **逐字移植，不是重写**：登录段与循环体原样搬运 + 调用点替换；行为差异仅一处——
   worker 执行体从 `main([])` 换成 `ensure_login()`（两者对 worker 等价：ensure_login
   自带 sweep/建库自举，且 `--help` 等分支对空 argv 本就不触达）。
2. **打桩兼容是第一约束**：全仓验收靠"门面广播"打桩（`A.check_online = 桩` 写进所有
   拥有该名字的模块）。因此 application 三模块对下层函数**一律模块级 import** ——
   迁移后 `A.` 桩自动可达，B6.x（15 个登录场景）**一行未改**全部通过，这是本次
   重构最重要的验证信号。
3. **观测缝随实现走**：以 `A.main` 为观测点的守望用例（W4/W6/W7/W9/W11/W13/
   W14/W15/W17/W18 + health_unit A 组 + service_unit W1.x）把计数桩换到
   `A.ensure_login`，断言语义不变（触发次数/原因措辞全保留）；其中 service_unit
   的桩从"直接改 W 模块属性"升级为"门面广播"（业务名字的实现已不在 service.watch）。
4. **status_manager 是 application 层唯一允许 import service 的模块**（用户规格：
   状态查询要聚合 service 段）。方向单向无环（service.watch → application.watch_manager
   → …，无人回头 import status_manager），由 static_audit 新断言长期看守。
   ⚠ 教训：曾把 service 取数写成函数内延迟导入——桩打在模块 `__dict__` 上够不着
   调用时的新鲜导入，S4 组立刻失败；改为模块级导入后语义与全仓一致。
5. **不做的事**：不合并双存储、不拆 servicectl、不引入框架（对照分析报告 S6——
   收益不成比例，违背"不增加无意义代码"）。

## 4. 验证证据

- **冒烟**：门面 12 个关键再导出 ✓；`cli.status.collect_status is status_manager.collect_status`
  ✓；`service.watch.parse_ts is 门面.parse_ts`（兼容再导出同一对象）✓；
  `watch_should_login.__module__ == 'application.watch_manager'` ✓；
  `--status --no-probe` / `--help` rc 正常 ✓。
- **回归**：`gate.py --full` **9/9**：unit_core **80/80**（含 B6.1-B6.26 登录全场景、
  B6.18 探测计数、B6.25/26 D9 兜底）· watch_unit **22/22** · db_unit **41/41** ·
  service_unit **50/50** · health_unit **34/34** · static_audit **12 组**（新增 1 组）·
  readonly_probe 7+2 环境不适用 · status_unit **20/20**（新增 S2.0 兼容包装断言）·
  atomic_repro 通过；生产文件指纹：未解释差异 = 无。
- **边界**：`grep "from cli" src/service src/application` 仅剩 docstring 里的历史说明，
  代码级反向边 = 0。
- 证据文件：`evidence/gate-results.json`（含各套件输出尾部）。

## 5. 修复过程中的两次失败（记录留档）

1. 第一轮 gate 7/9：`watch_unit` 5 败（W9/W11/W15/W17/W18）+ `status_unit` 3 败。
   - watch_unit：还有 7 处观测缝（W9/W11/W13/W14/W15/W17/W18）桩在 `A.main` ——
     逐处换成 `A.ensure_login`（`*a` 签名），W15/W17 的桩同时承担"认证时读 pid
     文件"的观测器，语义原样保留。
   - status_unit：S4 的"打坏"段直接赋值 `CS.*` —— 实现已迁 SM，桩落空。
2. 第二轮 gate 8/9：`status_unit` S4.2/S4.3 仍败 —— `_collect_service` 里的
   **延迟导入**绕过了模块级桩（见裁定 4），改模块级导入后 20/20。
3. 教训：**迁移"打桩可达性"要按"名字住在谁的 `__dict__`"逐点核对**，不能只看
   调用关系。

## 6. 已知限制与后续

- **R2 未动**（守望循环写盘被拒的防线缺口）——不属于本阶段范围，仍是 Phase 2 前置
  建议项（分析报告 §7 顺序不变）。
- UI/serve（Phase 2）：现在有了 `login()/ensure_login()` 这个与表现层无关的入口，
  serve 端点直接暴露它们即可，不会再碰 CLI。
- 行尾提示：本次经编辑工具写入的 8 个 .py 为 LF（git 已归一化提交；bat/vbs 的
  CRLF 红线未触碰，`scripts_crlf_no_bom` 断言通过）。

## 7. 资料来源

- 迁移前后行数：`wc -l`（本文 §2.2）；提交：`git log -1`（本仓库，Phase 1 提交）
- 打桩机制：`src/autologin.py:167-193`（`_PROJECT_PKGS`/`_FacadeModule`）、
  `tests/harness/sandbox_util.py:307-372`（`Stubs.install` 全部走 `A.<name> =`）
- 原登录段/循环体：迁移前 `cli/main.py:316-498`、`service/watch.py:265-404`
  （git 历史可查证逐字对应）
- 验证：`evidence/gate-results.json`（2026-10-02，9/9）
