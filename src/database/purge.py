"""database/purge.py — **凭据清除**的唯一实现（P0-1）。

`--purge-credentials` 与「卸载服务时可选清除凭据」都调用这里，**不复制第二份实现**
—— 两份实现早晚漂移，而漂移的后果恰恰是"以为清了其实没清"。

## 清除范围（边界写死在下面；README 与命令行摘要同步同一份口径）

| 目标 | 动作 | 说明 |
|---|---|---|
| `data/config.json` | 删除 | 删文件比写 `{}` 更彻底（`load_conf` 的回退链由下面几项一起清） |
| `data/config.json.bak` | 删除 | 依赖 `database/config.py::save_conf` 的备份顺序修正，否则这里会一直有明文 |
| `data/config.json.bak-*`（严格前缀，且含凭据键） | 删除 | **MI-3 / ADR D-22**：派生备份本无生产者、无清理者，实测残留且含凭据键；**只在显式 purge 下删**（禁止启动/保存自动删） |
| `campus.db` → `config` 表 | `DELETE FROM config` | 凭据镜像 |
| `campus.db` → `events` 表 | 默认 `DELETE FROM events`；`keep_events=True` 保留 | 事件含 SSID / 门户 / 时间，不含口令 |
| `data/state.json` | **不碰** | 只有运行状态 / 统计 / 网络快照 |
| `data/python_path.txt` | **不碰** | 解释器路径，不是凭据 |
| 日志 | **不碰** | 要清日志请用现成的"清空日志"入口 |

## 清完自检（"实现完整"的判据）

重新走一遍 `load_conf()` 与 `sqlite_store.load_config_db()`，任一还能读到账号 / 口令
字段 → 算本次未完成，并把残留位置逐项列进 `leftover`。只报告"我删了几个文件"是不够的：
必须证明**两条读路径都拿不到凭据**。
"""

import json
import os
import sqlite3

from core.constants import CONF_PATH
from core.logio import log
from database import sqlite_store

__all__ = ["CREDENTIAL_KEYS", "CONF_BAK_PREFIX", "purge_credentials", "preview",
           "running_writers", "stale_conf_baks"]

#: 视为"凭据"的配置键（摘要与自检都按它判定；含机器作用域那一份）
CREDENTIAL_KEYS = ("username", "password", "password_dpapi", "password_dpapi_machine")

#: `config.json` 派生备份的**严格前缀**（MI-3 / ADR D-22）。
#: ⚠ 写死前缀（不是任意 `*.bak-*`），避免误伤别的备份；且只有**含凭据键**的才清。
CONF_BAK_PREFIX = "config.json.bak-"


def _credential_bearing(path):
    """这个文件是不是"含凭据键"的配置派生文件？读不动 / 非 JSON / 非 dict → False。

    ⚠ 只判**键是否存在**（不打印任何值）—— 与 ADR §3.1 的记录规范一致。
    """
    try:
        with open(path, encoding="utf-8") as fh:
            obj = json.load(fh)
    except (OSError, ValueError):
        return False
    if not isinstance(obj, dict):
        return False
    return any(obj.get(k) for k in CREDENTIAL_KEYS)


def stale_conf_baks():
    """`config.json.bak-*` 里**含凭据键**的残留清单（**只读**，不删任何文件）。

    本函数只被 `preview()` 与 `purge_credentials()` 调用 —— 显式清除路径。
    **绝不**挂在启动/保存/定时等隐式路径上（MI-3 Non-goals）。
    """
    d = os.path.dirname(CONF_PATH) or "."
    try:
        names = os.listdir(d)
    except OSError:
        return []
    out = []
    for n in sorted(names):
        if not n.startswith(CONF_BAK_PREFIX):
            continue
        p = os.path.join(d, n)
        if os.path.isfile(p) and _credential_bearing(p):
            out.append(p)
    return out


def preview(keep_events=False):
    """清除前摘要（**只读**，不改任何文件）：将要处理的路径与行数。

    让用户先看到"清哪些"，再决定要不要输入确认字面量。
    """
    info = {"config_json": os.path.isfile(CONF_PATH),
            "config_bak": os.path.isfile(CONF_PATH + ".bak"),
            "conf_bak_stale": len(stale_conf_baks()),
            "keep_events": bool(keep_events),
            "db_exists": False, "db_ok": False,
            "db_config_rows": 0, "db_events_rows": 0,
            "wincred": False}
    try:                                     # 凭据管理器条目（主来源，只读探测）
        from core import wincred
        from database.config import WINCRED_TARGET
        info["wincred"] = bool(wincred.read_generic(WINCRED_TARGET))
    except Exception:                                        # noqa: BLE001
        info["wincred"] = False
    st = sqlite_store.db_status()
    info["db_exists"] = bool(st.get("exists"))
    info["db_ok"] = bool(st.get("ok"))
    info["db_config_rows"] = int(st.get("config_rows") or 0)
    info["db_events_rows"] = int(st.get("events") or 0)
    return info


def running_writers():
    """正在跑、且可能正持有凭据的实例清单（**只用于提示**；本模块不擅自处置它们）。

    清凭据时如果守望/服务还在跑，它们手里的配置副本可能在下一轮被写回去 ——
    所以要么先停（命令行的 `--stop-first`），要么明确知道风险后继续。
    """
    out = []
    try:
        from service.watch import watch_status
        w = watch_status(verify_cmdline=False)
        if w.get("running"):
            out.append("守望进程（PID %s）" % (w.get("pid") or "?"))
    except Exception as e:                                       # noqa: BLE001
        log("purge：检查守望状态失败（忽略）：%r" % (e,))
    try:
        from service import servicectl as SC
        st = SC.status()
        if st.get("installed") and st.get("state") == SC.WS.SERVICE_RUNNING:
            out.append("Windows 服务 %s" % SC.WS.SERVICE_NAME)
    except Exception as e:                                       # noqa: BLE001
        log("purge：检查服务状态失败（忽略）：%r" % (e,))
    return out


def purge_credentials(keep_events=False, confirm=False):
    """执行清除。`confirm=False` 时**一个文件都不动**，直接返回"未确认"（防误触）。

    返回 dict：

        ok              bool      是否全部清除干净（`leftover` 为空）
        cancelled       bool      是否因为没确认而根本没执行
        config_json     bool      该目标已达成（本来就不存在也算达成，故可反复执行）
        config_bak      bool
        conf_bak_stale  int       实际删掉的 `config.json.bak-*`（含凭据键）个数
        db_config       bool
        db_config_rows  int       实际从 config 表删掉的行数
        db_events_rows  int       实际从 events 表删掉的行数（`keep_events` 时为 0）
        db_events       int|None  清除后 events 表的行数（保留时就是原样行数）
        leftover        list      自检发现的残留（空 = 干净）
    """
    res = {"ok": False, "cancelled": not confirm, "keep_events": bool(keep_events),
           "config_json": False, "config_bak": False, "conf_bak_stale": 0,
           "db_config": False, "wincred": False,
           "db_config_rows": 0, "db_events_rows": 0, "db_events": None,
           "leftover": []}
    if not confirm:
        res["leftover"] = ["未确认（confirm=False）：一个文件都没动"]
        return res

    # ---- 1) 两个 JSON 文件 ----
    for key, path in (("config_json", CONF_PATH), ("config_bak", CONF_PATH + ".bak")):
        if not os.path.exists(path):
            res[key] = True                    # 本来就没有 = 目标已达成（幂等）
            continue
        try:
            os.remove(path)
            res[key] = True
        except OSError as e:
            res["leftover"].append("删除失败 %s：%s" % (path, e))

    # ---- 1b) `config.json.bak-*` 派生备份（MI-3 / ADR D-22）----
    # 这些文件**本无生产者、无清理者**，实测残留且含凭据键（ADR §3.1）。
    # ⚠ 只在本函数（显式 purge）里删；**绝不**挂到启动/保存/定时等隐式路径。
    for p in stale_conf_baks():
        try:
            os.remove(p)
            res["conf_bak_stale"] += 1
        except OSError as e:
            res["leftover"].append("删除失败 %s：%s" % (p, e))

    # ---- 2) campus.db：config 表必清；events 表默认清，keep_events 保留 ----
    dbp = sqlite_store.db_path()
    if not os.path.isfile(dbp):
        res["db_config"] = True                # 库不存在就没什么可清（也**不**顺手建一个）
        res["db_events"] = 0
    else:
        conn = None
        try:
            conn, _ = sqlite_store._open_or_recover(dbp)
            if conn is None:
                res["leftover"].append("campus.db 打不开（可能被别的进程占用）：%s" % dbp)
            else:
                conn.execute("BEGIN IMMEDIATE")
                res["db_config_rows"] = conn.execute("DELETE FROM config").rowcount
                if not keep_events:
                    res["db_events_rows"] = conn.execute("DELETE FROM events").rowcount
                conn.execute("COMMIT")
                res["db_config"] = True
        except sqlite3.Error as e:
            try:
                if conn is not None:
                    conn.execute("ROLLBACK")
            except Exception:                                    # noqa: BLE001
                pass
            res["leftover"].append("campus.db 清除失败：%s" % e)
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:                                # noqa: BLE001
                    pass

    # ---- 3) Windows 凭据管理器条目（2026-10-05 凭据硬化后它是**主来源**）----
    # 不清它，"彻底清除已保存的账号与密码"就是**假的**：认证照样能用那一份。
    # ⚠ 这里**不**去动 config 里的 DPAPI 密文之外的东西 —— 尤其**不**做任何
    #   自动迁移/自动删除（§十四）；本函数本来就是"用户显式要求清空"的入口。
    res["wincred"] = _purge_wincred(res)

    # ---- 4) 清完自检 ----
    _verify(res)
    res["ok"] = not res["leftover"]
    log("凭据已清除：config.json/.bak 已删除（派生备份 bak-* 清掉 %d 个），"
        "DB config 表已清空，凭据管理器条目 %s（config %d 行；events %s）"
        % (res["conf_bak_stale"],
           "已删除" if res["wincred"] else "未删除",
           res["db_config_rows"],
           ("保留 %s 行" % res["db_events"]) if keep_events
           else ("清掉 %d 行" % res["db_events_rows"])))
    return res


def _purge_wincred(res):
    """删掉 `CampusLink/login` 凭据条目；返回"目标已达成"（本来就没有 / 已删掉）。

    失败**不算成功**：删不掉就把原因记进 `res["leftover"]`（`ok` 因此为 False），
    绝不回一句"已清除"了事 —— 那正是"假删除"。
    """
    try:
        from core import wincred
        from database.config import WINCRED_TARGET
        if wincred.read_generic(WINCRED_TARGET):
            if not wincred.delete_generic(WINCRED_TARGET):
                res["leftover"].append("凭据管理器条目删除失败：%s" % WINCRED_TARGET)
            elif wincred.read_generic(WINCRED_TARGET):
                res["leftover"].append("凭据管理器条目删除后仍可读到：%s" % WINCRED_TARGET)
        return not wincred.read_generic(WINCRED_TARGET)
    except Exception as e:                                   # noqa: BLE001
        res["leftover"].append("凭据管理器清除失败：%s" % e)
        return False


def _verify(res):
    """清完自检：**所有**读路径都必须拿不到凭据，否则把残留位置记进 `res["leftover"]`。

    第三条读路径 = Windows 凭据管理器（2026-10-05 起它是认证的**主来源**）：
    只查 config 的自检会漏掉它，从而报"已清除"而认证其实还能跑。
    """
    from database.config import load_conf
    conf = load_conf()
    if isinstance(conf, dict):
        bad = sorted(k for k in CREDENTIAL_KEYS if conf.get(k))
        if bad:
            res["leftover"].append("load_conf() 仍能读到凭据字段：%s" % ", ".join(bad))
    try:
        from core import wincred
        from database.config import WINCRED_TARGET
        got = wincred.read_generic(WINCRED_TARGET)
        if got and got[1]:
            res["leftover"].append("Windows 凭据管理器仍有条目：%s" % WINCRED_TARGET)
    except Exception:                                        # noqa: BLE001
        pass                                    # 平台不支持 → 这条读路径不存在
    dbc = sqlite_store.load_config_db()
    if isinstance(dbc, dict) and dbc:
        res["leftover"].append("campus.db 的 config 表仍有 %d 行" % len(dbc))
    # 第四条读路径：`config.json.bak-*` 派生副本（MI-3 / ADR D-22）——
    # 只查 config.json 的自检会漏掉它，从而报"已清除"而密文其实还躺在数据目录。
    stale_left = stale_conf_baks()
    if stale_left:
        res["leftover"].append(
            "config.json.bak-* 类残留仍有 %d 个（含凭据键）：%s"
            % (len(stale_left), ", ".join(os.path.basename(p) for p in stale_left)))
    st = sqlite_store.db_status()
    if st.get("ok"):
        res["db_events"] = int(st.get("events") or 0)
    elif res["db_events"] is None:
        res["db_events"] = 0
