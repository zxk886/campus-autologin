# -*- coding: utf-8 -*-
"""应用层（application）：登录编排 · 守望业务 · 统一状态查询。

把"业务怎么串"从表现层（cli / 未来 UI）与基础设施层（service.watch 的常驻骨架）
里隔离出来。2026-10-02 Phase 1 新增，迁移裁定见 docs/history/refactor-phase1-report.md。

    login_manager   登录编排（对外仅 login / ensure_login 两个入口）
    watch_manager   守望业务（检测判定 / 调度登录 / 运行状态）
    status_manager   统一状态查询（三组十项）

依赖方向：本层 → core / database / network / portal（模块级）；
service 仅 status 查询一个消费点（运行时导入）；**不依赖 cli / ui**。
"""
