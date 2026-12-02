# 文档索引（campus-autologin）

> 本文件是 `docs/` 的**唯一入口**。找文档先看这里，新增文档按文末「维护约定」放置。
> 最后整理：2026-10-13。

## 目录结构

```
docs/
├── README.md                          ← 本索引
├── RELEASE-BASELINE-2026-10-05.md     ← ★ 正式交接基线（14a1086）：冻结范围/证据分级/复现步骤
├── ADR-v1.1.md                        ← ★ 架构决策记录（ADR v1.1，**现行**）：基线双轨/写通道硬规则/M-1..M-4/Phase 0-6/Q-1..Q-11
├── Backend_Integration_Decision_Record_v1.0.md ← ⚠ 已被 ADR-v1.1.md 取代（保留供追溯 D-1..D-15）
├── 代码库全览.md                        ← 现行：代码现状的唯一权威描述
├── optimization-report-2026-10-03.md   ← 现行：最近一轮优化的最终报告
├── v3-product-architecture.md          ← 现行：目标架构与演进路线图
├── PHASE-V1.1-AUDIT.md                 ← ★ 现行：v1.1 第一阶段功能缺口审计（Gap Matrix + 优先级 + 实施顺序）
├── releases/                           ← 发布留存（按版本）：产物哈希 / 验证结论 / 安装冒烟 / 遗留风险
└── history/                            ← 历史档案（22 份）：已完成、被取代或只作证据留档
```

## 现行文档（9 份）

| 文档 | 定位 | 什么时候读 |
|---|---|---|
| [RELEASE-BASELINE-2026-10-05.md](RELEASE-BASELINE-2026-10-05.md) | **正式交接基线**：冻结的生产范围、已验证/受限/无效证据分级、技术债、复现步骤 | **接手 / 动代码之前，先读它** |
| [ADR-v1.1.md](ADR-v1.1.md) | **架构决策记录（ADR v1.1，现行）**：**基线双轨**（`v2.6.3-ui-frozen` = 视觉冻结 / **Flutter HEAD = 集成基线**）· **写通道硬规则**（不新增 HTTP 写 API + 写操作优先 CLI 子进程）· **老 UI 无感** · **禁止假成功**（全局）· 真源归属 · 凭据落点与清除语义更正 · latency 两口径 · 契约演进 · **M-1..M-4** · **Phase 0-6** 重排 · D-1..D-22 · Q-1..Q-11 + Mermaid 终态架构 | **动 UI↔后端集成之前，先读它** |
| [Backend_Integration_Decision_Record_v1.0.md](Backend_Integration_Decision_Record_v1.0.md) | ⚠️ **已被 [ADR-v1.1.md](ADR-v1.1.md) 取代**（D-1..D-15 仍然有效，v1.1 §5 有逐条对照）。**不要**再沿用它"UI 已冻结 `v2.6.3-ui-frozen`"的前提 | 追溯旧决策 / 查 D-1..D-15 原文 |
| [代码库全览.md](代码库全览.md) | 代码现状的唯一权威描述：分层、依赖方向、各模块职责、门禁清单、硬约束 | **动代码之前** |
| [optimization-report-2026-10-03.md](optimization-report-2026-10-03.md) | 最近一轮优化的实施报告（审计 → 实施 → 收官），含最终测试计数 | 想知道"上一轮改了什么、为什么" |
| [v3-product-architecture.md](v3-product-architecture.md) | 从「脚本项目」到「长期维护产品」的目标架构与分阶段路线图 | 规划下一步做哪块 |
| [PHASE-V1.1-AUDIT.md](PHASE-V1.1-AUDIT.md) | **★ v1.1 第一阶段功能缺口审计（只读）**：真实调用链走查 · UI/后端能力矩阵 · **17 项 Gap Matrix**（P0×3 / P1×6 / P2×7 / P3×1）· 数据源真值表 · 优先级与实施顺序 · 冻结面与 `UNFREEZE_REQUIRED` 触发点 | **做 v1.1 任何功能之前，先读它** |
| [project-status-2026-10-13.md](project-status-2026-10-13.md) | **★ 项目状态总览（2026-10-13 整理轮的单一入口）**：当前版本 · 双仓 HEAD 与未提交清单 · **V1.1 七项的 IMPLEMENTED/TESTED/COMMITTED/RELEASED 四态** · 本轮实跑门禁数字（13/14，含 `readonly_probe` 环境归因）· V1.0.2 产物哈希一致性 · 未闭合问题 · 下一步 | **想知道"项目现在什么状态、接着该做什么"，先看它** |
| [BACKEND-CONTRACT-history-2026-10-05.md](BACKEND-CONTRACT-history-2026-10-05.md) | **`GET /api/history` 的冻结契约**（只读台账）：字段白名单、游标分页、错误模型、安全与只读证据、性能实测、mutation 验证 | 动 `/api/history` 或让界面接历史台账之前 |

根目录的 [`docs/manual.md`](../README.md) 面向**使用者**（怎么装、怎么用、怎么排查）；`docs/` 面向**开发者**。

## 发布记录（`docs/releases/`）

> 每个**正式版本**的产物哈希、四类验证结论、安装冒烟结果与遗留风险。**只增不改**（同维护约定 4）。
> 是"这一版到底发了什么、凭什么说可以发"的权威留存。

| 文档 | 版本 | 记录了什么 |
|---|---|---|
| [releases/v1.1.0-release-record.md](releases/v1.1.0-release-record.md) | **v1.1.0**（2026-10-13，**VALIDATION REQUIRED，未打标签**） | 产物三件套哈希（Setup / ZIP / 绿色目录 tree）+ 冒烟变体 · 本轮实跑 **flutter test 294/294 · analyze 无问题 · flutter_contract 20/20 · gate 13/14 · 冒烟 77/80** · 四项失败**逐条环境归因**（本机无生产安装/不在校园网） · V1.1 七项逐文件测试复核 · 版本五处同步 · 关闭办法 |
| [releases/v1.0.2-release-record.md](releases/v1.0.2-release-record.md) | **v1.0.2**（2026-10-07） | 产物三件套哈希（Setup / ZIP / 绿色目录 tree）· Credential/Logging/Runtime/Frontend/README 五项验证 · **安装冒烟 80/80**（含 §六 文件路径/自带 runtime/数据目录 ACL/凭据） · flutter 294/294 · gate 14/14 · RISK-1 ACCEPTED + P2/P3 遗留 · 相对 v1.0.1 的关键变更 |

## Phase 3-B 基线 / 审计记录（`docs/evidence/`）

> 每个 MI 落地前的 Step 0 冻结记录 + 落地后回填的验收结果。**只增不改**（同维护约定 4）。

| 文档 | 记录了什么 |
|---|---|
| [evidence/phase3b-mi5-baseline.md](evidence/phase3b-mi5-baseline.md) | **MI-5 最终行为同步 + 发布前审计**：Step 0 基线 · 文档一致性审计（14 处）· 三段模型口径 · Architecture/Security/Reliability 审计 |
| [evidence/phase3b-mi4b-baseline.md](evidence/phase3b-mi4b-baseline.md) | MI-4B：配置修改调用点审计 + `update_conf()` 事务化入口（读-改-写进锁）实现与验收 |
| [evidence/phase3b-mi3-baseline.md](evidence/phase3b-mi3-baseline.md) | MI-3：残留清理基线（DB 镜像 / `.bak-*` 派生备份 / 凭据残留状态快照） |
| [evidence/phase3b-mi2-baseline.md](evidence/phase3b-mi2-baseline.md) | MI-2：凭据权威迁移基线（读序反转前后的事实核对） |

## 关键证据入口（`evidence/`）

> 机器产出与手写留档都在 `evidence/`（见维护约定 4）。以下是发布判断要看的那几份：

| 路径 | 内容 |
|---|---|
| [evidence/release-readiness-2026-10-05/final-closure-audit.md](../evidence/release-readiness-2026-10-05/final-closure-audit.md) | **最终收口审计**（决定 RELEASE_READY_WITH_EVIDENCE_LIMITATION） |
| [evidence/retry-policy-audit-2026-10-05/](../evidence/retry-policy-audit-2026-10-05/) | 重试策略冻结审计：`final-report.md` · `mutation-report.md`（M1/M2/M3）· `repro-2026-10-05.md`（48.5/48.5/108.5 实跑复现） |
| [evidence/retry-cycle-audit-2026-10-05/final-report.md](../evidence/retry-cycle-audit-2026-10-05/final-report.md) | 失败→下一次自动认证的周期实测 |
| [evidence/live-auth-2026-10-02.md](../evidence/live-auth-2026-10-02.md) · [probe-timing-2026-10-02.md](../evidence/probe-timing-2026-10-02.md) | 真机认证通过 · 探测耗时优化 |
| [evidence/ocr-benchmark-2026-10-04-expanded/CONCLUSION.md](../evidence/ocr-benchmark-2026-10-04-expanded/CONCLUSION.md) · [evidence/charset-final-2026-10-04/](../evidence/charset-final-2026-10-04/) | OCR 人工确认口径（60.0%）· 字符集 0-8 |
| [evidence/release-readiness-2026-10-04/risk-register.md](../evidence/release-readiness-2026-10-04/risk-register.md) | P0~P3 风险登记簿（含 GT 来源声明） |

## 近期报告（`docs/` 根，点时间）

| 文档 | 日期 | 记录了什么 |
|---|---|---|
| [phase2b-history-authority-2026-10-06.md](phase2b-history-authority-2026-10-06.md) | 2026-10-06 | **★ Phase 2-B 状态真源收口：Connection History（阶段归档）** —— 结论 **已满足 Backend authority**，`Code changes: NONE`。含数据流（连接事件 → `store.finish()` → `campus.db:events` → `repository.read_event_page` → `history_manager` → `GET /api/history` → Flutter `RealHistoryService`）· **唯一写入/唯一 INSERT/真源** 三要素（`state.json.history` 只是 20 条镜像）· Flutter 侧 `RealHistoryService` + **全仓无 Mock history** + 「本次会话」属临时 UI feedback（内存 `ConnectionEvent`，上限 50、零持久化、独立分区）· 契约 **Backend↔contract 8/8（有门禁）/ Contract↔Flutter 8/8（无门禁）** · **G-1/G-2 → Phase 2-C** + 两条待委员会裁定项 |
| [phase2a-probe-ms-2026-10-06.md](phase2a-probe-ms-2026-10-06.md) | 2026-10-06 | **★ Phase 2-A 状态真源收口（阶段归档，已交付）**：把后端**已算出却被丢弃**的门户探测耗时暴露为 **`network.probe_ms`**（毫秒 · `int\|null` · 未探测为 `null`）。含数据流（`ProbeEvidence.elapsed_ms → portal_state → status_manager → GET /api/status → Flutter`）· **5 条架构决策**（口径 B ≠ `client.rtt_ms` / ms / `int\|null` / null=未执行门户探测 / **不进入 watch 周期**）· 修改记录（`57bc019`，生产 3 文件 +67/−11、测试 4 文件 +7 断言）· 验证（gate **13/13** · api_unit **85/85** · 真实 `StatusDto` 兼容 PASS）· ADR 对齐（老 UI 无感 · contract v1 无破坏 · 单一写入者 · 无新增 endpoint）+ 遗留边界 4 条 |
| [Backend-Integration-Readiness-Report.md](Backend-Integration-Readiness-Report.md) | 2026-10-06 | **★ Backend Integration Readiness Audit v1.0 —— ADR v1.1 的主要依据**：端点全表（5 业务 + 1 自述）· 能力存在性六项 · 数据性质 A/B/C/D（**Mock = 0**）· 状态所有权与配置系统审计 · 凭据安全（含 `config.json.bak-*` 残留面）· CLI 能力表 · Mock→API 映射 · **S-1..S-10 已满足** · **R-1..R-12 风险** · **M-1..M-3 前提更正** · **Q-10/Q-11** · ADR 符合度 **6.8/10**（读侧 READY / 写侧 NOT READY） |
| [Campus Link Backend Integration Audit v2.md](Campus%20Link%20Backend%20Integration%20Audit%20v2.md) | 2026-10-06 | **★ UI ↔ 后端闭环审计 v2（当前口径）**：架构图 · 33 项 UI 功能矩阵（FULL 14 / PARTIAL 5 / MOCK 6 / MISSING 8）· 端点覆盖（UI 调不存在的 API = 0、返回 mock = 0、**能力未暴露 = 11**）· **四处真源**（Flutter json / 后端 config.json / Windows 凭据库 / 内存）· 状态归属 · 8 处路径耦合 · P0/P1/P2 与实施路线。**含 4 件待拍板** |
| [UI-Backend闭环审计与补全规划-2026-10-06.md](UI-Backend闭环审计与补全规划-2026-10-06.md) | 2026-10-06 | v1 版闭环审计。**已被 `Campus Link Backend Integration Audit v2.md` 取代**（v2 更正了它的两条错误结论：gateway 其实早已暴露、v2.6.3-ui-frozen 是 Flutter 仓的 git tag） |
| [v3-next-phase-planning-2026-10-05.md](v3-next-phase-planning-2026-10-05.md) | 2026-10-05 | **v3 下一阶段规划**：Gap Analysis（UI 是唯一产品缺口）+ Phase 决策（本轮 `PHASE1_BLOCKED`，含缺失前置）。**⚠️ 该文"UI 不存在"的判断已被 2026-10-06 审计更正 —— Flutter 工程已存在，但在本仓之外**（`D:\campus-autologin\ui 1\campus_net_flutter`），其阻塞前置 ①② 已解除 |
| [auth-flow-audit-2026-10-04.md](auth-flow-audit-2026-10-04.md) | 2026-10-04 | 认证流程事实审计：判定 CAPTCHA = `SERVER_ENFORCED`（测试矩阵 B/C/D 实测） |
| [auth-channel-survey-2026-10-04.md](auth-channel-survey-2026-10-04.md) | 2026-10-04 | CAPTCHA-free 路径调查（802.1X 排除；MAC 无感知认证为 B 级候选） |
| [ocr-audit-2026-10-04.md](ocr-audit-2026-10-04.md) | 2026-10-04 | ddddocr 识别审计与优化评估（30 张口径，**数字已作废**，见文内口径注） |

## 历史档案（`docs/history/`，22 份）

> ⚠️ 这些文档**写于各自日期**，如实记录当时的状态与决策，**不再维护**。
> 里面提到的路径可能是搬移前的旧布局（如 `ui.py`、`验收证据/harness/`、`src/ui_contract.py`）；
> 且文档之间的相互引用仍按搬移前的**扁平写法**（`docs/xxx.md`），实际位置见下表。
> **要了解现状，请一律以「现行文档」为准。**

### 架构与重构

| 文档 | 日期 | 记录了什么 |
|---|---|---|
| [架构升级-迁移报告.md](history/架构升级-迁移报告.md) | 2026-10-01 | 单文件脚本 → 分层模块化（提交 `8572a89`） |
| [refactor-phase1-report.md](history/refactor-phase1-report.md) | 2026-10-02 | 新增 `application/` 编排层 |
| [refactor-phase2-database.md](history/refactor-phase2-database.md) | 2026-10-02 | 数据层升级：`repository` 统一网关，消除双真源 |
| [domain-layer-extraction.md](history/domain-layer-extraction.md) | 2026-10-02 | 抽出 `domain/` 纯规则层（只依赖标准库 `re`） |
| [settings-system.md](history/settings-system.md) | 2026-10-02 | 统一配置系统（`core/settings.py`，四层优先级） |
| [服务化-迁移报告.md](history/服务化-迁移报告.md) | 2026-10-01 | 守望程序 → Windows 服务（含自启机制的两条路线） |

### 审计、质量与优化

| 文档 | 日期 | 记录了什么 |
|---|---|---|
| [architecture-analysis-current.md](history/architecture-analysis-current.md) | 2026-10-02 | 动刀前的现状基线（基线 `267473c`） |
| [code-quality-report.md](history/code-quality-report.md) | 2026-10-02 | AST 实测的代码质量审查 |
| [项目生产级审计报告.md](history/项目生产级审计报告.md) | 2026-10-01 | 7 个维度的生产级审计（D1/D2/D3/L4/P1 等问题的出处） |
| [优化.md](history/优化.md) | 2026-10-01 | 三路只读走查的优化建议（P0–P3 编号体系） |
| [校园网自动连接优化方案.md](history/校园网自动连接优化方案.md) | 2026-10-01 | 早期的大方案（含 §39 不变量清单） |
| [optimization-audit-2026-10-03.md](history/optimization-audit-2026-10-03.md) | 2026-10-03 | 最近一轮优化的**审计**部分（逐条证据与被推翻的假设） |

### 验收与实施记录

| 文档 | 日期 | 记录了什么 |
|---|---|---|
| [验收报告-2026-09-28.md](history/验收报告-2026-09-28.md) | 2026-09-28 | 旧桌面 UI 时期的只读验收（第 1–8 节是修复前状态） |
| [全面验收-2026-10-01.md](history/全面验收-2026-10-01.md) | 2026-10-01 | 分层架构全量验收（快照：9/9 套件全绿） |
| [P0-实施方案.md](history/P0-实施方案.md) | 2026-10-01 | 凭据清除 / 日志脱敏 / 遗留产物的实施方案与实施结果 |
| [项目功能报告.md](history/项目功能报告.md) | 2026-10-01 | 当时实际具备的能力清单（含"已移除 / 未实现"） |

### 接口与前端设计

| 文档 | 日期 | 记录了什么 |
|---|---|---|
| [local-api-design.md](history/local-api-design.md) | 2026-10-02 | `src/api/` 的 localhost HTTP 接口设计（已实现） |
| [flutter-integration.md](history/flutter-integration.md) | 2026-10-02 | Flutter / WebView2 前端的接入契约（已实现契约部分） |
| [UI设计说明.md](history/UI设计说明.md) | 2026-10-01 | 已移除的旧桌面 UI（v1.2.0 苹果风）的实现规范 |
| [UI重构大纲_苹果风.md](history/UI重构大纲_苹果风.md) | 2026-10-01 | 旧 UI 的重构大纲 |
| [UI设计方案_v2_深色玻璃拟态.md](history/UI设计方案_v2_深色玻璃拟态.md) | 2026-10-01 | 旧 UI 的 v2 设计方案 |

### 代码库快照

| 文档 | 日期 | 记录了什么 |
|---|---|---|
| [代码库全览-2026-10-02.md](history/代码库全览-2026-10-02.md) | 2026-10-02 | 已被 [`代码库全览.md`](代码库全览.md) 取代的当日快照 |
| [ocr-benchmark-plan-2026-10-04.md](ocr-benchmark-plan-2026-10-04.md) | 2026-10-04 | 验证码优化任务书的**因地制宜修订版**：原条款 → 实测结论 → 修订后；含「判断库能力可用性的三层判据」「判断要不要换完整版看什么」等可复用经验 |
| [ocr-expanded-eval-plan-2026-10-04.md](ocr-expanded-eval-plan-2026-10-04.md) | 2026-10-04 | **扩大样本评测**的执行计划：把冻结基线测到 100~200 张独立样本上。含前置条件（校园网 WiFi）、5 条任务书修订、需扩展的工具清单、预期与风险 |

## 维护约定

1. **常青文档**（架构 / 全览 / 契约 / 路线图）留在 `docs/` 根 —— 它们随代码持续更新。
2. **点时间报告**（审计 / 验收 / 实施 / 迁移）产出时放 `docs/` 根，文件名带日期
   （`<主题>-YYYY-MM-DD.md`）。**下一轮同类报告产出时，把上一轮的移入 `docs/history/`**
   并在本索引登记。
3. **`docs/history/` 内的文档只增不改**：正文不改（它们是被引用作证据的历史），
   搬移时也不重写其内部链接 —— 由本索引说明新旧路径的对应关系。
4. **机器产出的验收证据放 `evidence/`**（`gate-results.json`、`static-audit.*`、
   `unit-results.*` 等由 harness 生成），不放 `docs/`。
   其中手写的决策/清单类记录（`evidence/批次B-D-决策记录-*.md`、`批次C-性能基线.md`、
   `批次D-契约收敛清单.md`、`批次B-UI生命周期-实施清单.md`、`live-auth-*.md`、
   `probe-timing-*.md`）**属留档证据，同样只增不改**。
5. 新增文档后**在这个索引里登记一行**（现行走上表，历史走对应分组表）。
