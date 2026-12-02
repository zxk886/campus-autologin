# -*- coding: utf-8 -*-
"""domain/ —— **纯业务规则层**（零 IO / 零 ctypes / 零网络 / 零项目内依赖）。

## 为什么要有这一层

这些规则原先散在「常量文件」和「调用点」之间：结果词表躺在
`core/constants.py` 里跟超时、端口、路径混着；校园网判定躺在
`core/campus.py` 里；门户回执文案解析躺在 `portal/login.py` 里跟真发 HTTP 的
`_submit_login()` 同一个模块；退避曲线躺在 `database/store.py` 里跟 SQLite 写盘
挨着。共同点是**全是纯判定**，没有一个字节的 IO —— 但没有任何标记能阻止下一个人
往里面加一次 `os.getenv()` 或者一次网络探测。

## 归属判据（写新代码时按这个放）

放 `domain/` 的条件是「**给同样的输入永远给同样的输出，且不碰外部世界**」。

| 模块 | 放什么 |
|---|---|
| `results.py` | 认证结果词表、退出码与两张文案表 |
| `backoff.py` | 失败退避曲线、离线复查预算 |
| `guard.py`   | 校园网判定（SSID 前缀 + IP 段） |
| `policy.py`  | 门户回执解析、需要接管 / 确定性失败的判定 |

## 硬约束（由 `static_audit.py::domain_is_pure` 机器把关）

`domain/` 下的模块**只允许 import `re`**（正则表达式无法避免，且它本身是纯的）。
出现 `ctypes` / `os` / `socket` / `urllib` / `requests` / 任何本项目其它包
→ 门禁报红。注释里写的"我不会 IO"不算数，只有这条门禁算数。

## 收益

`domain/` 整包可以原样搬到别的运行环境（例如将来做 Android 端）——
纯判定不依赖平台，也不需要跟着 DPAPI / netsvc / SCM 一起搬。

## ⚠ 注意：新增一个包要登记**四处**

（这条已经踩过三次，症状分别是"所有套件 import 期挂"、"新代码完全没人管"、
"用例红了但看不出为什么"、"打包出的 exe 起不来"）

1. `tests/harness/sandbox_util.py::COPY_TREES`
2. `tests/harness/static_audit.py::PKG_DIRS`
3. `src/autologin.py::_PROJECT_PKGS`（打桩广播的判据）
4. `scripts/打包服务.bat` 的 `--hidden-import`
"""
