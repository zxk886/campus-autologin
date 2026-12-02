"""core/logio.py

基础层：常量、日志、加密、进程、校园网判定。**不依赖本项目其它层**。

由 src/autologin.py 机械搬移而来（2026-10-01 分层重构），
**函数体未做任何改写**；跨模块依赖由工具按 AST 引用自动生成。
"""

import json
import os
import sys
import time

from core.constants import LOG_PATH, SERVICE_LOG_PATH
from core.mask import mask_text
# 用 `from core import settings as _S`：绑定函数对象会让验收桩打不到
# （见 core/settings.py 模块注释与 Phase 2 purge 转发层的同一个坑）。
from core import settings as _S

LOG_ROTATE_BYTES = 512 * 1024      # 主日志超过这个大小就轮转（保留最近两三份，够排查）
SERVICE_LOG_ROTATE_BYTES = 256 * 1024   # 服务日志量小，阈值给一半就够（同样是留 2 份）


MANUAL_TAG = ""
def set_manual_tag(tag):
    global MANUAL_TAG
    MANUAL_TAG = tag or ""
def _format_line(msg):
    """日志行的**唯一格式化入口**（`log()` 与 `svc_log()` 都过它）。

    2026-10-01（P0-2）：末尾对整行做一次**兜底脱敏** —— 手机号一律掩码。
    放在这里而不是各调用点，是因为"新增一处日志就漏一次账号"几乎必然发生；
    `_format_line` 是两条日志通道的共同咽喉，一处覆盖全部，且不依赖调用方自觉。
    误伤面很小：只命中"11 位、1 开头、第二位 3–9、前后都不是数字"的连续数字串，
    IP / 门户 URL 参数 / 时间戳都不会被改（见 core/mask.py）。
    """
    prefix = ("[%s] " % MANUAL_TAG) if MANUAL_TAG else ""
    return "[%s] %s%s" % (time.strftime("%Y-%m-%d %H:%M:%S"), prefix, mask_text(msg))


def _emergency_report(reason):
    """**日志系统自身失效时的兜底通道**（2026-10-07 Phase 4.1 Logging Hardening）。

    为什么只能写 stderr：`_write_log_line` / `rotate_log` 是**所有日志的咽喉**，
    它们失败时"再记一条日志"必然同样失败（同一个文件、同一个原因）。所以这里：

    * 只往 `sys.stderr` 写**一行固定句式 + 原因**，**不写日志内容**（`line` 可能很长，
      也没必要把同一份内容再复述一遍）；
    * **不调用 `log()` / `svc_log()`** —— 否则会递归回同一个失败点；
    * **绝不抛**：连 stderr 都不可用时静默放弃（这是唯一允许的"再失败"）；
    * **不改变业务流程**：调用方照原样继续 —— **日志失败 ≠ 程序失败**。

    ⚠ 为什么不"每进程只报一次"：本项目日志量本来就低（只在需要动作时写），
      而"每次都报"才能证明**持续**写不进去；少报反而会让人误以为只坏了一次。
    """
    try:
        sys.stderr.write("[logio] 日志写入失败（%s）；本条日志未能落盘\n" % (reason,))
        sys.stderr.flush()
    except Exception:                     # noqa: BLE001
        pass                              # 连 stderr 都没有 → 到此为止，绝不重试


def _write_log_line(path, line, limit=LOG_ROTATE_BYTES):
    """把一行写进指定日志文件：先轮转、再追加；两处失败都不许抛。

    抽出来的理由（复用 vs 复制）：守望日志与服务日志是**同一套语义**
    —— 时间戳前缀、超限轮转、轮转失败绝不丢日志 —— 实现必须只有一份。

    2026-10-07（Phase 4.1）：两处 `except: pass` 改为**经 `_emergency_report` 留痕**。
    原因：磁盘满 / 权限不足 / 文件被占时，追加失败会让**这一行彻底消失且无人知道**，
    排障信息随之丢失（违反「日志系统不得静默失败」）。留痕只写 stderr、不抛异常，
    所以「日志失败 ≠ 程序失败」这条契约一字未变。
    """
    try:
        rotate_log(limit, path=path)      # 轮转失败不能拖累写入（方案 §20）
    except Exception as e:                # noqa: BLE001
        _emergency_report("轮转异常：%s: %s" % (type(e).__name__, e))
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception as e:                # noqa: BLE001
        _emergency_report("%s: %s（%s）" % (type(e).__name__, e, path))


def log(msg, echo=True, level="info"):
    """主日志入口。`level` 是 2026-10-02 Phase 3 新增的可选参数（默认 `"info"`）。

    **既有调用点一个字都不用改** —— 它们全是 `log(msg)` 或 `log(msg, echo=...)`，
    默认 `"info"` 正好等于改造前的行为（全部落盘）。新增的级别过滤只对
    显式写了 `level="debug"` 的调用点生效。
    级别由 `core/settings.py` 的 `log.level` 决定（CLI / 环境变量 / config.json），
    默认 `"info"` → debug 被丢弃、info 及以上照旧，**默认路径行为逐字不变**。
    """
    if not _S.log_enabled(level):
        return
    line = _format_line(msg)
    if echo:
        try:
            print(line)
        except Exception:
            pass
    _write_log_line(LOG_PATH, line)


def svc_log(msg, echo=True, level="info"):
    """**服务生命周期日志** → `data/service.log`（与守望日志分开，便于分别排查）。

    为什么要单独一路（2026-10-01 服务化）：守望在"已在线"的轮次里整轮不写日志，
    于是 autologin.log 可能长时间纹丝不动 —— 这时"服务到底起没起、为什么没起、
    谁在什么时候把它停了"就必须有地方看。两者都在 `data/` 下。

    `level` 与 `log()` 同义（Phase 3），共用同一个 `log.level` 配置。
    """
    if not _S.log_enabled(level):
        return
    line = _format_line(msg)
    if echo:
        try:
            print(line)
        except Exception:
            pass
    _write_log_line(SERVICE_LOG_PATH, line, limit=SERVICE_LOG_ROTATE_BYTES)


def rotate_log(limit=LOG_ROTATE_BYTES, path=None):
    """日志超过上限就轮转成 `.old`（更旧的一份顺位成 `.old.1`）。

    为什么单独拆出来：以前"轮转"和"写日志"共用一个 try，只要 `os.replace` 抛异常
    （目标被别的进程 / 杀软持有），**这条日志就彻底消失且没人知道**（方案 §20）。
    现在轮转失败只影响轮转，日志照写。

    `path` 默认主日志；服务日志复用同一实现（2026-10-01 服务化新增的参数，
    不传时与以前逐字等价）。
    """
    path = path or LOG_PATH
    try:
        if not os.path.exists(path) or os.path.getsize(path) <= limit:
            return False
    except OSError as e:
        # 读不到大小 ⇒ 无法判断是否需要轮转 ⇒ **静默跳过轮转**（上限从此失效）。
        # 2026-10-07 Phase 4.1：留痕（以前这里直接 return False，谁也不知道轮转停了）。
        _emergency_report("读取日志大小失败，本次跳过轮转：%s: %s" % (type(e).__name__, e))
        return False
    old = path + ".old"
    try:
        if os.path.exists(old):
            os.replace(old, path + ".old.1")
    except OSError as e:
        # 归档顺位失败（`.old` → `.old.1`）⇒ 旧归档链断掉；不影响本行写入，但要可见。
        _emergency_report("归档顺位失败（.old → .old.1）：%s: %s" % (type(e).__name__, e))
    try:
        os.replace(path, old)
        return True
    except OSError as e:
        # ⚠ 这里**不能**调 log()：log() 会再进来轮转，轮转又失败就是无限递归。
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write("[%s] 日志轮转失败（不影响本次写入）：%s\n"
                        % (time.strftime("%Y-%m-%d %H:%M:%S"), e))
        except OSError as e2:
            # 连"在日志里留一行轮转失败"都写不进去（与追加失败同因）⇒ 走 stderr 兜底。
            _emergency_report("轮转失败且无法在日志里留痕：%s: %s"
                              % (type(e2).__name__, e2))
        return False
def clear_logs(include_archive=False):
    """显式"清空日志"的**唯一入口**：先改名备份，再开一份空的。

    为什么不再直接 `open(LOG_PATH, "w")` 截断（方案 §18）：截断会抹掉守望进程刚写的
    现场，而它还在往里追加（两个进程抢同一个文件）。备份名固定 `.ui-bak`，
    调用方要把路径提示给用户。
    返回 `(是否清空, 备份路径或 None)`。
    """
    bak = None
    try:
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 0:
            bak = LOG_PATH + ".ui-bak"
            os.replace(LOG_PATH, bak)
    except OSError:
        bak = None
    try:
        with open(LOG_PATH, "w", encoding="utf-8") as f:
            f.write("")
    except OSError:
        return False, bak
    if include_archive:
        for p in (LOG_PATH + ".old", LOG_PATH + ".old.1"):
            try:
                if os.path.exists(p):
                    os.remove(p)
            except OSError:
                pass
    return True, bak
