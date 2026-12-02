# -*- coding: utf-8 -*-
"""core/wincred.py —— Windows 凭据管理器（Credential Manager）的访问层。

## 为什么需要它（2026-10-05 凭据安全硬化）

安全评审的结论（`docs/CREDENTIAL-WRITE-SECURITY-REVIEW-2026-10-05.md`）是：
**UI 与后端共用同一个凭据条目，密码永不经过 localhost API**。
UI 侧已经用 `CredWriteW` 写 `CampusLink/login`（单条 entry、一次写、原子），
后端只需要**读**同一个条目 —— 本模块就是那把读钥匙（ctypes，无新依赖，
与 `core/crypto.py` 的 DPAPI 同一风格）。

## 作用域与边界（刻意不扩大）

- 只认**当前用户**的凭据库、只认 `CRED_TYPE_GENERIC`；**不做** machine-wide 机密、
  **不**改 target 名、**不**碰任何跨用户共享；
- 服务 / LocalSystem 形态读不到（不同用户 SID / 没有用户配置单元）→ 调用方
  **必须回退**到既有 `password_dpapi`（见 `database/config.py::get_credentials`），
  可用性一点不动；
- 凭据的写入/删除**不在认证链上**：`write_generic` / `delete_generic` 是给
  (a) 验收 harness 做**真实 Win32 往返**自证、(b) 将来的显式迁移/删除动作用的；
  日常认证只走 `read_generic`。

## 三个硬约定

1. **不抛异常**：凭据库不可用（非 Windows / 服务身份 / 权限不足 / 条目不存在）
   一律返回 `None`/`False` —— 凭据读取失败不能让认证整条链断掉；
2. **口令按 UTF-8 解码**：UI 侧用 `utf8.encode` 写入（不是 Windows 惯用的 UTF-16），
   两边必须逐字对齐；本模块对 UTF-16LE 也留了兜底，避免读成乱码；
3. **不打印任何凭据内容**：本模块没有任何日志输出。
"""

import ctypes
import sys

__all__ = ["available", "read_generic", "write_generic", "delete_generic",
           "CRED_TYPE_GENERIC", "CRED_PERSIST_LOCAL_MACHINE"]

#: UI 侧同值（`windows_credential_store.dart` 的 `_credTypeGeneric`）。
CRED_TYPE_GENERIC = 1
#: UI 侧同值（`_credPersistLocalMachine`）—— 跨登录会话保留在**该用户**的凭据库里。
CRED_PERSIST_LOCAL_MACHINE = 2

_WIN = sys.platform == "win32"

if _WIN:                                                     # pragma: no cover
    from ctypes import wintypes

    class _FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD),
                    ("dwHighDateTime", wintypes.DWORD)]

    class _CREDENTIALW(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD),
                    ("Type", wintypes.DWORD),
                    ("TargetName", wintypes.LPWSTR),
                    ("Comment", wintypes.LPWSTR),
                    ("LastWritten", _FILETIME),
                    ("CredentialBlobSize", wintypes.DWORD),
                    ("CredentialBlob", ctypes.POINTER(ctypes.c_char)),
                    ("Persist", wintypes.DWORD),
                    ("AttributeCount", wintypes.DWORD),
                    ("Attributes", ctypes.c_void_p),
                    ("TargetAlias", wintypes.LPWSTR),
                    ("UserName", wintypes.LPWSTR)]

    _ADVAPI = None

    def _api():
        """取 advapi32 并固定原型（只做一次）。"""
        global _ADVAPI
        if _ADVAPI is None:
            adv = ctypes.WinDLL("advapi32", use_last_error=True)
            adv.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD,
                                      wintypes.DWORD,
                                      ctypes.POINTER(
                                          ctypes.POINTER(_CREDENTIALW))]
            adv.CredReadW.restype = wintypes.BOOL
            adv.CredWriteW.argtypes = [ctypes.POINTER(_CREDENTIALW),
                                       wintypes.DWORD]
            adv.CredWriteW.restype = wintypes.BOOL
            adv.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD,
                                        wintypes.DWORD]
            adv.CredDeleteW.restype = wintypes.BOOL
            adv.CredFree.argtypes = [ctypes.c_void_p]
            adv.CredFree.restype = None
            _ADVAPI = adv
        return _ADVAPI


def available():
    """本机是否具备读凭据库的能力（只看平台；服务身份下的**读失败**由调用方回退）。"""
    return bool(_WIN)


def read_generic(target):
    """读一条 generic 凭据 → `(account, password)`；读不到 / 不可用 → `None`。

    **绝不抛异常**（见模块 docstring 的硬约定 1）。
    """
    if not _WIN:
        return None
    try:
        adv = _api()
        ptr = ctypes.POINTER(_CREDENTIALW)()
        if not adv.CredReadW(str(target), CRED_TYPE_GENERIC, 0,
                             ctypes.byref(ptr)):
            return None
        try:
            cred = ptr.contents
            size = int(cred.CredentialBlobSize)
            if size <= 0 or not cred.CredentialBlob:
                return None
            raw = ctypes.string_at(cred.CredentialBlob, size)
            try:
                pwd = raw.decode("utf-8")
            except UnicodeDecodeError:
                # 兜底：其他写入方可能用 UTF-16LE。UI 不是，但别读成乱码。
                pwd = raw.decode("utf-16-le", "replace").rstrip("\x00")
            return cred.UserName or "", pwd
        finally:
            adv.CredFree(ctypes.cast(ptr, ctypes.c_void_p))
    except Exception:                                        # noqa: BLE001
        return None


def write_generic(target, account, password):
    """写一条 generic 凭据（**单条 entry、一次 `CredWriteW`** → 原子替换）。

    与 UI 侧逐字对齐：`CRED_TYPE_GENERIC` + `CRED_PERSIST_LOCAL_MACHINE`，
    口令以 UTF-8 存进 `CredentialBlob`。失败返回 `False`，不抛。
    """
    if not _WIN:
        return False
    try:
        adv = _api()
        blob = password.encode("utf-8")
        blob_buf = ctypes.create_string_buffer(blob, len(blob))
        cred = _CREDENTIALW()
        cred.Flags = 0
        cred.Type = CRED_TYPE_GENERIC
        cred.TargetName = str(target)
        cred.CredentialBlobSize = len(blob)
        cred.CredentialBlob = ctypes.cast(blob_buf,
                                         ctypes.POINTER(ctypes.c_char))
        cred.Persist = CRED_PERSIST_LOCAL_MACHINE
        cred.AttributeCount = 0
        cred.UserName = str(account)
        return bool(adv.CredWriteW(ctypes.byref(cred), 0))
    except Exception:                                        # noqa: BLE001
        return False


def delete_generic(target):
    """删一条 generic 凭据；不存在也算成功（返回 `False` 只代表"没删掉且非不存在"）。"""
    if not _WIN:
        return False
    try:
        adv = _api()
        return bool(adv.CredDeleteW(str(target), CRED_TYPE_GENERIC, 0))
    except Exception:                                        # noqa: BLE001
        return False
