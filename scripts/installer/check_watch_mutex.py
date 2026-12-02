# -*- coding: utf-8 -*-
"""安装器自检助手：**只读**探测 Campus Link 单实例互斥体是否已被持有。

为什么需要它（2026-10-08）：守望（`src/service/watch.py`）用命名互斥体
`CampusNetAutoLogin-Watch` 保证单实例。升级安装时若**旧版本 watcher 仍在运行**
（它可能来自另一个安装根目录，`--watch-stop` 找不到它的 pid 文件），安装器起的
新守望会因 `ERROR_ALREADY_EXISTS` 直接退出、既不生成 `data\\api.json`，安装器
于是盲等 45 秒才报一句笼统的 "Backend failed to start"。本助手让安装器在
`schtasks /Run` **之前**就能分清「已有守望」（立即报告）与「真启动失败」。

用法：
    python -E check_watch_mutex.py [--mutex NAME]

退出码（安装器据此分流，绝不含糊）：
    0  互斥体不存在   → 当前没有守望在跑，可以正常启动（CASE A）
    4  互斥体已被持有 → 已有守望在跑，安装器应**立即**报告（CASE B，不等待）
    2  助手没跑成（非 Windows / 参数错 / OpenMutexW 报别的错）→ 按"未知"处理

    ⚠ 约定「其它一切情况 = 未知」而不是「未知 = 冲突」：助手自身失败时安装器
      必须照旧走正常的启动 + 等待流程，绝不把助手的问题伪装成互斥体冲突。

实现要点：**只 OpenMutexW，不 CreateMutexW**。
    - 产品用 `CreateMutexW(None, False, name)` 建**会话级**裸名互斥体（无 Global\\
      前缀），所以这里也用裸名 `OpenMutexW`，才能落在同一命名空间。
    - OpenMutexW 只**打开**已存在的对象，既不创建也不修改，更不会去关产品持有的
      那个句柄 —— 对正在运行的守望**零副作用**（这正是本轮刻意不做"跨 root 接管 /
      杀进程"的同一原则）。
"""
import argparse
import ctypes
import sys

# 与 src/core/constants.py 的 WATCH_MUTEX 保持一致（裸名 = 会话级，与产品同命名空间）
DEFAULT_MUTEX = "CampusNetAutoLogin-Watch"
SYNCHRONIZE = 0x00100000
ERROR_FILE_NOT_FOUND = 2

RC_FREE = 0     # 互斥体不存在 —— 可以启动
RC_HELD = 4     # 互斥体已被持有 —— 已有守望（与产品 RC_SKIPPED 同值，语义一致）
RC_UNKNOWN = 2  # 助手没跑成 —— 调用方按"未知"处理


def mutex_held(name):
    """互斥体是否已被持有：True / False；无法判定时抛异常（由调用方转成"未知"）。"""
    if not sys.platform.startswith("win"):
        raise OSError("非 Windows 平台，无法探测命名互斥体")
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenMutexW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
    k32.OpenMutexW.restype = ctypes.c_void_p
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    k32.CloseHandle.restype = ctypes.c_int
    handle = k32.OpenMutexW(SYNCHRONIZE, False, name)
    if handle:
        k32.CloseHandle(handle)          # 只关我们**自己**打开的这个句柄
        return True
    err = ctypes.get_last_error()
    if err == ERROR_FILE_NOT_FOUND:
        return False                     # 对象不存在 = 没有守望
    raise OSError("OpenMutexW 失败，GetLastError=%d" % err)


def main(argv=None):
    # 助手可能被 SW_HIDE 拉起、stdout 编码随机器而异；显式转 utf-8 + 容错，
    # 免得一句中文日志把助手自己弄崩（那会被安装器读成"未知"）。
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                            # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description="只读探测 Campus Link 守望互斥体")
    ap.add_argument("--mutex", default=DEFAULT_MUTEX, help="互斥体名（测试可用临时名）")
    args = ap.parse_args(argv)
    try:
        held = mutex_held(args.mutex)
    except Exception as exc:                                     # noqa: BLE001
        print("互斥体预检未完成（%s），按未知处理" % exc)
        return RC_UNKNOWN
    if held:
        print("检测到已有守望持有互斥体 %s（CASE B）" % args.mutex)
        return RC_HELD
    print("未检测到守望互斥体 %s，可以启动（CASE A）" % args.mutex)
    return RC_FREE


if __name__ == "__main__":
    sys.exit(main())