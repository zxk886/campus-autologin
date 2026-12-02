# -*- coding: utf-8 -*-
"""api/routes/ —— 四个端点的实现。

每个模块导出**一个**处理函数，签名统一为
`(query=None, body=None, client=None)`，由 `api/router.py` 的路由表登记。

硬约束：只调 `application` 层，不 import portal / database / network。
"""
