"""core/crypto.py

基础层：常量、日志、加密、进程、校园网判定。**不依赖本项目其它层**。

由 src/autologin.py 机械搬移而来（2026-10-01 分层重构），
**函数体未做任何改写**；跨模块依赖由工具按 AST 引用自动生成。
"""

import base64
import ctypes
import ctypes.wintypes as wt
import random

from core.constants import RSA_PUB_B64


def _der_read_len(buf, i):
    b = buf[i]
    i += 1
    if b < 0x80:
        return b, i
    n = b & 0x7F
    return int.from_bytes(buf[i:i + n], "big"), i + n
def parse_rsa_pubkey(pem_b64):
    """解析 SubjectPublicKeyInfo(DER, base64) -> (n, e)"""
    der = base64.b64decode(pem_b64)
    i = der.index(0x03)                 # BIT STRING
    _, i = _der_read_len(der, i + 1)
    i += 1                              # unused-bits
    assert der[i] == 0x30, "expected SEQUENCE"
    _, i = _der_read_len(der, i + 1)
    assert der[i] == 0x02, "expected INTEGER(modulus)"
    ln, i = _der_read_len(der, i + 1)
    n = int.from_bytes(der[i:i + ln], "big")
    i += ln
    assert der[i] == 0x02, "expected INTEGER(exponent)"
    ln, i = _der_read_len(der, i + 1)
    e = int.from_bytes(der[i:i + ln], "big")
    return n, e
RSA_N, RSA_E = parse_rsa_pubkey(RSA_PUB_B64)
def rsa_pkcs1v15_encrypt(message, n=RSA_N, e=RSA_E):
    """RFC 8017 PKCS#1 v1.5 加密（EM = 00 02 PS 00 M，PS 随机且无 0x00）。"""
    k = (n.bit_length() + 7) // 8
    if len(message) > k - 11:
        raise ValueError("密码过长，超出 512bit 密钥可加密长度")
    rnd = random.SystemRandom()
    ps = bytes(rnd.randrange(1, 256) for _ in range(k - len(message) - 3))
    em = b"\x00\x02" + ps + b"\x00" + message
    return pow(int.from_bytes(em, "big"), e, n).to_bytes(k, "big")
def encrypt_password(plain):
    """还原前端 encodeBase64(encrypt(pwd))：两层 base64。"""
    return base64.b64encode(
        base64.b64encode(rsa_pkcs1v15_encrypt(plain.encode("utf-8")))
    ).decode("ascii")
class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]
def _blob(data):
    buf = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
def _dpapi(data, protect, flags):
    """DPAPI 统一实现：`protect=True` 加密 / `False` 解密，`flags` 决定作用域。

    抽出来是为了让"用户作用域"与"机器作用域"共用同一段调用约定 —— 两个作用域
    只差 `dwFlags` 一个常量，分开写两份 `ctypes` 调用纯属复制（复用 vs 复制判定）。
    """
    out = _Blob()
    fn = (ctypes.windll.crypt32.CryptProtectData if protect
          else ctypes.windll.crypt32.CryptUnprotectData)
    if not fn(ctypes.byref(_blob(data)), None, None, None, None, flags,
              ctypes.byref(out)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def dpapi_protect(data):
    return _dpapi(data, True, 0)
def dpapi_unprotect(data):
    return _dpapi(data, False, 0)
CRYPTPROTECT_LOCAL_MACHINE = 0x04


def dpapi_protect_machine(data):
    """**机器作用域**加密（2026-10-01 服务化新增）。

    ⚠️ 保护强度**低于**用户作用域：任何在本机运行的进程都能解开（不需要是同一个
    用户）。只有一种情况必须用它 —— 服务以 LocalSystem 身份运行时，`SYSTEM`
    解不开用户作用域的密文，此时才由安装程序显式迁移（需 `--allow-machine-scope`）。
    默认路径（服务以你自己的账户运行）完全不碰这个函数。
    """
    return _dpapi(data, True, CRYPTPROTECT_LOCAL_MACHINE)


def dpapi_unprotect_machine(data):
    """解开机器作用域密文。

    `flags` 传 0：**作用域记录在密文自身的头部**，DPAPI 解压时按密文自己选主密钥，
    不需要调用方再声明一遍（实测：机器作用域加密 → flags=0 解密可正常还原）。
    保留这个独立函数名，是为了让调用点一眼看出"这里期望的是机器作用域密文"。
    """
    return _dpapi(data, False, 0)
