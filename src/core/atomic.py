"""core/atomic.py —— 原子写 JSON 的**唯一实现**。

## 为什么在这里（2026-10-03 F8）

`api/server.py` 要写一份"端口发现文件"，但 **`api/` 层不能 import `database/`** ——
`static_audit.py::api_no_low_level_import` 的黑名单含 `database`，`api_unit.py`
里还有同一判据的独立副本。所以原子写必须有一份**下层**实现。
`core/` 层做文件 IO 已有先例（`core/logio.py` 的 `_write_log_line` / `clear_logs`），
所以这不是破例，而是把"怎么安全落盘"这条横切关注点放到它该在的层。

`database/store.py::_atomic_write_json` 现在**委托到这里**（同名同签名），
于是全仓只有一份实现，`repository` 的再导出与 `__all__` 都不用动。

## 这里的临时文件名会被自动清掉

`database/store.py::sweep_stale_tmp` 的 `TMP_NAME_RE` 匹配
`<目标>.<pid>.<tid>.tmp` ⇒ 本模块产出的 `api.json.<pid>.<tid>.tmp`
崩溃残留**会被守望的残留清理顺带清掉**，不需要另写一套。

## 跨进程命名互斥体也住在这里（2026-10-06 Phase 3-B MI-4A）

`_NamedMutex` 原先定义在 `database/store.py`，只服务于 state.json 的写入口
（`update_state`）。配置写入口（`database/config.py::save_conf`）也需要同一把
跨进程锁，而"哪个文件被保护"与"怎么原子落盘"是同一类关注点，于是把互斥体
**原样搬来本模块**（`store.py` 改为从这里再导出，全仓仍只有一份实现）。

本模块由此多两个项目内依赖：`core.constants`（取绝对路径与超时量级）与
`core.logio`（降级时写一行日志）。两者都在 `core/` 内且不反向依赖本模块，
`api/` 层本来就同时依赖它们，所以不引入环、也不越层。
"""

import hashlib
import json
import os
import threading
import time

from core import constants as _C
from core.logio import log


def write_json_atomic(path, obj, **dump_kw):
    """原子写 JSON：**每个写者用独立的临时文件名**，再 `os.replace` 替换。

    为什么临时名要带进程号/线程号：守望进程和界面进程（以及界面里的探测线程）
    都可能同时写 state.json。如果大家共用一个 `state.json.tmp`：
    甲刚写完、乙又把同一个 tmp 清空重写，甲随后 os.replace 出去的可能是**乙的半成品** ——
    读取端就会解析失败（离线单测 B5.6 实测：769 次读里撞见 12 次半截 JSON）。
    独占临时名之后，"要么读到旧内容、要么读到完整新内容"，中间态永远不可见。

    ⚠ 语义与旧实现**逐字一致**（`store._atomic_write_json` 现在委托到这里）：
    失败时**抛**（调用方 `update_state` 靠 `OSError` 做退避重试），
    成功时临时文件已被 replace 掉，`finally` 只管失败路径。
    """
    tmp = "%s.%d.%d.tmp" % (path, os.getpid(), threading.get_ident())
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, **dump_kw)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        # Windows 上"替换一个正被读打开的文件"会直接 PermissionError（共享冲突）——
        # 另一个写者、杀软、索引器都会造成这种瞬时占用，小步重试即可（实测 79 次读/54 次写都属这类）。
        for i in range(6):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if i == 5:
                    raise
                time.sleep(0.02 * (i + 1))
    finally:
        try:
            if os.path.exists(tmp):          # 成功时 tmp 已被 replace 掉，这里只管失败路径
                os.remove(tmp)
        except OSError:
            pass


def read_json(path, default=None):
    """读 JSON；**读不到或坏了都返回 `default`**，绝不抛（诊断性读取）。

    与 `database/store.py::_load_json` 的差别：那个会区分 `ok / missing / corrupt`
    三种状态（`load_state` 依赖它），而这里只需要"能不能拿到一份能用的字典"。
    """
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return default
    return data if isinstance(data, dict) else default


# ---------------------------------------------------------------------------
# 跨进程命名互斥体（2026-10-06 Phase 3-B MI-4A：从 database/store.py **原样搬来**，
# 逻辑一字未改 —— 见模块文档末尾。store.py 改为从这里再导出，全仓仍只有一份实现。）
# ---------------------------------------------------------------------------
#: 配置写锁最多等多久（秒）。量级与 `core.constants.STATE_LOCK_TIMEOUT` 对齐：
#: 配置写是"点一下"级操作，等 2 秒拿不到锁就该**失败返回**，绝不无限等。
CONF_LOCK_TIMEOUT = 2.0

#: 配置写锁名前缀。与 STATE/WATCH/LOGIN 三个**固定字面量**锁名刻意不同族 ——
#: 见 `conf_mutex_name()` 的理由。
CONF_MUTEX_PREFIX = "CampusNetAutoLogin-Config"


def conf_mutex_name(conf_path=None):
    """配置写入口的命名互斥体名 —— **按被保护文件所在目录**派生（同目录同名）。

    为什么不能像 `STATE_MUTEX` 那样写死一个字面量（2026-10-06 实测）：

    - 验收沙箱会把整棵包树复制到 `%TEMP%\\calogin-accept-<pid>\\app\\` 并**改写路径常量**
      （`sandbox_util` 的门面广播），多套 harness 还会并行跑（沙箱本就按进程号隔离）。
      写死的锁名会让"沙箱里的 save_conf"和"生产/另一套 harness 的 save_conf"
      抢**同一把**跨进程锁 —— 一边在写就另一边超时失败，症状是随机假红。
    - 反过来，`data/` 被指到不同目录（`CAMPUS_AUTOLOGIN_ROOT` / `database.path`）时，
      两处 `config.json` 本就是不同文件，**不该**互相阻塞。

    所以锁名跟着**文件**走：`hash(normcase(abspath(配置文件所在目录)))[:8]`。
    ⚠ `conf_path` 由调用方**调用时**传入（`database/config.py::save_conf` 传自己的
    `CONF_PATH`）—— 这样"谁被保护"与"锁交给谁"永远是同一个文件，
    即使沙箱/测试把 `CONF_PATH` 重绑到别处也不会错配。
    """
    path = os.path.abspath(conf_path or _C.CONF_PATH)
    tag = hashlib.sha1(os.path.normcase(os.path.dirname(path))
                       .encode("utf-8")).hexdigest()[:8]
    return "%s-%s" % (CONF_MUTEX_PREFIX, tag)


class _NamedMutex(object):
    """Windows 命名互斥体：跨进程互斥（守望进程 / 界面进程 / CLI 都在用）。

    - `acquire()` 拿到 → True；被别人占着且超时 → False；
    - ctypes 不可用 / 建锁失败 → `degraded=True` 且返回 True：宁可继续跑，
      也不能因为拿不到锁就整个卡住（但会写一行日志，不让降级悄悄发生）；
    - 支持 `with`，退出时自动释放。
    """

    def __init__(self, name, timeout=_C.STATE_LOCK_TIMEOUT):
        self.name = name
        self.timeout = timeout
        self.acquired = False
        self.degraded = False
        self._handle = None
        self._k32 = None

    def acquire(self):
        try:
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL,
                                         wintypes.LPCWSTR]
            k32.CreateMutexW.restype = wintypes.HANDLE
            k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            k32.WaitForSingleObject.restype = wintypes.DWORD
            k32.ReleaseMutex.argtypes = [wintypes.HANDLE]
            k32.ReleaseMutex.restype = wintypes.BOOL
            k32.CloseHandle.argtypes = [wintypes.HANDLE]
            h = k32.CreateMutexW(None, False, self.name)
            if not h:
                self.degraded = True
                log("互斥体 %s 创建失败（err=%s），本次不加锁继续"
                    % (self.name, ctypes.get_last_error()))
                return True
            ms = 0 if self.timeout <= 0 else int(self.timeout * 1000)
            rc = k32.WaitForSingleObject(h, ms)
            # 0x00 = WAIT_OBJECT_0；0x80 = WAIT_ABANDONED（上一个持有者崩了，仍算拿到）
            if rc not in (0x00000000, 0x00000080):
                k32.CloseHandle(h)
                return False
            self._handle = h
            self._k32 = k32
            self.acquired = True
            return True
        except Exception as e:          # noqa: BLE001
            self.degraded = True
            log("互斥体 %s 不可用（%s），本次不加锁继续" % (self.name, e))
            return True

    def release(self):
        if self._handle:
            try:
                self._k32.ReleaseMutex(self._handle)
                self._k32.CloseHandle(self._handle)
            except Exception:           # noqa: BLE001
                pass
        self._handle = None
        self.acquired = False

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()
        return False
