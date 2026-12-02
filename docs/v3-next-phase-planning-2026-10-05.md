# v3 下一阶段规划 · Gap Analysis & Phase Decision（2026-10-05）

> 事实基线：`14a1086`（生产冻结）+ 工作树。本文**不改任何生产代码**。
> 方法：通读 `RELEASE-BASELINE-2026-10-05.md` · `代码库全览.md` · `v3-product-architecture.md` ·
> `optimization-report-2026-10-03.md` · `docs/manual.md`，再**对照实际代码**（非凭记忆）。
> 结论：**本轮不做新的生产实现**，理由见 §6。

---

## 1. Current State（已具备什么）

| 能力 | 现状（实测/文档核对） |
|---|---|
| 认证主链路 | ✅ 真机跑通（守望自动认证，`live-auth-2026-10-02.md`） |
| 开机自启 | ✅ 计划任务，重启后守望自起（2026-10-03 实证）；服务形态代码完整 |
| 本地 HTTP API | ✅ `src/api/` 4 端点（status/login/logs/config）+ `/api/` 自述；只绑回环、跨站拒绝、凭据零外传 |
| UI 契约 | ✅ `src/ui/contract.py`：`Backend`（进程内，17 方法）+ `ApiContract`（跨进程，6 方法）+ 全部 DTO + `StatusItem/StatusGroup` |
| 状态可观测 | ✅ `--status` 三组十项（含 `watch_stale`、双写漂移结论）；`scripts\状态面板.bat` |
| 配置管理 | ✅ 四级优先级（CLI > env > config.json > 默认）；`--settings` 只读总览 |
| 凭据 | ✅ DPAPI 加密 + 原子写 + `.bak` 回退 + `--purge-credentials` 双向自检 |
| 安装/卸载 | ✅ `安装.bat`（零密码计划任务）/ `安装服务.bat` / `卸载*.bat` |
| 打包 | ✅ `打包服务.bat` → `dist\CampusAutoLoginService\CampusAutoLoginService.exe`（已存在） |
| 验收网 | ✅ 11 套件 / gate 11 步；`unit_core` 135 · `watch_unit` 46 |
| **UI** | ❌ **不存在**（2026-10-01 旧界面整体移除，"重新设计中"） |

---

## 2. Target State（v3 目标六层）

```
Flutter/WebView2 UI  →  localhost API  →  Application  →  Domain  →  Infrastructure  →  Windows Service
   （缺）                  ✅               ✅             ✅           ✅                  ✅（已装）
```

v3 的核心判断至今成立：**中间四层已建好，两头（上 UI / 下服务）曾是断的**。
其中"下服务"已于 2026-10-03 接上；**"上 UI"是唯一仍断的一头。**

---

## 3. Gap（差在哪里）

| # | Gap | 性质 | 备注 |
|---|---|---|---|
| G1 | **没有 UI** | 🔴 产品级缺口 | 旧界面（customtkinter）被**刻意移除**，README 明示"正在重新设计"。这是唯一真正的产品缺口。 |
| G2 | 没有任何东西自动拉起本地 API | 🟡 UI 前置 | `--api` 目前是**手敲**的 CLI 开关；没有任何进程代管它（v3 §5.1 记："谁启动 API 是安装器的职责"）。 |
| G3 | 打包漏 `--hidden-import api/ui` | ⚪ **虚警** | **实测确认**：服务路径（`winservice`→`watch`→`application`）**不 import api/ui** ⇒ 当前不影响产物。属文档措辞问题，不是缺陷。 |
| G4 | 契约只核到二级键 / 日志 `entries[]` 无分页 | ⚪ 条件性 | 文档明记"真出现三层时扩"/"需要时设计游标" ⇒ 未触发，不构成现在的工作。 |
| G5 | 设置/凭据无写端点（UI 要"改密码"时） | 🟡 安全门 | v3 §2.4/§5.1/§7 明记：**加写端点前必须先做安全评估**，不能顺手加。 |
| G6 | R2：守望跨轮次异常逃逸（历史两次） | 🟡 根因未定位 | 用例已补（`service_unit` W2.1/W2.2 变异验证通过）；但根因在 `watch_manager.py`（**冻结区**）。 |

**Gap 收敛**：产品化缺口 = **G1（UI）**；G2 是 G1 的必要前置；其余为条件性/虚警/安全门/冻结区。

---

## 4. Dependencies（谁必须先做）

```
G1（UI）
 ├─ 前置① 形态决策：进程内 Python UI  vs  跨进程 Flutter/WebView2   ← **尚未决定**
 ├─ 前置② 前端代码库/分支（本仓库之外，或新增顶层目录）
 ├─ 前置③ 验收方式：UI 专用 harness 随旧界面一并删除，需重建（否则"改了没证据"）
 └─ 前置④（仅跨进程形态）G2：安装器/服务自动拉起 API + 固定端口
```

**关键实测约束（决定 UI 形态即决定可行性）**：

- **浏览器型 UI 走不通（除非改安全策略）**：`server.py::check_origin` 只允许
  `Sec-Fetch-Site ∈ {none, same-origin, loopback}`。另起一个回环端口托管前端 →
  请求是 `same-site` ⇒ **403**。要跨端口就必须放宽 `_ALLOWED_FETCH_SITES`
  ⇒ **动安全面，需单独评估**（不是"顺手加一行"）。
- **原生型 UI 天然可行**：Flutter/WebView2 的 HTTP 客户端**不发** `Origin`/`Sec-Fetch-Site`
  ⇒ 走 `check_origin` 的"命令行客户端放行"分支。这正是 v3 选 Flutter 的原因。

---

## 5. Risk（哪些会碰到冻结范围）

| 路径 | 是否碰冻结区 | 风险 |
|---|---|---|
| 实现 UI（任一形态） | 否（新增代码） | 中：范围大、无现成 harness、形态未定 |
| G2 自动拉起 API 放**服务**里 | ⚠ 接近冻结行为 | `service/watch.py` 是"最重的一层"，改它=动常驻主循环 |
| G2 自动拉起 API 放**安装器脚本**里 | 否 | 低，但需产品决策（多一个常驻进程） |
| G5 写端点 | 否 | 高：安全评估未做 |
| G6 R2 根因定位 | 🔴 **是**（`watch_manager.py`） | 冻结区，非"新发现的明确 correctness bug"⇒ 不得动 |

---

## 6. Phase 决策

### 本轮：`PHASE1_BLOCKED`

**为什么不是别的**（逐条否掉进仓候选，避免"为提交而造工作"）：

| 候选 | 否决理由 |
|---|---|
| 浏览器状态面板（改 `api/` 提供 HTML） | **与 API 的刻意设计冲突**（JSON-only / 无 CORS / 精确路由 / 4 端点 + `nosniff`），且浏览器跨端口被 `check_origin` 拒 ⇒ 要动安全面 |
| 修 `打包服务.bat` 的 api/ui hidden-import | **虚警**（G3 已实测服务路径不 import api/ui）⇒ 改了没有任何行为变化 |
| `--version` / 产品版本号 | 真实但**非最高价值**，且属"锦上添花"，不足以构成独立 Phase |
| API 自动拉起 / 固定端口 | 属 G2，**只在选定跨进程 UI 后才有意义**；且放服务里会碰重层 |
| R2 根因定位 | **冻结区**，无新发现的明确 bug ⇒ 禁止 |
| 设置/凭据写端点 | **安全评估未做** ⇒ v3 §7 明令先评估 |

**⇒ 当前 V3 Phase 1 不成立，缺失的前置条件是**：

```
一个 UI 形态决策（进程内 Python UI  vs  跨进程 Flutter/WebView2）
+ 一个前端代码库/目录
+ 一套 UI 验收方式（旧 ui_probe 已随旧界面删除）
```

这三项都**不是本仓库内可以单方面、低风险完成的工程改动**，而是产品决策 +
新子项目。在它们定下来之前，任何"在边界区域硬造一个改动"都会违反
"不要为了显示工作量而修改代码"。**因此本轮不改生产代码。**

### V3 Phase 1（规划，待前置满足后实施）

> **一句话**：实现"最小可用 UI"，形态**建议跨进程原生**（Flutter/WebView2）——
> 因为它是唯一**不必动安全面**就能连上现有 API 的形态，且 `ApiContract`+DTO 已就绪。

范围（建议）：状态页（`GET /api/status`，轮询 + 可见性驱动）+ 日志页（`/api/logs`）
+ 配置只读页（`/api/config`）+ 一次性凭据录入（走 `--set-password` 等价的既有写路径，
**不新增 API 写端点**）。**不含**：改密码写端点（需安全评估，另行立项）。

前置（Phase 1 开工前必须完成）：
1. 定形态（建议 Flutter/WebView2）+ 定端口策略（建议 `--api-port=8788`）；
2. **G2：让安装器在注册计划任务/服务时一并拉起 API**（放**脚本**层，不碰 `service/watch.py`）；
3. 建 UI 验收方式（至少：契约一致性 + 一个"能起来/能取到 status"的冒烟）。

### V3 Phase 2（规划）

- 设置写入口（`POST /api/settings`）——**先做安全评估**：口令保护、CSRF/Origin、审计。
- 日志分页（`entries[]` 游标协议）——量大时再做。
- 契约三级键核对（`STATUS_DTO_PATHS` 扩展）——真出现三层时再做。

### V3 Phase 3（规划）

- `core/platform.py` 平台抽象（成本低，先做；不为 Android 提前实现）。
- Android 实现——**等真实需求**（目标校园网是 Windows + AILK 门户）。
- R2 根因定位——仅在出现新的可复现崩溃证据、且判定为明确 correctness bug 时，
  才申请解冻 `watch_manager.py`。

---

## 7. 本轮结论

```
Decision: PHASE1_BLOCKED
Production code changed: NO
Reason: 唯一真正的产品缺口是 UI（G1）；它是本仓库之外的独立前端项目，
        且形态未决、验收 harness 缺失。其余进仓候选均为 虚警/条件性/安全门/冻结区。
Missing prerequisite: UI 形态决策 + 前端代码库 + UI 验收方式。
```
