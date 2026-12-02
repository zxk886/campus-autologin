# Campus Link · Flutter Desktop UI 设计报告

> 版本：**v2.6.3 · Pre-Backend Final UI**
> 当前状态：**FROZEN（Pre-Backend Final UI · 见 §37）**
> 平台：Windows Desktop（EXE，固定 800×600）
> 技术栈：Flutter + Material 3 + Provider + window_manager + tray_manager
> 架构：Clean Architecture
> 日期：2026-10-02

### Current Authority（阅读本报告的唯一入口）

| 层级 | 章节 | 性质 |
|---|---|---|
| **L0 · Current Design Tokens** | **§2 Design System** | **当前有效的设计令牌登记表**（Colors / Spacing / Radius / Typography / Motion / Shadows）；除 L1 明确覆盖某项外，§2 的 Token 即为当前值 |
| **L1 · Final Design Baseline** | **§21 v2.6.3 Motion Refinement** | **唯一当前最高设计规范（实施依据）**；继承 v2.6.2 全部视觉规则，仅覆盖 Motion / Interaction |
| L2 · Implementation / QA Record | §16 Visual QA、§17 Freeze Audit、§18 Documentation Cleanup、§19 Documentation Hardening、§20 Code-Truth Reconciliation、§22 v2.6.3 Motion QA | 只记录当前实现事实、静态检查与构建结果、审计过程、已知遗留；**不覆盖 L1** |
| L3 · Historical Records | §3–§15（含 v2.1 / v2.3 / v2.4 / v2.5 / v2.6 / v2.6.1 / **v2.6.2（Historical Final Design Baseline）**） | 仅记录设计演进，**不作为当前实施依据** |

```
L0 · Current Design Tokens
└── §2   Design System（当前有效的设计令牌来源）

L1 · Final Design Baseline
└── §21  v2.6.3 Motion Refinement（唯一最高设计规范）

L2 · Implementation / QA Record
├── §16  Visual QA（v2.6.2）
├── §17  Final Freeze Audit（v2.6.2）
├── §18  Documentation Cleanup
├── §19  Documentation Hardening
├── §20  Code-Truth Reconciliation
└── §22  v2.6.3 Motion QA（本轮）

L3 · Historical Records
└── §3–§15（含 v2.6.2 Final Design Baseline，已转为历史）
```

> **优先级**：**§21（当前 L1）对设计决策拥有最高优先级；§2 为 L1 提供当前有效的 Design Token。若 L1 明确指定新的 Token 值，则以 L1 优先。**
> 历史 Baseline **§15 v2.6.2** 已转为 **Historical Final Design Baseline**：其视觉规则被 §21 继承，未被 §21 覆盖的部分继续有效。
>
> `§2` **不是纯历史章节**——它是当前的 **Design Token Registry**，不得因版本演进被当作历史资料忽略；但其中的过期数值必须显式标注 **Historical Value**。

**权威规则（必须遵守）**

1. **设计规范权威 = 最近一个标记为 Final Design Baseline 的章节。当前 Final Design Baseline = §21 v2.6.3 Motion Refinement。**（上一版 §15 v2.6.2 已转为 Historical Baseline，其视觉规则由 §21 继承）
2. **QA / Audit 章节只记录实现事实与验证结果，不覆盖设计规范。**
3. **历史章节仅用于记录演进，不作为当前实现依据。**
4. **当历史章节与 Final Design Baseline 冲突时，以 Final Design Baseline 为唯一实施依据。**
5. 当前状态为 **PASS WITH MANUAL VISUAL QA PENDING**；在获得真实运行窗口截图并完成人工检查前，**不得改为「完全冻结 / PASS」**。
6. 维护约定见 **〇.1**（每次交付都必须落文档，但只有设计规范变更才升级 Design Baseline）。

---

## 〇、职责边界（重要）

本报告与当前交付**仅覆盖 UI 层**：

- ✅ 负责：视觉语言、布局结构、组件使用、交互与动效、设计令牌、桌面体验。
- ✅ 负责：**登记 UI 所需的接口需求**（见第九章），供后续业务/系统侧实现。
- ❌ 不负责：真实网络连接、认证协议、系统开机启动、日志落盘等业务逻辑实现。

当前所有业务数据由 `data/services/` 下的 **Mock 实现**提供，UI 已完成对接与状态流转，接口替换后 UI 无需改动。

### 〇.1 文档维护约定（长期有效 · 必须遵守）

> **每一次完成的改动（UI 调整 / 审计 / 修复 / 规格变更 / 验收）都必须同步写入本报告，不得只汇报不落文档。**

| 约定 | 说明 |
|---|---|
| 追加式记录 | 每轮交付在本报告**追加一个记录章节**（如 §16 → §17 → §18…），**不允许覆盖或删除历史章节** |
| **版本号规则** | **只有设计规范（Design Baseline）发生变更时才升级版本号**；纯 QA、审计、Bug Fix、文档整理**不升级** Design Baseline |
| 示例 | `§15 v2.6.2 Final Design Baseline` → `§16 v2.6.2 Visual QA` → `§17 v2.6.2 Final Freeze Audit` → `§18 v2.6.2 Post-Freeze Bug Fix #1`（**不因为加 QA 章节就把 v2.6.2 改成 v2.6.3**） |
| 每章必含 | ① 修改文件表（文件 / 实际修改 / 原因 / 优先级）② 关键优化 ③ 未修改区域（`core/` `data/` `services/` 是否零改动）④ 规格一致性逐项 ⑤ 构建与静态扫描结果 ⑥ 人工视觉 QA 待确认项 |
| 权威指向 | **设计权威 = 最近的 Final Design Baseline 章节**；历史章节仅作资料 |
| 诚实原则 | 未获得真实窗口截图时，**不得声称完成人工视觉验收**；已知遗留必须显式登记；**不得把「规范要求」写成「已经实现」** |
| 冲突标记 | 历史章节中与当前 Baseline 冲突的内容，必须显式标记 **⚠️ Historical Specification** |
| 文档头部 | 版本号、当前状态与 Current Authority 指向必须随每次交付同步更新 |

**后续任何 UI 修改必须遵循**：

1. 先判断是否违反当前 Final Design Baseline；
2. 如需修改**设计规范**，则新增一个 `Final Design Baseline` 章节（并升级版本号）；
3. 如只是 Bug Fix / QA / 审计 / 文档整理，则**追加记录章节**，不改变 Design Baseline；
4. 每次交付记录：修改文件、原因、验证结果、人工 QA 状态；
5. 不允许覆盖历史章节；
6. 不允许把 QA 结果伪装成视觉验收；
7. 不允许让历史章节重新成为当前实施依据。

### 〇.2 固定防漂移流程（每次交付必执行 · 已脚本化）

```powershell
# 在工程根目录执行
powershell -ExecutionPolicy Bypass -File docs\verify-ui-doc.ps1
```

脚本 `docs/verify-ui-doc.ps1` 以**代码为真值**读取 design token 与结构计数，与本文档记录的当前值逐项比对，输出 `OK / DRIFT`（存在漂移时退出码为 1，可直接接入 CI）。

| 覆盖类别 | 校验项 |
|---|---|
| 尺寸令牌 | `sidebarWidth 196` / `sidebarWidthCollapsed 56` / `navItemHeight 38` / `tileHeight 56` / `titleBarHeight 40` / `buttonHeight 40` / `statusOrbSize 144` / `primaryButton 240×44` / `compositionShift 24` / `safeZoneDash·Gap 4·4` |
| 数值令牌 | `enhancementDefault 0.22` / `sidebarHoverAlpha 0.04` / `orbRingAlpha 0.34` / `orbGlassAlpha 0.04` / `safeZoneAlpha 0.26` / `orbGlowConnected 0.08` |
| 结构与禁用项 | `CustomPainter 0` / `BackdropFilter 1` / `AnimationController 1` / `repeat() 0` / `Card·GridView·DataTable·FAB = 0` / UI 层硬编码 `fontSize·Duration·Color = 0` / `StatusStyle` 引用 `0` |

> `DataTable` 仅统计**实际调用** `DataTable(`；注释/文档提及以 info 行单独输出（当前为 1，usage 必须保持 0）。

**交付顺序（固定 5 步）**

1. 改代码（或仅改文档）；
2. 运行本脚本 → 必须输出 `NO DRIFT`；
3. 若仍有漂移：先修正文档「当前值」段落（§2 / §20），**再**对照；
4. 追加**记录章节**（§21、§22…）；**只有设计规范变更才新增 Final Design Baseline 并升级版本号**；
5. 更新文档头部版本 / 当前状态 / Current Authority 指向。

> 触发条件：**任何 UI 改动、审计、Bug Fix、文档整理交付后都必须执行**；不允许「只汇报不落文档」，也不允许文档与代码长期不一致。

---

## 一、产品定位

| 项 | 内容 |
|---|---|
| 产品名 | **Campus Link** |
| 定位 | 校园网智能连接助手（网络助手，不是数据管理后台 / 不是监控仪表盘） |
| 核心诉求 | 打开 1 秒内知道：是否联网 / 是否连接校园网 / 是否需要重新认证 / 是否开启自动连接 |
| 设计参考 | Windows 11 Settings、macOS System Settings、Raycast、Linear Desktop、Arc、Clash Verge |
| 气质 | 高级、克制、专业、安静、工具软件感、长时间使用舒适 |

**设计红线**：无大量卡片、无渐变背景、无霓虹、无 3D、无炫光、无复杂动画。

---

## 二、设计系统（`lib/design/`，单一令牌来源）— **L0 · Current Design Tokens**

> **本章为当前有效的 Design Token Registry**（不是历史章节）。
> 除 §15 明确覆盖某项外，本章数值即为当前有效值；已过期的数值在行内标注 **Historical Value**。

UI 层**禁止硬编码**颜色、尺寸、圆角、字号、时长——全部取自以下 6 个令牌文件。

### 2.1 配色 `colors.dart`
| Token | 值 | 用途 |
|---|---|---|
| primary | `#3AA8FF` | 主操作、选中态、连接中 |
| primaryHover | `#55B8FF` | 主色元素 Hover |
| primaryActive | `#78C8FF` | 主色元素按下 |
| onPrimaryDark | `#06121A` | 深色主题下主色按钮文字 |
| success | `#30D158` | 已连接 / 成功 |
| warning | `#FF9F0A` | 警告 |
| error | `#FF453A` | 失败 / 关闭按钮危险态 |
| background | `#0D0F12` | 页面底色 |
| surface | `#15171C` | 侧边栏 / 分组容器 |
| surfaceVariant | `#20232A` | 输入框 / Hover 底 / 设置行 |
| terminalBackground | `#090909` | 日志终端底 |
| terminalForeground | `#D4D4D4` | 终端正文 |
| secondary | `#64D2FF` | 次级强调色 |
| acrylicBase | `#141419` | 侧栏 Acrylic 玻璃底色（略亮于背景） |
| outlineDark / outlineStrongDark | `#1AFFFFFF`（10% 白）/ `#2EFFFFFF`（18% 白） | 描边 / 强描边 |
| （浅色主题）backgroundLight / surfaceLight / surfaceVariantLight | `#F5F6F8` / `#FFFFFF` / `#EDEFF3` | 主题切换备用（当前默认深色） |

文本三层：`#F2F3F5` / `#9BA1A9` / `#6B7280`。

**透明度令牌（当前值）**：`hoverAlpha 0.06` ｜ `sidebarHoverAlpha 0.04`（侧栏 Hover）｜ `safeZoneAlpha 0.26` ｜ `ambientOverlayAlpha 0.08`（环境色仅叠加于侧栏玻璃）｜ `focusOutlineAlpha 0.40`（键盘焦点）｜ `dividerSubtleAlpha 0.10`（分隔线）。
> ⚠️ **Reserved（当前无消费者）**：`orbGlowConnected 0.08` / `orbGlowConnecting 0.06` / `orbGlowIdle 0.04` / `orbRingAlpha 0.34` / `orbGlassAlpha 0.04` —— 随状态球整层移除（§26），令牌保留以备回归。

> **颜色字面量归属（代码事实）**：全库 `Color(0xFF…)` 共 **23 处，全部位于 `design/colors.dart`**（令牌定义本身）；`presentation/` 与 `app/` 层硬编码十六进制颜色 = **0**。即：UI 层颜色只能来自本章令牌。
>
> **框架语义常量例外（已登记 · 非配色决策，§33）**：`Colors.transparent`（无填充占位：presentation 13 / app 7）、`Colors.black`（Splash 幕布、背景暗化层：presentation 2）、`Colors.white`（危险态前景、预览焦点描边、主题描边：presentation 2 / app 4）。这些是 Flutter 语义常量而非品牌配色；纳入令牌需改 `design/` 并走 §〇.2 流程，本轮**不改取值**。

### 2.2 间距与尺寸 `spacing.dart`
4 倍数阶梯（2/4/8/12/16/24/32）+ 布局常量（**当前有效值**）：

| Token | 当前值 | 说明 |
|---|---|---|
| `sidebarWidth` / `sidebarWidthCollapsed` | **196** / **56** | 侧边栏展开 / 收缩（~~180~~ 为 **Historical Value**） |
| `navItemHeight` | 38 | 导航项高度 |
| `tileHeight` | 56 | SettingTile 高度 |
| `titleBarHeight` | 40 | 自绘标题栏 |
| `buttonHeight` | 40 | **通用按钮**高度 |
| `primaryButtonWidth` / `primaryButtonHeight` | **240 × 44** | **Network Center 主操作按钮专用** |
| `commandBarHeight` | 40 | 命令栏 / 搜索栏 |
| `statusOrbSize` | 144 | ⚠️ **reserved（当前无消费者，§34 起成立）**：状态球已整层移除（§26），设置页预览里遗留的「状态球引导方框」亦已于 §34 移除；令牌保留以备回归，**不代表当前存在该组件**（`orbRingRatio .62` / `orbGlassRatio .56` 同为 reserved） |
| `compositionShift` / `compositionCenterBand` | 24 / 0.35 | 主体避让偏移上限 / 居中阈值 |
| `safeZoneDash` / `safeZoneGap` | 4 / 4 | Safe Zone 虚线步长 |
| `backgroundPreviewHeight` | 132 | 背景编辑预览高度 |
| `windowWidth` / `windowHeight` | 800 / 600 | 固定窗口（用于 Safe Zone / 构图换算） |
| `pagePadding` / `pagePaddingVertical` | 28 / 24 | 内容区水平 / 垂直外边距 |
| `sectionGap` / `headerGap` | 28 / 12 | 区块间距 / 区块标题与内容间距 |
| `listItemPadding` | 14 | 列表项垂直内边距 |

> **重要区分**：`buttonHeight = 40` 为通用按钮高度；**Network Center 主操作按钮使用独立的 `primaryButtonWidth/Height = 240×44`**，不得回退为 40px。

### 2.3 圆角 `radius.dart`
| Token | 值 | 用途 |
|---|---|---|
| `sm` | 6 | 小圆角（内联块） |
| `md` / `navItem` | 10 / 10 | 行、输入、按钮 / 导航项 |
| `lg` / `card` | 14 / 14 | 卡片、分组容器 |
| `pill` | 999 | 胶囊（Chip / 主按钮 Capsule） |
| `circle` | 1000 | 圆形（状态球等） |

### 2.4 字体 `typography.dart`
- 正文 Segoe UI（中文回退微软雅黑 / 苹方 / Noto）；代码 **JetBrains Mono**（已打包，离线可用）。
- 层级（代码真值）：`display 24` / `pageTitle 20` / `sectionTitle 16` / `body 14` / `label 13` / `caption 12` / `micro 11` / `nano 10`。
- **Text Enhancement（当前值）**：`enhancementDefault = 0.22`（默认强度）；轻描边 threshold = **0.75**、alpha = **0.18**；主投影最高 alpha 0.55。
  > ~~0.35~~ 为 **Historical Value**（v2.6.1），**不得出现在任何当前规范段落中**。

### 2.5 动效 `motion.dart`（v2.1 新增）
| Token | 值 | 用途 |
|---|---|---|
| fast | 120ms | Hover / 微交互 |
| press | 80ms | 按下反馈（与 `AppMicroMotion.press` 对齐） |
| normal | 220ms | 页面切换 |
| slow | 350ms | 状态球变色 / 数字过渡 |
| sidebar | 140ms | 侧边栏 Hover 与选中高亮 |
| breathe | 1800ms | 状态球呼吸周期 |
| tooltipWait | 500ms | Tooltip 延迟（非动画） |
| popover | 160ms | 弹层（Dialog / Popover）进场（v2.6.3 新增） |
| `pageIn` | 180ms | 页面切换总窗口（v2.6.3；原 220ms） |
| `pageOut` | 110ms | 旧页面淡出时长（v2.6.3） |
| `pageEnterDelay` | 0.10 | 新页面进场错峰起点（v2.6.3） |
| `pageEnterScaleFrom` | 0.992 | 页面进场初始缩放（v2.6.3 新增） |
| `pageEnterOffsetY` | 4 | 页面进场初始垂直位移 px（v2.6.3 新增） |

曲线：`standard = easeOutCubic`、`quick = easeOut`、`symmetric = easeInOutSine`。

### 2.6 阴影 `shadows.dart`（v2.1 新增）
`none / subtle / raised`。本设计以**零投影 + 描边 + 色彩分层**为主，阴影仅预留给菜单、弹层等浮起场景。

---

## 三、窗口架构（MainShell）

> ℹ️ **本章的窗口结构（标题栏 40 / 侧栏 + 内容 / AnimatedSwitcher）仍为当前有效背景说明。**
> ⚠️ 其中 **Sidebar `180px` 为 Historical Value**（ASCII 图为 v2.1 时期），**当前值 = 196 / 56**（见 §2.2 / §15 / §17）；窗口固定 **800×600**。

```
┌─────────────────────────────────┐
│ Campus Link            –   ×    │ 自绘标题栏 40px
├─────────┬───────────────────────┤
│ Sidebar │ Content               │
│ 196px   │ AnimatedSwitcher      │
│         │ (淡入 + scale 0.98→1) │
│ 网络状态│                       │
│ 连接管理│                       │
│ 日志    │                       │
│ 连接历史│                       │
│ 网络信息│                       │
│ 设置    │                       │
│ ─────── │                       │
│ 自动连接│                 [ON]  │
└─────────┴───────────────────────┘
```

- 窗口 **固定 800×600**，不可缩放。
- 页面切换：`AnimatedSwitcher`，opacity 0→1 + **scale 0.98→1**，220ms `easeOutCubic`（Raycast 风格）。

---

## 四、侧边栏（`shell/sidebar.dart`）

> ⚠️ **Historical Specification**：本章记录演进值 —— 宽度 **220 → 180 → 196**、收缩 **68 → 56**，底部曾包含「自动连接 + 当前网络状态」。
> **当前实现**：宽度 **196 / 56**、Normal 透明 / Hover 4% / Selected 10%、导航项 38px / 圆角 10px / 2px Accent Indicator、**底部只保留 Auto Connect**（见 §15 / §17）。

- 宽度 **180**（收缩 **56**），底色 `surface`，与内容区形成层次。
- **三态背景**：Normal 透明 / Hover `surfaceVariant` / Selected `primary 10%`，动画统一 `sidebar` 140ms。
- **图标统一线性**（Material outlined）：选中不再切换 filled，仅靠主色与背景高亮区分。
- 6 个导航项：网络状态 / 连接管理 / 日志（未读 `Badge`）/ 连接历史 / 网络信息 / 设置。
- 品牌头「Campus Link」+ 收起按钮；底部 `Divider` + 自动连接 `Switch`。

---

## 五、页面设计

### 5.1 Network Center（首页）

> ⚠️ **Historical Specification**（§5.1）
>
> 本节记录首页的历史演进，**不构成当前实现要求**。当前实现必须以 **§15.2（144px 四层状态球）** 为准。
> 演进链：v2.4 状态球 168px 三层 → **v2.6.1 一度移除状态球（首页零图形）** → **v2.6.2 恢复并冻结 144px 四层 Status Orb（CustomPainter = `_OrbPainter`）**。
> 下文「已移除 / 零图形」等描述**均为 v2.6.1 历史状态，已被 v2.6.2 取代**。

Center Layout，**零 Card、零 GridView**，80% 空间服务网络状态（v2.6.2 下由状态球承担状态识别）。

- 文案层：`Campus Network` 小标签 → 状态大字 → 副标题 → IP / 延迟（JetBrains Mono，`AnimatedNumber` 平滑过渡）。
- 单一主行动点：Connect / Connecting（转圈）/ Disconnect / Retry（v2.6.2 起文案与加载态一律来自 `NetworkUiCopy`）。
- 底部行式（无 Card）：Auto Connect `Switch`；分隔线 + Last Connected。
- 动效（v2.6.2）：状态球呼吸仅 Connected 运行（`1.0→1.03` / 1800ms / `easeInOutSine`），Detecting/Connecting 仅柔光明暗，Disconnected/Error `stop()`。

### 5.2 连接管理
macOS 设置风格单列（最大宽 460 居中），标签在字段上方：
`DropdownMenu`（学校）+ `TextFormField`（账号/密码，带校验）+ 行式 `Switch`（自动登录）+ 全宽主按钮。错误/连接中用轻量行提示（非 Banner）。

### 5.3 日志（VS Code 终端风格）
- 终端面板：底色 `#090909`、圆角 10、描边、常驻细滚动条。
- 顶部三段式：标题行（Logs + 条数 + 菜单）/ 搜索框（`log_search_bar.dart`）/ **等级过滤 `LogFilterChips`（全部 / INFO / WARNING / ERROR）**。
  > **代码事实（v2.6.2 修正）**：日志过滤**不是 `SegmentedButton`**，而是 `pages/logs/widgets/log_filter_chips.dart` 的 `LogFilterChips`（Chip 形式，更轻量）；`SegmentedButton` 当前仅用于**设置页**（连接模式、关闭窗口行为）。
- 条目：`RichText` 首行「时间 + 等级」+ `SelectableText` 正文（JetBrains Mono）。
- 配色：INFO 弱化灰（普通文本观感）、SUCCESS 绿、WARNING 橙、ERROR 红，**不过度高亮**。
- 菜单：复制全部 / 导出到文件（`Documents\campus_link_logs.txt`）/ 清空（二次确认）。

### 5.4 连接历史（v2.1 新增）
- 按「今天 / 昨天」分组，`ListTile` + `Divider`，**不用 Table**。
- 每行：结果图标（成功绿 / 失败红 / 重连橙 / 未知中性）+ 事件 + 等宽时间。
- **V4 起数据真实**：`GET /api/history` 的台账逐条渲染（时间 / 结果 / 原因 / SSID / IP /
  网络状态），最新在前、滚到底用游标翻页；「本次会话」仍明确标注是 UI 自记（见 §45）。

### 5.5 网络信息
`ListTile` + `ExpansionTile` + `Divider`，**禁用 DataTable**。分组：设备（Windows 11 / 电脑名）、网络适配器（含折叠详情）、网络（MAC / IP / DNS）、历史连接记录（折叠）。

### 5.6 设置（Windows Settings 风格）
统一 `SettingTile`（标题 / 描述 / 右侧控件槽位 + Hover），5 个分组：

| 分组 | 控件 |
|---|---|
| 连接 | `Switch` ×3 + `SegmentedButton`（自动/手动） |
| 网络检测 | `Slider`（5–60 秒） |
| 日志 | `Switch` + `DropdownMenu` |
| 高级 | `ExpansionTile` ×2 |
| 关于 | `ListTile` + `showAboutDialog` |

`SettingTile` 与 `InfoGroup` 均为共享组件（`presentation/widgets/`），跨页复用。

---

## 六、桌面体验

| 能力 | 实现 |
|---|---|
| Hover | 侧边栏项、窗口按钮、设置行、首选项行等全部 `MouseRegion` + `AnimatedContainer`（120/140ms） |
| Tooltip | 所有图标按钮与收缩态导航项 |
| 快捷键 | `Ctrl + Space` 快速连接（`Shortcuts` + `Actions` + `CallbackAction`） |
| 键盘导航 | Tab / Enter / Escape（焦点遍历、弹层关闭、搜索清除） |
| 系统托盘 | 左键显示窗口；右键菜单 |
| 后台运行 | 关闭窗口隐藏到托盘；托盘「退出」才结束进程 |

**托盘菜单**（v2.1 重设计）：
```
Campus Link
● 已连接
────────
立即连接 / 断开连接
暂停自动连接 / 启用自动连接
打开窗口
设置
退出
```
状态行随连接状态刷新（低频，非常驻重建）。

---

## 七、动效规范

| 场景 | 时长 | 曲线 | 说明 |
|---|---|---|---|
| Hover / 微交互 | 120ms | easeOut | 背景淡入 |
| 侧边栏高亮 | 140ms | easeOut | 三态切换 |
| 页面切换 | 220ms | easeOutCubic | 淡入 + 0.98→1 缩放 |
| 状态球变色 | 350ms | easeOutCubic | 状态迁移 |
| 数字过渡 | 350ms | — | 延迟等数值 |
| 状态球呼吸 | 1800ms | easeInOutSine | scale 1.0→1.03 |

**状态球动画语义（当前，v2.6.2）**

| 状态 | 动画 | 说明 |
|---|---|---|
| **Connected** | **呼吸** `scale 1.0 → 1.03` | 1800ms / `easeInOutSine`（`AppMotion.breathe` + `AppMotion.symmetric`） |
| **Detecting** | **仅柔光明暗反馈** | **不旋转、不 scale** |
| **Connecting** | **仅柔光明暗反馈** | **不旋转、不 scale** |
| **Disconnected** | 静止 | `stop()` |
| **Error** | 静止 | `stop()` |

> **真正的 `scale` 呼吸动画仅属于 Connected 状态。**

**性能约束（当前）**：`AnimationController = 2`（Splash **one-shot 1** + Status Orb **state-bound 1**）；**Persistent Runtime = 0**；`repeat() = 1`（仅状态球，且离开 Connected/Detecting/Connecting 即 `stop()`）；页面切换为一次性动画；无 `AnimationController` 泄漏。
> ~~「仅连接中 / 已连接运行」且「全项目 1 个 AnimationController」~~ 为 **Historical Specification**（见 §10 章头与 §10.6）。

---

## 八、架构

```
lib/
├── design/     colors / spacing / radius / typography / motion / shadows
├── app/        应用装配 + 主题 + 导航
├── core/       模型 + 服务抽象接口 + 工具
├── data/       Mock 服务实现（可替换）
└── presentation/
    ├── shell/      标题栏 / 侧边栏 / 页面切换 / 托盘 / 快捷键
    ├── widgets/    InfoGroup / SettingTile / AnimatedNumber（共享）
    └── pages/      六个页面 + 各自 widgets 子目录
```

- `AppController`（`ChangeNotifier`）为唯一状态源，注入四大服务接口。
- 服务接口定义在 `core/services/`，实现在 `data/services/`（当前为 Mock）。

---

## 九、所需接口清单（业务能力 ↔ UI 消费点）

> 以下为 UI 已预留消费点的能力。接口签名存在于 `core/services/`（**既有接口在 Phase 1 中一字未改**）；
> 「当前状态」列为 **Phase 1 真实接入后**的实际情况，落地细节与实测坑见 §41。

| # | 接口 / 能力 | UI 消费位置 | 期望返回 / 行为 | 当前状态 |
|---|---|---|---|---|
| 1 | 网络可达性检测 | 首页状态文案、启动检测 | 是否联网、校园网是否可达、认证服务器是否可探测 | **真实**（`GET /api/status`；浅探测 `network.online = null` = 「未测」，不等同 false） |
| 2 | 连接 / 断开 | 首页主按钮、连接页、托盘菜单 | 认证登录（学校+账号+密码）、登出、重连；成功/失败状态 | **只读真实状态**：`connect()` 触发深探测并如实回报当前可达性；**触发 `POST /api/login` 与断开 → Phase 1B**（后端无断开端点，不伪造） |
| 3 | 实时指标 | 首页 IP / 延迟 | 内网 IP、延迟 ms（可选上下行速率） | **IP 真实**（`status.network.ip`）；**延迟 = 客户端实测**的一次 HTTP 往返（tooltip 已标注）；公网 IP 后端不提供 → 显示占位 |
| 4 | 自动连接 | 首页开关、侧边栏底部、设置 | 开关生效；断线自动重连；失败重试 | Mock（仅配置） |
| 5 | 开机启动 / 启动检测 | 设置「开机启动」「启动检测」 | 写注册表或计划任务；启动时自动检测并连接 | Mock |
| 6 | 日志读写 | 日志页 | 分级日志（INFO/SUCCESS/WARNING/ERROR）写入、读取、保留天数、导出 | **读取真实**（`GET /api/logs` → `entries[]`；映射 `debug/info→info`、`warn→warning`、`error→error`，**不造 success**）；写入/清空后端未提供 |
| 7 | **连接历史**（新增） | 连接历史页 | 按日分组的连接记录：时间、事件类型（成功/失败/重连）、描述 | **真实**（`GET /api/history`，游标分页；见 §45） |
| 8 | **设备与网络信息**（新增） | 网络信息页 | 系统版本、电脑名、网卡型号、MAC、IP、DNS、信号强度 | **真实**（SSID/WiFi/IP/网关/DNS/电脑名来自 `/api/status` + 本机；公网 IP / MAC / 信号强度 / 信道 / 网卡型号明确「暂未获取」） |
| 9 | **失败原因细分**（新增） | 连接页错误提示、历史页 | 错误码/文案：密码错误、账号欠费、被限制、服务器不可达 | 仅通用文案 |
| 10 | 状态变更推送 | 托盘状态行、SnackBar | 状态变化时回调，驱动托盘菜单与提示刷新 | UI 已预留调用点 |
| 11 | 配置持久化 | 全部设置项（含外观 / 关闭行为） | 设置项保存到本地并在启动时恢复 | **已落盘** `%APPDATA%\CampusLink\settings.json`（`FileSettingsRepository`，防抖 + 退出兜底） |
| 12 | **本地文件选择器**（新增） | 设置 → 外观 → 使用本地图片 | 弹出 Windows 原生文件对话框，返回选中图片路径（png/jpg/webp/bmp） | 现为路径手输 |
| 13 | **图片元数据读取**（可选） | 设置 → 外观 → 焦点预览 | 原图宽高比，用于精确绘制裁切框 | 由解码结果推断 |

**接口契约要求（建议）**：
- 所有状态以 `ConnectionStatus`（connected / connecting / disconnected / error）枚举回流，UI 依此驱动状态文案配色与动效。
- 日志统一带 `LogLevel` 与时间戳，UI 依此做等级过滤与着色。
- 连接历史条目建议结构：`{ time: DateTime, type: enum(success|failed|reconnect), message: String }`。

---

## 十、v2.3 沉浸背景系统

> ⚠️ **Historical Specification**：本章含历史数值 —— 全局暗幕、单层遮罩、侧栏/状态球旧透明度、以及“全项目仅 1 个 `AnimationController`”。
> **当前实现**：**无全局暗幕**（`AppBackground.overlayOpacity = 0`），遮罩改为**分区矩阵**（首页 8–16% / 连接 15–22% / 历史 12–20% / 网络 15–22% / 设置 18–26% / 日志 25–35%）；
> `AnimationController = 2`（Splash one-shot + 状态球 state-bound），**Persistent Runtime = 0**，`repeat() = 1`（见 §15 / §17）。

> 图片是本版本的核心视觉资产：目标占据 **70%–80% 视觉面积**，UI 像浮在图片上的系统工具。

### 10.1 背景模块（`presentation/widgets/background/`）
| 文件 | 职责 |
|---|---|
| `background_config.dart` | 配置模型：图片路径、Focal Point（alignment）、scale、遮罩强度、开关 |
| `image_background.dart` | 图片层：`BoxFit.cover` + 焦点 + 缩放；高质量重采样 + 解码缓存 |
| `app_background.dart` | 最底层容器：三层栈（图片 → 遮罩 → UI），无背景动画 |

### 10.2 层级结构
```
Layer 1  原始图片   cover + Focal(alignment) + scale，FilterQuality.high
Layer 2  轻量遮罩   透明黑 0.05–0.50（默认 0.20），按页面可调
Layer 3  UI         Acrylic 侧栏 | 内容半透明 | 状态球低不透明
```

### 10.3 各区域透明度
| 区域 | 处理 | 效果 |
|---|---|---|
| 侧边栏 | `BackdropFilter(blur σ=20)` + `rgba(20,20,25,0.65)` | 图片透过毛玻璃可见，不被完全遮挡 |
| 内容区 | `rgba(13,15,18,0.45)` | 背景隐约透出 |
| 首页 Network Center | `rgba(13,15,18,0.22)` | 遮挡最少，最大展示图片 |
| 状态球 | 填充 0.06 / 环 0.30 / 柔光 0.04–0.07 | 仅剩细环与图标，不形成大面积遮挡 |

### 10.4 Focal Point（主体保护）
- `alignment.x` 为负 → 裁切窗口偏向图片左侧 → **画面内容右移**；正值相反。
- `scale`（默认 1.15）轻微放大，配合焦点继续右移且**不露白边**。
- 当前默认：`alignment(-1.0, 0)` + `scale 1.15`。

### 10.5 图片主题自适应（规格第九节）

启动或换图时，对图片做一次 **48px 宽采样**，按 `0.2126R + 0.7152G + 0.0722B` 求平均亮度（跳过透明像素）并分档：

| 分档 | 判定 | 遮罩 | 侧栏 Acrylic |
|---|---|---|---|
| dark | 平均亮度 < 0.33 | **0.10** | 0.60（更透） |
| medium | 0.33 – 0.62 | 0.20 | 0.65 |
| bright | > 0.62 | **0.32** | 0.75（更实） |

- 分档结果驱动：背景遮罩强度、侧栏毛玻璃不透明度。
- 亮图自动加深遮罩保证文字可读，暗图减少遮罩避免过度压暗。
- 接入点：`AppController.detectBackgroundBrightness()`；`AppShell` 启动时检测一次，**换图自动重检**。
- 性能：仅启动/换图各采样一次，非常驻计算；失败静默沿用当前档位。
- 当前背景（夜景暗图）自动判定为 `dark` → 遮罩 0.10、侧栏 0.60。

### 10.6 画质与性能
- 画质：`FilterQuality.high` + `isAntiAlias`，`ResizeImage.resizeIfNeeded(cacheWidth)`（小图按原始分辨率解码，大图降采样）。
- 性能：
  - 图片**只 decode 一次**（`ImageProvider` 缓存 + `gaplessPlayback`），页面切换不重复解码。
  - 背景层包 `RepaintBoundary`，与 UI 重绘隔离。
  - 背景**无任何动画**（禁止动态移动）。
  - ⚠️ **Historical Specification**（原文）：~~常驻动画仅状态球呼吸，且仅在「连接中 / 已连接」运行，断开即 `stop()`；全项目仅 1 个 `AnimationController`。~~
  **当前实际实现**：
  ```text
  AnimationController = 2
    Splash     → One-shot        → 1
    Status Orb → State-bound     → 1
  Persistent Runtime → 0
  repeat()           → 1（仅 Status Orb）
  Connected             → 呼吸 scale 1.0→1.03（1800ms / easeInOutSine）
  Detecting / Connecting → 仅柔光明暗（不旋转、不 scale）
  Disconnected / Error   → stop()
  ```
- 已知项：连接状态下 Mock 速率定时器 1Hz 触发一次 `notifyListeners()`（低频，背景不重建解码）。

### 10.7 背景设置（设置页「外观」分组）
| 项 | 控件 |
|---|---|
| 背景图片 | 96px 缩略预览（`cacheWidth: 480`） |
| 遮罩透明度 | `Slider` 5%–50% |
| 图片位置 | `DropdownMenu` 偏左 / 居中 / 偏右 |
| 恢复默认 | `SettingTile`（onTap） |

状态接入：`AppController` 新增 `background` + `updateBackground()` + `resetBackground()`（增量扩展，未重写状态管理）。

### 10.8 v2.3 修改文件清单
**新增**
- `lib/presentation/widgets/background/background_config.dart`
- `lib/presentation/widgets/background/image_background.dart`
- `lib/presentation/widgets/background/app_background.dart`
- `lib/presentation/widgets/background/background_brightness.dart`（亮度自适应）
- `lib/presentation/pages/settings/widgets/appearance_settings_group.dart`
- `assets/images/background/background.jpg`

**修改**
- `lib/presentation/shell/app_shell.dart`（接入 `AppBackground`、内容半透明层、改读控制器背景）
- `lib/presentation/shell/sidebar.dart`（Acrylic 毛玻璃）
- `lib/presentation/controllers/app_controller.dart`（背景状态 + 更新/恢复方法）
- `lib/presentation/pages/dashboard/widgets/network_status_widget.dart`（降低不透明度）
- `lib/presentation/pages/settings/settings_page.dart`（加入外观分组）
- `lib/presentation/pages/{connection,logs,history,devices,settings}/*`（Scaffold 背景透明）
- `pubspec.yaml`（声明背景图资源）

---

## 十一、v2.4 极致精修（Premium Desktop）

> ⚠️ **Historical Specification**：本章为 v2.4 记录，以下内容**均已过期**：
> - 「状态球 **168px** 四层 / 填充 0.05」（§11.5）→ 当前 **144px**（Glow 4–8% / Ring 1.2px / Inner Glass 4% + σ6 / 语义图标 ≈43px），见 **§15.2**
> - 「侧栏底部状态区：自动连接 + **当前网络状态**」（§11.4）→ 当前**底部只保留 Auto Connect**（§15.6 / §17.5）
> - 窗口进入动画（`window_enter_animation.dart`）→ 已移除
> - §11.9 文件清单中的 `app_shell.dart`「进入动画 / ESC」描述亦属该时期实现

> 目标：从「好看的工具软件」升级为「高级系统级桌面应用」。
> 只改 `presentation/` 与 `design/`，未触碰 `core/services`、`data/services`，未重写业务逻辑。

### 11.1 设计原则
Calm / Minimal / Professional / Premium / System Utility。
保持：无大量 Card、无 GridView、无渐变背景、无 3D、无廉价发光、无复杂动画。
新增强调：空间层次、微交互、玻璃材质、信息密度控制、桌面原生感。

### 11.2 Dynamic Acrylic Environment（背景四层）
```
Layer 1  原始图片（cover + Focal + 高清重采样）+ 极弱视差 ±3px
Layer 2  Color Adaptation：亮度分档 + 图片主色（ambientColor）
Layer 3  Acrylic Material：分区遮罩 + 侧栏玻璃 + 状态球内玻璃
Layer 4  UI
```

**按页面动态遮罩**（内容区面板）
| 页面 | 遮罩 | 说明 |
|---|---|---|
| Network Center | **0.12** | 遮挡最少，最大展示图片 |
| 连接管理 | 0.20 | — |
| 设置 | 0.25 | 表单可读性 |
| 日志 | **0.35** | 终端对比度 |
| 历史 / 网络信息 | 0.22 | 默认 |

**景深**：`background_depth.dart` —— 鼠标移动驱动背景 ±3px 位移，UI 固定；独立 StatefulWidget + `Transform.translate` + `RepaintBoundary` + 位移阈值节流，**不触发侧栏模糊重算**。

**环境色**：`background_tint.dart` —— 48px 采样，按色相分桶取占比最大桶均值（跳过近黑/近白/低饱和），得到 `ambientColor`；仅作用于侧栏玻璃（8% 叠加）与状态球光晕（≤12% 混色），**不写入主题、不改主题色**。启动/换图各计算一次。

### 11.3 窗口体验
- 标题栏 40px **三段式**：左 Logo + Campus Link / **中 当前页面标题** / 右 主题·最小化·关闭；关闭 Hover 为 Windows 红色危险态。
- 窗口进入动画：opacity 0→1、scale 0.96→1、220ms、easeOutCubic（`window_enter_animation.dart`，一次性）。

### 11.4 Sidebar（196px）
- 宽度 180 → **196**（令牌 `AppSpacing.sidebarWidth`）。
- 品牌区：Logo + Campus Link + 小字幕 **Campus Network Assistant**（12px，secondary）。
- 导航项：**38px** 高、**10px** 圆角、Hover `surfaceVariant 60%`、Selected `primary 12%`、**左侧 2px accent indicator**（Linear 风格）、140ms。
- 底部改为**状态区**：● 自动连接开关 + ● 当前网络状态。

### 11.5 Network Center（首页）
- 视觉中心 **Y 轴 45%**（`Alignment(0, -0.1)`，非完全居中）。
- 状态球 **168px 四层**：Ambient glow → Outer ring → **Inner glass**（局部 `ClipOval + BackdropFilter`，填充 0.05）→ Icon。
- 状态层级（macOS WiFi 面板）：小标题 `Campus Network` / 大标题 `Connected` / 网络名 / `IP` / `Latency`。
- 主按钮：**Floating Action Capsule 240×44**，hover 微上浮 -1px、press 缩放反馈；文案 `Connect / Connecting… / Disconnect / Retry`。

### 11.6 微交互与动效令牌
- `design/interactions/`：`hover.dart`（120ms + 可选上浮）、`press.dart`（80ms 缩放）、`focus.dart`（Tab 聚焦 + Enter 触发 + primary 40% outline）。
- `design/micro_motion.dart`：page 220 / hover 120 / press 80 / state 350，统一 `easeOutCubic`。
- 令牌扩展：spacing（196 / 38 / 56 / 40）、radius（navItem 10、pill 复用）、colors（ambient 8%、focus 40%、divider 8%）。

### 11.7 页面升级
- **日志**：Command Bar 搜索（**Ctrl+K** 聚焦，附快捷键提示）→ Filter Chips（全部/INFO/WARNING/ERROR）→ 日志；条目带**时间轴**（左侧圆点 + 细线）。
- **设置**：Group Header **11px uppercase secondary**；SettingTile **56 高**；Divider **8%**。
- **空状态**：`EmptyState`（Icon + 标题 + 描述，无 Card），覆盖日志 / 历史 / 网络信息。

### 11.8 无障碍
- 统一 `AppTooltip`（**500ms** 延迟），所有图标按钮必带 Tooltip。
- 键盘：Tab 遍历、Enter 触发（`AppFocus`）、**ESC** 取消焦点/退出、**Ctrl+K** 聚焦搜索、**Ctrl+Space** 快速连接。

### 11.9 v2.4 文件清单
**新增**：`design/micro_motion.dart`、`design/interactions/{hover,press,focus}.dart`、`widgets/background/{background_depth,background_tint}.dart`、`widgets/empty_state.dart`、`widgets/app_tooltip.dart`、`shell/window_enter_animation.dart`、`pages/logs/widgets/{log_search_bar,log_filter_chips}.dart`

**修改**：`app_shell.dart`（按页遮罩/进入动画/ESC）、`app_drag_bar.dart`（三段式）、`sidebar.dart`（196 + 状态区 + 环境色）、`quick_connect_shortcuts.dart`（ESC）、`dashboard_page.dart` + `network_status_widget.dart` + `primary_action_button.dart`、`logs_page.dart` + `log_list_item.dart`、`info_group.dart` + `setting_tile.dart`、`history_page.dart`、`app_controller.dart`（ambientColor + 联合检测）、`design/{spacing,radius,colors,motion}.dart`

---

## 十二、自检结果（v2.1 + v2.3 + v2.4）

> ⚠️ **Historical Specification**：本章数值为**当时的自检结果**，已过时。
> 当前数值（代码真值）：`AnimationController = 2`（Persistent Runtime **0**）、`BackdropFilter = 2`（Sidebar Acrylic + Status Orb Inner Glass）、`CustomPainter = 1`（仅状态球）、**Dart 文件 = 76**、`repeat() = 1`。以 **§17.7 / §20** 为准。

| 检查项 | 状态 |
|---|---|
| `flutter analyze` | ✅ 0 error |
| `flutter build windows --release` | ✅ 成功并启动 |
| UI 层硬编码颜色 | ✅ 0 处 |
| UI 层硬编码动画时长 | ✅ 0 处 |
| 禁用组件（`Card()` / `GridView` / `DataTable` / `FAB`） | ✅ 实际调用 0 处 |
| 设计令牌完整性 | ✅ colors / spacing / radius / typography / motion / shadows |
| 页面 ≤200 行、组件独立文件 | ✅ |
| 架构与服务接口未被修改 | ✅ |
| v2.3 背景系统（Step 1–7） | ✅ 全部完成 |
| 图片亮度自适应（规格第九节） | ✅ 已完成（48px 采样分档） |
| 截图检查 | ⚠️ 需人工确认（无法截取原生窗口） |
| v2.4 七个任务 | ✅ 全部完成（analyze 0 error、build 成功） |
| 服务层未被修改 | ✅ `core/services`、`data/services` 零改动 |
| UI 层硬编码时长 | ✅ 仅剩 `app/theme` 中 Tooltip 默认 400ms（业务 Tooltip 均用 AppTooltip 500ms） |

### 附：图标替换（额外交付）
- EXE 图标 `windows/runner/resources/app_icon.ico`、托盘图标 `assets/tray_icon.ico` 已替换为校徽多尺寸 ICO（16/24/32/48/64/128/256，白底转透明）。
- 转换工具留档：`tools/make_ico.ps1`（PNG → 多尺寸 ICO）。

---

## 十三、v2.5–v2.6 迭代与验收

> ⚠️ **Historical Specification**：本章为 v2.5–v2.6 的迭代记录（含当时的模型/数值）。**不作为当前实施依据**。

### 13.1 Personal Edition（v2.5）
| 能力 | 实现 |
|---|---|
| 智能焦点（主体保护） | `background_focus.dart`：48px 采样，「饱和度×明度」加权求主体质心 → 自动设 Focal Point（限幅 ±0.8） |
| 首页图片最大化 | 首页内容遮罩 `0.12 → 0.08`，图片可见区域 > 70% |
| Personal Branding | 标题栏 `Campus Link` + 副标题（**昵称优先**，未填写显示 `Personal Edition`）；设置 → 外观可填昵称 |
| 启动动画 | `personal_splash.dart`：黑幕淡出 → 背景显现 → Logo 成形 → 主页，总 **900ms** |
| 名字 | 应用固定深色（移除主题切换） |

### 13.2 品牌与图标
- 校徽（山西农业大学）用于：标题栏 30px / 侧栏（后移除）/ Splash 88px / 托盘 / EXE 图标
- 图标重建管线 `tools/make_icons_mono.ps1`：**单色红重建**（`t = (255 - min(RGB)) / (255 - baseRedMin)`），根治白边、发粉、方形残影；托盘图标 372KB → **17.5KB**
- 侧栏品牌区已删除（品牌只在标题栏一处，避免重复）

### 13.3 全局细节统一（v2.6）
| 维度 | 统一结果 |
|---|---|
| 字号 | 补 `label 13 / micro 11 / nano 10` 令牌，**硬编码 fontSize = 0 处** |
| 分隔线 | 全部走 `scheme.outline`；`dividerSubtleAlpha` 对齐 0.10 |
| Hover | 全部走 `AppColors.hoverAlpha = 0.06`，**硬编码 hover 值 = 0 处** |
| 圆角 | 面板 `lg(14)` / 行与输入 `md(10)` / 胶囊 `pill` |
| 颜色 | 新增 `scrim` / `acrylicBase` 令牌，**硬编码颜色 = 0 处** |

### 13.4 动效优化
| 场景 | 时长 | 说明 |
|---|---|---|
| 页面切换 | 220ms | 进场淡入 + `0.985→1` 缩放；**出场仅淡出**（不缩放） |
| 侧栏收起/展开 | 220ms | 宽度平滑过渡（原为瞬间跳变） |
| 内容遮罩切页 | 220ms | 明暗渐变（原为硬切） |
| 状态色变化 | 350ms | `AnimatedDefaultTextStyle` 颜色渐变 |
| 主按钮状态 | 220ms | `AnimatedSwitcher` 交叉淡入 |
| Hover / 按压 | 120 / 80ms | `AppHover` / `AppPress` |
| 启动 | 900ms | 一次性，播放完移除遮罩 |

删除冗余的 `window_enter_animation.dart`（与 Splash 冲突的双重启动动画）。

### 13.5 验收结果
| 检查项 | 结果 |
|---|---|
| `flutter analyze` | ✅ **0 error** |
| `flutter build windows --release` | ✅ 成功并启动 |
| `core/`、`data/` 改动 | ✅ **零改动** |
| 硬编码 fontSize | ✅ **0 处** |
| 硬编码颜色 | ✅ **0 处** |
| 硬编码动画时长 | ✅ **0 处** |
| 禁用组件（Card/GridView/DataTable/FAB） | ✅ **0 处** |
| **Runtime Persistent** `AnimationController`（长期常驻） | ✅ **0 个** |
| **One-shot** `AnimationController`（一次性 / 按状态） | ✅ Splash 1 个（播放完移除遮罩）+ 状态球 1 个（仅连接态运行，断开即 `stop()`） |
| `BackdropFilter` | ⚠️ ~~1 个~~ → **Historical**；当前 = **2**（Sidebar Acrylic + Status Orb Inner Glass），以 §17.7 为准 |
| Dart 文件 / 令牌文件 | 71 / 10 |
| 截图检查 | ⚠️ 需人工确认（无法截取原生窗口） |

### 13.6 已知遗留
1. **进程堆积**：因「关闭 = 隐藏到托盘」+ 反复构建测试，早期 10 个实例受系统保护无法由脚本结束，需手动清理（任务管理器 / 注销）。已实现**单实例保护**（`app/single_instance.dart`，本地端口握手 + 唤起已有窗口）防止复发。
2. 原始高清校徽源图被 IDE history 清理，当前 Logo 为 128px（自 ICO 提取），高 DPI 下略软。

## 十四、v2.6.1 Final UI Polish（历史基线 · 已被 §15 取代）

> ⚠️ **Historical Specification**
>
> 本章曾是 v2.6.1 的权威基线，**现已被 §15（v2.6.2 Final Design Baseline）取代**。
> 本章中与 §15 冲突的内容（**状态球一度被整体删除、Text Enhancement 默认 0.35**）**一律以 §15 为准**：
> - 状态球：v2.6.1 曾移除 → **v2.6.2 已恢复并冻结 144px 四层**（§15.2）
> - Text Enhancement：本章 0.35 → **当前唯一有效值 `AppTypography.enhancementDefault = 0.22`**（§15.6 / §17.2）
>
> 本章保留用于记录演进，**不作为当前实施依据**。

### 14.1 设计目标
「商业级 Windows 网络助手」而非数据后台：打开 1 秒知道网络状态、看到自己的背景图、动效克制、800×600 不拥挤、具备个人属性。全程**增量精修**，不重构架构、不改服务接口、不删功能。

### 14.2 品牌与昵称（规格第十一节）
| 项 | 规定 |
|---|---|
| 标题栏品牌 | **固定** `Campus Link` / `Personal Edition`，**不显示用户昵称** |
| 昵称位置 | **仅** 设置 → 外观 → **个性化名称（Personalization）** |
| 昵称为空 | 该处显示默认 `Personal Edition` |
| 约束 | 昵称**不改变**标题栏品牌文案；控制器由 `brandSubtitle` 改为 `displayName` |

### 14.3 首页 Network Center（状态球的最终决定）
按「减少而不是增加」原则演进，最终形态如下：

| 阶段 | 内容 | 结果 |
|---|---|---|
| v2.6.1-1 | 恢复 144px 四层状态球（Ambient Glow / Ring / Inner Glass / Center Icon） | 中心 KaiLogo 遮挡背景 |
| v2.6.1-2 | 删除中心 Logo，玻璃衬底 18%→4%、σ8→σ6 | 呈现「空环 + 柔光」 |
| v2.6.1-3（**已被取代**） | ~~移除整个状态球（组件文件删除）~~ | 首页零图形、零遮挡 —— **该状态已作废** |

> ⚠️ **Historical Specification**：v2.6.1 曾整体移除状态球；**v2.6.2 已恢复并冻结 144px 四层 Status Orb**。
> 当前实现以 **§15.2** 为准：四层 = Ambient Glow（4–8%）/ Ring（1.2px）/ Inner Glass（4% + σ6）/ Center Icon（≈43px 语义图标），CustomPainter = `_OrbPainter`（全项目唯一）。
> 下文「首页最终结构与反馈来源」中**去掉状态球的描述均属历史**。

首页最终结构与反馈来源：

```
Campus Network            ← 12px 弱化小标签
Connected / Connecting…   ← 24px 状态大字（状态色，AnimatedDefaultTextStyle 220ms 过渡）
Campus WiFi / No campus network detected
IP        10.xx.xx.xx
Latency   12 ms
[ Connect / Disconnect ]  ← 唯一主行动点（连接中：转圈 + 禁用）
─────────────
Auto Connect            ON
─────────────
Last Connected       08:20
```

- 状态反馈 = **状态大字颜色** + **主按钮文案/转圈**，不再依赖任何图形元素。
- 首页零 `Card`、零 `GridView`、零 `CustomPainter`、零常驻动画。
- 「启动检测」行从首页移除（能力保留在设置 → 连接分组）。

### 14.4 背景分区遮罩矩阵（规格第四节）
每页有规格区间，**实际值由图片亮度在该区间内插值**（暗图取下限以保持图片明亮，亮图取上限以保证可读）：

| 页面 | 规格范围 | 暗图 | 中｜亮图 |
|---|---|---|---|
| Network Center | 8%–16% | 8% | 12% / 16% |
| Connection | 15%–22% | 15% | 18.5% / 22% |
| History | 12%–20% | 12% | 16% / 20% |
| Network | 15%–22% | 15% | 18.5% / 22% |
| Settings | 18%–26% | 18% | 22% / 26% |
| Logs | 25%–35% | 25% | 30% / 35% |

- 实现：`AppShell._overlayForPage(page, brightness)`，枚举 `BackgroundBrightness` 映射 0 / 0.5 / 1 做线性插值。
- 全局暗幕已**移除**（`AppBackground.overlayOpacity = 0`），遮罩只由内容区按页绘制，并保留 220ms 过渡。
- 用户「额外遮罩」滑块语义改为 **在各页基准之上叠加**（0–15%，默认 0），不再覆盖分区策略。
- 首页原图可见度 ≈ **84%**（满足 ≥70%）。

### 14.5 背景智能构图（规格第五节）
设置 → 外观 → **背景图片** 内提供可拖动焦点预览：

- 预览为缩略图解码 `cacheWidth: 480`（低开销），实时按 `Alignment + scale` 重构图。
- 圆点 = 焦点，`GestureDetector(onPanDown/onPanUpdate)` 直接把落点归一化为 `Alignment(-1…1)`，拖到哪就以哪为主体。
- **缩放滑块 1.0–1.6×**（12 档），用于避开边缘裁切。
- 底层仍只保存 `Alignment + scale` 两个量，不引入额外数据结构。

### 14.6 背景图片生命周期（规格第六节）
```
用户图片 → BackgroundStore.adopt() → 复制到 %AppData%\CampusLink\backgrounds\background_<时间戳>.<ext>
                                   ↓ 失败（路径不存在 / 无权限 / 非法后缀）
                                   静默回退默认背景（SnackBar：图片不可用，已保持原背景）
```
- 程序内部**只用副本**，用户删除或移动原图、U 盘拔出都不会导致背景失效。
- 仅接受 `.png/.jpg/.jpeg/.webp/.bmp`，其他后缀按 `.png` 处理，避免写入异常内容。
- 换图后自动重算亮度 / 环境色 / 自动焦点（仅在图片变化时计算一次）。

### 14.7 Text Enhancement（规格第十节）
原「文字对比度」重定义为 **Text Enhancement（文字增强）**：

| 项 | 值 |
|---|---|
| 默认强度 | ~~0.35~~ → **Historical**；**当前唯一有效值 `AppTypography.enhancementDefault = 0.22`**（§15.6 / §17.2） |
| 组成 | 微弱投影（最高 0.55 透明度，blur 3–9）+ 中高强度追加 **0.6px 四向轻描边**（局部对比保护） |
| 禁止 | 强烈 Drop Shadow；高不透明黑边 |
| 令牌 | `AppTypography.enhancementDefault` / `shadowFor(enhancement)` |

### 14.8 日志页（规格第十七节）
- 页面遮罩取 **25%–35%** 区间（暗图 25%），不再整块背景被压黑。
- 终端面板 `#090909 @ 90%` 透明度：保留终端质感，但不成为满屏纯黑块。
- 其余保持：JetBrains Mono、`ListView.builder` + `Scrollbar`、RichText 时间/等级、SelectableText 正文、等级过滤（全部 / INFO / WARNING / ERROR）、复制 / 导出 / 清空、Ctrl+K 搜索。

### 14.9 关闭窗口行为（规格第十六节）
| 项 | 规定 |
|---|---|
| 默认行为 | 关闭 = **最小化到托盘**（保持后台运行） |
| 首次关闭 | 弹窗一次性说明：「Campus Link 会继续在后台运行」（说明自动连接/检测/托盘），按钮 **知道了**，确认后才隐藏 |
| 设置项 | 设置 → 高级 → **关闭窗口行为**：`最小化到托盘` / `直接退出`（SegmentedButton，`SegmentedButton` 实时生效） |
| 实现 | `app/close_behavior.dart`（`ChangeNotifier` 单例）+ `main.dart` 的 `_WindowCloseListener` 分流 + `AppShell` 负责弹窗 |

### 14.10 空状态规范（规格第十八节）
- **禁止**出现裸 `-`、`—` 作为空状态。
- 首页：IP 空 → `Not available`；最近连接空 → `No record yet`。
- 数据占位（控制器 ip/dns/mac）统一为可读文案 `Not available`。
- 列表型空状态使用 `EmptyState`（图标 + 标题 + 描述），日志 / 历史页已具备。

### 14.11 文件清单
**新增（3）**

| 文件 | 说明 |
|---|---|
| `presentation/widgets/background/background_store.dart` | 背景副本管理（AppData + 静默回退） |
| `app/close_behavior.dart` | 关闭窗口行为状态（托盘/退出 + 首次提示） |
| `presentation/pages/history/history_page.dart`（v2.1 起） | 连接历史页 |

**修改（11）**
`presentation/shell/app_shell.dart`（分区遮罩矩阵 + 首次关闭弹窗）、`shell/app_drag_bar.dart`（固定品牌文案）、`pages/dashboard/dashboard_page.dart`（移除状态球 + 按规格精简行 + 空状态文案）、`pages/settings/widgets/appearance_settings_group.dart`（焦点拖拽预览 / 缩放 / 额外遮罩 / Text Enhancement / Personalization / 本地图片）、`pages/settings/widgets/advanced_settings_group.dart`（关闭窗口行为）、`pages/settings/settings_page.dart`、`pages/logs/logs_page.dart`（终端 90% 透明）、`presentation/controllers/app_controller.dart`（`adoptBackground` / `displayName` / 默认增强强度 / 占位文案）、`widgets/background/background_config.dart`（遮罩语义与默认值）、`design/{spacing,typography}.dart`、`main.dart`（关闭分流）

**删除（1）**：`pages/dashboard/widgets/network_status_widget.dart` + `AppSpacing.statusOrbSize` 令牌。

### 14.12 验收结果（v2.6.1）
| 检查项 | 结果 |
|---|---|
| `flutter analyze` | ✅ **0 error / 0 warning** |
| `flutter build windows --release` | ✅ 成功并启动（固定 800×600） |
| 硬编码 fontSize / 颜色 / 动画时长（UI 层） | ✅ 0 / 0 / 0 |
| 禁用组件（`Card()` / `GridView` / `DataTable` / `FAB`） | ✅ 0 |
| 状态球残留引用 | ✅ 0（组件与令牌均已清除） |
| `core/`、`data/` 改动 | ✅ 零改动（Clean Architecture / 服务接口不变） |
| 常驻动画 | ✅ 0（首页零图形，无 `repeat()`） |
| 截图检查 | ⚠️ 需人工确认（无法截取原生窗口） |

### 14.13 已知边界
1. **本地图片选择**：未引入文件选择依赖，改为「路径输入 + 应用」；如需原生对话框，属新依赖（见第九章接口 12）。
2. **关闭行为设置**为内存态，应用重启回到默认「最小化到托盘」，持久化依赖接口 11。
3. **像素级观感**需人工肉眼确认（本环境无法截取原生窗口）。

---

## 十五、v2.6.2 Final Visual Refinement（**Historical Final Design Baseline · 已被 §21 取代**）

> ⚠️ **Historical Final Design Baseline**
> 本章的**视觉规则**（状态球 144px 四层、Sidebar 196/56、遮罩矩阵、Composition Shift、Safe Zone、Text Enhancement 0.22、BackdropFilter 2、CustomPainter 1）**仍由 §21 继承并继续有效**；
> 本章中被 §21 **覆盖的 Motion 部分**（页面切换曲线/位移、按钮按下幅度、状态球颜色与图标过渡、reduce-motion 行为）**以 §21 为准**。

> **本章为最高权威**。此前任何与本章冲突的描述一律以本章为准。
> 本轮定位：**减法**。不扩功能、不动架构，只提升完成度。

### 15.1 冻结的两条铁律
| 项 | 规定 |
|---|---|
| **状态球必须存在** | **144px** `CustomPainter` 四层：`Ambient Glow → Ring → Inner Glass → Center Icon`。**不得删除、不得改为纯文字、不得回退 168px** |
| **昵称只在设置里** | 标题栏固定 `Campus Link` / `Personal Edition`；昵称仅在 设置 → 外观 → **Nickname**（留空显示 Personal Edition），且**永不改变标题栏品牌** |

### 15.2 状态球实现（144px 四层）

> **Status Orb 唯一当前规则**：`144 × 144`；四层 = `Ambient Glow → Ring → Inner Glass → Center Icon`；**必须存在**。
> **CustomPainter = 1**，全项目唯一 CustomPainter 即 **`_OrbPainter`（Status Orb）**。
> **Safe Zone 不是 CustomPainter**——它由 `_SafeZoneOverlay` + `_DashedLine` 组成（见 §15.4）。
> 历史：`168px`（v2.4）与「删除状态球、首页零图形 / 零 CustomPainter」（v2.6.1）**均为 Historical Specification**，不得作为当前实现依据。
```
Layer 1  Ambient Glow   径向柔光 4%–8%（token：orbGlowConnected .08 / orbGlowConnecting .06 / orbGlowIdle .04）
Layer 2  Ring           1.2px 细环，直径 = 144 × 0.62；颜色随状态
Layer 3  Inner Glass    ClipOval(144 × 0.56) + BackdropFilter σ6 + 4% 衬底（不成深色圆块）
Layer 4  Center Icon    网络语义图标，144 × 0.30 ≈ 43px
```
| 状态 | 图标 | 颜色 | 动画 |
|---|---|---|---|
| Checking network | `sync` | Primary | 柔光轻微明暗反馈（**不旋转**） |
| Disconnected | `wifi_off` | Secondary Text | 静止 |
| Connecting | `sync` | Primary | 柔光轻微明暗反馈 |
| Connected | `wifi` | Success | 轻微呼吸 `1.0 → 1.03` / 1800ms |
| Error | `error_outline` | Error | 静止 |

禁止：霓虹、粒子、3D、强烈发光、巨大 Logo、持续旋转。

### 15.3 UI 状态文案统一（不改 core）
业务枚举 `ConnectionStatus` **保持 4 态不动**（`disconnected / connecting / connected / error`）。
UI 层新增 `presentation/controllers/network_ui_state.dart`：

```
NetworkUiState { detecting, disconnected, connecting, connected, error }
NetworkUiCopy  { state, title, subtitle, color, icon, actionLabel, busy }
NetworkUiStateResolver.resolve(status, {isDetecting, networkName, errorMessage})
```

| UI 状态 | 触发条件 | 标题 | 副标题 | 主按钮 |
|---|---|---|---|---|
| Detecting | `disconnected` + `isDetecting` | Checking network | Detecting campus network… | Checking…（loading） |
| Disconnected | `disconnected` | Disconnected | No campus network | Connect |
| Connecting | `connecting` | Connecting… | Authenticating… | Connecting…（loading） |
| Connected | `connected` | Connected | 网络名（缺省 Campus WiFi） | Disconnect |
| Error | `error` | Connection failed | 具体失败原因 | Retry |

- 首页状态球、标题、副标题、图标、颜色**全部取自同一 `NetworkUiCopy`**，页面不再各写一套状态逻辑。
- 「检测中」标记为 presentation 层字段 `AppController.isDetecting`（由「重新检测」驱动），**不污染 `core`**。

**Allowed Form-Gating Exception（唯一例外）**

> **`ConnectionPage` 对 `ConnectionStatus` 的直接使用仅用于交互门控**（连接中/已连接时禁止重复提交、局部连接状态提示），**不负责生成全局网络状态视觉语义**。
> 这是 **Allowed exception**，**不是第二套网络状态系统**，也不是状态链路违规。

**Not Allowed**：Dashboard / Status Orb / Primary Action Button / Tray 自行重新解释网络状态（必须经 `NetworkUiStateResolver`）。

### 15.4 P0 · Safe Zone 背景预览（设置 → 外观）
背景编辑器新增**极轻**安全区提示（1px 虚线，`AppColors.safeZoneAlpha = 0.26`）：

```
┌────────────────────────────┐
│░░░░░░│                      │  ← Sidebar Safe Zone（196px 覆盖带）
│░░░░░░│        ○             │  ← 状态球区域（内容区中心偏上，等比换算）
│░░░░░░│                      │
└────────────────────────────┘
```
- 无网格、无大面积半透明块，仅提示「哪里不要放主体」。
- 虚线步长取 `AppSpacing.safeZoneDash / safeZoneGap`（4 / 4）；侧栏宽度与窗口尺寸均取令牌（`sidebarWidth 196`、`windowWidth 800`）。

### 15.5 P1 · Composition Zones（主体位置自适应避让）
依据焦点（Focal Point）水平位置，对**内容视觉中心**做极小偏移：

| 条件 | 主体位置 | 内容偏移 |
|---|---|---|
| `Focal X < -0.35` | 偏左 | **+24px（向右让位）** |
| `Focal X > 0.35` | 偏右 | **-24px（向左让位）** |
| 其余 | 居中 | 0 |

- 应用于 **Network Center / Connection / History / Network** 四页（通过各自 padding 的左右差实现，**总宽度不变**，无溢出风险）。
- **Sidebar 永不移动**；偏移上限 `AppSpacing.compositionShift = 24`，阈值 `compositionCenterBand = 0.35`。
- 不引入任何「AI 主体识别」，完全手动可控。

### 15.6 本轮其他调整
| 项 | 变化 |
|---|---|
| 首页信息压缩 | 状态只出现一次；IP + 延迟改为**单行双指标**（数值 JetBrains Mono + 极小标签），无 Card |
| 主按钮 | 240×44 令牌化（`primaryButtonWidth/Height`）、hover 微浮、press 80ms、loading 明确 |
| Sidebar 减重 | Normal 完全透明 / Hover **4%**（`sidebarHoverAlpha`）/ Selected **10%**；**删除底部「当前网络状态」行**，只剩 Auto Connect |
| Text Enhancement | 默认 **0.35 → 0.22**；轻描边阈值 `0.5 → 0.75`、透明度 `0.22 → 0.18` |
| Blur | 保持 **仅 2 处**：Sidebar Acrylic + 状态球 Inner Glass（内容区/设置分组无 backdrop） |
| 背景遮罩 | 分区矩阵不变（首页 8–16%、日志 25–35%），未新增大面积暗幕 |

### 15.7 验收结果（v2.6.2）
| 检查项 | 结果 |
|---|---|
| `flutter analyze` | ✅ **0 error / 0 warning** |
| `flutter build windows --release` | ✅ 成功并启动（800×600） |
| `core/` / `data/` 改动 | ✅ **零改动** |
| 硬编码 fontSize / 颜色 / Duration（UI 层） | ✅ 0 / 0 / 0 |
| 禁用组件（Card / GridView / DataTable / FAB） | ✅ 0 |
| Runtime Persistent `AnimationController` | ✅ **0** |
| One-shot `AnimationController` | ✅ Splash 1 + 状态球 1（按状态运行） |
| 实机像素级视觉 | ⚠️ **截图无法自动获得**，需人工肉眼确认（重点：Safe Zone 轻重、±24px 偏移是否自然） |

### 15.8 UI 冻结声明
本轮之后 **UI 进入冻结**：不再新增效果、不再扩张功能、不再改动 `core/` 与 `data/`。
后续需求一律进入「接口清单（第九章）」由业务侧实现，UI 仅在必要时做最小适配。

---

## 十六、v2.6.2 Visual QA 与一致性收敛（QA 记录）

> 本轮不新增设计，只做 **Visual QA → 架构一致性检查 → 最小修正 → 构建验证**。
> 设计规则仍以第十五章为准；本章记录 QA 后的**实现现状**。

### 16.1 审计方式与限制
| 项 | 结果 |
|---|---|
| `git status` | ⚠️ **不可用**：该目录非 git 仓库（`fatal: not a git repository`），审计改为文件级检索 |
| 检索项 | `CustomPainter` / `BackdropFilter` / `AnimationController` / `repeat()` / `Card(` / `GridView` / `DataTable` / `FloatingActionButton` / `fontSize:` / `Color(` / `Duration(` / `ConnectionStatus` / `isDetecting` / `nickname` / `brandSubtitle` / `displayName` / `ambientColor` / `compositionShift` / `safeZone` / `overlayOpacity` |

### 16.2 审计发现的真实问题（4 项）
| # | 问题 | 违反规则 | 修正 |
|---|---|---|---|
| 1 | 上次迭代新增的 `_SafeZonePainter`（背景预览虚线）是**第二个 CustomPainter** | §三「唯一允许的 CustomPainter 是 144px 状态球」 | 改为纯 Widget 虚线：`_SafeZoneOverlay` + `_DashedLine`（1px 线段拼接，dash 4 / gap 4 / alpha 0.26），**视觉与参数不变** |
| 2 | `PrimaryActionButton` 自持 `ConnectionStatus` 判断（第三套状态逻辑） | §五「主按钮只消费 `NetworkUiCopy`」 | 入参改为 `NetworkUiCopy copy`，加载/文案全部来自解析器 |
| 3 | `Sidebar` 仍接收 `statusLabel` / `statusColor`，收缩态重复表达网络状态 | §五 / §九「侧边栏不得有独立状态逻辑、底部只保留 Auto Connect」 | 删除两个字段与参数；收缩态 Tooltip 仅表达「自动连接已开启/已关闭」 |
| 4 | `AppShell` 托盘菜单用 `StatusStyle.resolve` 另取一份文案 | §五「全应用文案单一来源」 | 托盘改用 `NetworkUiStateResolver` → `copy.title` |

### 16.3 修正后的状态链路（唯一）
```
ConnectionStatus（core，4 态不动）
        ↓  NetworkUiStateResolver.resolve(status, isDetecting:)
NetworkUiCopy { state, title, subtitle, color, icon, actionLabel, busy }
        ↓
Status Orb ｜ 状态标题 ｜ 副标题 ｜ Primary Action Button ｜ 托盘菜单
```
- `isDetecting` 属 presentation（`AppController.isDetecting`，由「重新检测」驱动），**core 未参与**。
- `StatusStyle`（`core/utils/`）在 presentation 层**已零引用**；因属 core 冻结范围，**未删除**，仅登记。

### 16.4 本轮修改文件（6）
| 文件 | 修改内容 | 原因 |
|---|---|---|
| `pages/settings/widgets/appearance_settings_group.dart` | `_SafeZonePainter` → `_SafeZoneOverlay`/`_DashedLine`；新增 `displayName` 参数用于 Nickname 副标题 | 唯一 CustomPainter 规则；`displayName` 统一 |
| `pages/dashboard/widgets/primary_action_button.dart` | 入参 `ConnectionStatus` → `NetworkUiCopy` | 单一状态来源 |
| `pages/dashboard/dashboard_page.dart` | 主按钮传 `copy: ui`；指标改为**同行**「标签 + 数值」 | 单一来源；§七 紧凑信息行 |
| `shell/sidebar.dart` | 删除状态字段/参数；收缩态语义收敛 | §五 / §九 |
| `shell/app_shell.dart` | 托盘文案走解析器；Sidebar 调用瘦身；导入 `network_ui_state` 取代 `status_style` | §五 |
| `pages/settings/settings_page.dart` | 传入 `controller.displayName` | §十六 |

**Design Token**：本轮**无新增**（Safe Zone 复用 `safeZoneDash/safeZoneGap/safeZoneAlpha`、`sidebarWidth/windowWidth`）。

### 16.5 QA 后实现现状（可复核）
| 指标 | 值 |
|---|---|
| CustomPainter 类 | **1**（仅 `_OrbPainter`，144px 状态球） |
| BackdropFilter | **2**（Sidebar Acrylic + Orb Inner Glass） |
| AnimationController | **2**：Splash（one-shot） + 状态球（state-bound） |
| · Runtime Persistent | **0** |
| `repeat()` | **1**（仅状态球；Disconnected / Error `stop()`） |
| 硬编码 fontSize / Color / Duration | 0 / 0 / 0 |
| Card / GridView / DataTable / FAB | 0 / 0 / 0 / 0 |
| `brandSubtitle` | 已不存在（统一 `displayName`） |

### 16.6 800×600 高度预算（计算值）
```
可用内容高 = 600 − 标题栏 40 = 560px
Network Center 实际 ≈ 500px  → 首屏免滚动 ✅（静态布局估算，非运行时硬编码尺寸）
Connection / History / Network / Settings → 允许垂直滚动 ✅
Logs：Header 40 + Search 40 + Filter ~32，Terminal 占剩余高度 ✅
SettingTile 高度 = token tileHeight = 56px（未为塞屏而缩小）✅
```

### 16.7 遗留与人工视觉检查（须人眼确认）
**本轮未获得任何实际窗口截图，不做也不声称完成人工视觉验收。** 待确认项：

1. Status Orb 是否过强（Glow 4–8% / Ring 1.2px 是否弱于 Connected 标题）
2. Safe Zone 虚线是否**平时几乎注意不到**，方框位置与实际状态球落点是否一致
3. Composition Shift ±24px 是否出现「歪斜感」
4. 800×600 下 Network Center 首屏、Settings 的 Appearance/Advanced、Logs 密度
5. Sidebar 收缩态图标对齐与 Tooltip 完整性
6. `isDetecting` 目前仅由「重新检测」触发，**启动检测尚未接入**（需业务侧检测事件，属第九章接口范畴）

---

## 十七、v2.6.2 Final Freeze Audit（冻结审计记录）

> 本章记录 **Final Freeze Audit** 的审计差异、最小修正与最终指标。
> 设计规则仍以第十五章为准；QA 过程见第十六章；本章为**冻结前最后一次审计**。

### 17.1 审计方法与限制
| 项 | 结果 |
|---|---|
| `git status` | ⚠️ **不可用**：目录非 git 仓库（`fatal: not a git repository`），采用文件级静态检索 |
| 检索项 | `CustomPainter` / `BackdropFilter` / `AnimationController` / `repeat()` / `Card(` / `GridView` / `DataTable` / `FloatingActionButton` / `fontSize:` / `Color(` / `Duration(` / `ConnectionStatus` / `NetworkUiState` / `NetworkUiCopy` / `NetworkUiStateResolver` / `isDetecting` / `displayName` / `brandSubtitle` / `ambientColor` / `compositionShift` / `safeZone` / `overlayOpacity` / `StatusStyle` / `Curves.` |

### 17.2 差异清单（问题 → 当前实现 → v2.6.2 要求 → 是否修改）
| # | 问题 | 当前实现（审计前） | v2.6.2 要求 | 修改 |
|---|---|---|---|---|
| 1 | 状态球呼吸曲线 | `AnimatedBuilder(_controller)` 直接取 `value` → **线性三角波** | §6：`1.0 → 1.03`、1800ms、**`easeInOutSine`** | ✅ **P0 修正** |
| 2 | AppShell 状态映射 | `_showStatusSnackBar` 直接用 `ConnectionStatus.connected/error/disconnected` 自写文案与颜色 | §7：AppShell **不得重新编写网络状态映射** | ✅ **P0 修正** |
| 3 | CustomPainter 数量 | 1（仅 `_OrbPainter`）；Safe Zone 为 Widget 虚线 | §4：唯一允许 CustomPainter = 状态球 | ➖ 已符合，不改 |
| 4 | Text Enhancement | token `0.22`，controller 引用 token，UI 动态显示 | §5：`0.22`，描边阈值 0.75 / 0.18 | ➖ 已符合，不改 |
| 5 | BackdropFilter | 2（Sidebar Acrylic + Orb Glass） | §12：= 2 | ➖ 已符合，不改 |
| 6 | Composition Shift | padding 差值 ±24px，全 token | §10：token、不改宽度、不动 Sidebar | ➖ 已符合，不改 |
| 7 | Safe Zone | 1px 虚线 dash4/gap4/alpha .26，纯 Widget | §11：保持极轻、无网格 | ➖ 已符合，不改 |
| 8 | `isDetecting` 生命周期 | `recheckNetwork()` 内 `try { setDetecting(true) … } finally { setDetecting(false) }` | §8：异常必须恢复 false | ➖ 已符合，不改 |
| 9 | Nickname / `brandSubtitle` | `displayName` 统一；`brandSubtitle` 全库 0 | §14：标题栏固定品牌 | ➖ 已符合，不改 |
| 10 | `StatusStyle` | presentation 引用 0，仅剩自身声明 | §16：保持现状、不删 core、仅记录 | ➖ 记录，不改 |

### 17.3 P0 修正详情
**(1) 状态球呼吸曲线（`network_status_widget.dart`）**
```dart
_controller = AnimationController(vsync: this, duration: AppMotion.breathe);
// 新增：easeInOutSine（AppMotion.symmetric）
_breath = CurvedAnimation(parent: _controller, curve: AppMotion.symmetric);
// 渲染改为消费曲线值
AnimatedBuilder(animation: _breath, builder: (context, _) { final t = _breath.value; … })
```
生命周期不变：`Connected` 呼吸；`Detecting / Connecting` 仅柔光明暗（**无旋转、无 scale**）；`Disconnected / Error` → `stop()` 且 `value = 0`（`CurvedAnimation` 在 0 处安全归零）。

**(2) AppShell 状态映射（`app_shell.dart`）**
```dart
final copy = NetworkUiStateResolver.resolve(status);
final prevState = NetworkUiStateResolver.resolve(prev).state;
// 判定与颜色全部来自 copy，不再直接比较 ConnectionStatus
if (copy.state == NetworkUiState.connected)      … '校园网连接成功'
else if (copy.state == NetworkUiState.error)     … '连接失败：账号或密码错误'
else if (copy.state == NetworkUiState.disconnected && prevState == NetworkUiState.connected) … '已断开连接'
backgroundColor: copy.color.withValues(alpha: 0.92)
```

### 17.4 未修改区域（架构冻结）
| 区域 | 修改数 |
|---|---|
| `lib/core/` | **0** ✅ |
| `lib/data/` | **0** ✅ |
| `lib/core/services/`、`lib/data/services/` | **0** ✅（接口与 Mock 未动） |
| Provider / 架构 / 依赖 / 主色 / 窗口尺寸 | **均未改动** ✅ |

### 17.5 状态链路（最终确认）
```
ConnectionStatus（core，4 态）→ NetworkUiStateResolver → NetworkUiCopy → { Orb, 标题, 副标题, 主按钮, 托盘, SnackBar }
```
| 消费点 | 结论 |
|---|---|
| Status Orb | ✅ 只消费 `NetworkUiCopy` |
| 状态标题 / 副标题 | ✅ 只消费 `NetworkUiCopy` |
| Primary Action Button | ✅ 入参即 `NetworkUiCopy`，内部无 `ConnectionStatus` |
| Tray 状态文案 | ✅ `copy.title` |
| AppShell（SnackBar） | ✅ 本轮修正后经解析器判定与着色 |
| Sidebar | ✅ 无网络状态字段，仅 Auto Connect |
| Dashboard | ✅ 页面内零 `ConnectionStatus` 引用 |

**已记录（未修改）**：`connection_page.dart` 仍以 `ConnectionStatus` 做**表单门控**（连接中/已连接时禁止提交）与内联提示——属既有交互设计，按 **Minimal Change** 原则不改，登记备查。
**已记录（未修改）**：`core/utils/status_style.dart` 在 presentation 无引用，标为 **Deprecated / Do Not Use**，因 core 冻结不删除、不加注释。

### 17.6 800×600 QA
| 页面 | 结论 |
|---|---|
| Network Center | ✅ 首屏免滚动（未缩小字体 / 状态球 / 按钮）。可用内容高 = 600 − 标题栏 40 = **560px**；内容 **≈500px** —— ⚠️ **500px 为静态布局估算，不是运行时硬编码尺寸**，代码中不得将页面写成固定 500px |
| Connection / History / Network / Settings | ✅ 均 `ListView` 可滚动；SettingTile 高 = token 56（未压缩） |
| Logs | ✅ Header 40 + Search 40 + Filter ≈32，终端占剩余高度 |

未发现 `RenderFlex overflow` 迹象；无重复巨大 vertical gap（全部走 `AppSpacing` 阶梯）。

### 17.7 最终结构指标（实际扫描）
```
CustomPainter : 1      BackdropFilter : 2      AnimationController : 2
Persistent AnimationController : 0     repeat() : 1（仅状态球）
Card( : 0    GridView : 0    DataTable : 0（唯一命中为注释「不使用 DataTable」）    FAB : 0
硬编码 fontSize / Color / Duration : 0 / 0 / 0
brandSubtitle : 0      StatusStyle presentation 引用 : 0（全库仅自身声明 1）
```

### 17.8 Build
```
flutter analyze                  : 0 error / 0 warning
flutter build windows --release  : 成功（固定 800×600，启动验证通过）
```

### 17.9 人工视觉 QA（仍待确认）
**本轮未获得任何真实运行窗口截图，不进行也不声称完成人工视觉验收。**
1. Status Orb 是否过强（Glow 4–8% / Ring 1.2px 是否弱于 `Connected` 标题）
2. Safe Zone 虚线是否几乎不可见、方框与状态球落点是否吻合
3. Composition Shift ±24px 是否自然
4. 800×600 实机：Network Center 首屏、Settings 的 Appearance/Advanced、Logs 密度
5. Sidebar 收缩态对齐与 Tooltip 完整性
6. **本轮唯一可感知的视觉变化**：呼吸曲线由线性改为 `easeInOutSine` 后的观感

### 17.10 结论
**PASS WITH MANUAL VISUAL QA PENDING**
无未解决的实际代码问题；`core/` `data/` `services/` 全部 0 修改；结构指标全部达标；仅剩人眼确认项与 2 项已登记的不修改事项。v2.6.2 为**内部一致、代码一致、可长期冻结**的最终 UI 基线。

---

## 十八、v2.6.2 Documentation Consistency Cleanup（文档一致性整理记录）

> **性质**：纯文档整理（Documentation Consistency Cleanup）。**不改变 Design Baseline**，**不修改任何代码**。
> Design Baseline 仍为 **§15 v2.6.2**。

### 18.1 范围
| 项 | 内容 |
|---|---|
| 修改对象 | 仅 `docs/UI设计报告.md` |
| 未修改 | 全部 Flutter 代码、`lib/core/`、`lib/data/`、服务接口、`pubspec.yaml` |
| 目标 | 当前规范无歧义；历史内容不被误认为当前要求；QA/审计与设计规范分层；冻结条件明确；历史演进完整保留 |

### 18.2 解决的文档冲突
| 冲突 | 原文旧值 | 当前最终值 | 处理方式 |
|---|---|---|---|
| **Status Orb** | §5.1 / §14.3：v2.6.1 一度整体移除，「首页零图形」 | **144px 四层必须存在**（§15.2） | §5.1 / §14.3 加 ⚠️ Historical Specification，明确「v2.6.1 移除 → v2.6.2 恢复并冻结」；不删除历史记录 |
| **CustomPainter** | §10 / §12 语义曾为「仅侧栏/零 CustomPainter」 | **唯一允许 = 144px Status Orb（`_OrbPainter`）** | §十 / §十二 加历史标记并写明当前值；Safe Zone 明确为 **Widget-based dashed overlay**（`_SafeZoneOverlay` / `_DashedLine`），不得写作 CustomPainter |
| **Text Enhancement** | §11.6 时期 0.35（§14.7 亦为 0.35） | **`enhancementDefault = 0.22`**；描边阈值 0.75 / 透明度 0.18 | §14 章头与 §14.7 行标注 Historical；写明当前唯一有效值 |
| **Sidebar** | §四 演进值 220 → 180；曾含「自动连接 + 当前网络状态」 | **196 / 56**；Normal 透明 / Hover 4% / Selected 10%；**底部只保留 Auto Connect** | §四 加历史标记 + 当前值；§三 ASCII 中的 180px 标注为历史 |
| **AnimationController** | §10 / §12：「全项目仅 1 个」 | **2**（Splash one-shot + Status Orb state-bound）；**Persistent Runtime = 0**；`repeat() = 1` | §十 / §十二 标注历史，指向 §17.7 |
| **BackdropFilter** | §十二：「1 个（侧栏 Acrylic）」 | **2**（Sidebar Acrylic + Status Orb Inner Glass） | §十二 行内标注 Historical → §17.7 |
| **页面遮罩（Overlay）** | §十：全局暗幕 / 单层遮罩 | **无全局暗幕**（`AppBackground.overlayOpacity = 0`）；**分区矩阵**：首页 8–16% / 连接 15–22% / 历史 12–20% / 网络 15–22% / 设置 18–26% / 日志 25–35% | §十 加历史标记并给出当前矩阵 |
| **Composition Shift** | 历史无此项 | `Focal X < -0.35 → +24px`、`> 0.35 → -24px`、其余 0；走 `AppSpacing.compositionShift` / `compositionCenterBand`；**仅改变内容视觉中心**，不动 Sidebar / 标题栏 / Focal Point / 滚动区宽度 / 内容总宽度 / 窗口尺寸 | 保留 §15.5 为唯一规则来源；文档不把它写成硬编码布局规则 |

### 18.3 权威层级（清理后）
```
L1  §15 v2.6.2 Final Design Baseline   ← 唯一当前设计规范
L2  §16 Visual QA  |  §17 Final Freeze Audit   ← 实现事实与审计，不覆盖 L1
L3  §2–§14   ← 历史演进（含 v2.1 / v2.3 / v2.4 / v2.5 / v2.6 / v2.6.1）
```
- 文档头部新增 **Current Authority** 区块与 6 条权威规则，阅读者第一眼即可定位执行依据。
- §〇.1 明确：**追加记录章节 ≠ 升级版本号**；纯 QA / 审计 / Bug Fix / 文档整理不改变 Design Baseline。

### 18.4 是否修改代码
| 区域 | 结果 |
|---|---|
| Flutter 代码 | **No changes** |
| `lib/core/` | **0** |
| `lib/data/` | **0** |
| `services`（core/data 下接口与 Mock） | **0** |
| `pubspec.yaml` / 依赖 / 主题 / 尺寸 | **0** |

### 18.5 当前最终状态
**PASS WITH MANUAL VISUAL QA PENDING**

（Code / Static QA：PASS；Architecture Boundary：PASS；Build：PASS；Automated Visual Rules：PASS；**Real Pixel Visual QA：PENDING**）

### 18.6 人工视觉 QA（仍待确认，未进行截图验收）
1. Status Orb 视觉重量（是否弱于 `Connected` 标题）
2. Safe Zone 视觉重量（是否几乎不可见；方框与实际落点是否吻合）
3. Composition Shift ±24px 自然度
4. 800×600 实际观感（Network Center 首屏、Settings 的 Appearance/Advanced、Logs 密度）
5. Sidebar 收缩态对齐与 Tooltip
6. Logs / Settings 实际密度

### 18.7 历史记录保留声明
本次清理**未删除任何历史内容**：v2.1（§十二）、v2.3（§十）、v2.4（§十一）、v2.5–v2.6（§十三）、v2.6.1（§十四）、v2.6.2（§十五）、Visual QA（§十六）、Final Freeze Audit（§十七）全部保留，仅追加历史标记与权威关系说明。

### 18.8 未虚构实现（如实登记）
以下仍属**接口清单范畴**，**未被本次文档整理写成「已完成」**：
1. **启动检测**接入 `isDetecting`（当前仅「重新检测」触发）；
2. **本地原生文件选择器**（当前为「路径输入 + 应用」）；
3. **配置持久化**（`CloseBehavior` 等仍为内存态）。

---

## 十九、v2.6.2 Documentation Hardening（最终文档硬化记录）

> **性质**：文档硬化（Documentation Hardening）。**不升级 Design Baseline**（仍为 §15 v2.6.2），**不修改任何代码**。
> 目标：使本报告成为 **Single Source of Truth（SSOT）** —— 未来任何 AI / Claude Code 阅读后都不会因历史版本产生歧义。

### 19.1 最终权威模型
```text
L0 · Current Design Tokens   §2 Design System         → 当前有效令牌来源
L1 · Final Design Baseline   §15 v2.6.2               → 当前唯一最高设计规范
L2 · Implementation / QA     §16 Visual QA、§17 Audit → 只记录实现事实，不覆盖 L1
L3 · Historical Records      §3–§14                   → 历史演进，不构成实施依据
```
**优先级**：§15 最高；§2 提供当前有效 Token；**§15 明确指定新 Token 值时以 §15 为准**；历史章（§3–§14）永不覆盖 L1。

### 19.2 本轮修复的文档冲突
| 项目 | 历史值 | 当前值 | 是否修复 |
|---|---|---|---|
| Sidebar | 180 | **196 / 56** | ✅ §2.2 写为当前值，180 标 Historical Value；§四 保留演进链 |
| Status Orb | 168 / 删除 | **144** | ✅ §15.2 写为唯一规则；§5.1 / §14.3 / §11 标 Historical |
| Text Enhancement | 0.35 | **0.22**（阈值 0.75 / alpha 0.18） | ✅ §2.4 写为当前值，0.35 标 Historical Value |
| AnimationController | 1 | **2**（Splash one-shot / Orb state-bound，Persistent **0**，`repeat()` **1**） | ✅ §7 与 §10.6 给当前实现块，原文划删除线并标 Historical |
| BackdropFilter | 1 | **2**（Sidebar Acrylic + Orb Inner Glass） | ✅ §十二 行内标 Historical → §17.7 |
| CustomPainter | 0 | **1**（仅 `_OrbPainter`；Safe Zone 为 Widget 虚线） | ✅ §15.2 明确唯一规则；§十 / §十二 标历史 |
| Primary Button | 40 | **240 × 44**（专用 Token，不可回退 40） | ✅ §2.2 区分 `buttonHeight 40` 与 `primaryButtonWidth/Height` |
| Animation | Connecting 呼吸 | **仅 Connected 呼吸**（Detecting/Connecting 仅柔光明暗，不旋转不 scale） | ✅ §7 新增状态语义表并写明「真正 scale 呼吸仅属 Connected」 |

### 19.3 补充明确项
| 项 | 硬化结果 |
|---|---|
| §2 定位 | 由「历史章节」修正为 **L0 · Current Design Token Registry**（非历史），过期值需标 Historical Value |
| §3 定位 | 窗口结构仍为当前背景说明；**仅 `180px` 标为 Historical Value**（不整章否定） |
| Composition Shift | 明确 **仅改变页面内容视觉中心**，不改 Sidebar / 标题栏 / Background Focal Point / 滚动区宽度 / 内容总宽度 / 窗口尺寸；**不是新的固定布局宽度** |
| Safe Zone | 明确 **不使用 CustomPainter**（`_SafeZoneOverlay` / `_DashedLine`，1px / dash 4 / gap 4 / alpha 0.26）；`_SafeZonePainter` 仅作为 §16 的历史审计记录保留 |
| 800×600 | 明确 **560px 可用高 / ≈500px 内容为静态估算**，非运行时硬编码尺寸；各页允许滚动策略不变 |
| 状态链路 | 明确 **Allowed Form-Gating Exception**：`ConnectionPage` 可用 `ConnectionStatus` 做表单门控；Dashboard / Orb / Button / Tray 不得自行解释状态 |
| `StatusStyle` | 准确描述为「历史遗留未使用工具，presentation 引用 0；因 core 冻结不删除、不修改，仅登记 Deprecated / Do Not Use」——**文档未声称代码已加 `@Deprecated`** |
| 维护规则 | 明确：**设计规范变更 → 新增 Final Design Baseline 并升级版本号**；Bug Fix / QA / Documentation Cleanup → **追加记录章节，不升级 Baseline**（示例：§19 Post-Freeze Bug Fix / §20 QA Follow-up / §21 Documentation Maintenance） |

### 19.4 是否修改代码
| 区域 | 结果 |
|---|---|
| Flutter code | **No changes** |
| `core/` | **0** |
| `data/` | **0** |
| `services`（core/data 下接口与 Mock） | **0** |
| `pubspec.yaml` / 依赖 / 主题 / UI 数值 | **0** |

### 19.5 当前 Baseline / QA
```text
Design Baseline : v2.6.2 · §15
QA              : PASS WITH MANUAL VISUAL QA PENDING
```
- **已通过**：Static Code QA ｜ Architecture Boundary ｜ Build ｜ Design Rule Scan（`CustomPainter 1` / `BackdropFilter 2` / `AnimationController 2` / `Persistent 0` / `repeat() 1` / `Card 0` / `GridView 0` / `DataTable 0` / `FAB 0` / 硬编码 0-0-0）｜ 结构指标
- **待人工确认**：Status Orb 视觉重量 ｜ Safe Zone 视觉重量 ｜ Composition Shift 自然度 ｜ 800×600 实际观感 ｜ Sidebar 收缩态对齐 ｜ Tooltip 完整性 ｜ Logs 密度 ｜ Settings 密度

### 19.6 章节职责边界（长期）
| 章节 | 回答的问题 |
|---|---|
| §2 | 当前有哪些 **Design Token**（值是多少） |
| §15 | **UI 应该是什么样**（唯一规范） |
| §16 | **当前实现检查后是什么样** |
| §17 | **冻结前最后一次审计发现并修复了什么** |
| §18 | **文档自身进行了什么一致性清理** |
| §19 | **文档做了哪些最终硬化以消除歧义** |

### 19.7 历史保留声明
本轮**未删除任何历史章节 / QA 记录 / 审计证据**（v2.1 §十二、v2.3 §十、v2.4 §十一、v2.5–v2.6 §十三、v2.6.1 §十四、v2.6.2 §十五、QA §十六、Freeze Audit §十七、Cleanup §十八全部保留），仅追加权威关系、Historical 标记与当前值对照。

---

## 二十、v2.6.2 Code-Truth Reconciliation（代码倒逼文档校验记录）

> **性质**：以**代码为真值**反向校验文档「当前值」，修正文档漂移（Documentation Drift）。
> **不升级 Design Baseline**（仍为 §15 v2.6.2），**不修改任何代码**。

### 20.1 校验方式
对 `lib/design/*`（令牌 6 文件）与 `lib/presentation/**`、`lib/main.dart` 做逐项读取，与文档「当前值」段落比对；发现不一致即以代码为准修正文档。

### 20.2 发现并修正的文档漂移（4 项实质性）
| # | 文档原文 | 代码真值 | 处理 |
|---|---|---|---|
| 1 | §5.3 日志过滤为 **`SegmentedButton`**（全部 / INFO / WARNING / ERROR） | `pages/logs/widgets/log_filter_chips.dart` → **`LogFilterChips`**（Chip 形式）；`SegmentedButton` 仅用于**设置页**（连接模式 / 关闭窗口行为） | ✅ 已修正 §5.3 并加代码事实说明 |
| 2 | §2.4 字号层级「24 / 20 / 16 / 14 / 12」 | `typography.dart`：**display 24 / pageTitle 20 / sectionTitle 16 / body 14 / label 13 / caption 12 / micro 11 / nano 10**（共 8 级） | ✅ 已按代码补全 |
| 3 | §2.2 仅列「页面边距 28」 | 尚有 `pagePaddingVertical 24` / `sectionGap 28` / `headerGap 12` / `listItemPadding 14` | ✅ 已补入 §2.2 表 |
| 4 | §十二 自检表「Dart 文件 71」 | 当前 **76** 个 Dart 文件 | ✅ §十二 历史横幅标注当前值 76 |

### 20.3 补齐的缺失令牌（文档未收录但代码存在）
| 文件 | 补齐内容 |
|---|---|
| `colors.dart` | `secondary #64D2FF`、`acrylicBase #141419`、`outlineDark #1AFFFFFF` / `outlineStrongDark #2EFFFFFF`、`focusOutlineAlpha 0.40`、`dividerSubtleAlpha 0.10`、浅色主题三元组（`backgroundLight` / `surfaceLight` / `surfaceVariantLight`） |
| `radius.dart` | `circle = 1000`（圆形：状态球） |
| `motion.dart` | `press 80ms`、`tooltipWait 500ms`；曲线 `standard/quick/symmetric` |
| `spacing.dart` | `pagePaddingVertical` / `sectionGap` / `headerGap` / `listItemPadding` |

### 20.4 校验一致项（文档 = 代码，无需修改）
| 项 | 代码真值 | 文档 |
|---|---|---|
| 侧边栏 | `sidebarWidth 196` / `sidebarWidthCollapsed 56` / `navItemHeight 38` / Hover `0.04` / Selected `0.10` | ✅ 一致 |
| 状态球 | `statusOrbSize 144` / ring `.62` / glass `.56`（σ6 / 4%）/ icon `.30`（≈43px）/ Glow `.08/.06/.04` / Ring `1.2px` | ✅ 一致 |
| 主按钮 | `primaryButtonWidth/Height 240×44`；通用 `buttonHeight 40` | ✅ 一致 |
| 遮罩矩阵 | `dashboard 0.08–0.16 / connection 0.15–0.22 / history 0.12–0.20 / devices 0.15–0.22 / settings 0.18–0.26 / logs 0.25–0.35`，全局暗幕 = 0 | ✅ 一致 |
| Composition Shift | `compositionShift 24` / `compositionCenterBand 0.35`，用于 dashboard / connection / history / devices 四页 padding 差值；Sidebar 不动 | ✅ 一致 |
| Safe Zone | 纯 Widget（`_SafeZoneOverlay` / `_DashedLine`），`safeZoneDash/Gap 4/4`、alpha `0.26`、1px | ✅ 一致 |
| 窗口 | `main.dart` → `Size(800, 600)`，标题栏 `40` | ✅ 一致 |
| 品牌 | 标题栏硬文案 `Personal Edition`；`displayName` 仅设置页使用；`brandSubtitle` 不存在 | ✅ 一致 |
| 状态链路 | `NetworkUiState { detecting, disconnected, connecting, connected, error }`；`StatusStyle` 在 presentation 引用 **0** | ✅ 一致 |
| 日志终端 | `AppColors.terminalBackground.withValues(alpha: 0.90)` | ✅ 一致 |

### 20.5 结构指标（本次扫描，代码真值）
```text
Dart 文件              : 76
CustomPainter          : 1（仅 _OrbPainter / 状态球）
BackdropFilter         : 2（Sidebar Acrylic + Orb Inner Glass）
AnimationController    : 2（Splash one-shot + Orb state-bound）｜Persistent Runtime : 0
repeat()               : 1（仅状态球）
Card( / GridView / DataTable / FAB : 0 / 0 / 0（唯一命中为注释）/ 0
硬编码 fontSize / Duration（presentation）: 0 / 0
硬编码 Color            : UI 层 0；全库 23 处均在 design/colors.dart（令牌定义本身）
StatusStyle（presentation 引用）: 0
```

### 20.6 是否修改代码
| 区域 | 结果 |
|---|---|
| Flutter code | **No changes** |
| `core/` / `data/` / `services` | **0 / 0 / 0** |
| `pubspec.yaml`、主题、UI 数值 | **0** |

### 20.7 固定动作（脚本化）
本轮已将防漂移校验**固化为可复用脚本**，并写入 **〇.2**：

```powershell
powershell -ExecutionPolicy Bypass -File docs\verify-ui-doc.ps1
```
实测结果（本轮末尾）：

```text
=== Campus Link - UI Token Truth Check ===
  OK  sidebarWidth 196 | sidebarWidthCollapsed 56 | navItemHeight 38 | tileHeight 56
  OK  titleBarHeight 40 | buttonHeight 40 | statusOrbSize 144 | primaryButton 240x44
  OK  compositionShift 24 | safeZoneDash 4 | safeZoneGap 4
  OK  enhancementDefault 0.22 | sidebarHoverAlpha 0.04 | orbRingAlpha 0.34
  OK  orbGlassAlpha 0.04 | safeZoneAlpha 0.26 | orbGlowConnected 0.08

=== Structure Count Check ===
  OK  customPainter 1 | backdropFilter 2 | animController 2 | repeat 1
  OK  card 0 | gridView 0 | dataTable 0 | fab 0
  OK  hardcodedSize 0 | hardcodedDur 0 | hardcodedColorUI 0 | statusStyleRef 0

Dart files (info): 76
DataTable bare mentions incl. comments: 1 (usage must stay 0)
RESULT: NO DRIFT - doc current values match code.
```

> 脚本首版因含非 ASCII 字符在 PowerShell 5.1 下解析失败（按 ANSI 读取），已改为**纯 ASCII 输出**；`DataTable` 亦由「裸词」改为只统计 `DataTable(` 实际调用，避免注释误报。这两点已固化在脚本注释中。

### 20.8 结论
文档「当前值」段落现已与代码逐项对齐；历史章节仍保留原值并带 **Historical** 标记。
**当前 Baseline 未变（§15 v2.6.2），QA 状态未变（PASS WITH MANUAL VISUAL QA PENDING）。**

---

## 二十一、v2.6.3 Motion Refinement（**L1 · Final Design Baseline · 当前唯一设计规范**）

> **章节编号说明**：任务书中建议使用 §19，但 §19 / §20 已被文档清理与代码倒逼章节占用；按「**不覆盖历史、不改变既有编号**」原则，本轮新 Baseline 顺延为 **§21**。
>
> **继承关系**：本章**继承 v2.6.2（§15）的全部视觉规则**（144px 四层状态球、Sidebar 196/56、分区遮罩矩阵、Composition Shift、Safe Zone、Text Enhancement 0.22、BackdropFilter 2、CustomPainter 1）。
> **本章仅覆盖 Motion / Interaction refinement**；未在本章重新定义的部分，**继续继承 §15 v2.6.2**。
>
> **目标**：不是增加动画数量，而是提升动画质量 —— **Calm / Minimal / Professional / Continuous / Predictable**。

### 21.1 Motion Token（语义 → 实际 API）
| 语义 | 值 | 实际 Token |
|---|---|---|
| micro | 80ms | `AppMotion.press` / `AppMicroMotion.press` |
| fast | 120ms | `AppMotion.fast` / `AppMicroMotion.hover` |
| nav | 140ms | `AppMotion.sidebar` |
| **popover** | **160ms** | `AppMotion.popover`（**v2.6.3 新增**） |
| normal | 220ms | `AppMotion.normal` / `AppMicroMotion.page` |
| state | 350ms | `AppMotion.slow` / `AppMicroMotion.state` |
| breathe | 1800ms | `AppMotion.breathe` |

曲线：`standard = easeOutCubic`｜`quick = easeOut`｜`symmetric = easeInOutSine`。
**禁止**在 Widget 内写 `Duration(milliseconds: …)`；**禁止**新增 `fast2 / normal2 / specialFast` 之类别名。

### 21.2 Page Transition（**180ms 总窗口 · 进出错峰**）
```text
总窗口      : 180ms（AppMotion.pageIn）
Outgoing    : opacity 1 → 0，仅占窗口前 110ms（AppMotion.pageOut），曲线 easeIn（加速离场）
Incoming    : 错峰 10% 后进场（AppMotion.pageEnterDelay）
              opacity 0 → 1 ｜ scale 0.992 → 1 ｜ translateY +4px → 0（easeOutCubic）
```
- **关键**：**不允许两个整页同时半透明**——旧页面提前离场、新页面错峰进场，消除「发灰 / 迟钝」的交叉淡入。
- 原值 `220ms`（v2.6.2 / §15）已由本轮精修为 **180ms（in）/ 110ms（out）**，原值保留备查。
- 实现：`shell/page_switcher.dart`（`AnimatedSwitcher` + `Interval` 分档 + `FadeTransition` + `Transform.translate` + `Transform.scale`）。
- **一次性动画**，不形成 persistent animation；`AnimatedBuilder` 使用 `child` 缓存页面子树，避免重复构建。
- 禁止：横向滑入、大幅位移、bounce、spring、旧页面 scale-down、双页同时半透明的长时间重叠。

### 21.3 Status Orb —— **已移除（v2.6.3 Post-Freeze UI Fix #4）**

> **当前结果**：首页**不再有状态球**（`Ambient Glow / Ring / Inner Glass / Center Icon` 全部移除，组件文件已删除）。
> **CustomPainter 当前 = 0**；`BackdropFilter` 当前 = **1**（仅 Sidebar Acrylic）。
> **首页状态如何表达**：**主按钮语义**（`Connect` / `Connecting…` / `Disconnect` / `Retry`，来自 `NetworkUiCopy`）**+ 副标题一行**（网络名 / `Detecting campus network…` / 失败原因）。
>
> 历史沿革（仅备查，不得作为当前实现依据）：
> v2.4 168px 三层 → v2.6.1 一度移除 → v2.6.2 恢复 144px 四层 → v2.6.3 去中心图标（三层）→ **v2.6.3 Fix #4 整层移除**。
>
> 相关令牌（`statusOrbSize` / `orbRingRatio` / `orbGlassRatio` / `orbGlow*` / `orbRingAlpha` / `orbGlassAlpha`）**保留为 reserved**，当前无消费者；若回归须在本章重新定义并同步 §2。

### 21.3.1 状态文字（当前唯一状态呈现）
| 状态 | 主按钮（`NetworkUiCopy.actionLabel`） | **状态行**（`NetworkUiCopy.subtitle`） | 颜色 |
|---|---|---|---|
| Detecting | `Checking…`（loading） | `Detecting campus network…` | Primary |
| Disconnected | `Connect` | `No campus network` | Secondary Text |
| Connecting | `Connecting…`（loading） | `Authenticating…` | Primary |
| Connected | `Disconnect` | 网络名（缺省 `Campus WiFi`） | Success |
| Error | `Retry` | 具体失败原因 | Error |

- **状态行是首页唯一状态锚点**：`AppTypography.sectionTitle (16)` / `w600` / 颜色取自 `NetworkUiCopy.color`，颜色随状态 **350ms `AnimatedDefaultTextStyle`** 平滑过渡；文字不做位移。
- **不得**在各页面重新解释 `ConnectionStatus`（唯一链路见 §21 前言）。

### 21.3.2 首页 Network Center 排版（v2.6.3 重排）
```text
              Campus Network                 ← caption 12 / muted / letterSpacing 0.6
              ↓ AppSpacing.xxl (32)
              Campus WiFi                    ← 状态行 16 / w600 / 状态色
              ↓ AppSpacing.sm (8)
              10.xx.xx.xx      12 ms          ← 单行辅助指标（小标签 + JetBrains Mono）
              ↓ AppSpacing.sectionGap (28)
              [ Connect / Connecting… / Disconnect / Retry ]   ← 240 × 44
              ↓ AppSpacing.sectionGap (28)
              ────────────────────────────
              Auto Connect              ON
              Last Connected         08:20
```
- 布局容器：`CustomScrollView → SliverFillRemaining → Align(0,-0.1) → ConstrainedBox(maxWidth 420)`；**Center Layout 保持**。
- 横向：`EdgeInsets.only(left/right = AppSpacing.xl ± CompositionShift.offsetFor(focalX))`（总宽不变）。
- 节奏只用令牌：`xxl / sm / sectionGap / md`；**不得**新增硬编码间距。
- 禁止：状态球、状态大字（24px display）、Card、Grid、图形元素。

### 21.4 Primary Action Button（240 × 44 固定）
| 项 | 规格 |
|---|---|
| 尺寸 | `240 × 44`（`primaryButtonWidth/Height`）——**文案变化绝不改变宽高** |
| Hover | 120ms，`translateY 0 → -1px` + 背景轻微变化（**不加 Glow**） |
| Press | **1.0 → 0.985 → 1.0**，80ms（`AppMicroMotion.press`）——「按下 → 恢复」，不停留缩小 |
| 内容切换 | `AnimatedSwitcher` 淡出/淡入（Connect / Connecting… / Disconnect / Retry） |
| Loading | 小 `CircularProgressIndicator` + 文案，**布局稳定**；禁止 width/height 动画与横向 reflow |

### 21.5 Sidebar（196 / 56）
| 项 | 规格 |
|---|---|
| 导航项 | 38px / 圆角 10 / 三态背景（Normal 透明、Hover 4%、Selected 10%） |
| Hover | 120ms |
| Indicator | 2px Accent，140ms（`nav`） |
| 收缩 / 展开 | 220ms；Label opacity 与 width 允许 **40–60ms 轻微错位**，避免三者完全线性导致机械感；Icon 保持稳定 |
| 收缩态 | **默认即为收缩态（56px，Icon only + Tooltip）**；**底部只保留 Auto Connect**，品牌只在标题栏 |

### 21.6 其他场景
| 场景 | 规格 |
|---|---|
| Settings 展开 | `AnimatedSize` + opacity（高度 0 → actual，opacity 0 → 1）；禁止大幅 Slide / Bounce / Card appearance 动画 |
| Dialog | 进场 opacity 0 → 1 + scale 0.98 → 1，**160–180ms**（`AppMotion.popover`）；退出仅 fade |
| Tooltip | 延迟 500ms 保留；出现仅 **Fade**（不 scale / blur / slide），Windows Desktop 观感 |
| Logs 新增条目 | opacity 0 → 1 + `translateY 2px → 0`，100–140ms；**高频追加时直接 append 不播放单条动画**；Terminal 不持续动画、不额外抖动 |
| History 新增 | Fade + 2px Y；禁止大幅 Slide / Bounce / Scale pop |
| EmptyState | 保持静态为主；需要时仅初次 Fade + 2px Y；禁止 icon bounce / scale in / 连续动画 |
| Background | **完全冻结**：图片静止，禁止动态移动 / 持续视差 / 自动漂移 / 动态模糊 |
| Composition Shift | **静态决定**（`±24px` 由 Focal Point 决定），**不随时间动画** |

### 21.7 动画预算与层级
- **一级**（Button / Navigation / Page Transition）：同一时刻**最多一个**。
- **二级**（Status Orb Glow / 状态文字颜色）：可存在但必须极轻。
- **背景**：不得动画。
- 禁止任何装饰性动画：动画必须有信息意义或交互反馈意义。

### 21.8 Accessibility（Reduce Motion）
`MediaQuery.disableAnimations == true` 时：
- Status Orb：**停止呼吸**并立即到达目标色（`stop()` + `value = 0`）；状态仍由颜色 + 图标明确表达；
- Page Transition：`duration = Duration.zero`（立即切换）；
- Press：`Duration.zero`（立即反馈）。
**核心状态必须立即到达目标视觉状态**，不得因关闭动画导致状态不明确。

### 21.9 Performance 约束
- 动画重绘限制在自身组件：页面切换使用 `AnimatedBuilder(child:)` 缓存页面子树；按钮内容切换由 `AnimatedSwitcher` 局部承担。
- **禁止**：Button press 触发整个 `AppShell` rebuild；任何动画触发 Background rebuild 或重新 decode；Sidebar 交互触发整页 rebuild。
- **动画控制器现状（v2.6.3 Fix #4 后）**：
  ```text
  AnimationController    : 1（仅 Splash / one-shot）
  Persistent Runtime     : 0
  State-bound            : 0
  repeat()               : 0
  ```
- 不得新增 Banner / Button / Sidebar / Logs / Settings 的长期运行 controller（局部优先 implicit animation）。

### 21.10 生命周期要求
- 全项目**无条件常驻动画**；唯一 `AnimationController` 为 Splash 的一次性进场（播放完即移除遮罩）；
- 必须无：重复 `repeat()`、重复 listener、ticker 泄漏、`dispose` 后仍执行；
- 隐式动画（`AnimatedSwitcher` / `AnimatedContainer` / `AnimatedScale` / `TweenAnimationBuilder`）不得在 `dispose` 后继续驱动布局；
- `didChangeDependencies` 处理 reduce-motion 变化（页面切换 / Press 已接入）。

### 21.11 标题栏（本版确认）
```text
左：Logo + Campus Link / Personal Edition        右：最小化 / 关闭
```
- **标题栏不显示页面标题**（页面自身已表达所在位置，避免重复与视觉噪音）——由 §23/§24 记录的两轮实机反馈确认，旧「三段式（中：当前页面标题）」属历史实现。
- 品牌文案固定 `Campus Link / Personal Edition`，昵称永不进入标题栏（继承 §15.1）。

---

## 二十二、v2.6.3 Motion QA（本轮记录 · L2）

### 22.1 修改文件
| 文件 | 修改 | 原因 | 优先级 |
|---|---|---|---|
| `design/motion.dart` | 新增 `popover 160ms`、`pageEnterScaleFrom 0.992`、`pageEnterOffsetY 4` | 语义 Token 对齐 + 页面进场参数令牌化 | P0 |
| `presentation/shell/page_switcher.dart` | 进场 `scale 0.985 → 0.992`、新增 `translateY +4 → 0`；出场保持仅淡出；`AnimatedBuilder(child:)` 缓存；reduce-motion 立即切换 | 消除「切页感」，符合 §21.2 | P0 |
| `design/interactions/press.dart` | 默认按下缩放 `0.98 → 0.985`；reduce-motion 时 `Duration.zero` | 按压反馈更克制、可达性 | P0 |
| `presentation/pages/dashboard/widgets/network_status_widget.dart` | 颜色/Glow 走 `TweenAnimationBuilder<ColorTween>`（350ms）；Icon 走 `AnimatedSwitcher`（仅淡入淡出）；`didChangeDependencies` 处理 reduce-motion；`AnimatedBuilder(child: 玻璃层)` 缓存 | 状态切换连续、无跳变；性能与无障碍 | P0 |

### 22.2 P0 / P1 完成情况
| 优先级 | 项 | 状态 |
|---|---|---|
| P0 | Page Transition | ✅ |
| P0 | Status Orb state transition（颜色/Glow/Icon 同步） | ✅ |
| P0 | Connected breathing curve（`easeInOutSine`，已含上一轮修正） | ✅ 保持 |
| P0 | Primary Button press `1 → 0.985 → 1` / 80ms | ✅ |
| P0 | Button content transition（`AnimatedSwitcher` 已有，布局稳定） | ✅ 已符合 |
| P0 | NetworkUiCopy animation consistency（唯一状态源） | ✅ 已符合 |
| P1 | Sidebar indicator **位置插值** | ⚠️ **未做**：需为导航列引入 `Stack + AnimatedPositioned` 位置计算，风险高于收益，按 §18 保留现状（逐项 2px indicator，140ms） |
| P1 | Sidebar 收缩时序 | ✅ 已符合（Label 与 width 由各自 `AnimatedContainer` 驱动，存在天然 40–60ms 错位） |
| P1 | Settings Expansion | ✅ 已符合（`ExpansionTile` 默认高度动画 + 内容淡入，无 bounce/slide） |
| P1 | Dialog 160ms / 0.98→1 | ⚠️ **未做**：沿用 Material 默认 Dialog 过渡；如需精确值需包装全部 `showDialog` 调用点，本轮按「不为形式重构」保留 |
| P2 | Logs / History / EmptyState 插入动画 | ⚠️ **未新增**：当前无抖动、无跳动，符合「已经足够好可以不做」 |

### 22.3 第三方依赖
**Not Added** —— `No new animation dependency required.`
（全部使用 Flutter 原生隐式动画 + `AnimatedSwitcher` + `TweenAnimationBuilder`；未引入 `flutter_animate`，未改动 `pubspec.yaml`。）

### 22.4 AnimationController
```text
Total        : 2
Persistent   : 0
One-shot     : 1（Splash）
State-bound  : 1（Status Orb）
repeat()     : 1（仅 Status Orb；Disconnected / Error / reduce-motion 时 stop()）
```

### 22.5 结构约束
```text
CustomPainter    : 1（仅 _OrbPainter）
BackdropFilter   : 2（Sidebar Acrylic + Orb Inner Glass）
Card             : 0
GridView         : 0
DataTable        : 0（usage；注释提及 1）
FloatingActionButton : 0
硬编码 fontSize / Color / Duration（UI 层）: 0 / 0 / 0
```

### 22.6 状态链路
```text
ConnectionStatus → NetworkUiStateResolver → NetworkUiCopy → Orb / Title / Subtitle / Primary Action / Tray / SnackBar
```
- Orb、Title、Subtitle、Primary Action、Tray、SnackBar：**只消费 `NetworkUiCopy`** ✅
- Dashboard：不自行解释 `ConnectionStatus` ✅
- Sidebar：不维护网络状态系统 ✅
- `ConnectionPage`：仅 **Form Gating Exception** ✅

### 22.7 性能与无障碍
| 项 | 结论 |
|---|---|
| 额外 persistent animation | 无（Persistent Runtime = 0） |
| 额外 rebuild | 无：Orb 动画限制在自身；页面切换缓存页面子树；Button 未触发 AppShell rebuild |
| 是否影响背景 | 否：Orb 动画不触发 Background rebuild / 重新 decode |
| 新 ticker / controller leak | 无：单一 controller，`dispose` 正常回收，`stop()` 归零 |
| `MediaQuery.disableAnimations` | ✅ 已处理（Orb / Page Transition / Press 三处） |

### 22.8 Build
```
flutter analyze                  : 0 error / 0 warning
flutter build windows --release  : 成功（固定 800×600，启动验证通过）
docs\verify-ui-doc.ps1           : NO DRIFT
```

### 22.9 Documentation
> **§21 created as new Final Design Baseline（v2.6.3）。**
> 原 **§15 v2.6.2 保留并转为 Historical Final Design Baseline**；§16–§20 全部保留（QA / 审计 / 清理 / 硬化 / 代码倒逼）；版本号 `v2.6.2 → v2.6.3`；Current Authority 已更新（L0 §2 / L1 §21 / L2 §16·§17·§18·§19·§20·§22 / L3 §3–§15）。

### 22.10 人工视觉 QA（未完成，未获得真实窗口截图）
**PASS WITH MANUAL VISUAL QA PENDING** —— 需人眼确认：
1. Page Transition 是否自然（无「PPT 切页」感）
2. Status Orb 是否抢眼
3. Connected 呼吸是否过强
4. Connecting Glow 是否像「正在工作」而非 Neon
5. Button Press 是否太明显
6. Sidebar Indicator 是否自然
7. Sidebar 收缩是否有卡顿
8. Settings 展开是否自然
9. Logs 高频下是否稳定
10. 800×600 实机是否拥挤

### 22.11 停止条件
满足 §49 全部条件（设计规则一致、Token 一致、状态链路唯一、无 controller 泄漏、Persistent = 0、Orb 正常、Button 稳定、Sidebar 连续、Settings 自然、Logs 稳定、analyze/build 通过、`core` / `data` 零改动）→ **本轮停止继续优化**，Campus Link 进入 **Motion Freeze Candidate**；后续新的动画需求必须进入下一版 Design Baseline。

---

## 二十三、v2.6.3 Post-Freeze Motion Fix #1（页面切换响应感精修）

> **性质**：Baseline 内部精修（不新增 Baseline、不改版本号）。
> **Design Baseline 仍为 §21 v2.6.3**；本轮仅**就地更新 §21.2**（原值保留记录），并按维护约定追加本章。
> 触发：实机反馈「**页面切换不够丝滑、有点拖沓**」。

### 23.1 问题定位（真实原因）
| # | 现象 | 根因 |
|---|---|---|
| 1 | 切换发灰、发闷 | `AnimatedSwitcher` 让**两个整页同时半透明**（内容区无实底），交叉淡入期间画面被稀释 |
| 2 | 拖沓、收尾长 | 进出都用 `easeOutCubic`（快起慢收）+ 220ms：旧页面有**长尾滞留**，与旧页面叠加 → 视觉上「迟迟不结束」 |
| 3 | 节奏对撞 | 进场/出场**同起同止**，两段动画争同一段时间，缺少主次 |

### 23.2 修正方案（Token 化，无新依赖）
```text
总窗口      220ms → 180ms（AppMotion.pageIn）
旧页面离场  占窗口前 110ms（AppMotion.pageOut），曲线 easeIn（加速让位）
新页面进场  错峰 10%（AppMotion.pageEnterDelay），随后 opacity/scale/translate 一气完成
```
- 实现：`page_switcher.dart` 用 `Interval(1 - pageOut/pageIn, 1.0)` 压缩旧的出场段，用 `Interval(pageEnterDelay, 1.0)` 让新页面错峰进场；`switchOutCurve` 由 `easeOutCubic` 改为 **`easeIn`**（加速离场）。
- 保持：`scale 0.992 → 1`、`translateY +4px → 0`、仅淡出出场、无 bounce / 无横向滑入、无常驻 controller、`AnimatedBuilder(child:)` 缓存页面子树。
- 无障碍不变：`disableAnimations` 时 `Duration.zero`。

### 23.3 修改文件
| 文件 | 修改 | 原因 | 优先级 |
|---|---|---|---|
| `design/motion.dart` | 新增 `pageIn 180ms` / `pageOut 110ms` / `pageEnterDelay 0.10` | 进出错峰需要独立令牌，禁止硬编码 | P0 |
| `presentation/shell/page_switcher.dart` | 进出错峰（`Interval` 分档）、`switchOutCurve → easeIn`、总窗口 180ms | 消除双页同时半透明与长尾滞留 | P0 |
| `docs/UI设计报告.md` | §21.2 就地精修（保留 220ms 原值）、§2.5 登记新令牌、新增本章 | 交付必落文档 | — |

### 23.4 验证
```text
flutter analyze                  : 0 error / 0 warning
flutter build windows --release  : 成功（固定 800×600，已启动验证）
docs\verify-ui-doc.ps1           : NO DRIFT
AnimationController              : 2（Persistent 0 / One-shot 1 / State-bound 1）
repeat()                         : 1（仅状态球）
CustomPainter 1 ｜ BackdropFilter 2 ｜ Card·GridView·DataTable·FAB 0 ｜ UI 层硬编码 0
第三方依赖                        : Not Added
core / data / services            : 0 / 0 / 0 改动
```

### 23.5 待人工确认
1. 页面切换是否已「利落且不突兀」（重点：Content 与 Settings 之间来回切）
2. 是否仍感到发灰 / 双影
3. 快速连点导航时是否稳定（无残影、无抖动）
4. 与侧栏 Indicator / 状态球动画是否仍保持「同一时刻最多一个一级动画」

---

## 二十四、v2.6.3 Post-Freeze UI Fix #2（标题栏移除页面标题）

> **性质**：Baseline 内部精修（不新增 Baseline、不改版本号）。
> 触发：实机反馈「**顶上这个字体去掉**」——标题栏中央的页面标题（如「网络状态」）与页面内容重复，属视觉噪音。
> **Design Baseline 仍为 §21 v2.6.3**；本章按维护约定追加，并在 §21.11 确认标题栏最终形态。

### 24.1 修改内容
| 项 | 修改前（历史实现） | 修改后（当前） |
|---|---|---|
| 标题栏布局 | 三段式：左品牌 ｜ **中：当前页面标题** ｜ 右窗口按钮 | **两段式：左品牌 ｜ 右窗口按钮**（中间 `Spacer`） |
| 标题栏文案 | `Campus Link` / `Personal Edition` + 页面标题 | 仅 `Campus Link` / `Personal Edition` |
| 依据 | §三 / §十一.3（历史章节） | §21.11（当前 Baseline 确认） |

> 说明：当前 Baseline §15 / §21 **并未要求**标题栏显示页面标题（页面自身已表达位置），因此本次移除属于**向 Baseline 收敛**，不是视觉规范变更。

### 24.2 修改文件
| 文件 | 修改 | 原因 | 优先级 |
|---|---|---|---|
| `presentation/shell/app_drag_bar.dart` | 删除中央页面标题 `Expanded` 区块，改为 `Spacer`；移除 `pageTitles` / `AppController` / `provider` 引用；更新类注释为「两段式」 | 消除重复信息与视觉噪音 | P1 |
| `docs/UI设计报告.md` | 新增 §21.11（标题栏本版确认）+ 本章 | 交付必落文档 | — |

### 24.3 验证
```text
flutter analyze                  : 0 error / 0 warning
flutter build windows --release  : 成功（固定 800×600，已启动验证）
docs\verify-ui-doc.ps1           : NO DRIFT
AnimationController 2（Persistent 0）｜ repeat() 1｜ CustomPainter 1｜ BackdropFilter 2
Card·GridView·DataTable·FAB 0 ｜ UI 层硬编码 0 ｜ 第三方依赖 Not Added
core / data / services : 0 / 0 / 0
```

### 24.4 待人工确认
1. 标题栏两段式在 800×600 下是否更干净（品牌在左、按钮在右）
2. 是否出现「不知道当前在哪一页」的困惑（若出现，考虑页面内已有标题是否足够，或在侧栏强化选中态——**不加回标题栏**）
3. 拖拽标题栏 / 最小化 / 关闭 的交互是否仍完整

---

## 二十五、v2.6.3 Post-Freeze UI Fix #3（状态球去图标 + 侧栏默认收缩）

> **性质**：Baseline 内部精修（不新增 Baseline、不改版本号）。
> 触发：实机反馈「**这个 logo 也去掉**（状态球中心图标）+ **改为默认侧边栏不展开**」。
> **Design Baseline 仍为 §21 v2.6.3**；本章按维护约定追加，并就地更新 **§21.3 / §21.5**。

### 25.1 修改内容
| # | 项 | 修改前 | 修改后 |
|---|---|---|---|
| 1 | 状态球中心图标 | Layer 4 `Center Icon`（`wifi` / `sync` / `wifi_off` / `error_outline`，`AnimatedSwitcher` 切换） | **移除**；状态球为**三层**：`Ambient Glow → Ring → Inner Glass`；状态由「**环色 + 柔光 + 页面状态大字**」表达 |
| 2 | 侧边栏初始状态 | `_sidebarCollapsed = false`（默认展开 196px） | **`_sidebarCollapsed = true`（默认收缩 56px，Icon only + Tooltip）** |
| 3 | 令牌 | `AppSpacing.orbIconRatio = 0.30` | **删除**（不再使用，注册表只保留当前值） |

> 影响面：状态球视觉权重进一步降低（不再与背景主体竞争），首页背景可见度与内容区宽度相应提升；收缩态仍可通过右上角 `chevron_right`（Tooltip「展开侧边栏」）一键展开。

### 25.2 修改文件
| 文件 | 修改 | 原因 | 优先级 |
|---|---|---|---|
| `presentation/pages/dashboard/widgets/network_status_widget.dart` | 删除中心图标图层与类注释中的 Layer 4 说明 | 实机反馈：图形与背景主体竞争 | P1 |
| `presentation/controllers/app_controller.dart` | `_sidebarCollapsed` 默认 `false → true` | 实机反馈：默认不展开 | P1 |
| `design/spacing.dart` | 删除 `orbIconRatio` | 令牌只保留当前使用值 | P1 |
| `docs/UI设计报告.md` | §2.2 令牌同步、§21.3 矩阵更新、§21.5 默认收缩、新增本章 | 交付必落文档 | — |

### 25.3 保留未变
- 状态球尺寸仍在 `144px`；CustomPainter 仍为 `_OrbPainter`（全项目唯一）；
- 动画语义不变：Connected 才做 `scale 1.0→1.03` 呼吸；Detecting / Connecting 仅 Glow 明暗、不缩放不旋转；Disconnected / Error 静止；
- 颜色/Glow 过渡仍为 `ColorTween 350ms`；`BackdropFilter` 仍为 2 处（Sidebar Acrylic + Orb Inner Glass）；
- Sidebar 仍为 `196 / 56`、导航项 38、圆角 10、三态 10% / 4% / 透明、底部只保留 Auto Connect。

### 25.4 验证
```text
flutter analyze                  : 0 error / 0 warning
flutter build windows --release  : 成功（固定 800×600，已启动验证）
docs\verify-ui-doc.ps1           : NO DRIFT
AnimationController 2（Persistent 0 / One-shot 1 / State-bound 1）｜ repeat() 1
CustomPainter 1 ｜ BackdropFilter 2 ｜ Card·GridView·DataTable·FAB 0 ｜ UI 层硬编码 0
第三方依赖 Not Added ｜ core / data / services : 0 / 0 / 0
```

### 25.5 待人工确认
1. 三层状态球（无图标）在**亮色背景**上是否仍能读出状态（环色 + 呼吸是否够）
2. 默认收缩后，首次使用是否**一眼看懂怎么展开**（右上角箭头 + Tooltip）
3. 收缩态下「自动连接」开关是否仍可发现（Tooltip）
4. 首页在收缩态下的内容居中与 800×600 观感

---

## 二十六、v2.6.3 Post-Freeze UI Fix #4（首页去状态球 + 去状态大字）

> **性质**：Baseline 内部精修（不新增 Baseline、不改版本号）。
> 触发：实机反馈「**环色 + 柔光 + 状态大字这个也删掉**」——状态球（环 + 柔光）与 24px 状态大字一并移除。
> **Design Baseline 仍为 §21 v2.6.3**；本章按维护约定追加，并就地重写 **§21.3**、同步 **§2.1 / §2.2**、更新 **`docs/verify-ui-doc.ps1`** 期望值。

### 26.1 修改内容
| # | 项 | 修改前 | 修改后 |
|---|---|---|---|
| 1 | 首页状态球 | `144px` 三层（Ambient Glow / Ring / Inner Glass，`CustomPainter`） | **整层移除**；组件文件 `network_status_widget.dart` **已删除** |
| 2 | 首页状态大字 | 24px `Connected / Connecting… / Disconnected / Connection failed`（`AnimatedDefaultTextStyle`） | **移除** |
| 3 | 状态表达 | 状态球（环色 + 柔光）+ 状态大字 + 主按钮 | **主按钮语义（Connect / Connecting… / Disconnect / Retry）+ 副标题一行（网络名 / Detecting… / 失败原因）** |
| 4 | 结构指标 | `CustomPainter 1` / `BackdropFilter 2` | **`CustomPainter 0` / `BackdropFilter 1`**（仅 Sidebar Acrylic） |
| 5 | 令牌 | `statusOrbSize` / `orbRingRatio` / `orbGlassRatio` / `orbGlow*` / `orbRingAlpha` / `orbGlassAlpha` 使用中 | **保留为 reserved（无消费者）**，§2 已标注；回归须重新定义 |

### 26.2 首页最终结构（800×600）
```text
Campus Network            ← 12px 弱化小标签
Campus WiFi / No campus network / Detecting campus network… / 失败原因   ← 副标题一行
10.xx.xx.xx   12 ms       ← 单行辅助指标（小标签 + 等宽数值）
[ Connect / Connecting… / Disconnect / Retry ]   ← 240×44 主行动（唯一状态与操作入口）
─────────────
Auto Connect              ON
─────────────
Last Connected           08:20
```
可读性保障：背景遮罩仍按分区矩阵（首页 8%–16%，受图片亮度调制）；`Text Enhancement` 仍为 `0.22`。

### 26.3 修改文件
| 文件 | 修改 | 原因 | 优先级 |
|---|---|---|---|
| `presentation/pages/dashboard/dashboard_page.dart` | 移除状态球与状态大字区块；清理 `NetworkStatusWidget` / `micro_motion.dart` 无用导入 | 实机反馈 | P1 |
| `presentation/pages/dashboard/widgets/network_status_widget.dart` | **删除**（无引用） | 不留死代码 | P1 |
| `docs/verify-ui-doc.ps1` | 期望值更新：`customPainter 1→0`、`backdropFilter 2→1` | 校验脚本必须与代码真值一致 | P1 |
| `docs/UI设计报告.md` | §21.3 重写（含 §21.3.1 状态文字矩阵）、§2.1 / §2.2 标注 reserved、新增本章 | 交付必落文档 | — |

### 26.4 保留未变
- 主按钮：`240×44`、Hover 120ms `-1px`、Press `1→0.985→1` 80ms、内容 `AnimatedSwitcher`、Loading 不改尺寸；
- 页面切换：180ms 总窗口 / 进出错峰 / `scale 0.992` / `+4px`；
- 侧栏：**默认收缩**、196/56、导航项 38、圆角 10、三态 10%/4%/透明、底部只保留 Auto Connect；
- 背景系统（Focal / Scale / Brightness / Overlay / Ambient / Safe Zone / Composition Shift）与 Text Enhancement `0.22` 全部未动；
- 状态链路仍唯一：`ConnectionStatus → NetworkUiStateResolver → NetworkUiCopy → Button / 副标题 / Tray / SnackBar`。

### 26.5 验证
```text
flutter analyze                  : 0 error / 0 warning
flutter build windows --release  : 成功（固定 800×600，已启动验证）
docs\verify-ui-doc.ps1           : NO DRIFT（期望值已同步为 CustomPainter 0 / BackdropFilter 1 / AnimationController 1 / repeat 0）
AnimationController 1（Persistent 0 / One-shot 1 = Splash / State-bound 0）｜ repeat() 0
Card·GridView·DataTable·FAB 0 ｜ UI 层硬编码 0 ｜ 第三方依赖 Not Added
core / data / services : 0 / 0 / 0
```

### 26.6 待人工确认（重要）
1. **首页是否缺了「一眼知状态」的锚点**——现在状态只在「按钮文案 + 副标题」上；若觉得不够醒目，**建议在不动背景的前提下**把副标题加粗/提亮（不改回状态球/大字）；
2. 首页纵向留白是否偏空（内容变少，`Align(0,-0.1)` 居中）——如偏空可将 `Composition Shift` 之外的整体对齐微调；
3. 亮色背景上按钮/副标题的可读性（必要时调高 Text Enhancement，不改回遮罩）。

---

## 二十七、v2.6.3 Post-Freeze UI Fix #5（首页 Network Center 重排版）

> **性质**：Baseline 内部精修（不新增 Baseline、不改版本号）。
> 触发：实机反馈「**重新排版一下网络状态**」——去掉状态球与状态大字后，首页需要重新建立**排版层级与状态锚点**。
> **Design Baseline 仍为 §21 v2.6.3**；本章按维护约定追加，并就地新增 **§21.3.2 首页排版规格**。

### 27.1 重排结果
```text
              Campus Network                 ← 小标签 12 / muted / 字距 0.6
              ↓ 32
              Campus WiFi                    ← 状态行 16 / w600 / 状态色（唯一状态锚点）
              ↓ 8
              10.xx.xx.xx      12 ms          ← 辅助指标：小标签 + 等宽数值
              ↓ 28
              [ Connect ]                    ← 240 × 44 主行动
              ↓ 28
              ────────────────────
              Auto Connect              ON
              Last Connected         08:20
```

### 27.2 排版决策（为什么这样排）
| # | 决策 | 理由 |
|---|---|---|
| 1 | 状态行提升为 `sectionTitle 16 / w600 / 状态色` | 去图形后必须保留**一眼可读的状态锚点**；不用 24px「大字」，避免抢背景主体 |
| 2 | 状态行同时承担「状态 + 网络名」 | `NetworkUiCopy.subtitle` 本身随状态变化（`Campus WiFi` / `No campus network` / `Detecting…` / 失败原因），无需再造文案 |
| 3 | 颜色改由 `AnimatedDefaultTextStyle` 350ms 过渡 | 状态切换连续、不跳变（原状态球承担的颜色过渡职责转移到此行） |
| 4 | 纵向节奏固定为 `xxl(32) → sm(8) → sectionGap(28) → sectionGap(28)` | 分组清晰：标签 / 状态+指标 / 操作 / 偏好，全部走令牌 |
| 5 | 保持 Center Layout 与 `maxWidth 420` | 与 §15 视觉语言一致；背景主体避让仍由 Composition Shift 负责 |
| 6 | 不恢复任何图形（状态球 / 圆点 / 环形） | 遵守 Fix #4 的删除决定 |

### 27.3 修改文件
| 文件 | 修改 | 原因 | 优先级 |
|---|---|---|---|
| `presentation/pages/dashboard/dashboard_page.dart` | 状态行改为 `AnimatedDefaultTextStyle`（16 / w600 / 状态色 / 350ms）；纵向节奏改为 `xxl→sm→sectionGap→sectionGap`；移除不再使用的 `strongAlpha`；更新类注释 | 重建排版层级与状态锚点 | P1 |
| `docs/UI设计报告.md` | 新增 §21.3.2 首页排版规格、§21.3.1 增补状态行样式、新增本章 | 交付必落文档 | — |

### 27.4 保留未变
主按钮 `240×44` 与全部交互动效、页面切换 180ms 错峰、侧栏默认收缩、背景系统、Text Enhancement `0.22`、状态链路唯一性。

### 27.5 验证
```text
flutter analyze                  : 0 error / 0 warning
flutter build windows --release  : 成功（固定 800×600，已启动验证）
docs\verify-ui-doc.ps1           : NO DRIFT
AnimationController 1（Persistent 0）｜ repeat() 0 ｜ CustomPainter 0 ｜ BackdropFilter 1
Card·GridView·DataTable·FAB 0 ｜ UI 层硬编码 0 ｜ 第三方依赖 Not Added
core / data / services : 0 / 0 / 0
```

### 27.6 待人工确认
1. 状态行（16 / w600 / 状态色）在**亮色背景**上是否够清楚（不够则调高 Text Enhancement，或改为 `w700`）；
2. 首页纵向留白是否合适（内容整体居中偏上 `Align(0, -0.1)`）；
3. 指标行与状态行的**间距 8px** 是否偏紧（如偏紧改 `md 12`）；
4. 是否需要「网络名 ↔ 状态」分两行（当前合并在一行，避免信息重复）。

---

## 二十八、v2.6.3 Post-Freeze Bug Fix #6（点击 X 有时关不掉）

> **性质**：**真实缺陷修复**（Post-Freeze Bug Fix，不新增 Baseline、不改版本号）。
> 触发：实机反馈「**为什么有时我点击 X，关不掉**」。
> **Design Baseline 仍为 §21 v2.6.3**；关闭行为规范仍为 §15.9，本章修正其实现缺陷。

### 28.1 复现现象
| 场景 | 表现 |
|---|---|
| **未连接 + 空闲** 时点标题栏 X | **完全没反应**：窗口既不隐藏、也不弹「会继续在后台运行」说明 |
| 已连接（统计定时器每秒通知）时点 X | 能生效，但**可能延迟 ~1 秒** |
| 已弹过说明后再点 X | 正常隐藏到托盘 ✅ |

### 28.2 根因（代码级）
关闭链路：
```text
标题栏 X（或窗口按钮）→ windowManager.close()
   → setPreventClose(true) 拦截 → onWindowClose()（main.dart）
       → 若「首次关闭」：CloseBehavior.requestTip() → notifyListeners()
           → 期望 AppShell 重建 → 弹说明 → 隐藏窗口
```
缺陷：**`AppShell` 从未监听 `CloseBehavior`**。原先的提示判断写在 `build()` 中间，而 `build()` 只由 `AppController` 的 `notifyListeners()` 触发：
- **未连接时**统计 `Timer.periodic(1s)` 不在运行 → 长时间没有任何通知 → 该帧永不重建 → **说明不弹、窗口不隐藏**（表现即「关不掉」）；
- **已连接时**每秒有通知 → 会被"顺带"触发，但最长要等 1 秒 → 表现即「延迟、像没反应」。

即：**关闭行为意外依赖了「每秒统计刷新」这个无关副作用**。

### 28.3 修复
| # | 修复点 | 说明 |
|---|---|---|
| 1 | `AppShell` 显式监听 | `build()` 改为 `ListenableBuilder(listenable: CloseBehavior.instance, …)`，`requestTip()` 当帧即触发重建 → 说明立即弹出 |
| 2 | 抽出 `_handleCloseTipRequest()` | 关闭提示逻辑从 `build()` 中部上移，独立方法 + `_closeTipVisible` 防重复弹窗 |
| 3 | `main.dart` 兜底 | `requestTip()` 后启动 700ms 兜底：若 UI 未接管（`tipShown` 仍为 false）则直接 `hide()`——**保证点 X 一定有结果**，永不卡死 |

> 语义不变：默认「关闭 = 最小化到托盘」；首次关闭展示一次性说明；设置 → 高级 可改「直接退出」（§15.9）。

### 28.4 修改文件
| 文件 | 修改 | 优先级 |
|---|---|---|
| `presentation/shell/app_shell.dart` | `build()` 包裹 `ListenableBuilder(CloseBehavior)`；新增 `_handleCloseTipRequest()` 与 `_closeTipVisible`；移除 `build()` 中部的旧提示逻辑 | P0 |
| `main.dart` | 关闭监听增加 700ms 兜底隐藏 | P0 |
| `docs/UI设计报告.md` | 新增本章 | — |

### 28.5 验证
```text
flutter analyze                  : 0 error / 0 warning
flutter build windows --release  : 成功（固定 800×600，已启动验证）
docs\verify-ui-doc.ps1           : NO DRIFT
core / data / services : 0 / 0 / 0 ｜ 第三方依赖 Not Added
```

### 28.6 手动验收（3 个场景都要过）
1. **未连接空闲**时点 X → 立即弹一次性说明 → 点「知道了」→ 隐藏到托盘；
2. 再次点 X（说明已弹过）→ **立即**隐藏到托盘，无延迟；
3. 设置 → 高级 → 改为「直接退出」→ 点 X → **进程真正退出**（任务管理器无残留）。

---

## 二十九、v2.6.3 Post-Freeze Interaction Audit（按键 / 交互逻辑全量审计 + Fix #7）

> **性质**：交互逻辑审计 + 缺陷修复（Post-Freeze Bug Fix，不新增 Baseline、不改版本号）。
> 触发：实机反馈「**仔细检查一下所有的按键逻辑有没有冲突和异常**」。
> **Design Baseline 仍为 §21 v2.6.3**。

### 29.1 全量审计结果
| 区域 | 交互项 | 结论 |
|---|---|---|
| 标题栏 | 拖动 / 最小化 / 关闭 | ✅ 只有一个关闭入口，无主题切换残留（不会与旧按钮冲突） |
| 标题栏 | 关闭（X） | ✅ 已由 §28（Fix #6）修复：显式监听 + 700ms 兜底 |
| 侧栏 | 6 个导航项 | ✅ 单选；点击当前页无副作用 |
| 侧栏 | 收缩 / 展开（chevron） | ✅ 收缩态仍有展开入口 + Tooltip |
| 侧栏 | 自动连接（**展开态**） | ✅ `Switch` 正常 |
| 侧栏 | **自动连接（收缩态）** | ❌ **仅静态圆点、不可点击** → **Fix #7-1** |
| 首页 | 主按钮 4 态 | ✅ Connect / Loading / Disconnect / Retry；`240×44` 固定；connecting 禁用 |
| 首页 | Auto Connect 行 | ✅ 与侧栏、设置页共用同一 `config.autoConnect`（单一状态源） |
| 首页 | 无凭证点 Connect | ✅ 跳转连接页 + 提示 |
| 连接页 | 提交按钮门控 | ✅ connected / connecting 直接 return（Form Gating 例外） |
| 连接页 | 表单校验 | ✅ 账号 / 密码非空 |
| 连接页 | Composition Shift 重复 watch | ⚠️ 轻微浪费 → **Fix #7-5** |
| 日志页 | Ctrl+K | ✅ 仅日志页生效（页面级 `Shortcuts`），与全局 Ctrl+Space / Esc 不冲突 |
| 日志页 | 搜索 × 等级过滤 | ✅ 组合正确，不互相覆盖 |
| 日志页 | 清空日志 | ✅ 二次确认；取消 / 清空分支正确 |
| 日志页 | **复制 / 导出（空日志）** | ❌ 静默无反应 → **Fix #7-4** |
| 历史页 | 列表 | ✅ 纯只读，无可点元素（无冲突） |
| 网络信息页 | `ExpansionTile` | ✅ 独立展开，互不影响 |
| 设置页 | 各组控件 | ✅ 统一 `updateConfig` / `updateBackground`；开关、滑块、下拉、分段互不覆盖 |
| 设置页 | 恢复默认 | ✅ 仅重置背景（不动昵称 / 文字增强），与行内文案一致 |
| 设置页 | 关闭窗口行为 | ✅ 与首次关闭提示语义一致（托盘 / 退出） |
| 设置页 | 关于 | ✅ `showAboutDialog` |
| 对话框 | 首次关闭说明 / 清空确认 | ✅ 仅此二者；Esc 由各自路由处理，不被全局快捷键吞掉 |
| 快捷键 | **Ctrl+Space** | ❌ 已连接时执行**断开**（破坏性误触）；connecting 重复提交无反馈 → **Fix #7-2** |
| 快捷键 | Esc | ✅ 仅取消焦点，不误关页面 |
| 托盘 | 菜单文案 ↔ 动作 | ✅ 已连接显示「断开连接」；自动连接文案随状态切换 |
| 托盘 | 退出 | ⚠️ 未销毁托盘图标 → **Fix #7-3** |

### 29.2 Fix #7 修复清单
| # | 问题 | 修复 |
|---|---|---|
| 7-1 | 侧栏**收缩态**「自动连接」只是静态圆点（默认收缩 ⇒ 无法切换自动连接） | 收缩态圆点改为**可点击**：`38×38` 命中区 + `SystemMouseCursors.click` + Tooltip「点击开启/关闭」 |
| 7-2 | `Ctrl+Space`「快速连接」在已连接时**断开网络**（破坏性误触）；connecting/detecting 无反馈 | **只负责连接，永不主动断开**：detecting → 「正在检测网络…」；connected → 「当前已连接校园网」；connecting → 「正在连接，请稍候…」；其余才真正发起连接 |
| 7-3 | 托盘「退出」未销毁图标（脏退出） | `_quit()` 先 `trayManager.destroy()`（try/catch 包裹）再 `close()` + `exit(0)` |
| 7-4 | 日志「复制全部 / 导出到文件」在空日志时**静默无反应** | 空数据时提示「暂无日志可复制 / 可导出」 |
| 7-5 | 连接页 `CompositionShift` 每帧 `watch` 两次 | 改为局部变量计算一次 |

### 29.3 修改文件
| 文件 | 修改 | 优先级 |
|---|---|---|
| `presentation/shell/sidebar.dart` | 收缩态自动连接改为可点击（命中区 + 光标 + Tooltip） | P0 |
| `presentation/shell/app_shell.dart` | `_quickConnect` 改为非破坏性（不再断开），补充 detecting/connecting 反馈 | P0 |
| `presentation/shell/app_tray.dart` | 退出前销毁托盘图标 | P1 |
| `presentation/pages/logs/widgets/log_toolbar.dart` | 空日志操作给出反馈 | P1 |
| `presentation/pages/connection/connection_page.dart` | Composition Shift 只计算一次 | P2 |
| `docs/UI设计报告.md` | 新增本章 | — |

### 29.4 验证
```text
flutter analyze                  : 0 error / 0 warning
flutter build windows --release  : 成功（固定 800×600，已启动验证）
docs\verify-ui-doc.ps1           : NO DRIFT
core / data / services : 0 / 0 / 0 ｜ 第三方依赖 Not Added
```

### 29.5 待人工确认
1. **收缩态**（默认）点击侧栏底部圆点能否切换自动连接，Tooltip 是否清楚；
2. `Ctrl+Space` 在**已连接**时是否只提示不断开；连点是否只出现「正在连接…」提示；
3. 托盘「退出」后通知区图标是否立即消失、任务管理器无残留进程；
4. 空日志时点「复制全部 / 导出到文件」是否有提示。

---

## 三十、v2.6.3 Post-Freeze UI Bug Audit（界面缺陷审计 + Fix #8）

> **性质**：UI 层缺陷审计与修复（Post-Freeze Bug Fix，不新增 Baseline、不改版本号）。
> 触发：实机反馈「**看看 ui 有 bug 吗**」。
> **Design Baseline 仍为 §21 v2.6.3**。

### 30.1 审计维度
1. **状态/数据呈现**：空数据是否伪装成有效值、单位与格式是否正确；
2. **文案一致性**：同一界面内语言是否混排、术语是否统一；
3. **布局鲁棒性**：窄宽 / 长文本 / 宽控件下是否溢出、截断、换行破版。

### 30.2 发现并修复（4 项，均为真实缺陷）
| # | 现象 | 根因 | 修复 |
|---|---|---|---|
| **8-1** | 首页未连接时 `Latency` 显示 **`0 ms`** —— 假数据，误导用户以为测到了延迟 | `AppController._latency` 断开时被重置为 `0`（line 252），而 `_MetricsRow` 无条件渲染 `${latencyMs} ms` | `latencyMs > 0` 才显示 `12 ms`，否则显示 `Not available`（与 IP 一致，且不触发数字动效） |
| **8-2** | 首页 `Last Connected` 显示 **`今天 08:20`**，与同屏全英文文案（`Campus Network` / `Auto Connect` / `Last Connected`）**中英混排** | `_formatLastConnected()` 硬编码中文「今天」 | 统一为 `Today HH:mm` / `MM-DD HH:mm` |
| **8-3** | 日志页等级过滤 Chips 用 `Row` 无滚动：侧栏展开或内容区变窄时 **横向溢出风险**（RenderFlex overflow） | `LogFilterChips` 使用 `Row` + 固定 `SizedBox(width: 8)` | 改为 `Wrap(spacing: 8, runSpacing: 8)`，自动换行，永不溢出 |
| **8-4** | 设置页 `SettingTile` 固定 56 高 + 宽 `trailing`（240px 输入框、分段按钮）会把标题/描述压窄 → **换行后被裁切成「半行字」** | 标题/描述 `Text` 无 `maxLines` / `overflow` | 标题与描述统一 `maxLines: 1` + `TextOverflow.ellipsis`，不再出现裁切 |

### 30.3 核对无缺陷项（重点确认过）
| 项 | 结论 |
|---|---|
| Splash 遮罩寿命 | ✅ `_controller` completed 时 `_done = true`，遮罩移除；无残留、无常驻 controller |
| 首页空状态 | ✅ IP 空 → `Not available`；`Last Connected` 空 → `No record yet`；**无裸「-」/「—」** |
| 状态链路呈现 | ✅ 按钮语义 + 状态行均来自 `NetworkUiCopy`，无第二套判断 |
| 主按钮尺寸稳定 | ✅ `240×44` 固定；Loading 用转圈，不改变宽高 |
| 收缩态侧栏 | ✅ 导航项 Tooltip、chevron 展开入口、底部自动连接（Fix #7 后可点击） |
| 日志页 | ✅ 终端 `#090909 @ 0.90`；搜索与过滤正交；清空有二次确认 |
| 网络信息页 | ✅ `ExpansionTile` 独立展开；无 DataTable |
| 设置页分组 | ✅ `InfoGroup` 统一容器；控件统一 `SettingTile` |
| Composition Shift | ✅ padding 差值实现，总宽不变（`maxWidth` 420 / 460 / 560 各自成立） |
| 深浅主题 | ✅ 仅深色可达（无主题切换入口），`colors.dart` 的浅色令牌属预留 |

### 30.4 修改文件
| 文件 | 修改 | 优先级 |
|---|---|---|
| `presentation/pages/dashboard/dashboard_page.dart` | 延迟空值判定（不再显示 `0 ms`）；`今天 → Today` | P1 |
| `presentation/pages/logs/widgets/log_filter_chips.dart` | `Row → Wrap`，消除横向溢出 | P1 |
| `presentation/widgets/setting_tile.dart` | 标题/描述单行省略，消除裁切 | P1 |
| `docs/UI设计报告.md` | 新增本章 | — |

### 30.5 验证
```text
flutter analyze                  : 0 error / 0 warning
flutter build windows --release  : 成功（固定 800×600，已启动验证）
docs\verify-ui-doc.ps1           : NO DRIFT
core / data / services : 0 / 0 / 0 ｜ 第三方依赖 Not Added
```

### 30.6 待人工肉眼确认（无法自动化）
1. 未连接时 `Latency = Not available`、连接后显示真实 `xx ms`；
2. `Last Connected` 是否已全部英文（`Today 08:20`）；
3. 侧栏展开时日志过滤 Chips 是否正常（不再横向溢出）；
4. 设置页「使用本地图片」「关闭窗口行为」两行的标题/描述是否出现省略号而非半行字；
5. **收缩态日志未读角标**是否压到侧栏边缘（当前未改，若拥挤可改为点状角标）。

---

## 三十一、v2.6.3 UI 规模 · 依赖 · 产物体积审计（**分析记录，未实施改动**）

> **性质**：只读分析（Analysis Only）。**未修改任何代码、未升级 Baseline**。
> 用途：为后续「体积优化 / 结构优化」提供决策依据。

### 31.1 模块依赖图
```text
main.dart（唯一组装点）
 ├─ core/services/*（4 个抽象接口） ◀── data/services/*（4 个 Mock 实现）
 └─ app/
     ├─ app.dart（MaterialApp + Provider 装配）
     ├─ theme/app_theme.dart      ┐
     ├─ navigation/app_navigation.dart（AppPage / navItems）
     ├─ close_behavior.dart       │
     └─ single_instance.dart      ┘
          │
          ▼
 presentation/
 ├─ controllers/
 │    ├─ app_controller.dart       ← 被 10 个文件依赖（唯一状态源）
 │    └─ network_ui_state.dart     ← 被  3 个文件依赖（Resolver + Copy）
 ├─ shell/  app_shell · sidebar · app_drag_bar · page_switcher · app_tray
 │          personal_splash · quick_connect_shortcuts
 ├─ pages/  dashboard · connection · logs · history · devices · settings
 └─ widgets/ background/*（7）· setting_tile · info_group · empty_state
             composition_shift · kai_logo · animated_number · app_tooltip

 design/  ← 被 83 处引用（colors / spacing / radius / typography /
            motion / micro_motion / shadows / interactions）
            ★ 零反向依赖：design 不 import 任何上层模块
```
| 依赖边 | 引用数 |
|---|---|
| `design/*` | 83 |
| `widgets/*`（presentation 内） | 47 |
| `core/*` | 36 |
| `controllers/app_controller.dart` | 10 |
| `package:provider` | 10 |
| `package:window_manager` | 4 |
| `data/*` | 4（仅 `main.dart` 装配） |
| `controllers/network_ui_state.dart` | 3 |

**结构不变式（当前成立）**：`design` 不依赖上层；`core`/`data` 不依赖 `presentation`；`data` 只被 `main.dart` 引用；`AppController` 是唯一状态源；UI 文案唯一来自 `NetworkUiCopy`。

### 31.2 代码规模（75 文件 / 6,134 行）
| 模块 | 文件 | 行数 |
|---|---|---|
| `presentation/` | 44 | 4,781 |
| `design/` | 10 | 571 |
| `app/` | 5 | 431 |
| `core/` | 11 | 173 |
| `data/` | 4 | 78 |
| `main.dart` | 1 | 100 |

**逐页明细（pages）**
| 页面 | 主文件 | 子组件（行数） |
|---|---|---|
| Dashboard | 247 | network_preference_rows 115 · primary_action_button 96 |
| Connection | 172 | credential_form 97 · school_dropdown 32 |
| Logs | 178 | log_toolbar 101 · log_list_item 101 · log_filter_chips 77 · log_search_bar 74 |
| Devices | 168 | — |
| History | 142 | — |
| Settings | 91 | appearance 416 · advanced 73 · connection 64 · log 48 · network 38 · about 42 |

**shell / controllers / widgets**：sidebar 353 · app_shell 294 · app_controller 284 · app_drag_bar 131 · app_tray 117 · network_ui_state 104 · page_switcher 80 · personal_splash 95 · quick_connect_shortcuts 59 · background/* 55–87。

> 结论：单文件最大 **416 行**（`appearance_settings_group.dart`，含预览与虚线绘制），其余 ≤353；无超长文件。

### 31.3 产物体积构成（Release = 31.2 MB / 22 文件）
| 项 | 大小 | 说明 |
|---|---|---|
| `campus_net.exe` | 0.41 MB | 你的代码产物 |
| 4 个 Flutter 引擎 DLL | 20.2 MB | 平台引擎，**不可裁剪** |
| `data\app.so` | 6.24 MB | Dart AOT 快照 |
| `flutter_assets\fonts\MaterialIcons-Regular.otf` | **1.61 MB** | ⚠️ 疑似**未做图标裁剪**（完整字体约 1.64 MB） |
| `assets\images\background\background.png` | **977 KB** | 内置默认背景（PNG） |
| `data\icudtl.dat` | 842 KB | ICU 数据，不可裁剪 |
| `JetBrainsMono` ×3 字重 | 806 KB | Regular / Medium / Bold |
| `CupertinoIcons.ttf` | 252 KB | ⚠️ 依赖 `cupertino_icons`，**代码中 0 次使用** |

### 31.4 优化建议（**待决策，未实施**）
| 档 | 措施 | 预期收益 | 风险 | 涉及 |
|---|---|---|---|---|
| A | 移除未使用的 `cupertino_icons` 依赖（`CupertinoIcons` 使用 0 次） | **≈ 250 KB** | 无（不影响现有图表） | `pubspec.yaml` |
| A | 默认背景 `background.png` → JPEG 或 WebP | **≈ 700 KB** | 极低（渲染无差异） | `assets/` |
| A | 若 `w500` 未用于等宽文本，删除 `JetBrainsMono-Medium.ttf` | **≈ 265 KB** | 低（需确认 3 处 `w500` 是否落在 mono 上） | `assets/fonts` + `pubspec` |
| B | 修复图标裁剪：`sidebar.dart` 的 `Icon(widget.item.icon)` 是非 const `IconData`，会导致 **icon font tree-shaking 放弃**（保留完整 1.6 MB） | **≈ 1.5 MB**（最大单项） | 中：需把图标改为 const 使用点或改用具名 const 分支，可能轻微改动 Sidebar 结构 | `presentation/shell/sidebar.dart` |
| C | AOT 调试信息分离：`flutter build windows --release --split-debug-info=<dir>` | 视符号量（通常数百 KB） | 低（需保留符号文件以便回溯堆栈） | 构建参数 |
| — | 不建议：裁剪 `icudtl.dat` / 引擎 DLL / 关闭 Material 字体 | — | 高（可能崩溃或缺字形） | — |

**预期总收益**：A+B ≈ **2.7 MB**（31.2 MB → 约 28.5 MB），其中图标裁剪为最大单项；C 为可选项。

> 注意：体积优化属**打包/资源层**改动，不影响 `design` 令牌、`presentation` 结构、Motion 与状态链路；其中 A/B 若实施需按 §〇.2 流程追加记录章节。

### 31.5 本次未改动
- 代码：**No changes**；`lib/core`、`lib/data`、`lib/design`、`lib/presentation`、`pubspec.yaml` 全部未动；
- Design Baseline：仍为 **§21 v2.6.3**。

---

## 三十二、v2.6.3 项目清理（依赖 / 资源 / 图标）+ Fix #9

> **性质**：工程清理（Dependency & Asset Cleanup，不新增 Baseline、不改版本号）。
> 触发：实机反馈「按顺序执行清理」。
> **Design Baseline 仍为 §21 v2.6.3**；§2 令牌数值、`design/`、Motion、状态链路全部未改。

### 32.1 执行结果一览
| 步骤 | 目标 | 结果 |
|---|---|---|
| 1 | 移除未使用依赖 | ✅ `cupertino_icons` 移除（代码引用 **0 次**）；`provider` / `window_manager` / `tray_manager` / `flutter_lints` 均在用，保留 |
| 2 | 图标字体 tree-shaking | ⚠️ **代码侧已完成**（5 处非 const `IconData` 全部改为常量分支）；但**实测体积未减少**——见 32.4 |
| 3 | 背景资源压缩 | ✅ PNG 977 KB → **JPEG 195 KB**（1080×810，质量 88），**−782 KB** |
| 3 | `JetBrainsMono-Medium` | ❌ **不可移除**：`AppTypography.mono()` 默认 `FontWeight.w500`，Medium **正在被所有等宽文本（IP / 延迟 / 日志）使用**（§31 的初判有误，已纠正） |
| 4 | 验证 | ✅ `analyze` 0/0 · `build` 成功 · `verify-ui-doc.ps1` **NO DRIFT** |

### 32.2 修改文件
| 文件 | 实际修改 | 原因 | 优先级 |
|---|---|---|---|
| `pubspec.yaml` | 删除 `cupertino_icons: ^1.0.8`；背景资源路径 `.png → .jpg` | 依赖与资源清理 | P1 |
| `assets/images/background/background.jpg` | **新增**（195 KB；原 PNG 977 KB 已删除） | 资源压缩 | P1 |
| `presentation/widgets/background/background_config.dart` | 默认背景路径 → `.jpg` | 跟随资源变更 | P1 |
| `presentation/shell/sidebar.dart` | 新增 `_navIcon()`（6 个常量分支）；`_HoverIcon` → `_ChevronButton`（常量 `chevron_left/right` 分支） | 消除非 const `IconData` | P1 |
| `presentation/shell/app_drag_bar.dart` | `_WindowButton` 去掉 `IconData` 入参，改按 `danger` 常量分支构造图标 | 同上 | P1 |
| `presentation/widgets/empty_state.dart` | `icon` 由 `IconData` 改为 `Widget` + 内部 `IconTheme`（尺寸/颜色仍统一） | 同上 | P1 |
| `presentation/pages/logs/logs_page.dart`、`pages/history/history_page.dart` | `EmptyState(icon: const Icon(...))`；历史记录 `IconData/Color` → `_HistoryKind` 枚举 + 常量图标分支 | 同上 | P1 |
| `docs/UI设计报告.md` | 新增本章 | 交付必落文档 | — |

### 32.3 体积结果（实测）
| 项 | 清理前 | 清理后 | 变化 |
|---|---|---|---|
| Release 合计 | 31.2 MB | **30.2 MB** | **−1.0 MB** |
| `background.png / .jpg` | 977 KB | **195 KB** | −782 KB |
| `CupertinoIcons.ttf` | 252 KB | **0**（packages 目录已不存在） | −252 KB |
| `MaterialIcons-Regular.otf` | 1,607 KB | 1,607 KB | 0 |

### 32.4 ⚠️ 未兑现项：图标字体裁剪（证据与结论）
- 代码侧已消除**全部**非 const `IconData`（复核 `Icon(` 用法：全部为 `Icons.x` 字面量或常量分支），理论上满足裁剪前提；
- 但实测：`flutter clean` + 完整 Release 重建后，`MaterialIcons-Regular.otf` 仍为 **1,606.6 KB**，且其**写入时间 = Flutter 缓存产物时间（2026/5/16）**，说明**该字体是从工具链缓存直接拷入，未被子集化**；
- 构建日志中**没有任何** tree-shake 警告（若因非 const `IconData` 放弃裁剪，Flutter 会打印明确警告）；
- **结论**：当前 Flutter 版本的 **Windows 桌面 Release 构建不对 MaterialIcons 做图标子集化**，因此「图标裁剪 ≈1.5 MB」的预期收益**无法兑现**（§31.4 的 B 档估算需作废）。
- 代码改动**保留**：属正确实践（避免非 const `IconData`），且一旦工具链在桌面端支持子集化即自动受益；不产生任何行为/视觉变化。
- 可行的替代（**未实施，需决策**）：用 `pyftsubset` 等工具离线裁剪字体并作为自定义字族引入——但会与 `Icons.*` 的码点映射耦合，**新增图标即可能缺字形**，维护成本高、风险大，不建议。

### 32.5 其余不可动项
| 项 | 原因 |
|---|---|
| 引擎 4 个 DLL（20.2 MB） | Flutter 运行时，不可裁剪 |
| `icudtl.dat`（842 KB） | ICU 数据，裁剪会导致国际化/编码异常 |
| `app.so`（6.2 MB） | Dart AOT 快照；可选 `--split-debug-info` 分离符号（未执行，待决策） |
| `JetBrainsMono-Medium.ttf` | **正在使用**（`mono()` 默认 w500） |

### 32.6 验证
```text
flutter analyze                  : 0 error / 0 warning
flutter clean + build --release  : 成功（固定 800×600，已启动验证）
docs\verify-ui-doc.ps1           : NO DRIFT（Design Token / 结构指标全部一致）
core / data / services           : 0 / 0 / 0 改动
design/ 令牌数值 / Motion / 状态链路 : 0 改动
第三方依赖                        : 净减少 1（移除 cupertino_icons，未新增）
```

### 32.7 风险点（需人工确认）
1. **依赖图变化**：`cupertino_icons` 移除后若曾（间接）引用 `CupertinoIcons` 字形会显示缺字形——当前代码引用 0 次，风险极低；
2. **背景图质量**：JPEG q88（1080×810）在 800×600 全屏铺满时几乎无差异，但**极端亮/暗渐变处可能出现轻微色带**——请实机看一眼设置页预览；
3. 图标相关代码改动（Sidebar / 标题栏 / 空状态 / 历史页）**视觉应完全一致**，请顺带确认图标未错位或变大小；
4. `ItemHeight` 等设计令牌未动（`IconTheme` 仅接管空状态图标的尺寸与颜色，取值仍为 `32` / `0.35`）。

---

## 三十三、v2.6.3 Post-Freeze Code Hygiene（代码卫生清理 · Motion Freeze 状态）

> **性质**：代码卫生清理（Code Hygiene，不新增 Baseline、不改版本号）。
> 触发：「**最终代码卫生清理**」——未使用 import / 零硬编码 / 真死代码 / 结构计数 / 交互逻辑保留。
> **Design Baseline 仍为 §21 v2.6.3**；`design/` 令牌**取值**、核心状态链路、§28–§30 交互逻辑**全部未改**。

### 33.1 执行结果一览
| 目标 | 结果 |
|---|---|
| 未使用 import | ✅ **0 处**（`analyze - unused_import` = 0；另以脚本交叉复核 `design/*` 令牌 import **无一处**是「导入但未用」） |
| presentation 零硬编码 **字号** | ⚠️→✅ 修复 **7 处**数值字号（`12/13/11` → `caption/label/micro`）；**0 残留** |
| presentation 零硬编码 **颜色** | ✅ `Color(0x…)`/`Color.fromRGBO` = **0**；仅存 Flutter 语义常量（§33.5，已登记例外） |
| presentation 零硬编码 **时长** | ✅ `Duration(…)` = **0**（动画时长全部走 `AppMotion`）。注：`main.dart` 的 `700ms` 关闭兜底（§28）不在 `presentation/` 口径内，属规定的固定等待 |
| 真正死代码 | ✅ 删除 `lib/core/utils/status_style.dart`（全库 **0 引用**）+ 空目录 `lib/core/utils/` |
| 结构计数符合当前 Baseline | ✅ `CustomPainter 0` / `BackdropFilter 1` / `AnimationController 1` / `repeat() 0`（= §26 / §27 记录值，脚本期望值一致） |
| §28–§30 已修复交互逻辑 | ✅ **全部保留**（逐项复核见 §33.4） |
| `flutter analyze` | ✅ **0 error / 0 warning / 3 info**（残留见 §33.6） |
| `docs\verify-ui-doc.ps1` | ✅ **NO DRIFT** |

### 33.2 修改文件（**10 个代码文件 + 1 份文档** · 全部为等价改写，无行为/视觉变化）
| 文件 | 修改 | 对应目标 |
|---|---|---|
| `presentation/pages/history/history_page.dart` | 1) `size: 13` → `AppTypography.label`；2) `today` / `yesterday` → `_today` / `_yesterday`（私有类型不得出现在公开 API）；3) 去掉冗余 `const`；4) 重建 `InfoGroup` 区块缩进 | 零硬编码 + analyze |
| `presentation/pages/logs/widgets/log_list_item.dart` | `size: 12/12/13` → `caption / caption / label`（3 处） | 零硬编码 |
| `presentation/pages/logs/widgets/log_search_bar.dart` | `size: 11` → `AppTypography.micro` | 零硬编码 |
| `presentation/pages/logs/widgets/log_toolbar.dart` | `size: 12` → `AppTypography.caption` | 零硬编码 |
| `presentation/pages/devices/devices_page.dart` | `size: 13` → `AppTypography.label` | 零硬编码 |
| `presentation/pages/dashboard/dashboard_page.dart` | `final p = (int n) => …` → `String p(int n) => …`（等价局部函数） | analyze |
| `presentation/pages/connection/connection_page.dart` | 单行 `if … return;` 补 `{}`（Form Gating 语义不变） | analyze |
| `presentation/controllers/app_controller.dart` | 同上补 `{}`（**仅括号，判断条件与顺序零改动**） | analyze |
| `presentation/widgets/animated_number.dart`、`widgets/kai_logo.dart` | 占位参数 `(_, __, ___)` → `(_, _, _)` | analyze |
| `docs/UI设计报告.md` | 修正 §〇.2 校验覆盖表过期结构计数（1/2/2/1 → **0/1/1/0**）；去除 §2.1 重复段落并登记颜色常量例外；新增本章 | 交付必落文档 |

> 说明：`12 / 13 / 11` 与令牌 `caption 12 / label 13 / micro 11` **数值完全相同**，因此**渲染结果逐像素一致**，不构成视觉改动。

### 33.3 删除文件（唯一死代码 · 可完整恢复）
| 文件 | 证据 | 说明 |
|---|---|---|
| `lib/core/utils/status_style.dart`（22 行） | `class StatusStyle` 全库引用 **1 处 = 自身声明**；`lib/`、`test/`、`tools/` 内 `import` **0**、`StatusStyle` 标识符 **0** | 状态 →（色, 文案）的历史映射工具，**已被 `NetworkUiStateResolver` + `NetworkUiCopy` 取代**（§08 状态链路唯一性） |
| `lib/core/utils/`（目录） | 删除后为空 | 无其它文件 |

> **与 §19 的差异说明**：§19 曾记录「因 **core 冻结**不删除、仅登记 Deprecated / Do Not Use」。本轮由用户指令（「检查并删除真正死代码」）**显式解冻该单文件**：它**不属于核心状态链路**（状态链路 = `ConnectionStatus → NetworkUiStateResolver → NetworkUiCopy`），删除后链路与行为**零变化**。
> **恢复方式**（如需回归）：内容为 `StatusStyle.resolve(ConnectionStatus)` → `(AppColors.success, '已连接')` / `(AppColors.primary, '连接中…')` / `(AppColors.error, '连接失败')` / `(AppColors.textSecondaryDark, '未连接')`，imports = `package:flutter/material.dart` + `../../design/colors.dart` + `../models/connection_status.dart`。

### 33.4 明确保留（零改动清单 · 逐项复核）
| 保留项 | 复核点（代码事实） |
|---|---|
| `design/` 令牌**取值** | 全部 6 个令牌文件未改；`verify-ui-doc.ps1` 18 项 token 全部 `OK` |
| 核心状态链路 | `ConnectionStatus → NetworkUiStateResolver → NetworkUiCopy`（唯一来源）未改；`AppController` 仅补 1 处括号 |
| §28 关闭链路（Fix #6） | `AppShell.build()` 仍 `ListenableBuilder(listenable: CloseBehavior.instance, …)`；`_handleCloseTipRequest()` + `_closeTipVisible` 防重复仍在；`main.dart` **700ms 兜底** `hide()` 仍在 |
| §29 侧栏收缩态自动连接（Fix #7-1） | 收缩态圆点仍为可点击：`navItemHeight(38) × 38` 命中区 + `SystemMouseCursors.click` + Tooltip「点击开启/关闭」 |
| §29 Ctrl+Space 非破坏性（Fix #7-2） | `_quickConnect()` 仍只连不断：detecting / connected / connecting 三态各自提示，**永不主动断开** |
| §29 托盘退出（Fix #7-3） | `app_tray.dart` `_quit()` 仍先 `await trayManager.destroy()` 再退出 |
| §29 空日志反馈（Fix #7-4） | `log_toolbar.dart` 仍提示「暂无日志可复制 / 暂无日志可导出」 |
| §29 连接页 Composition Shift（Fix #7-5） | `connection_page.dart` 仍为局部变量**只计算一次** |
| §30 Fix #8-1 / #8-2 / #8-3 / #8-4 | `latencyMs > 0` 才显示数值否则 `Not available`；`Today HH:mm`；`LogFilterChips` 仍 `Wrap`；`SettingTile` 标题/描述仍 `maxLines: 1` + 省略 |
| 首页排版（§27） | 状态行 16 / w600 / 状态色 + `AnimatedDefaultTextStyle 350ms`、`xxl→sm→sectionGap→sectionGap` 节奏、`maxWidth 420` 未动 |

### 33.5 硬编码颜色：已登记例外（**未改动**）
| 常量 | presentation | app/ | 用途 | 不改原因 |
|---|---|---|---|---|
| `Colors.transparent` | 13 | 7 | 「无填充」占位（`Scaffold.backgroundColor` / Hover 非激活态 / 分区遮罩透明档） | 语义为「无色」，不是配色决策；换成令牌只会新增一个等价常量 |
| `Colors.black` | 2 | 0 | Splash 幕布（`personal_splash`）、背景暗化层（`app_background`） | 纯黑幕布/暗化是**刻意的中性叠加**；`AppColors.scrim(#0D0F12)` 会微改叠加色相 → 属视觉改动，冻结期不做 |
| `Colors.white` | 2 | 4 | 关闭键 Hover 前景、预览焦点描边、主题描边 | 无等价现成令牌；新增令牌需改 `design/` 并走 §〇.2 流程 |

> 结论：`presentation/` 与 `app/` 层的**硬编码十六进制颜色仍为 0**；上表仅为 Flutter **框架语义常量**，已按「登记而非隐式忽略」原则写入 §2.1 与本章。

### 33.6 analyze 残留（3 条 info · 均为既有、非本次引入）
| 位置 | 规则 | 处置 |
|---|---|---|
| `core/models/log_entry.dart:13` | `prefer_function_declarations_over_variables` | **保留**：`core/models` 属冻结契约层，等价改写收益低于改动风险 |
| `presentation/controllers/app_controller.dart:199`、`:203` | `use_build_context_synchronously`（`await` 后使用 `context`） | **保留**：修正需引入 `context.mounted` 守卫，会改变「窗口销毁瞬间的背景检测」行为；**唯一状态源**按本次约束不动 |

> 0 **error** / 0 **warning**（与 §28–§32 的验证口径一致）；3 条 info 不影响构建与运行。

### 33.7 文档漂移登记（本次发现 · 原则：不覆盖历史章节）
| 项 | 处置 |
|---|---|
| §〇.2「校验覆盖表」结构与禁用项仍写 `CustomPainter 1 / BackdropFilter 2 / AnimationController 2 / repeat() 1`（与脚本期望值 `0/1/1/0` 自相矛盾） | ✅ **已修正** |
| §2.1「颜色字面量归属」段落**整段重复两次** | ✅ **已去重**（并补充常量例外） |
| §31.2 / §32.3 的「75 文件 / 6,134 行」「core 11 文件」为**当时快照** | ⏸ 保留（§31 明示为「分析记录」）；**当前值：74 文件 / core 10 文件** |
| §5 / §7 / §10 / §12 / §14 / §17 / §21 章头等处仍把「144px 四层状态球 / `BackdropFilter 2` / `CustomPainter 1` / `repeat() 1` / `AnimationController 2`」当作当前值（均为 Fix #3~#5 之前的记录） | ⏸ **本轮不改**（属历史/记录章节，按 §〇.1「不覆盖历史章节」）；**建议单开一次「文档调和」交付**统一处理，以免误导实现 |

### 33.8 验证
```text
flutter analyze                  : 0 error / 0 warning / 3 info（残留见 33.6）
flutter build windows --release  : 成功（20.0s，产物 build\windows\x64\runner\Release\campus_net.exe）
docs\verify-ui-doc.ps1           : NO DRIFT（18 项 token + 12 项结构指标全部 OK）
结构计数                          : CustomPainter 0 | BackdropFilter 1 | AnimationController 1 | repeat() 0
                                   Card 0 | GridView 0 | DataTable 0 | FAB 0
硬编码（presentation）            : fontSize 0 | Duration 0 | Color 0 ｜ StatusStyle 引用 0
Dart 文件                         : 74（原 75；仅删死代码）
core / data / services            : core −1 文件（死代码）｜ data / services 0 改动
design/ 令牌值 · Motion · 状态链路 : 0 改动
第三方依赖                        : Not Added / Not Removed
```

### 33.9 待人工确认
1. 日志页时间/等级（12）/ 正文（13）、设备页数值（13）、历史页时间（13）、`Ctrl+K` 提示（11）**视觉应与清理前完全一致**（数值未变，仅改为令牌引用）；
2. 历史页「今天 / 昨天」两组分组与空状态显示正常（字段改私有 + 缩进重建后）；
3. 侧栏收缩态点圆点仍能切换自动连接；`Ctrl+Space` 在已连接时仍只提示；
4. 点标题栏 X 仍立即弹一次性说明并隐藏到托盘（§28 兜底未动）。

---

## 三十四、v2.6.3 Post-Freeze 工作区净化 · 幽灵引导清除 · 检测层解耦（优化 / 清理 / 验收）

> **性质**：清理 + 优化 + 验收（不新增 Baseline、不改版本号）。
> 触发：「**全面优化，清理，验收，把另一套 UI 删掉，要干净整洁的文件环境**」。
> **Design Baseline 仍为 §21 v2.6.3**；`design/` 令牌值、核心状态链路、§28–§30 交互逻辑全部未改。

### 34.1 工作区净化：两套 UI → 一套（保留 Flutter 工程）
**事实**：工作区 `D:\campus-autologin\ui` 下同时存在**两套同产品 UI**：

| 位置 | 内容 | 处置 |
|---|---|---|
| `campus_net_flutter/` | Flutter Desktop（当前交付） | ✅ **保留** |
| 工作区**根目录** | Vite + React 19 + Tailwind 4 + shadcn 的**网页版 太谷农大-cucc**（`src/CampusNet.tsx` 单文件 ≈60KB + recharts 图表）、`node_modules`（**20,904 文件 / 225.9 MB**）、`dist/`、5 张截图、`dev*.log`、`logo问题分析.md` | ⛔ **24 项全部移入回收站** |

- 同时停止该 Web UI 自己的 Vite 开发服务器（`npm run dev -- --port 5199` / `vite --port 5199`，PID 15532 / 4864）——它持有 `src/`、`node_modules/` 与 `dev*.log` 句柄。
- 保留项：`.codebuddy/`（工程数据）与 `campus_net_flutter/`；净化后根目录**仅剩这两项**。
- `logo问题分析.md` 分析的是 Flutter 首页**已被 §26 删除**的旧状态球（`network_status_widget.dart` 168px + 校徽），随本套清理一并移除。

### 34.2 工程内清理
| 项 | 处置 | 说明 |
|---|---|---|
| `analyze.log` / `build.log` / `clean.log` / `pubget.log`（根级散落日志） | ⛔ 回收站 | 各次会话验证的临时产物 |
| `tools/` 下 5 个一次性脚本（`logo_from_black` / `logo_proc` / `logo_resize` / `make_ico` / `make_icons_mono`） | ⛔ 回收站 + 目录删除 | 图标/Logo 已生成完毕，脚本为一次性用途 |
| `flutter clean` | ✅ 已执行 | 清空 `build/` + `.dart_tool/` + `windows/flutter/ephemeral` + `.flutter-plugins-dependencies`（≈84 MB），随后完整重建 |

> ⚠️ **登记**：§12 / §13 中「转换工具留档：`tools/make_ico.ps1`」「图标重建管线 `tools/make_icons_mono.ps1`」两处指引**自本章起失效**（脚本已移除）。按 §〇.1「不覆盖历史章节」，历史章节不改写，仅在此登记。

### 34.3 幽灵引导清除（UI 精简 · 真实缺陷）
`presentation/pages/settings/widgets/appearance_settings_group.dart` 的 `_SafeZoneOverlay` 原按 `statusOrbSize = 144` 画**「状态球区域」虚线方框**，而首页状态球早已在 §26 整层删除 → 预览在为**一个不存在的组件**占位（幽灵引导）。

| 修改前 | 修改后 |
|---|---|
| ① 侧栏边界虚线 + ② `144px` 状态球虚线方框（按窗口宽度等比换算） | **仅保留 ① 侧栏边界虚线** |

- 删除计算：`scale` / `orbSide` / `contentCenterX` / `orbLeft` / `orbTop` / `lineCount`；
- 内容避让仍由 **Composition Shift（±24px，`AppSpacing.compositionShift`）** 承担，预览不再画框（不新增未定义 UI 元素）；
- 类注释同步说明该框的移除原因，防止回归。
- **连带修正**：§2.2 中 `statusOrbSize` 标注的「reserved（当前无消费者）」**自本章起才真正成立**（此前设置页预览仍在消费它）。

### 34.4 代码优化：背景检测层与 Widget 树解耦（lint 清零）
`AppController.detectBackgroundEnvironment / detectBackgroundBrightness` 原先在**多个 `await` 之后**继续使用 `BuildContext`（`use_build_context_synchronously`）。

| 层 | 修改前 | 修改后 |
|---|---|---|
| 检测器（3 个） | `detect/extract/suggest(BuildContext context, provider)`，内部自行 `createLocalImageConfiguration(context)` | `(ImageConfiguration config, provider)`，**不再持有 BuildContext** |
| 调用方 | `await detect(context, …)` → `await extract(context, …)` → `await suggest(context, …)` | **await 之前**构造一次 `createLocalImageConfiguration(context)`，之后只用 `config` |

收益：① 消除 2 条 `use_build_context_synchronously`；② 检测层不再依赖 Widget 树（分层更干净、可单测）；③ **行为等价**（配置构造时机与内容不变，仅提前一次）。
另：`LogEntry.formattedTime` 内部闭包改为局部函数声明（`prefer_function_declarations_over_variables`）。

### 34.5 修改文件
| 文件 | 修改 | 优先级 |
|---|---|---|
| `presentation/pages/settings/widgets/appearance_settings_group.dart` | 删除 `144px` 状态球虚线方框与相关计算；类注释更新 | P0 |
| `presentation/widgets/background/background_brightness.dart` | `detect` 入参 `BuildContext → ImageConfiguration` | P1 |
| `presentation/widgets/background/background_tint.dart` | `extract` 入参同上 | P1 |
| `presentation/widgets/background/background_focus.dart` | `suggest` 入参同上 | P1 |
| `presentation/controllers/app_controller.dart` | 两处检测方法改为「先取 config，后 await」 | P1 |
| `core/models/log_entry.dart` | 闭包 → 局部函数声明 | P2 |
| 工作区根目录 | 整套 Web UI（24 项）移入回收站；停止其 Vite 开发服务器 | P0 |
| 工程根 | 4 个散落 `.log`、`tools/` 5 个脚本移入回收站；`flutter clean` | P1 |
| `docs/UI设计报告.md` | §2.2 描述修正 + 新增本章 | 交付必落文档 |

### 34.6 验证（全部实测）
```text
flutter analyze                  : No issues found!（0 error / 0 warning / 0 info）
docs\verify-ui-doc.ps1           : NO DRIFT（18 项 token + 12 项结构指标全 OK）
flutter clean + pub get + build  : 成功（31.9s；Release 30.2 MB）
实机验收（Release exe）           : 启动 OK，标题「Campus Link」；窗口 800×600（**逻辑** @150% DPI → 1200×900 物理）
                                   ⚠️ 此处原记「物理 800×600」为命令行 DPI 测量误判，已在 §36.5 更正
                                   WS_THICKFRAME = False（不可拖拽缩放）；进程可干净退出（无残留）
硬编码（presentation）            : fontSize 0 ｜ Color(0x…) 0 ｜ Duration(milliseconds… 0
                                   非动画时长 6 处：Timer 1s/3s + SnackBar 2s×4
结构计数                          : CustomPainter 0 ｜ BackdropFilter 1 ｜ AnimationController 1 ｜ repeat() 0
Dart 文件                         : 74 ｜ 第三方依赖：未新增 / 未移除
design/ 令牌值 · Motion · 状态链路 : 0 改动 ｜ core：仅 1 处等价改写（log_entry）
```

### 34.7 遗留（可选 / 需决策）
1. **空 `test/` 目录** + pubspec 中**未被使用**的 `flutter_test` dev 依赖（当前 0 个测试）——是否删除需决策；
2. `MaterialIcons-Regular.otf` 仍为 **1,645,184 B**（桌面 Release 不做图标子集化，§32.4 结论不变）；
3. 发布前清单遗留：**设置无持久化**（后端阶段处理）。~~800×600 的 DPI 口径~~ **已排除**：窗口为 800×600 **逻辑**尺寸，各 DPI 下逻辑视口恒定，见 §36.5 与 `UI设计摘要.md`；
4. 唯一圆角字面量：`sidebar.dart:196` `BorderRadius.circular(1)`（2px 选中指示条半圆，无对应令牌）。

---

## 三十五、v2.6.3 交付前环境净化（缺陷修复 + 文档同步 + 干净起点）

> **性质**：清理 + 文档同步 + 缺陷修复（不新增 Baseline、不改版本号）。
> 触发：「**把当前文件夹清理干净，我准备把 UI 和后端连接做成 exe 程序了，需要干净的环境**」。
> **Design Baseline 仍为 §21 v2.6.3**；`design/` 令牌值、核心状态链路、§28–§30 交互逻辑全部未改。

### 35.1 缺陷修复：托盘图标临时目录泄漏（**真实缺陷**）
| 项 | 内容 |
|---|---|
| **现象** | `%TEMP%` 下累积 **81 个** `campus_link*` 随机目录（今日 09:52–20:24，**每启动一次新增一个，从不回收**） |
| **根因** | `main.dart` 的 `_materializeTrayIcon()` 使用 `Directory.systemTemp.createTempSync('campus_link')` —— 每次启动都新建随机目录 |
| **修复** | 改为**固定目录** `%TEMP%\campus_link\tray_icon.ico`：目录只创建一次，图标每次覆盖写入（`flush: true`） |
| **验证** | 手工清理 81 → **0**；重新构建并实机启动 → 固定路径**命中**，随机目录 **0 → 0**（不再新增）；进程干净退出 |

> 意义：这是**打包 EXE 前值得修的细节**——否则用户每启动一次程序就在系统临时目录里留下一个垃圾目录。

### 35.2 文档同步（两份过期文档）
| 文件 | 问题 | 处置 |
|---|---|---|
| `README.md` | 仍是 `flutter create` 模板（“A new Flutter project”），无法指导「接真实后端 + 打包 EXE」阶段 | **重写**：快速开始 / 目录结构 / 结构不变式 / 接入真实后端 4 步 / 必跑校验 / 打包说明 |
| `docs/UI设计摘要.md` | 停留在 **v2.6**，含已被修正的行为 | **更新为 v2.6.3**：状态行取代状态大字；`Ctrl+Space` **只连不断**；标题栏固定品牌文案（昵称仅在设置内）；动效全走令牌且 `repeat() = 0`；新增「DPI 口径」「设置不持久化」两条已知事项 |

### 35.3 工程与环境净化
| 项 | 体量 | 处置 |
|---|---|---|
| `build/` | 45.3 MB | `flutter clean` 清空 |
| `.dart_tool/` | 38.9 MB | `flutter clean` 清空，随后 `flutter pub get` 重建为最小可用状态 |
| `windows/flutter/ephemeral/` | **256.0 MB** | `flutter clean` 清空 |
| `%TEMP%\campus_link*` | 81 个残目录 | 已清理（源头见 §35.1） |
| `%APPDATA%\CampusLink` | — | **不存在**（无遗留） |
| 工作区根 | — | 仅 `.codebuddy/` + `campus_net_flutter/`（Web UI 见 §34.1） |
| 垃圾后缀扫描（`*.log/tmp/bak/old/swp`、`*~`、`.DS_Store`、`Thumbs.db`） | — | **0** |

### 35.4 exe 体积优化点（登记 · 未实施）
`windows/runner/resources/app_icon.ico` = **372,526 B**，而 `campus_net.exe` = **430,592 B** → 图标约占 exe 体积的 **86%**。用现有 128px 源图重建「精简多尺寸 PNG-ICO」预计可把 exe 压到 ≈80 KB 量级。因原生成脚本已在 §34.2 移除，实施需重建脚本；属**打包/资源层**改动，不动 `design/` 与 UI。

### 35.5 环境侧残留（非本工程可清除 · 需重启）
系统进程表中仍有 **10 条 `campus_net.exe` 残留记录**（PID 2148 / 3600 / 3608 / 20224 / 26976 / 27628 / 30660 / 34588 / 36352 / 37440，特征：**0 线程 / 20 KB 工作集 / 无窗口 / 不监听端口**）。`taskkill /F` 返回 **Access is denied**（进程对象被其它会话持有）→ **重启系统即清除**。不影响构建与运行：本次实机「启动 → 量窗口 → 退出」全程正常。

### 35.6 验证（全部实测）
```text
flutter analyze                  : No issues found!（0 error / 0 warning / 0 info）
docs\verify-ui-doc.ps1           : NO DRIFT（18 项 token + 12 项结构指标）
flutter build windows --release  : 成功（19.5s）
实机启动 / 退出                   : OK（标题「Campus Link」；固定托盘图标路径命中；
                                   随机临时目录 0 → 0；进程干净退出无残留）
结构计数                          : CustomPainter 0 ｜ BackdropFilter 1 ｜ AnimationController 1 ｜ repeat() 0
硬编码（presentation）            : fontSize 0 ｜ Color(0x…) 0 ｜ Duration(milliseconds…) 0
Dart 文件 74 ｜ 依赖：未新增 / 未移除 ｜ design/ 令牌值 · 状态链路：0 改动
最终工作区                        : 无 build/ 与 ephemeral（干净起点）；依赖已解析（.dart_tool 由 pub get 重建）
```

### 35.7 下一步：接真实后端（**原计划写"UI 零改动"，实际需要改动** —— 见 §41）
1. `core/services/` 四个接口**保持不变**；
2. 在 `data/services/` 新增真实实现（如 `real_connection_service.dart`）；
3. 只改 `main.dart` 的服务装配（`MockXxx()` → `RealXxx()`）；
4. `flutter build windows --release` → `build\windows\x64\runner\Release\campus_net.exe`。
   接口需求清单见**第九章**；UI 层不需要改动（`presentation/` 只消费 `AppController` 与 `NetworkUiCopy`）。

---

## 三十六、v2.6.3 Pre-Backend Final UI Polish（UI 冻结前最终视觉润色 · UI QA 记录）

> **性质**：UI 最终润色 + 真实缺陷修复（**Pre-Backend**，不接任何真实后端）。
> 触发：「**将现有 UI 打磨到可以作为最终产品视觉基线的程度**」（UI Final Polish / Pre-Backend）。
> **Design Baseline 仍为 §21 v2.6.3**；`core` / `data` / 服务接口 / 业务状态模型 **零改动**；
> 未引入依赖、未改窗口尺寸、未改产品名、未改标题栏结构、未重做 Logo 与设计系统。
> 版本标记：**v2.6.3 · Pre-Backend Final UI**。

### 36.1 UI 问题清单（修改前 · 全部来自实机截图/像素取证）
| 级别 | # | 问题 | 证据 |
|---|---|---|---|
| **P0** | 1 | **日志搜索框渲染错误**：放大镜前缀图标与 hint「搜索日志」不渲染，`Ctrl+K` 徽标被挤到输入框**正中**（应靠右） | 截图放大 `logs 搜索框`（`_ui` 取证） |
| **P0** | 2 | **错误文案硬编码且与实际原因不符**：连接页状态行、AppShell SnackBar 均写死「连接失败：账号或密码错误」；网络不可用等其他失败也会显示账号密码错误 | `connection_page.dart` `_StatusLine`、`app_shell.dart` `_showStatusSnackBar` |
| **P0** | 3 | **Sidebar 收起/展开有硬跳**：label 瞬间消失（无淡出），且 nav 图标在两种状态下水平位移 **≈6.5px** → 违反 §21.5「Label opacity 与 width 允许 40–60ms 错位；Icon 保持稳定」 | `sidebar.dart`（`if (!collapsed)` 直接移除 + 边距 8/12 不一致） |
| **P0** | 4 | **空状态在亮背景上几乎不可读**：连接历史空状态灰字直接压在亮照片上（无投影、alpha 仅 0.75/0.5） | 截图 `连接历史 空状态` |
| **P1** | 5 | **Detecting 状态不可达**：`recheckNetwork()` 无任何调用方（死代码）→ UI 五态中的「Checking network」永远无法出现，也无法验收 | `app_controller.dart`（旧 282 行仅定义） |
| **P1** | 6 | **连接历史是假数据**：页面内写死 5 条示例记录，空状态分支永不可达 | `history_page.dart`（`_today` / `_yesterday` 常量） |
| **P1** | 7 | **网络信息页几乎全是假数据**：`Windows 11` / MAC `A4-5E-60-xx-xx-01` / `10.184.1.5` / DNS `10.10.0.1` / 信号强度 / 4 条假历史；且值显示英文 `Not available` 与中文行混排 | `devices_page.dart` 静态常量 + 截图 |
| **P1** | 8 | **页面标题不统一**：日志页写死英文 `Logs`、连接页 `连接配置` ≠ 侧栏「连接管理」；`pageTitles` 单一来源未被使用 | `logs_page.dart` / `connection_page.dart` / `app/navigation` |
| **P1** | 9 | **托盘状态行语言不一致**：初始 `未连接`（中文）→ 首次状态变化后变 `Disconnected`（英文） | `app_tray.dart` 初值 vs `app_shell.dart` 用 `copy.title` |
| **P1** | 10 | **长文本会挤压布局**：首页状态行无 `maxLines`/`overflow`（失败原因可能很长）；指标行 `Row(min)` 无弹性（异常长 IP 会溢出） | `dashboard_page.dart` |
| **P1** | 11 | **滑块看起来像坏掉的控件**：未激活轨道与面板同色（均 `surfaceContainerHighest`）→ 深色面板上只剩一个蓝点 | 截图 `设置 检测间隔` |
| **P1** | 12 | **日志空状态中英混排**：`No connection logs yet` + 中文描述 | 截图 `日志 空状态` |
| **P1** | 13 | **ExpansionTile 缩进不一致**：「代理设置」无 `childrenPadding`，与「高级网络」/网络信息页对齐不同 | `advanced_settings_group.dart` |
| **P1** | 14 | **键盘 focus 覆盖不全**：`AppFocus` 全库 **0 引用**；侧栏折叠按钮与收缩态自动连接圆点是裸 `GestureDetector`（Tab 无法聚焦） | `design/interactions/focus.dart` 无消费者 |
| **P1** | 15 | 外观页提示文案错误：「虚线为 UI 安全区（侧栏 / **状态球**会覆盖的区域）」——状态球已在 §26 移除 | `appearance_settings_group.dart` |
| **P2** | 16 | 死代码 / 隐性问题：`NetworkUiCopy.title`（仅托盘消费且语言不一致）与 `icon`（0 引用）；`isDark`（0 引用）；`removeLog`（0 引用）；`_startStats` + `up/downSpeed/upHistory/downHistory`（**无任何 UI 消费**，却每秒 `notifyListeners()` 触发全应用重建并生成假速率）；延迟轮询 Timer 未保存句柄（dispose 后仍会回调） | `app_controller.dart` / `network_ui_state.dart` |
| **P2** | 17 | 「保存时间」下拉可点但 `onSelected: (_) {}`（假控件），与「代理设置」的禁用开关风格不一致 | `log_settings_group.dart` |
| **P2** | 18 | 版本号 `1.0.0` 在关于分组硬编码 3 处 | `about_group.dart` |
| **P2** | 19 | `Badge.count` 用默认 error 红表示「日志条数」（语义误导） | `sidebar.dart` |
| **P2** | 20 | Tooltip 双写（`AppTooltip` 内再套 `IconButton.tooltip`）+ 主题 400ms vs `AppTooltip` 500ms 不一致 | `log_search_bar.dart` / `app_theme.dart` |
| **P2** | 21 | 字面量残留：`sidebar` 头部 40 / nav 项 vertical 2 / `circular(1)`；`log_filter_chips` spacing 8；多处 `tilePadding: 16` | 各文件 |

### 36.2 实际修改（逐文件 → 修改内容 → 原因）
| 文件 | 修改内容 | 原因 |
|---|---|---|
| `pages/logs/widgets/log_search_bar.dart` | **重构为显式 `Row`**（放大镜 + `Expanded(TextField)` + 清除/`Ctrl+K`）；`Ctrl+K` 徽标改为 `hoverAlpha` + `outline` 描边；移除双 Tooltip | P0-1 |
| `pages/connection/connection_page.dart` | 标题取 `pageTitles[connection]`；`_StatusLine` 接收 `controller.lastError`，错误不再写死，长文案 2 行省略 | P0-2 / P1-8 |
| `shell/app_shell.dart` | SnackBar 错误文案取 `lastError`；托盘状态行改用 `copy.trayLabel`（中文） | P0-2 / P1-9 |
| `shell/sidebar.dart` | label 加 `AnimatedOpacity`（`AppMotion.popover` 160ms，与 220ms 宽度动画形成 **60ms 错位**）+ 淡出结束才移出布局；收缩/展开**同一套边距与内边距**、图标统一左对齐 → **图标零位移**；`Badge` 改主色；头部高度与 nav 项间距改用令牌；折叠按钮与收缩态圆点接入 `AppFocus` | P0-3 / P1-14 / P2-19 / P2-21 |
| `controllers/network_ui_state.dart` | 删除 `title` / `icon`；新增 `trayLabel`（中文短标签，托盘专用） | P1-9 / P2-16 |
| `controllers/app_controller.dart` | 新增 `lastError` 与 `history`（+`_record`）；连接/失败/断开/重新检测写入事件；删除 `isDark` / `removeLog` / 假速率统计与 1s 常驻 Timer；延迟轮询保存并释放句柄 | P0-2 / P1-5/6 / P2-16 |
| `controllers/connection_history.dart` | **新增**：`ConnectionEventKind` + `ConnectionEvent`（仅 UI 层记录） | P1-6 |
| `pages/dashboard/dashboard_page.dart` | 状态行 `maxLines: 1` + 省略；指标值限宽 140 + 省略；指标行尾新增**「重新检测网络」微按钮**（14px 图标 / 24×24 命中区 / `AppFocus` / 检测中转圈同尺寸）→ Detecting 状态可达且键盘可达 | P1-5 / P1-10 / P1-14 |
| `pages/history/history_page.dart` | **重做**：数据源改为 `controller.history`（真实事件），空状态真实可达并带入 `textContrast`；分组「今天 / 更早」；时间等宽 | P1-6 / P0-4 |
| `pages/devices/devices_page.dart` | **重做**：只展示当前真实可得值（状态 / 本机 IP / 公网 IP / 延迟 / 最近连接）+「设备与网卡」说明块（为什么现在没有内容）；`Not available` 视为空 → 中文「暂未获取」 | P1-7 |
| `pages/logs/logs_page.dart` | 标题取 `pageTitles[logs]`；空状态统一中文并说明原因 | P1-8 / P1-12 |
| `pages/logs/widgets/log_filter_chips.dart` | `Wrap` 间距改用 `AppSpacing.sm` | P2-21 |
| `pages/settings/widgets/advanced_settings_group.dart` | 「代理设置」补 `childrenPadding`（与「高级网络」一致）；`tilePadding` 令牌化；预留文案说明原因 | P1-13 / P2-21 |
| `pages/settings/widgets/log_settings_group.dart` | 「保存时间」改为 `enabled: false`（预留即禁用，不再是假控件） | P2-17 |
| `pages/settings/widgets/about_group.dart` | 文案全部取自 `AppInfo` 单一来源 | P2-18 |
| `app/app_info.dart` | **新增**：产品名 / 版本 / 版权 / 平台单一来源 | P2-18 |
| `pages/settings/widgets/appearance_settings_group.dart` | 修正「状态球」提示文案 | P1-15 |
| `widgets/empty_state.dart` | 新增 `contrast`：叠在背景图上的空状态提高不透明度（0.94/0.78）+ 叠加 `shadowFor`；描述限宽 420 | P0-4 |
| `app/theme/app_theme.dart` | 新增 `sliderTheme`（未激活轨道取 `outline`、thumb 主色、3px 轨高）；`tooltipTheme.waitDuration` 统一为 `AppMotion.tooltipWait` | P1-11 / P2-20 |
| `design/interactions/focus.dart` | 焦点环由 `decoration.border` 改为 `foregroundDecoration`（不占布局，聚焦不再挤动子元素） | P1-14 配套 |
| `docs/UI设计报告.md` / `docs/UI设计摘要.md` | 新增本章；更正窗口 DPI 口径（§34.6/§34.7/摘要 §七.4）；文档头版本标记更新 | 交付必落文档 |

### 36.3 刻意**没有**修改
| 项 | 说明 |
|---|---|
| **backend / 网络 / 认证** | 未接任何真实请求；`ConnectionService` / `NetworkService` / `LogService` / `AutostartService` 接口与其 Mock 行为**逐字未改** |
| **core / data** | `lib/core`、`lib/data` 零改动（`device_info.dart` 当时保留备用；V3 能力审计确认 **0 引用**后已删除，见 §46） |
| **业务状态模型** | `ConnectionStatus` 仍为 4 态；`isDetecting` 仍是 UI 层上下文 |
| **窗口尺寸 / 标题栏 / 产品名 / Logo** | 800×600 固定不变；标题栏结构与 `Campus Link / Personal Edition` 不变；Logo 未重做 |
| **Design Baseline / 设计系统** | §21 未被推翻；未新增令牌、未改任何令牌取值（`verify-ui-doc.ps1` 18 项 token 全 OK） |
| **Mock 失败场景扩展** | 「网络不可用 / 已在其他设备登录 / captcha」需改 `data/services` —— 本轮按「禁止改 data service」**未实施**，列入 §36.7 待决策 |
| **设置项 trailing 宽度 / 日志 IntrinsicHeight 性能 / SegmentedButton 选中图标一致性** | 属 P2，收益低于改动风险，列入 §36.7 |

### 36.4 QA（全部实测）
```text
flutter analyze                  : No issues found!（0 error / 0 warning / 0 info）
docs\verify-ui-doc.ps1           : NO DRIFT（18 项 token + 12 项结构指标）
flutter build windows --release  : 成功（18.8s）
实机（Release exe，150% DPI）      : 6 个页面 + Sidebar 收缩/展开 + 5 种状态逐一截图验收
结构红线                          : CustomPainter 0 ｜ BackdropFilter 1 ｜ AnimationController 1 ｜ repeat() 0
                                   Card 0 ｜ GridView 0 ｜ DataTable 0 ｜ FAB 0 ｜ 硬编码 fontSize/Color/Duration 0
Dart 文件                         : 76（+connection_history.dart +app_info.dart）
依赖                              : 未新增 / 未移除
```

**状态矩阵实机取证（首页）**
| 状态 | 结果 | 取值方式 |
|---|---|---|
| Disconnected | ✅ 截图 | 启动默认 |
| Detecting | ✅ 截图（状态行 `Detecting campus network…` / Primary） | 点指标行「重新检测」（Mock 300ms 窗口内抓帧） |
| Connecting | ✅ 截图（连接页 `正在与认证服务器通信…` + 主按钮 loading） | 连接页提交 |
| Connected | ✅ 由 Mock 成功路径覆盖（`Campus WiFi` / 延迟刷新；历史页同时记录成功事件） | 连接页提交（成功分支） |
| Error / Failure | ✅ 截图（首页状态行红字显示**真实失败原因** + 按钮变 `Retry`） | 密码填 `error` 的 Mock 失败分支 |

**逐页验收**：首页 ✅ / 连接管理 ✅ / 日志 ✅（搜索框、标题、空状态、Chips）/ 连接历史 ✅（空状态 + 真实事件）/ 网络信息 ✅（真实值 + 说明块）/ 设置 ✅（滑块轨道、禁用预留项、分组对齐）；Sidebar 收缩 56 ↔ 展开 196 ✅（label 淡出淡入、图标零位移）。

### 36.5 DPI 专项结论（**含对上轮误判的更正**）
| 项 | 结论 |
|---|---|
| 窗口口径 | `windowManager.setSize(800, 600)` 设置的是**逻辑尺寸**；150% DPI 下渲染为 **1200×900 物理**（DPI 正确缩放） |
| 100% / 125% / 150% | **逻辑视口恒为 800×600** → 布局完全一致，仅物理清晰度不同；首页不需要滚动、Sidebar/设置/日志/网络信息均无溢出或截断 |
| 首页是否滚动 | 不滚动（`SliverFillRemaining` + `Align(0,-0.1)`，内容 ≈ 500 逻辑高 < 560 可用高） |
| 文本截断 / 按钮挤压 | 无（状态行单行省略、指标值限宽省略、`SettingTile` 单行省略、`Wrap` Chips） |
| **更正** | §34.6 / §34.7 与 `UI设计摘要.md` 原记「800×600 为**物理**像素、150% 下逻辑仅 533×400」**是错的**：那是上一次用 **DPI-unaware 命令行工具**（`GetWindowRect` 返回虚拟化坐标，800×600 虚拟 = 1200×900 物理）测量导致的误判。本次采用「物理截图 + 像素测量 + 子窗口/指示条反推」复核后更正。 |

### 36.6 本次新增/保留的结构约束
- 继续禁止：状态球、状态大字、`Card`、`GridView`、`DataTable`、`FAB`、`CustomPainter`、`repeat()`、硬编码 `Color(0x…)`/`fontSize`/`Duration`；
- 新增 UI 元素仅 1 个：首页指标行尾「重新检测网络」微按钮（14px 图标 / 24×24 命中区，属于**已有状态的可达入口**，非新组件类型）；
- 动效只使用既有令牌（新增使用 `AppMotion.popover` 作为 label 淡出时长，属令牌复用，未新增令牌）。

### 36.7 遗留（P2 / 需决策）
1. **Mock 失败场景扩展**（网络不可用 / 已在其他设备登录 / captcha / stuck）：需改 `data/services/mock_connection_service.dart`（接口不变、不接网络）。本轮受「禁止改 data service」约束未做，**建议下一轮单独授权实施**；
2. `SegmentedButton` 选中图标不一致（「连接模式」显示 ✓、「关闭窗口行为」隐藏）；
3. 极亮照片上的空状态仍建议调高「文字增强」（机制已就绪）；
4. 日志列表每项使用 `IntrinsicHeight`（长列表性能）；
5. 设置项 trailing 控件宽度不统一（180/240/160，功能正常）；
6. ~~`device_info.dart` 目前无消费者（真实后端接入后启用）~~ → **V3 能力审计确认 0 引用并删除**（见 §46）；
7. 设置不持久化（后端阶段一并处理）。

---

## 三十七、v2.6.3 Mock 场景全覆盖 + UI Freeze（**Pre-Backend Final UI · Frozen**）

> **性质**：Mock 状态覆盖 + 压力测试 + 正式冻结记录（**不接真实后端**）。
> 触发：「Mock Service → UI 状态覆盖 → 实机验收」；目标是让 UI 在接入真实后端前**跑通所有重要业务状态**。
> **Design Baseline 仍为 §21 v2.6.3**；`core` 接口、`ConnectionStatus` 业务模型、`AppController` 架构、
> 窗口尺寸、标题栏、Sidebar、design token、页面布局结构 **均未改动**。
> **最终状态：`v2.6.3 · Pre-Backend Final UI (Frozen)`。**

### 37.1 新增 Mock 场景（触发方式：连接页**密码框口令**）
> 实现位置：`lib/data/services/mock_scenario.dart`（场景枚举 + 口令映射，仅 Mock 层）；
> `MockConnectionService` 依据口令返回结果，并把场景写入 `MockScenario.current` 供
> `MockNetworkService` 复用（`offline` 时检测不到数据）。
> **正式 UI 中没有任何测试按钮**：口令走既有密码输入框；真实实现替换 Mock 后，本文件与其消费者可整体删除。

| 口令（密码框） | 场景 | 连接结果 | 网络检测 | 备注 |
|---|---|---|---|---|
| 任意其他密码 | `normal` | ✅ 认证成功（分配 10.x 内网 IP + 公网 IP） | 正常数据 | 不影响正常使用 |
| `error` | `authFail` | ❌ 认证失败：账号或密码错误 | 正常 | 既有场景 |
| `offline` | `offline` | ❌ 网络不可用：未检测到可用的校园网络，请确认已连接校园 Wi-Fi | **`getPublicIp()`→''、`pingLatency()`→0** | 检测也拿不到数据 |
| `occupied` | `occupied` | ❌ 该账号已在其他设备在线，请先退出其他设备后重试 | 正常 | |
| `captcha` | `captcha` | ❌ 认证需要验证码：请在浏览器完成校园网认证页面的验证码后重试（**先卡住 3.6s**，用于观察 Connecting） | 正常 | 复用现有 Connecting → Error，**未新增 UI 状态** |
| `longerror` | `longError` | ❌ ≈150 字超长错误原因（长文案压力测试） | 正常 | |

**关于 captcha / stuck 的结论（§三.3 要求的判断）**：现有模型**可以正确承接**，无需新增 UI 状态——
「卡住」用已有的 `Connecting`（busy）表达；「需要验证码」是一次**需要用户到浏览器完成的终态失败**，
用 `Error` + `Retry` 表达即完整（文案已说明下一步做什么）。因此**未触碰 `core` 状态接口**。
若将来真实后端要求在应用内嵌验证码表单，那属于**新功能**（需新增 UI 状态与页面），本轮不做。

### 37.2 场景/压力测试触发的 UI 缺陷（3 处，均为真实缺陷并已修复）
| # | 现象（由哪个场景暴露） | 根因 | 修复 |
|---|---|---|---|
| 1 | 首页**指标行横向溢出**（新增的 800×600 压力测试捕获，溢出 70px） | 指标行 `Row(mainAxisSize.min)` 无可收缩项，数值仅限宽 140 | 两个指标改 `Flexible`（loose）+ 数值再包 `Flexible`；正常字体下**视觉完全不变**，窄空间自动省略 |
| 2 | 首页**信息行溢出**（同上，13px） | `Text + Spacer + Text` 两个固定宽文本 | 改为「标题 + `Expanded` 数值**右对齐**」→ 视觉一致、永不溢出 |
| 3 | **加载态主按钮在亮背景上几乎不可见**（`captcha` 场景实机截图：3.6s 卡住期间按钮「消失」） | `FilledButton` 默认禁用态 = `onSurface` 12% 背景，压在亮色照片上消失 | 显式半透明主色底（**主色令牌 + 派生透明度**，未新增 design token）+ `onPrimary` 前景 → Loading 始终可见，尺寸不变 |
| 4 | 无网络时历史记录出现「`公网 IP  · 延迟 0 ms`」且**无任何反馈**（`offline` 场景） | `recheckNetwork` 未区分「有结果 / 无结果」 | 区分二者：无结果时记录「未检测到可用网络」+ 输出 **WARNING 日志**（同时补齐 WARNING 级别的数据） |

### 37.3 修改文件
| 文件 | 修改 | 原因 |
|---|---|---|
| `data/services/mock_scenario.dart` | **新增**：`MockScenario` 枚举 + 口令映射 + `current` | 统一、可重复的场景入口（最小侵入，无 UI 改动） |
| `data/services/mock_connection_service.dart` | 口令 → 场景；5 类失败结果；captcha 走更长握手；`longMessage` 常量 | 场景覆盖（接口未改） |
| `data/services/mock_network_service.dart` | `offline` 场景下返回空串 / 0 | 让「网络不可用」在检测侧也真实 |
| `presentation/controllers/app_controller.dart` | `recheckNetwork` 区分有/无结果 + Warning 日志 | §37.2-4 |
| `presentation/controllers/connection_history.dart` | 新增纯函数 `splitByToday`（分组可测） | 可测性抽取（零视觉变化） |
| `presentation/pages/history/history_page.dart` | 改用 `splitByToday` | 同上 |
| `presentation/pages/dashboard/dashboard_page.dart` | 指标行 / 指标值改 `Flexible` | §37.2-1 |
| `presentation/pages/dashboard/widgets/network_preference_rows.dart` | 信息行改「标题 + Expanded 数值右对齐」 | §37.2-2 |
| `presentation/pages/dashboard/widgets/primary_action_button.dart` | 加载态显式可见样式 | §37.2-3 |
| `test/network_ui_state_test.dart` | **新增**：解析器状态矩阵（5 态 + trayLabel + 长原因） | 可重复回归 |
| `test/mock_scenario_test.dart` | **新增**：口令映射 / 各场景返回 / 网络联动 | 可重复回归 |
| `test/pages_stress_test.dart` | **新增**：首页 5 场景 + 长文案不溢出；日志 0/200 条 + 过滤搜索；历史分组 + 长原因 | 压力测试 |
| `docs/UI设计报告.md` | 新增本章；头部标记 Frozen | 交付必落文档 |

### 37.4 QA（全部实测）
```text
flutter analyze                  : No issues found!（0 error / 0 warning / 0 info）
flutter test                     : 29 tests, All tests passed!
docs\verify-ui-doc.ps1           : NO DRIFT（18 项 token + 12 项结构指标）
flutter build windows --release  : 成功
实机（Release exe，150% DPI）      : 逐场景截图验收（首页 / 日志 / 连接历史）
结构红线                          : CustomPainter 0 ｜ BackdropFilter 1 ｜ AnimationController 1 ｜ repeat() 0
                                   Card 0 ｜ GridView 0 ｜ DataTable 0 ｜ FAB 0 ｜ 硬编码 fontSize/Color/Duration 0
Dart 文件                         : 79（+mock_scenario，+3 测试文件）｜ 依赖：未新增 / 未移除
```

### 37.5 最终验收矩阵（实机截图 + 自动化测试）
| 场景 | 首页 | 日志 | 历史 | 托盘 | 长文案 | 结果 |
|---|---|---|---|---|---|---|
| Disconnected | ✅ 截图 | ✅（空状态「暂无运行日志」） | ✅（空状态「暂无连接记录」） | ✅ trayLabel「未连接」 | - | **通过** |
| Detecting | ✅ 截图（`Detecting campus network…` / Primary） | ✅（「重新检测网络…」） | - | ✅「正在检测网络…」 | - | **通过** |
| Connecting | ✅ 截图（`Authenticating…` + 可见 Loading 按钮） | ✅（「正在连接服务器（…）」） | - | ✅「连接中…」 | - | **通过** |
| Connected | ✅ 截图（`Campus WiFi` / 绿色 / `Disconnect` / IP 10.208.13.212 / `Today 13:45`） | ✅（「认证成功，已分配 IP：…」SUCCESS） | ✅（success 事件） | ✅「已连接」 | - | **通过** |
| Network unavailable | ✅ 截图（红字真实原因 + `Retry`） | ✅ ERROR + **WARNING**（检测无结果） | ✅（「未检测到可用网络」） | ✅「连接失败」 | ✅ 1 行省略 | **通过** |
| Auth failure | ✅ 截图 | ✅ ERROR | ✅（failure 事件） | ✅ | ✅ | **通过** |
| Other device online | ✅ 截图 | ✅ ERROR | ✅ | ✅ | ✅ | **通过** |
| Captcha / stuck | ✅ 截图（先 Connecting 卡住 → Error + Retry） | ✅ ERROR | ✅ | ✅ | ✅ | **通过** |

补充：日志页另有 **0 条空状态 / 200 条大量日志 / Warning / Error / 超长日志 / 等级过滤 / 关键词搜索** 的自动化用例
（`test/pages_stress_test.dart`，全部通过）；历史页另有 **0 条 / 1 条 / 多条 / 跨天（今天 / 更早）/ 长原因** 覆盖。
`Ctrl+K` / `Esc` 为页面级快捷键，沿用既有实现（本轮未改动），需人工按键复核。

### 37.6 Freeze 判定
| 冻结条件 | 结果 |
|---|---|
| 所有首页状态可达 | ✅ 5/5 实机截图 |
| 主要错误状态可达 | ✅ 4/4（网络不可用 / 认证失败 / 其他设备在线 / captcha） |
| 长文案不溢出 | ✅ 首页状态行与历史行均单行省略，按钮未被顶出窗口（自动化断言 + 截图） |
| 空状态正常 | ✅ 日志 / 历史（中文 + 说明原因 + 带文字对比度） |
| 日志正常 | ✅ 0 / 200 条 / 过滤 / 搜索 / 清空（清空有二次确认，既有实现） |
| 历史正常 | ✅ 空 / 1 / 多 / 跨天 / 长原因 |
| 托盘正常 | ✅ 四态文案统一取 `trayLabel`（中文，单测覆盖；托盘菜单肉眼可复核） |
| Release 正常 | ✅ 构建成功 + 逐场景实机运行 |
| analyze 0 issues | ✅ |
| verify-ui-doc = NO DRIFT | ✅ |

**结论：全部条件满足 → UI 冻结。当前标记 `v2.6.3 · Pre-Backend Final UI (Frozen)`。此后不再主动优化 UI。**

### 37.7 解冻条件与遗留（仅供后端阶段参考，本轮不做）
1. **captcha 内嵌表单**（若真实后端要求应用内完成验证码 → 需新增 UI 状态与页面，属新功能）；
2. **Connected 后首次延迟**需等 3s 轮询才有值（可改为连接成功后立即测一次，1 行改动）；
3. Mock 追加更多失败码（如 429 限流、维护中）——按需扩展 `mock_scenario.dart` 即可；
4. ~~`device_info.dart` 目前无消费者（真实后端接入后启用）~~ → **V3 能力审计确认 0 引用并删除**（见 §46）；
5. 设置不持久化（后端阶段一并处理）；
6. exe 图标 372 KB 占 exe 体积 86%（资源优化，未混入本提交）。

---

## 三十八、UI Freeze 基线封存（**v2.6.3 · Pre-Backend Final UI · FROZEN**）

> **性质**：**冻结封存记录**——仅登记基线、标签与变更规则，**不含任何代码 / UI / 令牌改动**。
> 触发：「UI Freeze 基线封存」。冻结对象 = 提交 `87971a8`（Tag `v2.6.3-ui-frozen`）。

### 38.1 封存信息
| 项 | 值 |
|---|---|
| 版本标记 | **`v2.6.3 · Pre-Backend Final UI (Frozen)`** |
| Design Baseline | §21 v2.6.3（未变更） |
| **冻结提交** | `87971a8` `test(mock): cover final UI state scenarios` |
| 前置提交 | `7e58a68` `style(ui): final polish before backend integration` |
| **封存 Tag** | **`v2.6.3-ui-frozen`** → `87971a8`（annotated，**不得移动**） |
| 含义 | 真实后端接入之前的 **UI 绝对基线**（不可破坏） |

### 38.2 冻结规则（后端阶段**默认禁止修改**）
| 禁止修改 | 范围 |
|---|---|
| `presentation/pages` · `presentation/widgets` · `presentation/shell` | 页面、组件、窗口壳（标题栏 / 侧栏 / 页面切换 / 托盘 / 快捷键） |
| `design/` | 全部设计令牌与交互封装（颜色 / 间距 / 圆角 / 字体 / 动效 / 阴影 / 焦点） |
| **UI 文案** | 所有用户可见文字（首页状态行、按钮、托盘菜单、设置项、空状态、Tooltip…） |
| **UI 状态视觉映射** | `NetworkUiStateResolver → NetworkUiCopy`（含 `subtitle` / `color` / `busy` / `trayLabel`） |
| 窗口尺寸 · Sidebar · 标题栏 | 800×600 固定、56 / 196、品牌文案与结构 |
| 动效 | 时长 / 曲线令牌与既有动画语义 |

### 38.3 解冻条件（满足其一即视为 **`UI Unfreeze`**）
1. **真实后端暴露出 UI 现有状态无法表达的业务状态**；
2. **安全问题**；
3. **明确的新产品需求**。

> 任何此类修改必须：**单独提交 + 单独验收 + 在本报告追加记录章节**，不得夹带在后端功能提交中。
> 若需要新增 UI 状态，须先说明现有五态（detecting / disconnected / connecting / connected / error）为何不足
> —— 参考 §37.1 对 captcha / stuck 的判定（该场景判定为**无需新增状态**）。

### 38.4 后端阶段变更原则：**Backend adapts to existing UI**（优先）
真实服务应尽量适配现有契约，而不是反过来改 UI：

| 现有契约 | 位置 | 要求 |
|---|---|---|
| `ConnectionStatus` | `core/models/connection_status.dart` | 保持 **4 态**不变 |
| `AppController` | `presentation/controllers/app_controller.dart` | 唯一状态源（架构不变） |
| `NetworkUiStateResolver` / `NetworkUiCopy` | `presentation/controllers/network_ui_state.dart` | 文案 / 颜色 / busy / trayLabel 的**唯一来源** |
| `ConnectionEvent` / `ConnectionEventKind` | `presentation/controllers/connection_history.dart` | 连接历史事件模型（UI 层） |
| 4 个服务接口 | `core/services/*.dart` | **接口签名不变**；实现替换（Mock → Real）只发生在 `data/services/` |
| 服务装配 | `main.dart` | 只改装配行（`MockXxx()` → `RealXxx()`） |
| Mock 场景思路 | `data/services/mock_scenario.dart` | 真实错误码 → 文案映射可复用同一「场景 → UI 表达」分层 |

### 38.5 封存时的基线 QA（全部通过）
```text
flutter analyze                  : No issues found!（0 error / 0 warning / 0 info）
flutter test                     : 29 tests, All tests passed!
docs\verify-ui-doc.ps1           : NO DRIFT（18 项 token + 12 项结构指标）
flutter build windows --release  : 成功
git status                       : working tree clean（无未跟踪文件；HEAD = 87971a8）
gitignore                        : build/ · .dart_tool/ · .idea/ · *.log · *.iml · windows/flutter/ephemeral 均被排除
```

### 38.6 后续流程
1. 后端功能开发限制在 `data/services/`（真实实现）与 `main.dart`（装配），**不触碰 UI**；
2. 若触发 §38.3 任一条件 → 独立分支/提交完成修改 → **重新冻结**并新建 Tag（如 `v2.6.4-ui-frozen`）；
3. 每次改动仍须执行 §〇.2 固定校验（`verify-ui-doc.ps1` 必须 `NO DRIFT`），只有设计规范变更才升级 Design Baseline。

---

## 三十九、Settings Persistence / Credential Infrastructure（持久化基础设施 · UI 冻结保持）

> **性质**：**基础设施**交付（不接后端、不改 UI）。触发：「Settings Persistence / Credential Infrastructure」。
> **UI 冻结保持 ✅**：`v2.6.3-ui-frozen`（`87971a8`）的冻结区 **零改动** ——
> `git diff v2.6.3-ui-frozen HEAD -- lib/presentation/pages lib/presentation/widgets lib/presentation/shell lib/design lib/app/theme` **输出为空**。
> 唯一改动的 presentation 文件是 `presentation/controllers/app_controller.dart`：**§38.2 的冻结清单不含 controllers**，
> 且 §六 明确要求「AppController：使用 repository」——它是仓储的唯一注入点，不是 UI 呈现层。
> Mock Service 继续正常工作；`core/services/*` 的 4 个业务接口签名**未改**。

### 39.1 Persistence Matrix（审计结论 → 实际落地）
| 设置 | 修改前来源 | 修改前持久化 | 类型 | 本轮存储位置 |
|---|---|---|---|---|
| Close Behavior | `CloseBehavior.instance.toTray`（app 层内存单例） | ❌ | `bool` | `settings.json` → `closeToTray` |
| Nickname | `AppController._nickname` | ❌ | `String` | `settings.json` → `nickname` |
| Background | `AppController._background`（`BackgroundConfig`，presentation 层） | ❌（图片副本已落盘 `%APPDATA%\CampusLink\backgrounds`，但**选中路径不记录**） | 路径 + `isAsset` + `alignment(x,y)` + `scale` + `overlayOpacity` + `enabled` + `autoFocus` | `settings.json` → `background{…}`（**仅路径与元数据，无二进制**） |
| Text Enhancement | `AppController._textContrast` | ❌ | `double`（0–1，越界收敛） | `settings.json` → `textContrast`（滑杆 → 防抖） |
| Auto Connect | `AppController._config.autoConnect`（`ConnectionConfig`） | ❌ | `bool`（连同 `autoStart`/`retryOnFail`/`checkIntervalSec`/`saveLogs`/`mode`） | `settings.json` → `connection{…}` |
| Username | 未持久化（`Credential` 仅内存；表单 local state） | ❌ | `String`（**非机密**） | `settings.json` → `account`（+ `school` / `autoLogin`） |
| Password | `Credential.password` 仅内存 | ❌ | **secret** | **Windows 凭据管理器**（`CampusLink/login`）——**绝不进入 settings.json / 日志** |
| 侧栏开合 / 当前页面 | `AppController._sidebarCollapsed` / `_page` | ❌ | 运行时状态 | **刻意不持久化**（保持首屏默认收缩的冻结外观） |
| 连接状态 / IP / 延迟 / 事件历史 / 日志内容 | 运行时 | ❌ | 运行时 | **刻意不持久化**（§五「不保存运行时状态」） |

### 39.2 架构（保持 `core ← data ← main.dart ← presentation`）
```text
core/services/settings_repository.dart   SettingsRepository（抽象 + saveDebounce 常量）
core/services/credential_store.dart      CredentialStore（抽象 + loginTarget 常量）
core/models/app_settings.dart            AppSettings / BackgroundSettings（toJson/fromJson/defaults/settingsVersion）
data/services/file_settings_repository.dart    FileSettingsRepository → %APPDATA%\CampusLink\settings.json
data/services/windows_credential_store.dart    WindowsCredentialStore → advapi32（dart:ffi）
main.dart                                唯一装配点：load() → 恢复凭据 → 注入 AppRoot/AppController → 显示窗口
presentation/controllers/app_controller.dart  消费仓储：内存态即时更新 + 异步落盘
```
- **禁止项落实**：Widget 不接触文件系统（`presentation` 无 `dart:io` 写文件、无 `%APPDATA%`）；`core`/`data` 不依赖 `presentation`；未直接序列化 `AppController`。

### 39.3 `settings.json` 实际结构（实测输出）
```json
{
  "settingsVersion": 1,
  "closeToTray": true,
  "nickname": "",
  "textContrast": 0.22,
  "account": "student",
  "school": "自动选择",
  "autoLogin": false,
  "connection": { "autoStart": false, "autoConnect": true, "retryOnFail": false,
                  "checkIntervalSec": 10, "saveLogs": false, "mode": "auto" },
  "background": { "imagePath": "assets/images/background/background.jpg", "isAsset": true,
                  "alignmentX": -0.0125, "alignmentY": -0.1524, "scale": 1.0,
                  "overlayOpacity": 0.1, "enabled": true, "autoFocus": true }
}
```
- 位置 `%APPDATA%\CampusLink\settings.json`：自动建目录；首次运行无文件 → 默认值；
- **无 `password` 任何字段**（有单测断言）；
- 解析容错：文件/目录缺失 → 默认值；JSON 损坏 / 顶层非对象 → 默认值；字段缺失 / 类型错误 → 该字段默认值；未知字段忽略；数值越界收敛；`settingsVersion` 供未来迁移；
- 写入：`settings.json.tmp` + rename（尽量原子），失败回退直写，**任何写入失败都不抛出**。

### 39.4 凭据方案：Windows 凭据管理器（**零新增依赖**）
| 评估项 | 结论 |
|---|---|
| 1. Windows 原生 API | ✅ **采用**：`CredWriteW / CredReadW / CredDeleteW`（`advapi32`），系统级加密、随用户账户保护，可在「凭据管理器」查看/删除 |
| 2. FFI | ✅ 采用 `dart:ffi`（Flutter SDK 自带）；**结构体用 `Struct` 声明式布局**（偏移由编译器按 x64 ABI 计算，避免手写偏移风险），缓冲用 `malloc`(msvcrt/ucrtbase) + `asTypedList` |
| 3. Flutter package | ❌ 不引入（也**不用** `package:ffi`：非 SDK 依赖，且本方案不需要） |
| 降级策略 | 非 Windows / 非 x64 / API 不可用 / 任何调用失败 → `read` 返回 `null`、`save/delete` 空操作；**绝不明文保存、绝不崩溃**；日志只输出 Win32 错误码与异常类型（**从不输出机密**） |
| 键设计 | `Target = CampusLink/login`（core 常量，装配与控制器共用）；`UserName = 账号`；`Blob = UTF-8 密码` |
| 保存时机 | **仅在登录成功后**写入密码（失败不留存错误密码）；账号 / 学校属非机密，提交即记住 |
| 实测 | `cmdkey /list:CampusLink/login` → `Target: CampusLink/login / Type: Generic / User: student / Local machine persistence`（**不显示密码**） |

### 39.5 保存策略（内存即时 + 磁盘异步）
| 设置类 | 策略 | 理由 |
|---|---|---|
| 昵称 / 开关 / 模式 / 关闭行为 / 换背景 / 恢复默认 | `_saveNow()` 立即保存 | 离散操作 |
| Text Enhancement / 背景缩放 / 遮罩 / 焦点拖拽 | `_saveDebounced()`（`SettingsRepository.saveDebounce`） | 连续拖动，避免每 1px 刷盘 |
- 内存状态**立即**更新，持久化**异步**完成；保存失败不影响当前体验；
- 节流窗口常量定义在 **core**（`SettingsRepository.saveDebounce`）而非 UI 层 —— `verify-ui-doc.ps1` 的 `hardcodedDur` 复检为 **0**（UI 层不得写死时长）。

### 39.6 启动生命周期（UI 首帧即最终值）
```text
main() → 固定窗口/单实例 → SettingsRepository.load() → AppSettings
       → CredentialStore.read(loginTarget) → initialCredential?
       → windowManager.show() → runApp(AppRoot(initialSettings, initialCredential))
       → AppController 构造期 _applySettings()（不触发回写）→ 首帧即最终状态
```
**不出现「先默认值、后跳变」**；不新增任何页面 loading；凭据缺失 → 静默降级为手动输入。

### 39.7 新增/修改文件
| 文件 | 类型 | 说明 |
|---|---|---|
| `core/models/app_settings.dart` | 新增 | `AppSettings` + `BackgroundSettings`：`defaults` / `toJson` / `fromJson` / `settingsVersion` |
| `core/services/settings_repository.dart` | 新增 | 仓储抽象 + `saveDebounce` |
| `core/services/credential_store.dart` | 新增 | 凭据抽象 + `loginTarget` |
| `core/models/connection_config.dart` | 修改 | 增加容错 `toJson/fromJson`（字段与语义不变） |
| `data/services/file_settings_repository.dart` | 新增 | 文件仓储（原子写 + 全容错） |
| `data/services/windows_credential_store.dart` | 新增 | 凭据管理器实现（dart:ffi） |
| `presentation/controllers/app_controller.dart` | 修改 | 仓储注入 / 启动恢复 / 保存节流 / 凭据写入（**getter 与状态语义零改动**） |
| `app/app.dart`、`main.dart` | 修改 | 装配注入 + 启动顺序 |
| `test/app_settings_test.dart`、`test/file_settings_repository_test.dart`、`test/app_controller_settings_test.dart`、`test/windows_credential_store_test.dart` | 新增 | 4 个测试文件 / 34 个用例 |
| 本报告 | 新增本章 | 交付记录 |

### 39.8 QA（全部实测）
```text
flutter analyze                  : No issues found!（0 error / 0 warning / 0 info）
flutter test                     : 63 tests, All tests passed!（原 29 → +34）
docs\verify-ui-doc.ps1           : NO DRIFT（18 token + 12 结构指标；hardcodedDur 修正后 = 0）
flutter build windows --release  : 成功（21.0s）
UI 冻结区 diff（vs v2.6.3-ui-frozen）: pages / widgets / shell / design / theme —— **空**
第三方依赖                        : 未新增 / 未移除
```

**实机验收（Release exe，Windows 150% DPI）**
| 场景 | 结果 |
|---|---|
| **A 修改并重启恢复** | ✅ 首页开关（自动连接）、设置页开关（失败重试 / 保存日志）经 UI 修改 → `settings.json` 立即反映 → **重启后开关状态 A/B 截图对比一致**；昵称 / 文字增强 / 关闭行为由单测覆盖恢复 |
| **A+ 关闭行为** | ✅ 配置读取与应用链路（`CloseBehavior.instance.toTray`）由单测断言；`settings.json` 写入实测；**窗口最终效果需人工点一次 X 确认**（自动化点击未触发窗口关闭链路） |
| **B 删除 settings.json** | ✅ 重启回默认（自动连接 OFF，截图对比 A 明确） |
| **C 损坏 settings.json** | ✅ 重启正常启动（进程存活 + 界面正常，走默认值） |
| **D 背景图被删除** | ✅ 先以自定义本地图（自绘纯色 PNG）重启 → **背景正确恢复为该图**；删除该图文件后重启 → **不崩溃、安全降级为内置背景** |
| **E 凭据** | ✅ 连接页输入账号密码并登录成功 → `settings.json` 仅含 `account/school`、**无密码**；`cmdkey /list` 证明密码在 **Windows 凭据管理器**；**重启后直接点首页 Connect 立即连上**（`Campus WiFi` / IP / `Disconnect`）→ 凭据已恢复；日志无密码 |

### 39.9 刻意未修改 / 遗留
| 项 | 说明 |
|---|---|
| UI 冻结区 | pages / widgets / shell / design / 文案 / 状态视觉映射 / 窗口尺寸 / Sidebar / 标题栏 / 动效 / Mock 场景 **全部未动** |
| 业务接口与后端 | `core/services/*` 4 个接口签名未改；仍为 Mock；无网络请求、无轮询、无认证 |
| 遗留 1 | ~~退出瞬间（< `saveDebounce`）的滑杆值可能不落盘（退出前未做 flush；离散设置不受影响）~~ → **已在 §40 修复**（退出/失焦同步 flush） |
| 遗留 2 | 侧栏开合 / 当前页面 / 亮度和主色（可重算）刻意不持久化 |
| 遗留 3 | 应用内暂无「清除已保存登录」入口（当前可用系统凭据管理器删除）；属新 UI 需求，需走 §38.3 解冻流程 |

---

## 四十、Persistence Lifecycle 收尾：退出前 flush 挂起的防抖写入（缺陷修复）

> **性质**：**缺陷修复**（持久化生命周期收尾；不改 UI、不接后端）。
> 触发：「对 Campus Link 做一次非常小的持久化生命周期收尾」。
> **UI 冻结保持 ✅**：冻结区（pages / widgets / shell / design / theme）diff 仍为空。
> 修复对象：**§39.9 遗留 1** —— 「退出瞬间（< `saveDebounce`）的防抖值可能尚未落盘」。

### 40.1 问题
滑杆类设置（Text Enhancement / 背景缩放 · 遮罩 · 焦点）走 400ms 防抖。用户在防抖触发前关闭程序时：
- 旧 `dispose()` 只 `_saveTimer?.cancel()` → **挂起的写入被直接丢弃**；
- 退出路径上 `await` 形式来不及完成（事件循环随时可能停止）。

### 40.2 修复（分层落地）
| 层 | 改动 | 作用 |
|---|---|---|
| `core/services/settings_repository.dart` | 新增 `void saveSync(AppSettings)` | 退出兜底契约：**不抛出**；实现应为**同步原子写** |
| `data/services/file_settings_repository.dart` | `save()` 改为 `saveSync()` 的薄包装；核心改为 `writeAsStringSync` + `renameSync`（失败回退直写） | 写入**同步**完成 → **不存在「写入中」竞态窗口** |
| `presentation/controllers/app_controller.dart` | ① 修订号 `_revision` / `_persistedRevision`；② 变更统一走 `_markChanged(immediate:)`；③ 新增 `flushSettingsSync()`；④ `_persist()` 写入期间若再变化则循环补写最终值；⑤ `dispose()` 调用 flush | 「最终内存状态 = 最终持久化状态」 |
| `main.dart` | 控制器所有权移到 `main`；`_WindowCloseListener` 持有控制器：`onWindowClose()` **先 flush 再隐藏/退出**；新增 `onWindowBlur() → flush` | 关闭前一定落盘；失焦安全点覆盖托盘退出 |
| `app/app.dart` | 改为接收已装配的 `AppController`（`ChangeNotifierProvider.value`） | 生命周期所有权归装配层 |

**退出覆盖矩阵**

| 退出方式 | 触发点 | 结果 |
|---|---|---|
| 点 X → 最小化到托盘 | `onWindowClose` → flush → hide | ✅ |
| 点 X → 直接退出 | `onWindowClose` → flush → destroy | ✅ |
| 其它窗口关闭请求 | 同上（`preventClose=true` 时所有关闭都经此） | ✅ |
| 托盘菜单「退出」 | 不经 `onWindowClose`（会先关掉 preventClose）→ 由 **`onWindowBlur`** 兜住（去点托盘必先失焦） | ✅ best-effort |
| 进程被强杀 | 无法拦截 | 已由失焦 / 防抖先行落盘 |

### 40.3 不重复写入与竞态
- 修订号单调推进 + `_revision == _persistedRevision` 判定 → 内容未变时 flush **不写**；
- 仓储为同步原子写 → flush 与异步写**不可能重叠**（「保存任务执行中关闭」不再有窗口）；
- 保存失败**不更新**修订号 → 之后仍能补写；失败永不抛出（退出绝不被保存失败拖垮）。

### 40.4 测试（+12 → 合计 **75**）
`test/settings_flush_test.dart`：
1. 修改后立即 flush（不等待 400ms）｜2. 多次快速修改只保存最终值｜3. 已 debounce 后再 flush 不重复写
4. 保存失败（同步 / 异步）不抛出、内存不回滚、可补写｜5. 退出生命周期（dispose）补齐写入且计时器不再触发
6. 超过防抖窗口后关闭不重复写｜7. 保存任务执行中关闭不丢最终值、不回退｜8. 无仓储（降级）安全空操作
9. 真实文件仓储：`save()` 未 `await` 即已落盘（无「写入中」窗口）
10. 真实文件仓储：滑杆改动 → `flushSettingsSync()` → 重新 `load()` 得到最终值
11. 真实文件仓储：防抖后退出 → 内容一致且无 `.tmp` 残留

### 40.5 QA 与实机
```text
flutter analyze                  : No issues found!（0 / 0 / 0）
flutter test                     : 75 tests, All tests passed!（原 63 → +12）
docs\verify-ui-doc.ps1           : NO DRIFT（hardcodedDur 仍为 0：节流常量仍在 core）
flutter build windows --release  : 成功（19.4s）

实机（Release · 150% DPI）：
  ① 设置页拖动「图片缩放」（防抖项）→ 0.1s 内窗口失焦 → settings.json 立即变为 1.25
     （**未等待 400ms 防抖**，证明退出/失焦 flush 生效）
  ② 强杀进程（模拟立即结束）→ 重启 → 界面显示「当前 1.25×」，文件值一致 ✅
```
> 说明：本环境**合成鼠标点击无法触发窗口关闭链路**（注入限制），因此「点 X」路径由单测 + 代码路径复核覆盖，
> 并按本次要求留待**人工点一次 X** 确认（属既有验证项，与本次修复无关）。

### 40.6 未修改
- 冻结区（pages / widgets / shell / design / 文案 / 视觉映射 / 窗口尺寸 / Sidebar / 标题栏 / 动效）**零改动**；
- 未接真实后端；Mock 不变；未新增 / 未移除依赖；UI 呈现与状态语义零改动。

---

## 四十一、UI Phase 1：真实后端接入（ApiClient / DTO / Real Services · Dashboard + Logs 闭环）

> **性质**：**功能接入**（数据来源与状态绑定），**不是 redesign**。
> **UI 视觉冻结保持 ✅**：布局 / 颜色 / 字体 / 视觉层级 / 页面结构 / 动效 / 导航 / 间距 **零改动**。
> **后端冻结保持 ✅**：`campus-autologin` 生产代码 **0 行变更**（只跑回归，不改代码）。
> 契约依据：`campus-autologin/evidence/api-contract-2026-10-05/`（真实采样冻结，`API_CONTRACT_READY`）。

### 41.1 范围（Phase 1A）

| 做了 | 没做（明确延后） |
|---|---|
| `ApiClient` + 地址发现 + 严格 DTO | `POST /api/login`（触发认证）→ **Phase 1B** |
| `RealNetworkService` / `RealConnectionService` / `RealLogService` | Settings 写操作 / 凭据管理 / 断开 / 设备管理 / 复杂历史持久化 / Installer |
| `main.dart` 装配替换（Mock → Real，**Mock 保留**） | `RealAutostartService`（后端无该端点；现 Mock 亦未被调用） |
| Dashboard 真实闭环 + Logs 真实闭环 + 有限重连 | 配置页接入（`/api/config` DTO 已实现并测，未接到页面） |

### 41.2 落地清单

| 位置 | 内容 |
|---|---|
| `core/services/`（**新增 3 个，既有接口 0 改动**） | `backend_status_service.dart`（`BackendStatusService`）、`backend_log_source.dart`（`BackendLogSource`）、`backend_failure.dart`（`BackendFailure` / `BackendFailureKind` 四类词汇） |
| `core/models/backend_snapshot.dart`（新增） | UI 视角的稳定形状；`online` 三态；`latency` 明确标注为**客户端实测** |
| `data/api/`（新增） | `api_client.dart`（`dart:io HttpClient`，**无第三方 HTTP 依赖**：不发不存在的第三方依赖，也不发 `Origin`/`Sec-Fetch-Site`）、`api_endpoints.dart`、`api_errors.dart`（6 类异常）、`json_reader.dart`、`dto/`（status / logs / config / login_result） |
| `data/services/real_*.dart`（新增 4） | `RealBackendStatusService`（DTO→快照映射的唯一位置）、`RealNetworkService`、`RealConnectionService`、`RealLogService` |
| `main.dart` / `app_controller.dart` / `dashboard_page.dart`（修改 3） | 服务装配；后端状态同步与状态映射；状态行用真实 SSID + 延迟口径 tooltip |
| `test/`（新增 4 文件，+23 用例） | `api_contract_test.dart`（真实样本内联）、`api_client_test.dart`（本地 `HttpServer` 桩：发现/成功/HTTP 错/超时/畸形/缺文件/连接被拒）、`real_services_test.dart`（服务映射 + 控制器 不可用→恢复 + "绝不调 login"）、`logs_page_integration_test.dart`（日志页真实闭环） |

### 41.3 契约要点（以真实样本为准，不猜字段）

1. `network` 是 **11 个字段**（旧文档只声明 8 个：另有 `wifi` / `detail` / `gateway`）；
2. `network.online` 是**三态**：`true` / `false` / **`null`（浅探测 = 未测）** —— 不许把 `null` 当 `false`；
3. `service.last_result` 只用后端的六个结果词（`online` / `login-ok` / `unconfirmed` / `takeover-need` / `failed` / `skipped`），UI **不造词**；
4. `POST /api/login` 响应是**嵌套** `status.watch.*` + `status.last_*`（不是旧文档那张"拍平"表）；
5. `config.items[].value` **多态**（`String` / `int` / `bool`），不强转 String；
6. 判"守望是否在跑"只看 `watch.watch_running` 布尔 —— 浅探测的 `watch_text` 会自相矛盾（`running=true` 却写"未运行"）；
7. 解析策略：**字段缺失 / 类型不符 → `ApiContractError`**（`invalidResponse`），**不用默认值兜底**（兜底会把契约漂移藏起来）。

### 41.4 状态映射（DTO → 现有 UI 状态，单点发生）

| 后端 | UI | 说明 |
|---|---|---|
| `network.online == true` | `connected` | 公网真可达（可能是免认证放行，也可能是脚本认证成功）；状态行显示真实 SSID |
| `network.online == false` | `disconnected` | 需要认证；把后端给的真实原因带进 `lastError` |
| `network.online == null` | **保持现状** | 浅探测未判定，不乱跳；随后深探测补上 |
| 后端不可用 / 答错 | `error` + `Backend unavailable` | 横幅文案来自四类词汇；**同时清空** IP / 延迟 / 可达性（避免"一边说后端不可用，一边显示上次的 IP/延迟"） |
| 后端恢复（**可能换端口**） | 复位错误 → 补一次深探测 → `connected` | 恢复时**必须复位**错误横幅（浅探测 `online=null` 会保持旧 error 状态） |

⚠ 判定**不**使用 `wifi_text`（WiFi 已连 ≠ 校园网已认证）；`--watch-stop`/断开等语义不在此列。

### 41.5 实测踩到的 4 个坑（都已修，写在这里避免重踩）

1. **`testWidgets` 跑在 FakeAsync 里** —— 直接 `await` 真实 IO（`HttpServer.bind`/写文件/HTTP）永远不完成 → 用例挂到 10 分钟超时。真实 IO 必须放进 `tester.runAsync()`。
2. **`TestWidgetsFlutterBinding` 会拦截所有 `HttpClient` 并返回 400** —— 即使是 `127.0.0.1` 桩也发不出去；需要在 `runAsync` 内 `HttpOverrides.global = null` 才能测到"真实 socket"这条链路。
3. **控制器带轮询 `Timer` 时不能用 `pumpAndSettle()`**（会一直等定时器排空）→ 用有限次 `pump()`；且用例结束前必须 `dispose()`，否则报"仍有 Timer 未取消"。
4. **两个真机才暴露的缺陷**：① 停机后仍显示上次的 `IP/延迟`（陈旧值 = 假数据）→ 不可用时清空运行时值；② 后端恢复后横幅仍是 `Backend unavailable`（浅探测 `online=null` 保持旧 error）→ 恢复时复位并补深探测。两条都补了断言。

### 41.6 QA 与实机

```text
flutter analyze                  : No issues found!（0 issue）
flutter test                     : 98 tests, All tests passed!（75 → +23）
docs\verify-ui-doc.ps1           : NO DRIFT
flutter build windows --release  : 成功（18.0s）
```

**真机 smoke（Release + 真实后端 API，非 Mock）**：

```text
① UI → 真实 localhost → GET /api/status?deep=false(+deep) → Dashboard
   状态行 CMCC-HOME-5G ｜ IP 192.168.1.50 ｜ Latency 94 ms（客户端实测）｜ Last Connected 10-04 12:04
② 后端 shutdown → UI 显示 Backend unavailable（红）+ Retry，IP/Latency 变 Not available（不显示陈旧值）
③ 后端 restart（**新端口**：4309 → 5927）→ UI 自动重新发现 → 恢复 CMCC-HOME-5G / 89 ms / Disconnect ✅
④ Logs 页：真实 `GET /api/logs` → `entries[]` 渲染（由 logs_page_integration_test 确定性覆盖）
```

**后端回归（本轮未改后端代码，仅验证）**：`watch_unit 46/46` ✓ · `unit_core 135/135` ✓ · `gate.py 11/11 步通过` ✓（含 `api_unit 58/58`、`readonly_probe 7 通过/0 失败/2 环境不适用`）· `git diff` 生产代码 **0 行变更** ✓。

### 41.7 未修改（冻结声明）

- 冻结区（`pages` 结构 / `widgets` / `shell` / `design` / 主题 / 文案规范 / 窗口尺寸 / 侧栏 / 标题栏 / 动效）**零改动**；
- `core/services/` 既有接口签名 **零改动**（只新增文件）；Mock 实现**保留**且未被删除；
- 本轮**不调用**真实 `POST /api/login`，不依赖校园网、不依赖真实 CAPTCHA、不写生产 `config.json`。

### 41.8 剩余 UI 工作（Phase 1B 及以后）

1. `POST /api/login` → Connect（长耗时同步操作，需 loading/取消/超时口径）；
2. Settings 写操作 + 凭据管理（后端 `/api/config` 已可读，DTO 已就绪）；
3. 断开（后端无端点 → 需后端先提供或明确"不支持"的产品语义）；
4. ~~设备页 / 历史页真实数据（当前静态示例）~~ → **均已完成**（设备页 Phase 3、历史页 V4 §45）；
5. `RealAutostartService`（后端无端点）；
6. 日志"清空"（后端刻意未提供 → 需产品决定是不支持还是加端点）。

---

## 四十二、UI Phase 1B：Connect 接入真实 `POST /api/login`

> **性质**：**功能接入**（认证调用链），不是 redesign。
> **UI 视觉冻结保持 ✅**：布局 / 颜色 / 字体 / 层级 / 页面结构 / 动效 / 导航 / 间距 **零改动**。
> **后端认证实现冻结保持 ✅**：`login_manager` / `watch_manager` / `backoff` / `probe` /
> OCR / captcha / retry / watchdog / `WATCH_INTERVAL` / `BACKOFF_STEPS` 全部 **0 行变更**。
> 契约依据：`campus-autologin/src/api/routes/login.py`（真实现）+ `src/domain/results.py`（词表）
> + `src/ui/contract.py`（`LoginRequest` / `LoginResponse` / `API_LONG_TIMEOUT_SEC = 120`）。

### 42.1 请求与响应（照实现，不照旧文档）

```jsonc
// POST /api/login   请求体可选，只有一个字段
{ "force": true }            // true = 忽略在线状态强制认证一次（后端 LoginRequest.force 默认值）

// 200 响应（**嵌套**，不是旧文档那张"拍平"表）
{ "ok": true, "rc": 0, "rc_text": "完成", "force": true,
  "credentials": { "configured": true, "has_username": true, "has_password": true,
                   "dpapi_ok": true, "source_ip": "", "detail": "已配置" },
  "status": { "watch": { "watch_running": true, "watch_text": "…", "watch_phase": "ONLINE" },
              "last_login": "…", "last_result": "login-ok" } }
```

**UI 从不发送凭据**（后端用自己配置/凭据库认证）；`http.Client` 超时取 `API_LONG_TIMEOUT_SEC = 120`
（覆盖后端最坏 `WAIT_NET_MAX = 90` 秒窗口）。

### 42.2 结果词与退出码 → UI 状态（判据全在后端，UI 只映射）

| 结果词 | rc | `RC_TEXT` | UI（复用既有 4 态模型） |
|---|---|---|---|
| `online` | 0 | 完成 | `connected`（状态行显示真实 SSID） |
| `login-ok` | 0 | 完成 | `connected` |
| `unconfirmed` | 0 ⚠ | 完成 | `error` 位 + 中性文案（**既非成功也非失败**：后端刻意把 `unconfirmed` 映射成 `RC_OK`） |
| `skipped` | 4 | 本轮跳过（没有重复提交） | `error` 位 + 文案（含"已有认证在跑"——连点第二下会拿到它） |
| `takeover-need` | 3 | 未完成 | `error` 位 + "账号在别处在线，等确认" |
| `failed` | 3 | 未完成 | `error` 位 + 文案 |
| （rc=1） | 1 | 没配账号密码或拿不到网络参数 | `error` 位 + 提示去后端配账号 |

⚠ `unconfirmed` / `skipped` 用 `error` 位承载是**刻意的取舍**：既有状态模型只有
`disconnected / connecting / connected / error`，而这两种结果"需要用户看一眼"，用
`error` 位能借现有卡片把**后端原话**显示出来（不新增状态、不改视觉）。
**颜色语义与业务语义的这点偏差已在此显式记录**，不隐藏。

### 42.3 状态流（Idle → Authenticating → 结果）

```text
Idle(disconnected/error)
   │  点 Connect（凭据已就绪）
   ▼
Authenticating：按钮禁用 + 加载态（`Connecting…`），控制器闸门 `loginInFlight = true`
   │  一次 POST /api/login（120s 超时，全程异步，主线程不阻塞）
   ▼
login-ok / online ─→ connected（SSID 来自 status）
                     └─ 后台补一次 deep 探测复核（login response → status → Dashboard）
failed / takeover-need ─→ error + 后端文案（只做**浅**探测更新 IP/守望，不让你多等几秒）
unconfirmed / skipped  ─→ error 位 + 中性文案（同上）
超时 / 不可达 / 畸形    ─→ error + `Request timeout` / `Backend unavailable` / `Invalid response`
   ▼
按钮恢复可用；**UI 不自动重试**（重试归后端 watchdog 或用户再点一次）
```

### 42.4 防重复与错误分类

- **1 次点击 = 1 次 POST**：① 控制器 `loginInFlight` 闸门；② 认证中按钮 `onPressed = null`。两条都有用例（含 widget 层真实点击）。
- 错误分类沿用 Phase 1 的四类词汇：`Backend unavailable / Request timeout / Server error / Invalid response`（**不显示堆栈**）。
- `ApiClient.close()` 之后的请求会得到**已分类**的失败（不再抛裸 `State error: Client is closed`）。

### 42.5 断开（§13）

后端没有断开端点 → `LoginApi.disconnectSupported = false` → 已连接时按钮文案为
`Not supported` 且**置灰**；`disconnect()` 只写一行提示，**不调用不存在的 API、不伪造断网、不动网卡**。

### 42.6 QA 与实机

```text
flutter analyze                  : No issues found!（0 issue）
flutter test                     : 114 tests, All tests passed!
  · login_api_test.dart          : 15/15（请求形状/五种结果词/200≠成功/防重复/超时/错误分类/闭环）
  · login_ui_test.dart           : 1/1（widget 层真实点击：1 click = 1 request + 加载态 + Not supported）
  · test/manual/*（默认跳过）     : 1 skipped（真实认证 smoke，需 CAMPUS_LINK_REAL_SMOKE=1）
docs\verify-ui-doc.ps1           : NO DRIFT
flutter build windows --release  : 成功
```

**真实后端 smoke（人工，走的就是 Connect 那条链路）**：

```text
发现地址 = http://127.0.0.1:10351/api/（source=…\data\api.json，端口动态发现）
认证前：online=true ssid=CMCC-HOME-5G ip=192.168.1.50 last_result=skipped login_count=16
认证结果：status=connected lastLoginResult=login-ok lastError=null      ← 耗时 29s（真认证）
认证后：last_result=login-ok login_count=17 last_login_at=2026-10-05 14:34:57
```

`login_count 16 → 17` + `last_login_at` 刷新到当下 ⇒ **后端真的执行了一次认证**，
UI 侧拿到的是真实结果并按真实状态落定（不是本地猜测）。

**后端回归**：`watch_unit 46/46` ✓ · `unit_core 135/135` ✓ · `gate.py 11/11 步通过` ✓（含 `api_unit 58/58`）· `git diff` 生产代码 **0 行** ✓。

### 42.7 本轮新踩的坑（都已修）

1. **`testWidgets` 会污染整个 isolate**：只要文件里有 `testWidgets`，`TestWidgetsFlutterBinding` 就把**所有** `HttpClient` 请求拦成 400 → 同文件里的纯 `test()` 全红（实测报 "Server error — 后端返回 HTTP 400"）。→ 需要真实本地 HTTP 的用例**单独成文件**，并在 `runAsync` 内 `HttpOverrides.global = null`。
2. **FakeAsync 与真实 IO 必须交替推进**：只 `runAsync` 或只 `pump`，POST 都到不了桩（`loginCount = 0`）——链路是"读发现文件 → 连后端 → 发请求 → 读响应"多段真实 IO。→ `runAsync + pump` 成对推进（见 `login_ui_test.dart` 的 `drive()`）。
3. **同一路径判断要忽略 query**：桩记录 `GET /api/logs?lines=800`，用精确相等去查恒为 -1（断言静默失效）。→ 前缀匹配。
4. **控制器销毁后仍有后台任务落地**：认证时发出的深探测在 `dispose()` 之后回调 → `notifyListeners()` 打在已销毁对象上抛 "used after being disposed"；`close()` 后的 `ApiClient` 会抛裸 `Bad state: Client is closed`。→ 加 `_disposed` 守卫（通知/排程双闸）+ 客户端关闭态给分类错误。
5. **临时目录删除会被在飞请求占用**（Windows 不允许删被占用文件，`PathAccessException errno=32`）→ 清理加容错重试。

### 42.8 未修改 / 剩余

- **未修改**：冻结区（pages 结构 / widgets / shell / design / 主题 / 文案规范 / 窗口尺寸 / 侧栏 / 标题栏 / 动效）**零改动**；`core/services/` 既有接口签名零改动；**不发送凭据**、无第二套凭据存储、无密码入日志；后端认证实现零改动。
- **剩余**：Settings 写操作 / 凭据管理界面 / 设备页 / 历史页 / 自启（后端无端点）/ 断开（后端无端点）→ 见 §41.8。

---

## 四十三、V3 Phase 2：Settings 真实性（Backend Config 只读 + 能力边界）

> **性质**：**能力表达修正**（不是 redesign，也不是给后端加接口）。
> **UI 视觉冻结保持 ✅**：颜色 / 字体 / 布局风格 / 导航 / 动画 / 整体视觉 **零改动**；
> 只改了"禁用态 / 只读展示 / 状态说明 / 数据绑定"。
> **后端 0 行变更 ✅**：不新增任何 endpoint（尤其**没有** `POST/PUT/PATCH /api/config`）。

### 43.1 为什么要做这一轮

Settings 页当时有 20 个控件/展示行，其中 **6 个是"看起来能用、实际没有后端契约"**：
它们只写本地 json、没有任何消费者。项目里原本就有一条约定
（`log_settings_group.dart`："【诚实控件】… 预留即为禁用"），本轮把它贯彻到全页。

### 43.2 结论矩阵（实现后的最终状态）

| 分类 | 项 | 表达方式 |
|---|---|---|
| **真实（后端只读）** | `portal.url` / `watch.interval` / `log.level` / `database.path` / `service.enabled` | 新分组「后端生效配置（只读）」：key + **多态 value** + `source_text` + `flag` + 后端原文 `note` |
| **真实（凭据只读）** | `configured` / `has_username` / `has_password` / `dpapi_ok` / `detail` | 新分组「凭据状态（只读）」：只有 Yes/No 与后端原话，**无写入口** |
| **真实（本地）** | 外观组（背景 / 缩放 / 遮罩 / 文字增强 / 昵称 / 恢复默认）、关闭窗口行为 | **不动**（真实落盘、真实生效） |
| **真实（本地，且写明口径）** | `检测间隔` | 保留可用；副标题："仅影响 UI 轮询后端的间隔；**不改变后端健康检查节奏**" |
| **Managed by backend** | `自动连接`（后端守望自愈）、`开机启动`（显示后端真实自启状态）、`失败重试`（策略冻结）、`保存日志`（后端自己写）、`连接模式`（后端无此概念） | **开关全部禁用** + 副标题写明归属（`Managed by backend` / `Automatic recovery is managed by Campus Link backend` / `Coming later`） |
| **Unsupported** | `保存时间`、`启用代理`、`修改凭据` | 保持禁用/只读 + 文案明确 `Not supported` / "需单独安全评估" |

### 43.3 后端契约依据（为什么只能读）

- `docs/history/local-api-design.md`："`/api/config` **不设写入口**（`POST /api/config` 不在路由表里）"，
  且 `api_unit` 有断言 **A5：无 `POST /api/config`** —— 加写端点会直接把后端门禁打红；
- `docs/history/flutter-integration.md` §八 R3："`settings` 节无写入口 …… `/api/config` 也**刻意**没有写端点"；
- `docs/v3-next-phase-planning-2026-10-05.md`：把"设置/凭据写端点"列为 **安全评估未做 ⇒ 不得动**。

因此本轮 **UI-only**：真实就接真实数据、本地的标 Local、后端管理的标 Managed、没有 API 的禁用 ——
**绝不**在 UI 侧制造"点一下、看起来成功、后端没变"的假象。

### 43.4 实现要点

| 层 | 文件 | 说明 |
|---|---|---|
| core | `models/backend_config_snapshot.dart`（新增） | 只读快照：`items`（**多态 value 保持原类型**，`displayValue` 只做显示格式化）、`credentials`（**不含 `source_ip`**）、`note` |
| core | `services/backend_config_service.dart`（新增） | 窄接口，**只有 `fetchConfig()`，没有任何 write 方法** |
| data | `services/real_backend_config_service.dart`（新增） | `GET /api/config`，10s 超时（可注入）；`ok=false` → `ApiContractError`；**不兜底** |
| presentation | `settings/widgets/backend_config_group.dart`、`credential_status_group.dart`（新增） | 两个只读分组（复用既有 `InfoGroup`/`SettingTile`，无新视觉语言） |
| presentation | `connection_settings_group.dart` / `network_settings_group.dart` / `log_settings_group.dart` | 假开关禁用 + 诚实副标题；自启显示后端真值 |
| presentation | `app_controller.dart` | `refreshBackendConfig()`（并发合并；失败只更新本组文案，**不动 Dashboard 状态**、绝不填假值）+ 自启状态 |
| presentation | `settings_page.dart` | 进入页面（post-frame）拉一次；滚到底部可见两个只读分组；**没有新增全局 Save/Apply** |

### 43.5 QA 与实机

```text
flutter analyze                  : No issues found!（0 issue）
flutter test                     : 128 tests, All tests passed!（114 → +14）
  · settings_api_test.dart       : 11/11（解析/多态 String·int·bool/缺字段/类型错误/不可用/HTTP500/畸形
                                   /凭据不泄露明文/只发 GET/改 UI 间隔不动后端 watch.interval/并发合并）
  · settings_ui_test.dart        : 3/3（真值+只读+5 个假开关全禁用+滑块仍可用+无全局 Save；
                                   不可用不填假值；恢复后可重读）
docs\verify-ui-doc.ps1           : NO DRIFT
flutter build windows --release  : 成功
```

**后端回归**：`watch_unit 46/46` ✓ · `unit_core 135/135` ✓ · `gate.py 11/11 步通过` ✓ · `git diff -- "*.py"` 为空（**0 行变更**）✓。

### 43.6 本轮踩到的坑（都已修）

1. **注入的裸 `HttpClient` 没设 `findProxy = DIRECT`** → 本机 fake-IP 代理下"连已关闭端口"不按预期快速失败（`error` 恒为 null）；生产 client 本来就是直连，测试注入时必须对齐。
2. **`HttpClient.connectionTimeout` 不等于请求超时**：连接被挂住时要等**整体**超时（10s）才会分类 —— 测试推进循环等不到；最终改用**确定性**触发（`data/api.json` 不存在，零网络）。
3. **ListView 只挂载可见项**：滚动后再去 `find` 上半页的控件必然找不到（"检测间隔必须可用"就是这么假红的）→ 断言要在对应屏幕位置做，或滚动扫描收集。
4. **`expect(actual, matcher, isFalse)` 多传了位置参数**（`isFalse` 要包在 matcher 里）。

### 43.7 未修改 / 剩余

- **未修改**：后端任何文件；`AppSettings` / `file_settings_repository`（本地设置保持原行为）；
  Devices / History / Disconnect / Clear logs（本轮不扩展，Disconnect 仍为 `Not supported`）。
- **剩余（按优先级）**：① 凭据写入需**单独安全评估**（后端无端点，UI 不做）；
  ② Devices / History 真实数据接入；③ Disconnect / Clear logs 需后端先提供端点；④ Autostart 的 UI 控制（需后端端点）。

---

## 四十四、V3 Phase 3：Devices / History 真实数据边界

> **性质**：**真实性边界**（不 redesign、不给后端加端点）。
> **UI 视觉冻结保持 ✅**：颜色 / 字体 / 布局风格 / 导航 / 动画 **零改动**；只改"真实数据 / 空 / 不可用"展示。
> **后端 0 行变更 ✅**。

### 44.1 Devices 字段矩阵（实测）

| 字段 | 后端是否有 | 来源 | 本轮 |
|---|---|---|---|
| 状态 | ✅ | `NetworkUiStateResolver`（业务状态 + 检测上下文） | 真实 |
| SSID | ✅ | `/api/status` → `network.ssid`（浅探测 = 占位串 `未检测`） | **接入**（占位串显示"暂未获取"） |
| WiFi | ✅ | `network.wifi_text` | **接入** |
| 本机 IP | ✅ | `network.ip` | 真实（已有） |
| 网关 | ✅ | `network.gateway` | **接入** |
| DNS | ✅ | `network.dns`（浅探测 `未测`） | **接入** |
| 电脑名 | ✅（本机自证） | `dart:io` 的 `Platform.localHostname` | **接入**（零网络依赖、零新包） |
| 公网 IP | ❌ | 后端无此字段；不引第三方服务 | **暂未获取** + 说明原因 |
| MAC 地址 | ❌（需平台耦合的系统调用） | —— | **暂未获取** + 说明原因 |
| 网卡型号 / 信道 / 信号强度 | ❌ | —— | 段落说明"没有数据来源" |

**结论：`PARTIAL`** —— 后端真正拥有的 5 个网络字段 + 电脑名全部接上；无人拥有的 3 项明确空白。

### 44.2 History 语义审计（不是凭感觉）

| 候选来源 | 实际内容 | 能否当连接历史 |
|---|---|---|
| `GET /api/logs` | 运行**日志文件**末尾若干行（`entries[]`：`ts/level/tag/text/raw`），含 API 启动行、守望碎碎念、UI 手动标记 | ❌ **不同语义** → **不冒充** |
| `GET /api/status` | 汇总：`last_result` / `last_result_text` / `last_login_at` / `login_count` / `db_events` / `db_text` | ⚠ 只有**最近一次 + 计数** → 可作只读汇总 |
| SQLite `events` 台账 | `id/ts/network_state/ssid/ip/result/reason/extra`；`repository.get_history()` → `sqlite_store.read_events()` | ✅ **真历史**，但**没有任何 HTTP 端点**（路由表仅 5 条） |

**结论（Phase 3 当时）：`HISTORY_BLOCKED`** —— 后端拥有台账、也有 repository 读取路径（`src/database/repository.py:177` /
`sqlite_store.py:487`），缺的只是**只读端点**。UI 当时选择：**不读 `campus.db`、不把日志当历史、不生成示例记录**。

**现状（V4）：已解除** —— `GET /api/history` 已实现并接入（见 §45）。契约正式版在后端仓库
`docs/BACKEND-CONTRACT-history-2026-10-05.md`；本篇 §44.2 的审计过程与
`docs/BACKEND-CONTRACT-GAP-history-events.md` 保留为**历史档案**。

### 44.3 实现要点

| 层 | 文件 | 说明 |
|---|---|---|
| presentation | `controllers/app_controller.dart` | 暴露 `gateway` / `dns` / `wifiText` / `loginCount` / `dbText`；不可用时**一并清空**（不显示陈旧网关/DNS/WiFi） |
| presentation | `pages/devices/devices_page.dart` | 「当前网络」9 行（含 SSID/WiFi/网关/DNS）+「本机」电脑名；公网 IP / MAC 明确"暂未获取"并写原因；`未检测`/`未测`/`无` 视为无值 |
| presentation | `pages/history/history_page.dart` | 「后端记录」只读汇总（结果 + 时间 + `login_count` + 台账原文）+「本次会话」分组（明确是 UI 记录）；**V4 起**再加「后端台账」真实列表 + 分页/刷新/空错误态（见 §45） |

### 44.4 QA 与实机

```text
flutter analyze                  : No issues found!
flutter test                     : 138 tests, All tests passed!（Phase 3 当时；V4 后为 151，见 §45.5）
  · devices_history_api_test.dart : 8/8（Devices 字段可达/浅探测占位/缺字段·类型错误/不可用清空；
                                       History 汇总真值/**UI 不制造历史**/畸形/不可用）
  · devices_history_ui_test.dart  : 2/2（Devices 页真值+暂未获取+旧假数据不得回归；
                                       History 页只读汇总+**不渲染任何示例记录**）
docs\verify-ui-doc.ps1           : NO DRIFT
flutter build windows --release  : 成功
```

**后端回归**：`watch_unit 46/46` ✓ · `unit_core 135/135` ✓ · `gate.py 11/11 步通过` ✓ · `git diff -- "*.py"` 为空（**0 行变更**）✓。

### 44.5 本轮踩到的坑

**`HttpServer.bind` / 写文件 / 建 `HttpClient` 都属于真实 IO**：只要发生在 `testWidgets` 的 FakeAsync 区里就永远不完成（两个用例各挂满 60s 超时）。→ 全部塞进 `tester.runAsync`，并先 `HttpOverrides.global = null` 再创建 client。

### 44.6 未修改 / 剩余

- **未修改**：Settings（Phase 2 完成）、Connect/Login（Phase 1B 完成）、后端任何文件；
- **剩余真实缺口**：① ~~连接历史只读端点~~ → **V4 已解决（§45）**；
  ② 凭据写入（需安全评估）；③ Autostart UI 控制（需端点）；④ Disconnect / Clear logs（需端点）。

---

## 四十五、UI V4：连接历史接入真实台账（`GET /api/history`）

> **性质**：**功能接入** —— 把 §44.2 判定为 `HISTORY_BLOCKED` 的那一项做完。**不是 redesign**：
> 布局 / 颜色 / 字体 / 层级 / 导航 / 动效 / 间距**零改动**（`verify-ui-doc.ps1` → NO DRIFT ✓）。
> 后端本轮**唯一**增量是一个**只读**端点；认证 / 守望 / OCR / retry 冻结区**一行未动**。

### 45.1 链路（现在完整了）

```text
SQLite events 表
  ↓ repository.read_event_page()（只读、白名单列，**不 select extra**）
  ↓ application/history_manager（排序 / 游标分页 / result_text）
  ↓ GET /api/history
  ↓ Flutter ApiClient.getJson → HistoryDto
  ↓ RealHistoryService → AppController
  ↓ History 页（真实列表 + 滚到底翻页）
```

### 45.2 契约要点（冻结版见后端 `docs/BACKEND-CONTRACT-history-2026-10-05.md`）

1. `items[]` **恰好 8 键**：`id / ts / network_state / ssid / ip / result / result_text / reason`；
   **`extra` 绝不返回**（自由 JSON：实测含内部摘要 `drift` 与门户回显文本）；
2. `order` 固定 `newest_first`（`id DESC`）→ 界面**不重排**；
3. 分页是**游标**（`before_id`，左开右闭）+ 首屏 50 / 硬顶 500；非法参数**夹取回落不报错**；
4. `result_text` 由**后端**给（界面不留第二份词表）；协议外的 result 原样回传；
5. `network_state` 是**自由值**（实测 `campus` / `not-campus`）→ 原样显示，**不穷尽 switch**；
6. 空台账 / 库不存在 → `items=[] total=0`，且**读操作绝不建库**。

### 45.3 UI 侧改动

| 位置 | 内容 |
|---|---|
| `data/api/dto/history_dto.dart`（新增） | `HistoryDto` / `HistoryItemDto`：八键**全必填**（少键 / 类型不符 → `ApiContractError`，不兜底） |
| `core/models/history_record.dart`（新增） | 台账模型 + `result → LoginOutcomeKind`（**只决定图标/配色**；文案一律用后端 `result_text`） |
| `core/services/backend_history_source.dart`（新增） | 窄接口：`records` / `hasMore` / `loadingMore` / `total` / `lastError` / `refresh` / `loadMore` |
| `data/services/real_history_service.dart`（新增） | API → DTO → 模型；**失败保留已显示记录**；`has_more=false` 不再请求；按 id 去重 |
| `controllers/app_controller.dart` | `historySource`（可空）+ 台账状态 + `ensureHistoryLoaded` / `refreshHistory` / `loadMoreHistory` |
| `pages/history/history_page.dart` | 「完整连接历史」行（条数 + 手动刷新）+「后端台账 · 最新在前」列表（时间/结果/原因/SSID/IP/网络状态）+ 滚底翻页 + 空/错误态 |
| `main.dart` | 装配 `RealHistoryService`（与状态/日志共用同一个 `ApiClient`） |

### 45.4 分页 UX 与空 / 错误态（照任务书 §25–§27）

- **进页面加载一次** + 行尾手动刷新 + 滚到底加载下一页；**不轮询**（历史不是 Dashboard）；
- 加载失败**不清空**已显示的记录；失败过之后**不自动重试**（否则每次切页面都会重打一遍后端），
  交给手动刷新；
- 空台账 → `No connection history yet`；后端没起 → `Backend unavailable`；
  后端答错 → `History unavailable` + **统一错误模型的原文**。

### 45.5 QA 与实机

```text
flutter analyze                      : No issues found!（0 issue）
flutter test                         : 151 tests, All tests passed!
  · history_service_test.dart        : 9/9（八键严格解析 / 缺键即 ApiContractError / 自由值 / 空台账；
                                             游标分页不重不漏 / has_more=false 不再请求 / 失败保留旧数据）
  · history_page_integration_test.dart: 4/4（真实台账渲染 + 滚底翻页 + 空台账 + 后端 500 统一错误 + 未接后端）
  · devices_history_ui_test.dart     : 2/2（历史页断言改为**后端真实台账**）
docs\verify-ui-doc.ps1               : NO DRIFT
flutter build windows --release      : 成功
```

**真机 smoke（Release + 真实后端 API + 真实 40 条台账）**：History 页显示
`共 40 条，已全部加载（最新在前）`；滚到底确认最旧一条是 **`09-27 11:47`**，
每条都带「结果中文 + 原始结果词 + SSID + IP + network_state」
（如 `login-ok · CUCC-SXXY · 198.18.0.1 · not-campus`）→ 覆盖 **2026-09-27 → 2026-10-05** ✓。

**后端回归（本轮后端只**新增**端点，不改既有逻辑）**：`watch_unit 46/46` ✓ ·
`unit_core 135/135` ✓ · `gate.py 11/11 步通过` ✓（`api_unit 58 → 75/75`）。

**Mutation 验证（证明用例真的会咬人）**

| 变异 | 结果 |
|---|---|
| M-H1'：数据层 `SELECT` 加 `extra` **且**出口改成整行透传 | `A7.13` **FAIL**；`contract_check::api_contract_history_items` **FAIL** |
| M-H2：绕过 `before_id`（永远返回首页） | `A7.6 / A7.7 / A7.8 / A7.9` **FAIL**（"51 页共 153 条，去重后 3 条"） |
| 只拆**一道**白名单（数据层或出口其一） | **仍绿** —— 白名单是两道独立防线，要泄露必须同时拆 |

### 45.6 本轮踩到的坑（都写进注释/用例了）

1. **`state.json` 的 `history[]` 是"按时间正序追加"**（`record_event` append、`hist[-1]` 最新），
   而 `events` 表按插入顺序发 id —— 播种测试数据若按"新→旧"写列表，`id DESC` 反而先给最旧那条
   （实测踩到，已在 `api_unit` A7 的播种处注明）；
2. **只读端点的白名单必须是两道**：数据层"不 select `extra`" + 出口逐字段重建。
   只删一道测试**不会**红（M-H1 第一次就没打红）→ mutation 要同时拆两处才作数；
3. **"失败后自动重试"会把 widget 测试挂住**：页面 post-frame 的 `ensureHistoryLoaded` 在
   上一次失败后会再发一次真实请求，而 `testWidgets` 的 FakeAsync 不推进真实 IO →
   改成"失败过就不自动重试，交给手动刷新"（也更符合 §27 的语义）。

### 45.7 未修改（冻结声明）

- 既有 `/api/status` · `/api/login` · `/api/logs` · `/api/config` **行为一行未改**；
  后端 `login_manager` / `watch_manager` / `domain/backoff` / `portal/probe` / OCR /
  retry / watchdog / `WATCH_INTERVAL` / `BACKOFF_STEPS` **0 行变更**；
- UI 冻结区（`design/` / `shell/` / `widgets/` / 其它页面 / 主题 / 文案规范）**零改动**；
- Mock 实现**保留**（测试与预览用），既有 service 接口**未改**（只新增窄接口）。

---

## 四十六、V3 最终能力审计（Capability Audit）

> **目标**：用户看到的每一项能力都与实际代码一致 —— 真的可用、本地的明确 Local、
> 后端管理的明确 Managed、没实现的明确 Not supported、没用的代码删掉。
> **本轮不新增任何功能/端点**，只修"错误的能力表达 + 过期文档 + 无引用死代码"。
> 后端**生产代码 0 行变更**（HEAD 仍是 `13cb897`）。

### 46.1 能力矩阵（最终）

| 能力 | 当前实现 | 数据来源 | 用户能操作 | 实际生效 | 分类 |
|---|---|---|---|---|---|
| Dashboard 状态 / IP / 延迟 | 真实 | `GET /api/status`（浅探测）+ 客户端实测往返 | 只读 | ✅ | **REAL** |
| 首页「重新检测」 | 真实 | `GET /api/status?deep=true` | 可点 | ✅ 触发后端深探测 | **REAL** |
| Connect | 真实 | `POST /api/login`（同步阻塞，120s 超时） | 可点 | ✅ 后端认证 | **REAL** |
| Authenticating / 结果 / 状态刷新 / 日志刷新 | 真实 | `/api/login` 响应 + `/api/status` + `/api/logs` | 只读 | ✅ | **REAL** |
| Logs（读取 / 搜索 / 过滤 / 复制 / 导出） | 真实 | `GET /api/logs`（搜索过滤是 UI 本地） | 可点 | ✅（导出写本地文件） | **REAL**（过滤 = LOCAL） |
| Clear logs | 真实但**只能清视图** | 后端**无**清空端点 | 可点（弹窗已如实说明） | ⚠ 只清 UI；后端文件不动 | **UNSUPPORTED**（后端侧） |
| History（台账列表 / 翻页 / 刷新） | 真实 | `GET /api/history` | 可点 | ✅ | **REAL** |
| 「本次会话」事件 | UI 本地 | `AppController._history`（内存，≤50，不持久化） | 只读 | ✅（仅本次运行） | **LOCAL** |
| Devices（SSID/WiFi/IP/网关/DNS/电脑名） | 真实 | `/api/status` + `Platform.localHostname` | 只读 | ✅ | **REAL** |
| Devices（公网 IP / MAC / 信号强度 / 信道 / 网卡型号） | 无来源 | —— | 只读「暂未获取」 | ❌ | **UNSUPPORTED**（如实空白） |
| Settings 外观 / 关闭行为 / 检测间隔 / 昵称 | 真实（本地） | `settings.json`（防抖 + 退出兜底） | 可点 | ✅ 本地持久化 | **LOCAL** |
| Settings 后端配置（门户地址 / 守望间隔 / 日志级别 / 库路径 / 服务开关） | 真实（只读） | `GET /api/config` | 只读（仅"重新读取"） | ✅ | **READ_ONLY** |
| Autostart | 只读显示 | `/api/status` 的 `autostart_*` 真值 | **不可操作**（开关禁用） | ❌ 界面不能改 | **BACKEND_MANAGED** |
| RetryOnFail / 失败重试 | 只读显示 | 后端策略（冻结） | **不可操作** | ✅ 由后端做 | **BACKEND_MANAGED** |
| AutoConnect（"自动连接"开关） | UI 本地偏好 | `settings.json` | 可点 | ⚠ 只影响界面显示（不触发连接） | **LOCAL** |
| 连接模式（自动 / 手动） | 占位 | —— | **禁用** | ❌ | **UNSUPPORTED** |
| 代理设置 | 占位 | —— | **禁用** | ❌ | **UNSUPPORTED** |
| Disconnect | 真实语义 = 后端无端点 | —— | **禁用**（首页 / 连接页 / 托盘） | ❌ 不伪造 | **UNSUPPORTED** |
| Credentials 读取（是否已配） | 真实（只读） | `/api/config` 的 `credentials` | 只读 | ✅ | **READ_ONLY** |
| Credentials 写入（改密码） | 未实现 | —— | 「修改凭据」按钮显示 `Not supported` | ❌ | **UNSUPPORTED**（需安全评估） |
| 开机启动控制 | 未实现 | —— | 无控件 | ❌ | **UNSUPPORTED** |

### 46.2 本轮实际修掉的"假能力"（用户可见）

| # | 位置 | 修前（假能力） | 修后 |
|---|---|---|---|
| 1 | `pages/connection/connection_page.dart` | 已连接时「断开连接」按钮**可点但什么都不做**（只写一行 warning 日志） | 按 `disconnectSupported` **置灰 + `Not supported`**（与首页同一文案来源 `kNotSupportedLabel`） |
| 2 | `shell/app_tray.dart` | 托盘「断开连接」菜单项可点但无效果 | 菜单项 **`disabled: true` + 文案「断开连接（后端未支持）」**；点击路径再兜一层，绝不触发空操作 |
| 3 | `pages/logs/widgets/log_toolbar.dart` | 弹窗写「此操作不可撤销」——对后端文件**不准确**；清空后无任何说明 | 弹窗与结果提示都改成**如实说明**：「只清空界面视图，`data/autologin.log` 不会被修改，下次刷新会读回」（能力由窄接口查询，不靠猜） |
| 4 | `main.dart`（生产装配） | 注入 `MockAutostartService()`，且**全库无人调用** = 生产对象图里的假实现 | **生产不再注入任何实现**；`AppController.autostartService` 改为可选；Mock 类保留给测试/预览 |

另外修正的能力表达（文案级）：连接模式 `'Coming later'` → `'Not supported（后端无连接模式概念）'`。

### 46.3 死代码

| 文件 | 引用 | 判定 | 动作 |
|---|---|---|---|
| `lib/core/models/device_info.dart` | 生产 0 / 测试 0 / 预览 0（仅 3 处文档写"保留备用"） | **DEAD_CODE** | **已删除**（文档 3 处同步为"已删除，见 §46"） |
| `mock_connection_service.dart` / `mock_log_service.dart` / `mock_network_service.dart` / `mock_scenario.dart` | 生产 0 / 测试多处 | 测试与预览资产 | **保留**（`main.dart` 注释已声明） |
| `mock_autostart_service.dart` | 测试 14 处 | 测试资产 | **保留**；生产注入已移除 |
| `windows_credential_store.dart` / `file_settings_repository.dart` / 全部 `real_*` / `data/api/**` | 生产装配使用 | 活代码 | 不动 |
| `core/services/*.dart` / `core/models/*.dart` | 均有引用（删掉 device_info 后） | 活代码 | 不动 |

### 46.4 Fake Capability Audit（结论）

```text
0 misleading interactive controls   （连接页断开 / 托盘断开 / 清空日志说明 已修）
0 fake history                      （台账来自 /api/history；「本次会话」明确标注 UI 本地）
0 fake device data                  （公网 IP / MAC / 信号强度等显示「暂未获取」，无占位假值）
0 fake backend settings             （后端项一律只读 + Managed/Not supported 文案）
0 fake disconnect                   （三处入口全部置灰/禁用，且控制器里不本地假断开）
0 mock in the production object graph（生产装配不再注入任何 Mock）
```

### 46.5 语义边界复核

- `/api/logs` = **运行日志**（`entries[]`），`/api/history` = **结构化连接/认证事件台账**；
  History 页不引用 `/api/logs`，Logs 页不引用 `/api/history`（grep 证实，零交叉）；
- `checkIntervalSec` **只**决定 UI 轮询 `GET /api/status` 的间隔（且下限 10s），
  失败退避是客户端自己的 15/30/60s —— **不触碰**后端 `WATCH_INTERVAL` / health cadence /
  `BACKOFF_STEPS` / `next_attempt_at`；
- 凭据只有一条路径：UI 不保存明文（`Credential` 仅内存；保存走 Windows 凭据管理器
  `CampusLink/login`），后端凭据在它自己的配置/凭据库里，`/api/config` 只回
  `configured/detail` 布尔；**没有第二套密码存储、没有明文 password、没有复制到 API、没有日志泄露**。

### 46.6 文档漂移修正

| 位置 | 修前 | 修后 |
|---|---|---|
| `docs/UI设计摘要.md` §六 | 「网络连接、认证、开机启动、日志落盘等真实功能尚未接入」 | 「真实后端已接入（Phase 1 → V4）」+ 后端管理/不支持清单 |
| `docs/UI设计摘要.md` §七-5 | 「设置暂不持久化」 | 「设置已持久化（`settings.json`；密码只进凭据库）」 |
| `docs/UI设计报告.md` §35.7 标题 | 「接真实后端（UI 零改动）」 | 「原计划写 UI 零改动，实际需要改动 —— 见 §41」 |
| §九 设备行 / 配置持久化行 | 「静态示例」/「仅内存」 | 「真实（来源逐项列出）」/「已落盘 settings.json」 |
| §36/§37 的 `device_info` 提及 ×3 | 「保留备用」 | 「V3 审计确认 0 引用并删除」 |
| §41.8 剩余工作第 4 条 | 「设备页/历史页真实数据（当前静态示例）」 | 已完成（Phase 3 / V4） |
| `README.md` Phase 3 段 | 以现在时陈述完整历史 `Not available` | 标注为「（Phase 3 当时）」+ 指向 V4 |
| `dashboard_page.dart` / `api_client.dart` / `login_result_dto.dart` 注释 | 「仍只用 Mock 服务」/「本轮尚未接通 login」/「Phase 1A 不调用」 | 与现状一致 |
| `History` 页空状态描述 | 字面 `**`（Flutter `Text` 会原样显示星号） | 去掉标记符号 |

**未动**：`TODO`/`FIXME` 全库为 0；`Phase 1A` 作为历史章节标题保留（VALID）；
凭据编辑的 `PHASE 2B / SECURITY REVIEW REQUIRED` 保留（VALID_ROADMAP，仍未实现）。

### 46.7 验证

```text
UI : flutter analyze 0 issues ✅   flutter test 157/157 ✅（151 → +6）
     flutter build windows --release PASS ✅   docs\verify-ui-doc.ps1 NO DRIFT ✅（Dart files 109 → 108）
Backend : watch_unit 46/46 ✅   unit_core 135/135 ✅   gate.py 11/11 ✅（rc=0）
          HEAD 13cb897 未变；git status 仅 evidence/*（生产代码 0 行变更）
新增测试（test/capability_honesty_test.dart + logs_page_integration_test 追加）：
  · 托盘项：未连接→可点「立即连接」；支持→「断开连接」可点；不支持→置灰 + 如实文案
  · 文案单点：`kNotSupportedLabel` 是唯一来源（首页/连接页/托盘）
  · 连接页：不支持 → 按钮 `onPressed == null`；**对照组**支持 → 可点（防"永远禁用"假绿）
  · 清空日志：弹窗先说明"后端文件不会被修改"，清空后提示同样如实
```

### 46.8 冻结区

```text
login_manager / watch_manager / domain/backoff / portal/probe / OCR / retry / watchdog
WATCH_INTERVAL / 60s health cadence / BACKOFF_STEPS / next_attempt_at
/api/status · /api/login · /api/logs · /api/config · /api/history
→ 全部 UNCHANGED（本轮后端 0 行变更）
```

### 46.9 剩余产品缺口（需要产品决策，非缺陷）

1. **Credential write**：后端无写入口 + 需安全评估（现为 `Not supported`）；
2. **Autostart control**：后端无端点（现为只读显示）；
3. **Disconnect**：后端无端点（现为三处禁用）；
4. **Clear logs**：后端刻意不提供（现为"只清视图 + 如实说明"）。

---

## 四十七、Credential Write 安全评审（只评估，未实施）

> 全文：`docs/CREDENTIAL-WRITE-SECURITY-REVIEW-2026-10-05.md`（14 节：现状流 / 真源 / 身份 / 暴露矩阵 /
> 威胁模型 / 端点建议 / 原子性 / 失败恢复 / 删除语义 / 审计日志 / 测试计划 / mutation / 冻结影响 / 决策）。

**决策**：`CREDENTIAL_WRITE_NEEDS_SECURITY_HARDENING` —— 评估轮**不改任何生产代码、不加 endpoint**；
`Credentials Write` 继续显示 `Not supported — Credential changes require a separate security review`（该状态正确）。

> **更新（同日实施的 CREDENTIAL SECURITY HARDENING）**：已按该评审的 1–4 项完成最小硬化 ——
> 后端凭据缝改为**凭据管理器优先 + DPAPI 兼容回退**（`core/wincred.py` 新增；`login_manager` 一行未改）、
> CLI `--set-password` 改 `getpass`（不回显）、UI 改为**先写凭据库再认证**（写失败即停）并缩短明文生命周期。
> **仍然未验证**：服务 / LocalSystem 形态的凭据可用性 = `NOT VERIFIED`（无真实服务身份 smoke，走的是未改动的 DPAPI 回退）。
> 诚实表述：**PRIMARY = Windows Credential Manager（同用户交互/计划任务）；COMPATIBILITY FALLBACK = 既有 DPAPI（服务/SYSTEM）**。

**本轮最重要的两个发现**

1. **当前存在两份凭据真源**：UI 写 Windows 凭据管理器（`CampusLink/login`，单条 entry 原子），
   后端另有 `data/config.json: password_dpapi`（DPAPI **用户作用域**）+ SQLite 镜像 ——
   而**只有后端那份参与认证**；真实后端下 `Credential.password` **没有任何生产消费者**
   （`login()` 只发 `{"force": …}`），即 UI 那份是历史遗留的**多余副本**，两者还会各自陈旧。
2. **localhost API 没有同用户/身份边界**（无 token/nonce，只判回环 + Origin）→
   后端自己的"API 不给新能力"论据对只读/登录成立，**对凭据写不成立**（本机任意进程覆盖凭据 = 新能力）。

**推荐架构（无 API 写端点）**：唯一真源 = **Windows 凭据管理器**；UI 负责写（已有实现），
后端在 `get_credentials()` 这个**缝**里先读凭据库、再回退旧 DPAPI 密文，迁移后清除 `password_dpapi`
—— `login_manager` 一行不改，且无需任何密码跨进程传递。

**最小硬化清单（下一轮前置）**：① 单一真源 + 迁移；② 不加凭据写端点（直至有同用户边界）；
③ `--set-password` 改用 `getpass`（现在 `input()` 会回显口令）；④ UI 提交后清表单、不再长期驻留明文；
⑤ 服务/LocalSystem 形态保持回退路径，不扩散机器作用域。

## 四十八、凭据 Post-Hardening 审计（Service 身份实测 + Delete 语义）

> 全文：`docs/CREDENTIAL-POST-HARDENING-AUDIT-2026-10-05.md`。**后端侧改动**（不在本仓库）：
> `application/log_manager.py` 状态诚实性 · `database/{config,purge,repository}.py` · `cli/main.py`。

**实测三个身份**（凭据来源用三个不同口令，谁被取到就是当时用的来源）：

| 身份 | 凭据管理器 | 有效来源 |
|---|---|---|
| 交互用户 | 可读 ✓ | **凭据管理器**（压过 config 里的两份密文） |
| 计划任务（同用户交互令牌） | 可读 ✓ | **凭据管理器**（与 UI 写入的是同一条目 ✓） |
| **LocalSystem** | **不可读** ✗ | machine-scope DPAPI 回退 ✓（只有 user-scope → 明确拿不到） |

**本轮最后修掉的一处 UI 不准确**：设置页那行 `DPAPI 可解密` 改为 **`凭据可用`** ——
后端的 `dpapi_ok` 在硬化后含义已是"能取到口令"，主来源可能是凭据管理器，
原来的标签会让用户以为口令一定存在 DPAPI 密文里。

**Delete 语义（下一轮实现 UI 时的依据）**：`Clear credentials` 必须清掉
**凭据库条目 + config 的四个口令键**，且界面的"已清除"以**后端 `/api/config` 真值为准**；
**只删主来源不得报成功**（实测：删掉凭据库条目后，config 里的旧密文仍能认证 = 假删除）。
`password_dpapi` 结论 **KEEP FALLBACK**（不自动删除）。

## 四十九、Clear credentials（设置页清除凭据，V4）

> 全文与后端契约：`docs/CREDENTIAL-POST-HARDENING-AUDIT-2026-10-05.md`（§5 Delete Semantics）；
> 后端声明在 `src/ui/contract.py::PURGE_CLI_*`（UI 与后端**同源**，并由 `contract_check` 核对）。

**架构（刻意不新增任何 HTTP 凭据端点）**

```text
Settings → Clear credentials
  ↓ 二次确认（列出将删除的四类东西 + 要求输入字面量 PURGE）
  ↓ 子进程调用后端既有 CLI：<解释器> -E <root>/src/autologin.py
                          --purge-credentials --yes --keep-events
  ↓ 重读 GET /api/config（**不以退出码为最终判据**）
  ↓ configured / has_username / has_password 全 false → 成功；否则如实报失败/部分失败
```

* **为什么不让 UI 自己删**：只删 Windows 凭据库条目 ≠ 没凭据（config 里的 DPAPI 密文照样能用）
  —— 那会造成"假清除"；删除语义全项目只允许一份实现（`database/purge.py`）；
* **定位**：`<root>/src/autologin.py` 必须存在才算命中；解释器 `<root>/.venv/Scripts/python.exe`
  → `<root>/data/python_path.txt`（安装时写入，`pythonw` 归一化成 `python`）；都没有就**如实报错**，
  绝不调用"随便一个 python"，也不硬编码开发机路径；
* **`--keep-events`**：连接历史与凭据无关，界面不清它；
* **argv / 日志 / 界面状态里都没有口令**（这条命令本来也不接受凭据参数）。

**成功 / 失败判据（诚实优先）**

| 情形 | 界面 |
|---|---|
| 退出码 0 **且** `configured/has_username/has_password` 全 false | `已清除：后端确认…` |
| 退出码 0 但后端仍显示有凭据 | `Credentials were not fully removed；后端仍显示：…` |
| 退出码 3（有残留）/ 超时 | `清除未完成（后端退出码 3）…`（失败，绝不写"已清除"） |
| 退出码 4（未确认）/ 找不到根或解释器 | `后端未确认，没有执行任何清除` / `找不到后端安装目录…` |

**本轮实测抓到并修掉的后端"假失败"**：CLI 用**管道**输出时 `✓/✗` 在 gbk 下编不出来 →
`print` 抛异常 → 进程按崩溃回 `RC_FAILED(3)`；即**清干净了也回 3**，界面只能报"未完成"。
既有 `db_unit` D8 是**进程内**调用（stdout 是 UTF-8 流）所以从没暴露。修法：`not isatty()` 时
把 stdout/stderr 的编码错误策略降级为 `replace`（真实控制台不受影响），并加 D10 回归（含反向对照）。

**UI 侧交付**：`CredentialPurgeService`（core 窄接口）· `RealCredentialPurgeService`（子进程 + 60s 超时 + 强杀）·
`AppController.clearCredentials()`（退出码 + 后端真值双判据；清空内存里的明文口令）·
`CredentialClearGroup`（危险色按钮 + 字面量确认 + 结果横幅）。
测试：新增 19 项（服务层 8 + 页面层 11，覆盖任务书 §15 的 12 条），Flutter 全量 **185/185**。

## 五十、能力边界收口（Final Capability Gap Audit）

> 全文：`docs/FINAL_CAPABILITY_GAP_AUDIT.md`（含逐能力事实表与安全评估）。
> **后端本轮 0 行改动**；UI 只修正两处"硬编码真值"，未新增任何能力。

**分类结论（只用七个词：REAL / LOCAL / BACKEND_MANAGED / READ_ONLY / UNSUPPORTED / DEAD_CODE / BLOCKED）**

| 能力 | 分类 | UI 应有形态 |
|---|---|---|
| 认证 · 状态 · 日志读 · 历史 · 凭据（来源/写入/清除） | REAL | 真按钮 / 真列表 / 真台账 |
| 后端生效配置 · 凭据状态 · 设备字段 | READ_ONLY | 只读展示，失败显示 `Backend unavailable` |
| 开机启动 · 自动连接（= 守望）· 失败重试 · 保存日志 | BACKEND_MANAGED | **开关置灰 + 显示后端真值**，副标题写明归属 |
| 断开/注销 | UNSUPPORTED | 置灰 + `Not supported`，**不发任何请求** |
| 连接模式 · 日志保留期 · 代理 / 高级网络 · 公网 IP / MAC | UNSUPPORTED | 禁用控件 + 说明"后端没有该语义" |
| 清空日志 | LOCAL（视图）+ BLOCKED（后端文件） | 名字里写明"**视图**"；后端文件不会被删 |
| 外观 / 昵称 / 检测间隔 / 关闭行为 | LOCAL | 真能改（落本地 `settings.json`） |
| `AutostartService` 抽象 + `MockAutostartService` | DEAD_CODE | 生产不注入、无人调用（记为清理债，本轮不动） |

**本轮两处诚实性修正（不改数据来源）**

1. **「自动连接」不再硬编码 `true`**：断线自愈就是**守望**在做 → 开关显示 `GET /api/status`
   的 `watch.running` 真值；后端不可用时显示关 + 副标题「未取到后端状态」，既不谎称"开着"，
   也不谎称"未运行"。新增回归（三态 + "三个开关一律不可改"）。
2. **「清空日志」→「清空日志视图」**（菜单项与弹窗标题）：后端没有清空接口，
   `data/autologin.log` 不会被删 —— 名字里就说清，正文与结果提示保持原有如实描述。

**明确不做**（理由见审计文档）：自启开关（无安全写入口）· 断开（后端无该语义）·
清空后端日志的 HTTP 端点（会拓宽本机写面；将来只走 CLI 缝）· 删除 DEAD_CODE（清理轮）。

**验证缺口（NOT VERIFIED，非阻塞）**：`service --account user` 身份下的凭据可用性 ——
安装该形态**必须提供该账户的 Windows 登录密码**，故不做；而当前真实自启形态是**计划任务**
（实测 `mode=task, ok=true`，登录后启动、不需存密码），该形态**已实测**可用。

## 五十一、发布候选收口（Final Release Audit）

> 全文：`docs/FINAL_RELEASE_AUDIT.md`（22 项 PASS/PARTIAL/NOT VERIFIED 表 + 隔离 Smoke 结果）。
> 结论：**RELEASE_READY_WITH_NOTES**。后端本轮仅 2 处脱敏；UI 本轮修 1 处发布级缺陷 + 命名对齐。

**修掉的发布级缺陷（历史）**：生产 `ApiClient()` 是无参构造 → `appDirectory`/`extraRoots`
恒为 null → locator 的"同目录/上一级兜底"**从未生效**，交付出去的 exe 只能靠环境变量找后端
（与代码注释声明相反）。修复：`ApiClient(extraRoots: defaultBackendRootCandidates())`
（exe 目录 + 上一级），`RealCredentialPurgeService` 的根候选与之同源；新增回归
`test/api_endpoints_test.dart`。**隔离 Smoke 实测**：打包 exe 不设环境变量即发现后端
（后端日志出现 api 请求），后端重启换端口后 UI 自动重连（不沿用旧端口）。

**命名对齐**：`windows/runner/Runner.rc` 的 ProductName / FileDescription / CompanyName /
版权，从 `campus_net` / `cn.campus` 改为 `Campus Link`（文件名 `campus_net.exe` 不动）。

**隔离 Smoke（18/18 全过）**：组装发布布局（src/scripts/README + ui/，排除 __pycache__）
→ 洁净度/敏感扫描（0 命中）→ 安装等价（`schtasks /Create` ONLOGON，隔离任务名）→ 首启
`data/api.json` → UI exe 发现（隔离 APPDATA，不设环境变量）→ 动态端口 + 重连 → 升级保留
（config 指纹不变、events 不变）→ 卸载保留（任务删、data/与凭据不清）→ 全清理 + 生产任务/凭据未动。

**NOTES（非阻塞）**：无脚本化安装器/组装器 · 后端无产品版本常量（最小版本规范见审计 §7）·
无依赖清单 · `service --account user` NOT VERIFIED · 真实认证未在发布轮执行（§13 只用离线）。

---

*本报告覆盖 UI 设计与接口需求登记（**Design Baseline：§21 v2.6.3 Motion Refinement**，继承 §15 v2.6.2 视觉规则）；UI 标记 **`v2.6.3 · Pre-Backend Final UI (Frozen)`**（封存 Tag `v2.6.3-ui-frozen` → `87971a8`）；Token 见 §2；QA / 审计见 §16–§20、§22–§40；一页版摘要见 `docs/UI设计摘要.md`；业务实现：**Phase 1（§41）+ Phase 1B（§42）+ Phase 2（§43）+ Phase 3（§44）+ V4 历史台账（§45）+ V3 能力审计（§46）+ 凭据安全评审（§47）+ 凭据 Post-Hardening 审计（§48）+ Clear credentials（§49）+ 能力边界收口（§50）+ 发布候选收口（§51）**，Mock 保留供测试/预览，持久化基础设施与生命周期见 §39–§40。*
