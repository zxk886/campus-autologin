> ⚠️ **历史档案（2026-10-03 归档）**：本文记录的是**写成当日**的状态与决策，**不再维护**，后续代码已多次变更。
> 现行文档与完整索引见 [`docs/README.md`](../README.md)。
> 文中若出现 `ui.py`、`验收证据/harness/`、`src/ui_contract.py` 等路径，属搬移前的旧布局。

# 架构分析（当前态）— campus-autologin

> 定位：为"从开发者工具升级为长期维护的桌面 Agent 产品"提供**动刀前的现状基线**。
> 本文档只分析、不改代码；所有结论带证据（文件:行号 或 当日实测命令）。
> 基线：2026-10-02，git `267473c`，gate --full 9/9 绿（evidence/gate-results.json）。

---

## 1. 当前架构图

### 1.1 分层与依赖方向（模块级 import，实测）

```
                    ┌────────────────────────────────────────────┐
   入口（进程形态）  │ scripts/*.bat ×16 │ 计划任务 │ CampusAutoLoginService.exe │
                    └──────────────────────┬─────────────────────┘
                                           ↓ 全部经 src/autologin.py（兼容门面，38 条再导出）
   ┌──────────────────────────────────────────────────────────────────────┐
   │ cli   main.py(518) 命令分发/收尾   status.py(272) 状态汇总            │  ← 顶层
   ├──────────────────────────────────────────────────────────────────────┤
   │ service  watch(609) 守望循环   winservice(425) SCM 宿主   servicectl(811)│
   ├──────────────────────────────────────────────────────────────────────┤
   │ portal   probe(128) 探测   captcha(312) OCR   login(153) 提交          │
   ├──────────────────────────────────────────────────────────────────────┤
   │ network  http(82) 源地址绑定   iface(205) IP/SSID/网关   health(216)   │
   ├──────────────────────────────────────────────────────────────────────┤
   │ database store(414) JSON入口/锁   sqlite_store(515) campus.db          │
   │          config(109) 凭据   purge(172) 凭据清除                        │
   ├──────────────────────────────────────────────────────────────────────┤
   │ core     constants(200)   logio(155)+mask(50)   crypto(116)            │
   │          proc(40)   campus(49)                                        │  ← 零上层依赖
   └──────────────────────────────────────────────────────────────────────┘
   ui/contract.py(520)：纯声明（14 个形状/协议），**零 import**，横切所有层
```

### 1.2 层间 import 矩阵（行依赖列；✓=模块级存在，⟲=仅函数内延迟导入）

| 依赖方 ↓ | core | database | network | portal | service | cli |
|---|---|---|---|---|---|---|
| core | 自包含（仅 constants/mask） | — | — | — | — | — |
| database | ✓ | 内部线性：config→store→sqlite_store；purge→sqlite_store | — | — | — | — |
| network | ✓ | — | 内部：health→http+iface | — | — | — |
| portal | ✓（crypto/constants/logio） | **✓ login→store**（login.py 反向写状态） | ✓ | 内部：login→captcha+probe | — | — |
| service | ✓ | ✓ watch→store/config | ✓ | **✗ 模块级无** | servicectl→winservice | **⟲ watch.py:180 函数内 `from cli.main import main`** |
| cli | ✓ | ✓ | ✓ | ✓ | ✓ | — |

三条**非显性边**（图上看不见、运行时真实存在）：

1. `service/watch.py:180` — `_LoginWorker._run()` 内 `from cli.main import main`：
   守望的认证执行**穿透到 CLI 入口函数**。这是分层重构时打破 service↔cli 循环的
   唯一手段，也是当前最大的结构性债（见 §5 R1）。
2. `service/winservice.py` 模块级**零项目 import**（纯 ctypes + 标准库）——设计使然：
   服务 exe 导入前先把 `--root` 写进 `CAMPUS_AUTOLOGIN_ROOT`，worker 靠
   `default_worker()`（winservice.py:175）延迟加载。
3. `src/autologin.py` 门面的**属性写入广播**（`_FacadeModule.__setattr__`）：
   `A.X = stub` 会广播到所有拥有 X 的项目模块 —— 验收沙箱的打桩语义全靠它。

## 2. 数据流

### 2.1 认证流（核心资产）

```
触发源四路：main() 单次 │ watch IP变化 │ watch 体检 auth-maybe-lost │ (未来 UI/serve)
   → probe.resolve_portal()      重定向抓 wlanuserip/动态参数（probe.py:62）
   → captcha.get_captcha_token() 取码 → OCR 子进程(ddddocr) → 码格式校验（captcha.py:34）
   → crypto.encrypt_password()   RSA PKCS1v15 + 双层 base64（crypto.py:63）
   → login.do_login()            POST /portalLogin.wlan → extract_msg / needs_takeover
   → store.finish()              record_event → save_state → sqlite 镜像（store.py:354→139→sqlite_store.save_state_db）
   → logio.log()                 每行经 mask_text 兜底脱敏（logio.py:38→mask.py:42）
   → 退出码 RESULT_TO_RC（constants）
```

### 2.2 状态流（`--status` / 未来 UI 首屏）

```
cli/status.collect_status(deep)（status.py:214）
  network: health.diagnose() + iface.default_gateway()（纯 ctypes）
  auth:    store.load_state() + probe.portal_state(deep 才发) + captcha.ocr_status()
  service: watch.watch_status() + sqlite_store.db_status() + servicectl.autostart_status()
  → dict{network,auth,service} → render_status_text() / status_health()（只认服务段+OCR）→ rc 0/3
```

### 2.3 服务生命周期流

```
SCM 启动 exe → winservice.main → ServiceHost(会话0) → do_watch(stop_event=Event)
  停止：SCM → stop_event 置位 → 可中断等待 → join 认证 worker → 删 watch.pid → 上报 STOPPED
  崩溃：SCM 恢复动作 10s×3（winservice.py:105 SC_ACTION）
```

### 2.4 凭据流

```
写入：cmd_set_password → crypto.dpapi_protect（用户作用域）→ config.save_conf（config.json + .bak）
服务体系：migrate_credential_to_machine_scope / drop_machine_scope_credential（servicectl.py:380/411）
读取：config.get_credentials → load_conf → dpapi_unprotect（unit_core B2.3 真实密文解密回归）
清除：cmd_purge_credentials → purge.purge_credentials（删 config.json/.bak + 清库 config/events 表）
      → _verify 双读路径自检，残留进 leftover（purge.py:80/157；db_unit D8.1-D8.6）
```

### 2.5 日志流

```
log()/svc_log() → _format_line()（mask_text 每行兜底）→ append autologin.log / service.log
→ >512KB 轮转 .old；手动标记 [手动测试]/[UI手动] 经 set_manual_tag
```

## 3. 调用链（入口 → 函数级）

**C1 单次运行**：`python src/autologin.py` → 门面 → `cli.main._cli()`(main.py:499) → `main(argv)`(main.py:222)：
help → `sweep_stale_tmp()` → `sqlite_store.ensure_ready()`（读操作保持无副作用，建库只在显式入口）→
命令分支（set-password / watch-stop / purge / watch）→ `load_conf` → net-health/status/check 分支 →
校园 SSID 护栏（campus_ssid_state）→ 在线即退 → `get_credentials` → 等网络(WAIT_NET≤90s) →
认证流(§2.1) → `finish()` → rc。

**C2 守望**：`--watch` → `do_watch()`(watch.py:209) → `_single_instance()` 互斥体 +
`_claim_watch_pid()` 原子抢占（双保险，让路不覆盖 pid）→ **后台线程先跑一次 `main([])`**
（保持"开机认证一次"语义，不阻塞巡检）→ 循环{ `net_identity` 采样 → 轮次门槛 + 60s 墙钟下限 →
`diagnose()` → 触发则 `worker.start(why)`；按墙钟每 15 s `update_state(_watch_health(...))` 写心跳 } →
worker 收尾 `_watch_settle_ip`。**认证执行 = watch.py:180 延迟导入 cli.main.main**。

**C3 服务**：C2 全程 + stop_event 优雅停（§2.3）。

**C4 状态查询**：`--status [--no-probe]` → main.py:182 分支 → `collect_status(deep, source_ip)` →
`render_status_text` → `status_health` → rc 0/3。

**C5 凭据清除**：`--purge-credentials [--keep-events] [--stop-first] [--yes]` →
`_ask_purge_confirm`（非 tty 必须显式 --yes，db_unit D8.1）→ `_stop_for_purge`（停守望防写）→
`purge_credentials` → `_verify`。

## 4. 测试覆盖情况

### 4.1 套件 ↔ 模块映射（gate.py --full，9 套件全绿基线）

| 套件（用例数） | 覆盖模块 | 方式 |
|---|---|---|
| unit_core(76) | core 全部（campus/crypto/mask B8.1/logio/proc）、portal 逻辑（needs_takeover B4.4、resolve_portal B4.11）、**端到端登录场景 B6.8/B6.11/B6.13/B6.15/B6.18（全程桩）**、门面语义 | 沙箱 + 门面广播打桩 |
| watch_unit(22) | watch：判定矩阵 W1、互斥体 W3、do_watch 桩观测 W4、健康触发 W6、节流 W7 | 桩 |
| db_unit(34) | store/sqlite_store/config + **purge D8.1-D8.6** | 沙箱（坏库/幂等/降级） |
| service_unit(46) | winservice 状态机（注入 worker）、servicectl 安装控制、卸载↔purge 透传 U1.x、凭据回退 | 桩 + ctypes 离线 |
| health_unit(34) | network/health 五项 + watch 触发与频率 | 桩（netsh 中英样本） |
| status_unit(19) | cli/status 三组十项、契约对齐、servicectl 任务目标校验 S7 | 桩 |
| static_audit(11 组) | 跨文件不变量：契约↔后端一致、契约纯声明、无盘符、bat 编码/哨兵/errorlevel、dist 无 py | 纯静态 |
| readonly_probe(7+2) | 真机只读：网络/门户/OCR 可用性/凭据可解密 | 真网络，绝不提交 |
| atomic_repro | state 并发写 → JSON 降级演练 | 真并发 |

### 4.2 覆盖缺口（诚实清单）

| 缺口 | 性质 | 缓解现状 |
|---|---|---|
| OCR **识别正确性** | 结构性：外部模型，离线不可断言 | readonly_probe 只验"装没装"；码格式校验 `_looks_like_code` 可桩测 |
| winservice **真实 SCM 链路** | 环境依赖（需管理员/会话0） | service_unit 覆盖状态机；真机安装曾实测（服务化迁移报告） |
| UI 运行时 | 契约只有静态断言 | 待新 UI（WebView2 方向已定） |
| 认证全链路真网 | 最近验收不在校园网 | 需回校园网重跑自检 + 真断网重启验证 |

## 5. 最大风险（按危害排序）

**R1（结构）登录编排居住在 CLI 层。** `watch.py:180` 延迟导入 `cli.main.main` 是全仓唯一的
service→cli 反边；`portal/login.py` 又反向依赖 `database.store` 写状态。后果：
① main() 的任何签名/行为演进直接打到守望；② 接入 UI（serve 模式）会诞生**第三个**
调用 main() 的客户端，把 CLI 入口变成事实上的内部 API —— 边界继续恶化。

**R2（可靠性）守望循环异常防线有缺口。** docstring 承诺"任何异常都吃掉继续守"
（watch.py:220），但实测 `os.replace` 连续 PermissionError 两次杀死守望进程
（日志停心跳、无"已停止"、残留 .tmp；两次均为写盘被拒）。说明循环内某条路径的异常
逃出了 except 覆盖范围，**缺口具体位置未定位** —— 这是动 UI 之前必须补的第一道防线。

**R3（运维）生产自启路径双重带病。** 计划任务 `CampusNet-AutoLogin` 参数仍指
`<root>\autologin.py`（文件已在 src/，下次开机静默失败），而计划任务又没有服务的
崩溃自愈。状态面板已能报红（`--status` rc=3），修复需管理员（装服务或重跑安装.bat）。

**R4（演进认知成本）三套"纪律维持的一致性"**：① 门面广播（新导出必须进门面）；
② 双存储三硬约束（读不建库/JSON优先/真镜像，db_unit D4/D5 兜底）；③ 契约双真相
（`STATUS_GROUPS` 在 contract.py 与 status.py 各一份，static_audit 3.7 + status_unit S6
双保险）。回归网在，但新会话/新人最易在此翻车。

## 6. 重构建议（不破坏 / 不重写 / 每阶段测试绿）

| # | 建议 | 动作量 | 风险 | 收益 |
|---|---|---|---|---|
| S1 | **提炼"一次认证编排"**：把 main() 登录段（护栏→凭据→探测→OCR→提交→收尾）提炼为 `portal/workflow.py::run_once(force, manual_tag, ...)`；三处调用方（cli.main、watch worker、未来 serve）统一改调它。B6.x 场景改打 workflow 层 | 中（纯搬移+转调） | 低（B6.x/W4 直接回归） | 消灭 R1 与隐藏边；serve/UI 获得稳定内部 API；portal→database 的写状态收进 workflow |
| S2 | **补守望异常防线**：先复现"写盘被拒杀死守望"（临时目录只读注入），定位逃逸路径，把循环体（含 update_state/finally 段）纳入 catch-all + 连续失败退避；死法固化为 watch_unit 回归用例 | 小 | 低 | 根治 R2；配合服务自愈形成双保险 |
| S3 | **cli/main.py 命令分发表**：现有 cmd_* 先例（set_password/watch_stop/purge）推广到其余分支，main() 只剩 dispatch + 公共前奏（sweep/ensure_ready） | 小（纯移动） | 极低 | 涨命令不再涨复杂度；为 serve 复用 cmd_ 语义 |
| S4 | **serve 模式（UI 接入前置）**：新增 `cli/serve.py`（stdlib http.server，127.0.0.1+token），端点=contract 操作（status/login/config/log/meta 下发 STATUS_GROUPS）；新增 serve_unit 套件 | 中（纯增量） | 低 | WebView2/C# 壳只需 HTTP；**依赖 S1**（端点调 workflow 而非 main） |
| S5 | 门面导出完整性断言：static_audit 增加一组"各层公开函数都出现在门面导出"的机械核对（若已有则跳过） | 极小 | 零 | 防新函数漏导出导致旧调用方 NameError |
| S6 | （远期可选，默认不做）双存储收敛为 DB 单真相、servicectl 拆分、契约单源化 | 大 | 高 | 仅当 JSON 兼容负担成为实际痛点时立项 |

**明确不做**：重写存储、重排分层目录、引入第三方框架（Flask/pydantic 等）——违背
"不增加无意义代码"与纯标准库约束。

## 7. 修改顺序（Phase 0-5，每阶段 gate.py --full 全绿 + 独立 git 提交）

```
Phase 0  基线固化（0 代码改动）
         git tag 基线 │ 跑 gate --full 留 evidence │ 处置 P0：管理员装服务/重跑安装.bat（S 之外的操作项）
Phase 1  可靠性防线 = S2（守望异常缺口复现→定位→修复→回归留仓）
         验证：watch_unit 新增死法用例 + gate 全绿
Phase 2  边界收敛 = S1（提炼 workflow）→ S3（命令分发表）
         验证：B6.x 改挂 workflow 后逐条通过；门面再导出同步；gate 全绿
Phase 3  UI 接入准备 = S4（serve 模式 + serve_unit）+ S5（导出完整性断言）
         验证：serve_unit 绿；readonly 探测确认 127.0.0.1+token；gate 全绿
Phase 4  桌面壳（C#/WebView2，另仓库或 ui/ 子目录，消费 /api/*）
         验证：契约对齐（STATUS_GROUPS 下发驱动渲染）；后台自动登录仍归 Windows 服务
Phase 5  （仅当确有痛点）S6 远期项立项评审
```

顺序原则：**先运维后代码、先防线后边界、先边界后功能**。S1 必须先于 S4——
否则 UI 成为第三个 main() 客户端，R1 固化成永久债。

## 8. 资料来源

- import 矩阵/隐藏边：`grep -oE "^(from|import) (core|database|...)…" 全 src 实测（2026-10-02）；
  watch.py:180、store.py:31、servicectl.py:43、winservice.py:175 逐条核实
- 调用链：cli/main.py:222-258（main 前奏与分支）、167-201（net-health/status 分支）、
  watch.py:209-258 + 360-404（循环骨架）、purge 链 db_unit.py:355-437
- 覆盖映射：tests/harness/*.py `case("` 清单（B2/B4/B6/B8、W1-W8、D4/D5/D8、U1、S7）
- 风险 R2/R3：2026-10-01 两次守望死亡实测记录 + 计划任务 XML 解码（Arguments 指旧路径）
- 规模数字：`wc -l`（31 文件 6648 行）、gate 9/9（evidence/gate-results.json）
