# Campus Link · 校园网智能连接助手

> **平台**：Windows Desktop（EXE，固定 800×600，不可缩放）
> **技术栈**：Flutter + Material 3 + Provider + window_manager + tray_manager
> **架构**：Clean Architecture
> **UI 状态**：**已冻结**（Design Baseline = `docs/UI设计报告.md` §21 v2.6.3）
> **当前阶段**：**UI Phase 1B 已完成** —— 已接入本地真实后端，Connect 走
> `POST /api/login`（详见 `docs/UI设计报告.md` §41 / §42）；Mock 实现保留，供测试与预览。

---

## 快速开始

```powershell
flutter pub get
flutter run -d windows                      # 开发调试
flutter build windows --release             # 打包 EXE
# 产物：build\windows\x64\runner\Release\campus_net.exe
```

## 目录结构

```text
lib/
├─ main.dart                    唯一组装点：窗口 / 托盘 / 单实例 / 关闭行为 / 服务注入
├─ app/                         MaterialApp + 主题 + 导航 + 单实例 + 关闭行为
├─ core/
│   ├─ models/                  领域模型（ConnectionStatus / Credential / LogEntry / BackendSnapshot …）
│   └─ services/                服务抽象接口（connection / network / log / autostart
│                               + Phase 1/1B 新增 backend_status / backend_log_source
│                                 / backend_failure / login_api）
├─ data/
│   ├─ api/                     ★ Phase 1：本地后端 HTTP 客户端（ApiClient + 地址发现 + DTO）
│   └─ services/                Mock 实现（测试/预览）+ Real* 实现（真实后端）
├─ design/                      设计令牌（颜色 / 间距 / 圆角 / 字体 / 动效 / 阴影 / 交互）
└─ presentation/
    ├─ controllers/             AppController（唯一状态源）+ NetworkUiStateResolver
    ├─ shell/                   窗口壳：标题栏 / 侧栏 / 页面切换 / 托盘 / Splash / 快捷键
    ├─ pages/                   dashboard · connection · logs · history · devices · settings
    └─ widgets/                 通用组件 + background/*（背景系统）
```

**结构不变式（改动时请勿破坏）**

1. `design/` 不依赖任何上层模块，是 UI 视觉的唯一来源（禁止在页面里硬编码颜色/字号/时长）；
2. `core/`、`data/` 不依赖 `presentation/`；`data/` 只被 `main.dart` 引用；
3. `AppController` 是唯一状态源；
4. UI 状态文案唯一来自 `NetworkUiStateResolver → NetworkUiCopy`（页面/按钮/托盘不得自行解释状态）。

## 接入真实后端

**Phase 1 已完成（2026-10-05）**：接入 `campus-autologin` 的本地 HTTP API，跑通
`Dashboard` 与 `Logs` 的真实数据闭环。**不是"UI 层零改动"**（原本文案过于乐观），实际改动是：

1. `core/services/` 的**既有接口一字未改**；新增 3 个窄接口 / 词汇：
   `BackendStatusService`（取状态快照）、`BackendLogSource`（异步刷日志）、
   `BackendFailure(+BackendFailureKind)`（后端失败的四类统一词汇，供 UI 决策文案与重连）；
2. `data/api/`：`ApiClient`（用 `dart:io HttpClient`，**不引第三方 HTTP 库**）+
   地址发现（`CAMPUS_LINK_API_URL` → `CAMPUS_AUTOLOGIN_ROOT/data/api.json` → 同目录兜底，
   **端口动态发现、绝不硬编码**；address 必须回环、prefix 必须 `/api/`）+
   严格 DTO（字段缺失/类型不符 → `ApiContractError`，**不兜底、不猜字段**）；
3. `data/services/real_*.dart`：`RealNetworkService` / `RealConnectionService` /
   `RealLogService` 实现既有接口；**Mock 实现保留**（测试与预览用）；
4. `presentation/` 只做**数据来源与状态绑定**（3 个文件）：`AppController` 增加后端状态同步
   （浅探测优先 → 后台深探测 → 有限退避重连）、`Dashboard` 状态行改用真实 SSID、
   延迟数值标注为**客户端实测**。布局 / 颜色 / 字体 / 层级 / 页面结构 / 导航**未改**。

**运行前置**：后端 API 需在运行。发现顺序（2026-10-05 起）：

```text
CAMPUS_LINK_API_URL → CAMPUS_AUTOLOGIN_ROOT/data/api.json
  → exe 所在目录及其上一级的 data/api.json（发布形态的默认路径，无需环境变量）
```

即：**绿色目录部署时**，把 `Release/` 整个目录放到后端根旁边（如 `<root>\ui\`），
后端 `--api` 在跑，UI 即可自动发现；只有两者不在一起时才设环境变量：

```powershell
$env:CAMPUS_AUTOLOGIN_ROOT = "<后端根>"                 # 或
$env:CAMPUS_LINK_API_URL   = "http://127.0.0.1:<port>/api/"
.\build\windows\x64\runner\Release\campus_net.exe
```

**Phase 1B（已完成）**：首页 Connect 接入真实 `POST /api/login`。

- 请求体**只有** `{"force": true}`（与后端 `LoginRequest` 契约一致；**UI 从不发送凭据**，
  认证由后端用自己配置/凭据库完成）；
- 超时 120s（后端认证最坏等 90s 网络就绪）；全程异步，界面不冻结；
- **HTTP 200 ≠ 认证成功**：成败看 `rc` / `rc_text` / `last_result`
  （`online` / `login-ok` / `unconfirmed` / `takeover-need` / `failed` / `skipped`），
  UI 只做显示映射，不造 `success` 这类词；
- 认证完成后**自动回读** `/api/status`（必要时再刷 `/api/logs`），界面状态以后端为准；
- **防重复**：认证进行中按钮置灰 + 控制器闸门 → 1 次点击 = 1 次 POST，UI **没有** retry 循环
  （重试归后端 watchdog）。

**Phase 2（已完成）**：设置页从"看起来都能改"改成**真实能力**表达。

- **Backend（只读）**：新增只读分组展示 `GET /api/config` 的五项生效配置
  （`portal.url` / `watch.interval` / `log.level` / `database.path` / `service.enabled`），
  含 `value`（**保持 String/int/bool 多态**）、`source_text`、`flag`，以及后端原文 `note`；
- **Credentials（只读）**：只显示 `configured / has_username / has_password / dpapi_ok / detail`
  —— 后端**永不返回明文**，UI 也不可能拿到；
- **Managed by backend**：`自动连接` / `开机启动` / `失败重试` / `保存日志` / `连接模式`
  这五项没有写接口（`开机启动` 显示后端真实自启状态）→ **开关全部禁用** + 副标题写明归属；
- **Local**：外观组、关闭窗口行为保持原样（真实落盘、真实生效）；
- **`检测间隔`** 保留可用，副标题写明**只影响 UI 轮询**、不改变后端健康检查节奏；
- **不新增任何写接口、不新增 Save/Apply**：后端 `/api/config` 刻意只读
  （`POST /api/config` 不在路由表里），UI 不伪造"保存成功"。

**V4（已完成）**：History 页接入**真实台账** —— `GET /api/history`（只读、游标分页、
最新在前、字段白名单）→ `HistoryDto` → `RealHistoryService` → 页面列表；进页面加载一次 +
手动刷新 + 滚到底翻页（**不轮询**）。空台账 `No connection history yet`、后端没起
`Backend unavailable`、后端答错 `History unavailable` + 统一错误文案；取不到新数据时
**保留**已显示记录。契约见后端 `docs/BACKEND-CONTRACT-history-2026-10-05.md`，落地记录见
`docs/UI设计报告.md` §45。

**Phase 3（已完成）**：Devices / History 的真实性边界。

- **Devices**：接上 `/api/status` 真实字段（SSID / WiFi / 本机 IP / 网关 / DNS）+ 本机电脑名
  （`Platform.localHostname`）；**公网 IP / MAC / 网卡型号** 一律显示「暂未获取」并说明原因
  （后端不提供公网 IP；MAC 需要平台耦合的系统调用）——不给占位假值；
- **History**：**V4 起完整历史已接通**（`GET /api/history`，见上方 V4 段）。本节记录的是
  Phase 3 当时的三类真实内容边界 —— ①「后端记录」= `/api/status` 的**汇总真值**
  （`last_result` / `last_login_at` / `login_count` / 台账原文）；②「本次会话」= UI 自己观察到的
  事件（明确标注、不持久化）。**（Phase 3 当时）**完整连接历史标记 **`Not available`** ——
  后端有 SQLite `events` 台账但没有只读端点，**不用 `/api/logs` 冒充历史**、不读 `campus.db`、
  不生成示例记录（见 `docs/BACKEND-CONTRACT-GAP-history-events.md`）。

**已知边界**：后端没有"断开"与"清空日志"端点 → 连接态按钮显示 `Not supported`（置灰，
**不伪造**断开、不碰网卡）；日志清空只清界面视图并留痕；改凭据需要单独的安全评估。

**真实认证 smoke（人工，默认跳过）**：

```powershell
$env:CAMPUS_AUTOLOGIN_ROOT = "D:\campus-autologin"
$env:CAMPUS_LINK_REAL_SMOKE = "1"
flutter test test/manual/real_backend_login_smoke.dart
```

接口需求清单见 `docs/UI设计报告.md` 第九章；落地记录（含实测踩到的坑）见 §41 / §42。

## 校验（每次改动后必跑）

```powershell
flutter analyze                                        # 必须 0 issue
flutter test                                           # 必须全绿（含真实接入的 DTO/发现/错误分类/恢复用例）
powershell -ExecutionPolicy Bypass -File docs\verify-ui-doc.ps1   # 必须输出 NO DRIFT
```

> 脚本以**代码为真值**校验设计令牌与结构计数是否与文档一致；出现 `DRIFT` 时，先修文档的「当前值」段落（§2 / §20），再追加记录章节。

## 文档

| 文件 | 用途 |
|---|---|
| `docs/UI设计报告.md` | **权威文档**：L0 §2 设计令牌 / L1 §21 Final Design Baseline / L2–L3 实现与审计记录 |
| `docs/UI设计摘要.md` | 一页版摘要（给非技术读者） |
| `docs/verify-ui-doc.ps1` | 防漂移校验脚本 |

## 打包说明

- 固定窗口 800×600（`main.dart` 中 `setMinimumSize/setMaximumSize/setSize` + `setResizable(false)`）；
- 关闭窗口 = 最小化到托盘（首次有一次性说明），真正退出走托盘菜单「退出」；
- 可选优化（未实施，详见报告 §34.7）：`windows/runner/resources/app_icon.ico` 现为 372 KB，用源图重建精简多尺寸 ICO 可显著减小 `campus_net.exe`；`--split-debug-info` 可分离 AOT 符号。
