"""cli/main.py

命令行入口：参数解析与退出码。

2026-10-02 Phase 1：默认路径的登录编排已迁往 application/login_manager.py
（`ensure_login`），本文件只剩"参数解析 + 命令分支 + 转调"；守望业务见
application/watch_manager.py。历史：由 src/autologin.py 机械搬移而来
（2026-10-01 分层重构，当时函数体未改写）。
"""

# ⚠ 2026-10-03 验收补：`base64` 是 `cmd_set_password` 真正用到的，却**从未 import**。
#   后果：用户执行 `--set-password` 并输入非空账号密码 ⇒ `:84` 必然抛
#   `NameError: name 'base64' is not defined`（该函数内没有 try，异常直达用户）。
#   为什么没被测试抓到：B6.27 把 `input` 打成空串 ⇒ 永远走 `:79-81` 的空输入早退。
#   ⚠ 这是**同一个文件里第二次犯"用了没 import"**（上一次是 `_CREATE_NO_WINDOW`，
#     症状是 `--watch-stop` 必然失败）。两次都是"用到的地方在打卡桩覆盖范围之外"。
#   ⇒ 防复发靠 `tests/harness/static_audit.py::no_undefined_names`（AST 门禁），
#     **不靠这里记得住**。
import base64
import getpass
import json
import os
import sys
import threading
import time

from application.login_manager import ensure_login
from core.constants import (CONF_PATH,
                            PRODUCT_VERSION, RC_FAILED, RC_NO_CREDENTIAL,
                            RC_OFFLINE, RC_OK, RC_SKIPPED, USAGE,
                            WATCH_INTERVAL, WATCH_PID_FILE,
                            # ⚠ 2026-10-03 补：`--watch-stop` 调 taskkill 时要用它。
                            #   以前**只用了没 import** —— 于是"停守望"必然抛
                            #   `NameError: _CREATE_NO_WINDOW is not defined`、
                            #   被 except 吞成"停止失败"，**守望根本停不掉**。
                            #   没被发现是因为 W19 那两条用例只覆盖"不杀进程"的分支
                            #   （测试里不敢真杀），真正杀进程那一行**零覆盖**。
                            _CREATE_NO_WINDOW)
from core.crypto import dpapi_protect, dpapi_unprotect
from core.logio import log
# MI-2 Commit A：迁移命令输出只报"有没有 / 做什么"，账号一律走掩码。
from core.mask import mask_account
from core.proc import _pid_alive
# Phase 3：配置中枢。`apply_cli` 在 main() 开头调一次，把 --interval= / --log-level= /
# --portal-url= / --database-path= / --service= 绑成进程级覆盖层，
# 于是 service / application / portal / database 各层读到的都是同一份配置。
from core import settings as _S
from database.config import (get_credentials, load_conf, read_wincred,
                             update_conf)
# Phase 2：数据访问统一经 database/repository.py（唯一网关，名字逐字不变）
from database.repository import ensure_ready, sweep_stale_tmp
from network.health import HEALTH_ONLINE, HEALTH_TEXT, diagnose
from network.iface import local_ip
from portal.probe import check_online, resolve_portal
from service.watch import _pid_is_watcher, _process_cmdline, do_watch, watch_pid_path


def cmd_settings():
    """`--settings`：打印五项受管配置的**生效值 + 来源**（只读，不碰网络）。

    新增于 Phase 3。存在的理由：配置统一之后，"为什么这台机器的守望是 5 秒、
    那台是 30 秒"必须有**一条命令**能问出答案，且要连"是谁定的"一起说清楚 ——
    只印值的话，配置了 `--interval=8` 和配了 `CAMPUS_WATCH_INTERVAL=8` 看不出区别，
    下次排查又要从头翻。退出码恒为 RC_OK（查到了就是成功）。
    """
    rows = _S.settings_explain()
    print("=" * 60)
    print(" 配置（优先级：CLI 参数 > 环境变量 > config.json > 默认值）")
    print("=" * 60)
    label = {"cli": "命令行", "env": "环境变量", "config": "config.json",
             "default": "默认值"}
    for r in rows:
        print(" %-17s = %s" % (r["key"], r["value"]))
        print("   %-15s 来源：%s" % ("", label.get(r["source"], r["source"])))
        print("   %-15s 覆盖方式：%s=N   或   %s=N" % ("", r["flag"], r["env"]))
        print("   %-15s 默认值出处：%s" % ("", r["default_from"]))
        print("   %-15s %s" % ("", r["doc"]))
        print("")
    warns = _S._instance().warnings()
    if warns:
        print(" ⚠ 解析失败并已降级的项：")
        for w in warns:
            print("   · %s" % w)
    else:
        print(" （无降级项：所有覆盖值都合法）")
    return RC_OK

def _settings_prune_nested(sec, key):
    """把 `settings` 节里**同键的嵌套写法**删掉（删空后不留空壳）。

    为什么必须删：读取器**优先认嵌套**（`settings._read_settings_section` 先按
    `watch.interval` 逐级 `.get`），所以嵌套与扁平同时存在时，嵌套那份会盖住刚写进去的
    值 —— 命令回"已写入"，`--settings` 却仍显示旧值。写入与撤销都要走这里。
    """
    parts = key.split(".")
    parents, node = [], sec
    for p in parts[:-1]:
        nxt = node.get(p) if isinstance(node, dict) else None
        if not isinstance(nxt, dict):
            return
        parents.append((node, p))
        node = nxt
    node.pop(parts[-1], None)
    for parent, name in reversed(parents):     # 清空壳：{"watch": {}} → 把 watch 一起去掉
        if isinstance(parent.get(name), dict) and not parent[name]:
            del parent[name]


def cmd_write_settings(argv):
    """`--set-setting key=value` / `--unset-setting key`：五项受管配置的**唯一非交互写入口**。

    新增于 Phase 3-B MI-1。存在的理由：这五项此前**只能手改 config.json** ——
    没有幂等写入口，脚本 / 安装流程 / 排障都得让用户去编辑 JSON（写坏一个括号就等于
    配置丢失，而 `load_conf` 只会静默回退），界面侧 `/api/config` 也只有 GET。
    本命令把"写配置"收成一条可脚本化的通道。

    三条硬约束：
    1. **只写 `settings` 节**（`SETTINGS_KEYS` 五项）；凭据类键一律**点名拒绝** ——
       它们有自己的录入通道（`--set-password` / 界面），不该出现在通用写通道里。
    2. **复用读取侧的判据**（`core.settings.validate_value` → `_Key.kind` + `LOG_LEVELS`）：
       写入合法而读取判非法，等于"写进去一个不生效的值"。
    3. **全有或全无**：同一条命令里任何一项不合法 ⇒ 整条拒绝、**一个字节都不写**
       （不留"一半写进去"的中间状态）。

    持久化只经 `save_conf()`（原子写 + `.bak` + DB 镜像 + MI-4A 的跨进程写锁）；
    本函数**不自己 open() 写文件**。

    ⚠ 写进去的只是**第三优先级**（CLI 参数 > 环境变量 > config.json > 默认值）：
    若当前环境/命令行正在覆盖该项，这份写入不会改变那边的生效值 —— 用 `--settings`
    看"每一项当前由哪一层决定"。

    退出码：RC_OK 全部成功；RC_FAILED 参数/键/值不合法（**未写盘**）。
    """
    _ascii_safe_stdio()          # 值可能含 GBK 编不出的字符，管道下要兜住（见该函数说明）
    ops, i = [], 0
    while i < len(argv):
        a = str(argv[i])
        nxt = str(argv[i + 1]) if i + 1 < len(argv) else ""
        if a == "--set-setting":
            ops.append(("set", nxt))
            i += 2
        elif a == "--unset-setting":
            ops.append(("unset", nxt))
            i += 2
        elif a.startswith("--set-setting="):
            ops.append(("set", a.split("=", 1)[1]))
            i += 1
        elif a.startswith("--unset-setting="):
            ops.append(("unset", a.split("=", 1)[1]))
            i += 1
        else:
            i += 1                      # 其它参数（--force 之类）与写配置无关，跳过

    # ---- 先全部校验，再决定写不写（全有或全无）----
    plan, errs = [], []
    for kind, raw in ops:
        if kind == "set":
            if "=" not in raw:
                errs.append("--set-setting 要写成 key=value（收到 %r）" % raw)
                continue
            key, val = raw.split("=", 1)
            key = key.strip()
        else:
            key, val = raw.strip(), None
        if key in _S.CREDENTIAL_KEYS_IN_CONF:
            errs.append("%s：**凭据类键不接受命令行写入** —— 用 --set-password"
                        "（DPAPI 加密）或界面录入" % key)
            continue
        if kind == "unset":
            if key not in _S.SETTINGS_KEYS:
                errs.append("%s：未受管的配置键（可用：%s）"
                            % (key, "、".join(_S.SETTINGS_KEYS)))
                continue
            plan.append((key, None))
            continue
        v, why = _S.validate_value(key, val)          # 与读取侧同一个判据
        if v is None:
            errs.append("%s=%r 不可用：%s" % (key, val, why))
            continue
        plan.append((key, v))

    if not ops:
        print("用法：--set-setting key=value（可重复） / --unset-setting key")
        print("      可写的键：%s" % "、".join(_S.SETTINGS_KEYS))
        return RC_FAILED
    if errs:
        print("未写入任何配置（本命令全有或全无）：")
        for e in errs:
            print("  · %s" % e)
        return RC_FAILED

    # ---- 落盘：update_conf() 内 load → 只改 settings 节 → save（读-改-写全在写锁内）----
    def _mutate(conf):
        sec = conf.get("settings")
        if not isinstance(sec, dict):
            sec = {}      # 手写成非 dict（写坏了）→ 就地重建；顶层其它键一个不动
        for key, v in plan:
            _settings_prune_nested(sec, key)  # 先清嵌套写法，免得它盖住新值
            if v is None:
                sec.pop(key, None)
            else:
                sec[key] = v                  # 统一写**扁平**键（读取器两种都认）
        conf["settings"] = sec

    update_conf(_mutate)                      # 唯一写盘路径（原子写 + .bak + DB 镜像 + 写锁）

    print("=" * 60)
    print(" 配置已更新：%s" % CONF_PATH)
    print("=" * 60)
    for key, v in plan:
        print("  %-17s %s" % (key, "已撤销（回落：环境变量 / 默认值）"
                              if v is None else "= %s" % v))
    print("")
    print(" ⚠ 这是**第三优先级**（config.json）：若当前环境/命令行用 CAMPUS_* 或同名")
    print("    开关覆盖着，它不会改变那边的生效值 —— 用 `--settings` 看当前由哪一层决定。")
    return RC_OK


def cmd_migrate_credential_authority():
    """`--migrate-credential-authority`：把**当前写入方**的口令迁进 `config.json` 的 DPAPI 权威。

    新增于 Phase 3-B MI-2 的 **Commit A（只新增迁移工具）**。背景：认证凭据有四个来源
    （凭据库 / config 明文 / config 用户作用域密文 / 机器作用域密文），而**唯一还在写凭据库的
    是界面**（本阶段冻结）。目标状态是 `config.json + DPAPI` 为唯一权威、凭据库降级为最后的
    兼容回退 —— **读序变更不在本提交里**（那是 Commit B），本提交只提供迁移工具。

    本工具只做一件很窄的事：

        读凭据库（没有 → 读 config 当前能用的那份）→ 拿到 (账号, 口令)
        → 用**既有** DPAPI 加密写回 config.json 的 `username` + `password_dpapi`（经 update_conf）

    三条硬约束（与规格逐条对应）：
    1. **不删凭据库条目**、不改 target 名 —— 本函数只 import「读凭据」那一个 API，
       删除相关的 API 一行都没碰（验收里有静态断言盯着这一点）；
    2. **不改读序、不改认证行为** —— 只写配置文件，读路径一个字没动；
    3. **幂等**：当 config 里那份密文解出来与本次要迁的口令**逐字相同**时**不写盘**。
       为什么必须这样判：DPAPI 每次加密的密文都不同，若每次无条件重写，第二次跑就会
       平白 churn 一次 `config.json` 与 `.bak`（还会把"迁移"变成"每次开机都改一次配置"）。
       反之，值**不同**（例如界面刚改过密码）→ 刷新 config —— 这正是
       「界面改密码后重跑本命令即生效」的实现。

    输出**只报"有没有 / 做什么"，绝不打印口令或密文**（账号走 `mask_account()`）。
    退出码：RC_OK 迁移完成或已是目标状态；RC_NO_CREDENTIAL 无口令可迁 / 只有口令没账号；
    RC_FAILED 写盘失败（例如配置写锁被占用）。
    """
    _ascii_safe_stdio()          # 输出含账号/路径，管道下要兜住编码

    # ① 读"当前写入方"的**凭据库那一侧**（与 config 无关，锁外读即可）：
    #    先看凭据库（界面至今仍写在它那里）；它为空则回退读 config 当前能用的那份（见 _mutate）。
    #    ⚠ 这是**本命令选择"迁移来源"**的顺序，与认证时的读序不是一回事 ——
    #      认证读序自 MI-2 Commit B 起是 **config 的 DPAPI 权威 → WinCred 兼容回退**。
    wc = read_wincred()
    wc_user, wc_pwd = ("", "")
    if wc:
        wc_user, wc_pwd = (wc[0] or "").strip(), (wc[1] or "")
    _r = {"src": "", "user": "", "plain": "", "state": ""}

    # ②③④ 读-判-改**整段在 update_conf 的写锁内**（"读在锁外"就是丢失更新窗口）
    def _mutate(conf):
        if wc_pwd:
            _r["src"], _r["user"], _r["plain"] = (
                "凭据库（CampusLink/login）", wc_user, wc_pwd)
        else:
            # 凭据库没有 → 取 config 这一层当前能用的那份（明文 / 用户作用域 / 机器作用域）。
            # 用 `get_credentials()` 而不是私有的 `_credentials_from_dpapi`：凭据库已确认为空，
            # 两者结果等价，而前者是**公开缝**、不会随内部重构漂移。
            c_user, c_pwd = get_credentials(conf)
            _r["src"] = "config.json" if c_pwd else ""
            _r["user"] = (c_user or "").strip() or (conf.get("username") or "").strip()
            _r["plain"] = c_pwd

        if not _r["plain"]:
            _r["state"] = "no-plain"
            return False             # 无变更 → 不写盘（与旧的早返回逐字一致）
        if not _r["user"]:
            _r["state"] = "no-user"
            return False
        # ③ 幂等判据：config 现有密文解出的口令与本次要迁的是否逐字相同（**只比较，不打印**）
        cur = ""
        if conf.get("password_dpapi"):
            try:
                cur = dpapi_unprotect(
                    base64.b64decode(conf["password_dpapi"])).decode("utf-8")
            except Exception:                                # noqa: BLE001
                cur = ""             # 解不开（换用户 / 密文坏）→ 视为"需要迁移"
        if cur and cur == _r["plain"] and (conf.get("username") or "").strip() == _r["user"]:
            _r["state"] = "idempotent"
            return False             # 已是目标状态 → 不写盘（幂等）
        # ④ 写回：username + password_dpapi（明文键由 save_conf 无条件清掉，这里也显式清一次）
        conf["username"] = _r["user"]
        conf.pop("password", None)
        conf["password_dpapi"] = base64.b64encode(
            dpapi_protect(_r["plain"].encode("utf-8"))).decode("ascii")
        _r["state"] = "written"

    try:
        update_conf(_mutate)         # 读-改-写整段在写锁内（原子写 + .bak + DB 镜像）
    except OSError as e:
        print("写入 config.json 失败：%s" % e)
        return RC_FAILED

    if _r["state"] == "no-plain":
        print("没有可迁移的口令：凭据库无条目，config.json 里也没有可用密文/明文。")
        print("  先用 `--set-password` 录入，或在界面里填写账号密码。")
        return RC_NO_CREDENTIAL
    if _r["state"] == "no-user":
        print("取到了口令但**没有账号**（凭据库里账号为空、config.json 里也没有 username）。")
        print("  本命令不做半迁移（只写口令不写账号会留下一个用不了的状态）——"
              "请用 `--set-password` 重录一次。")
        return RC_NO_CREDENTIAL
    if _r["state"] == "idempotent":
        print("=" * 60)
        print(" 凭据权威迁移：**已是目标状态，未写盘**（幂等）")
        print("=" * 60)
        print("  config.json 的 password_dpapi 解出的口令与来源（%s）逐字相同。" % _r["src"])
        print("  凭据库条目：%s（本命令不删除）" % ("仍存在" if wc_pwd else "无"))
        return RC_OK

    print("=" * 60)
    print(" 凭据权威迁移完成（只迁移：未删凭据库、未改读序）")
    print("=" * 60)
    print("  来源        : %s" % _r["src"])
    print("  账号        : %s" % (mask_account(_r["user"]) or "（空）"))
    print("  口令        : 已用 DPAPI 加密写入 config.json（长度 %d，不打印内容）"
          % len(_r["plain"]))
    print("  凭据库条目  : %s（本命令不删除）" % ("仍存在" if wc_pwd else "无"))
    print("")
    print(" 本命令只写 config.json（权威）；读路径的行为由运行时读序决定 ——")
    print(" 界面改过密码后，**重跑本命令**即可把新口令刷进 config.json。")
    return RC_OK


def cmd_set_password():
    # ⚠ MI-4B：这次 `load_conf()` **只用于取"账号"输入框的默认值**（只读、不改），
    #   真正的"读-改-写"在 `update_conf()` 的写锁内完成。默认值允许是上一刻的快照
    #   （用户可覆盖），它不参与写盘内容的正确性，因此不构成丢失更新窗口。
    conf = load_conf()
    print("=" * 56)
    print(" 校园网账号配置（密码用 Windows DPAPI 加密后保存）")
    print("=" * 56)
    u = input("宽带账号（如 155xxxxxxxx）：").strip() or conf.get("username", "")
    # ⚠ 口令用 getpass：不回显、不进终端回滚缓冲的可复制文本（`input()` 会回显）。
    #   参数名 / 退出码 / 安装流程都不变（2026-10-05 凭据安全硬化）。
    p = getpass.getpass("密码（输入时不显示）：").strip()
    if not u or not p:
        print("账号或密码为空，已取消。")
        return RC_NO_CREDENTIAL      # 没拿到有效凭据（不是"脚本崩了"）

    def _mutate(conf):
        conf["username"] = u
        conf.pop("password", None)
        conf["password_dpapi"] = base64.b64encode(
            dpapi_protect(p.encode("utf-8"))).decode("ascii")

    update_conf(_mutate)             # 读-改-写整段在写锁内（原子写 + .bak + DB 镜像）
    # §18：只记**固定句式**，账号要记必须走 mask_account —— 这里连账号都不记。
    log("Credentials updated")
    print("\n已写入 config.json（密码已加密，仅当前 Windows 用户可解密）。")
    return RC_OK
def cmd_watch_stop():
    """停掉后台守望：**先核对 PID + 命令行，再结束进程，最后确认它真的退了**。

    为什么不能只按"进程名像 Python"就杀（方案 §8）：watch.pid 在进程被强杀时
    （任务管理器 / 断电）不会被清理，系统回收 PID 后可能落到界面或别的 Python 程序上
    —— 那时就会误杀。所以必须看命令行确实是 `autologin.py --watch`。
    """
    path = watch_pid_path()
    if not os.path.isfile(path):
        print("没有 %s —— 守望大概没在跑（或已被手动结束）。" % WATCH_PID_FILE)
        return RC_SKIPPED             # "没事可做"≠"失败"（D6）
    try:
        pid = int(open(path, encoding="utf-8").read().strip())
    except Exception:              # noqa: BLE001
        pid = 0
    if pid <= 0:
        print("%s 内容不对，已删除，请手动确认。" % WATCH_PID_FILE)
        try:
            os.remove(path)
        except OSError:
            pass
        return RC_SKIPPED             # 残留文件清掉了，没有进程可停（D6）
    if not _pid_alive(pid):
        print("PID %d 已经不在运行（%s 是残留），已清理。" % (pid, WATCH_PID_FILE))
        try:
            os.remove(path)
        except OSError:
            pass
        return RC_OK
    cmdline = _process_cmdline(pid)
    if not _pid_is_watcher(cmdline):
        # 「不结束那个进程」是对的 —— PID 可能已被系统回收给别的程序，
        # 按 PID 杀会误伤（方案 §8）。
        # 但**必须清掉 watch.pid**：它记的 PID 已经不对了，留着只会持续让
        # 状态页显示一个不属于本项目的进程号（实测 2026-10-02：PID 3896 被回收
        # 给别的程序后，watch_status 一直报「未运行（PID 3896 是别的进程，
        # watch.pid 是残留）」，而那个文件永远没人清）。
        #
        # 返回码也从 RC_FAILED 改成 RC_OK：用户视角里「发现并清理了残留」是
        # **完成**而不是「失败」。而且这与上面「PID 已死 → 清文件 → RC_OK」
        # 是同一件事（守望没在跑 + 残留已清），两条路径必须一致 ——
        # 否则同一个状态会因 PID 回收的时机给出不同 rc，调用方没法判。
        print("PID %d 的命令行不是本项目的守望，为安全起见**不结束**它。" % pid)
        print("  实际命令行：%s" % (cmdline or "（读不到）"))
        try:
            os.remove(path)
            print("  已删除残留的 %s（里面记的 PID 已经不对了，留着会污染状态页）。"
                  % WATCH_PID_FILE)
            return RC_OK
        except OSError as e:
            print("  但 %s 删不掉（%s）—— 请手动确认后删除。" % (WATCH_PID_FILE, e))
            return RC_FAILED
    try:
        import subprocess
        # timeout=10：taskkill 正常 < 100 ms。⚠ 本轮补上 —— 这里原是**全仓最后
        # 一处没有超时的子进程调用**，网卡/杀软卡住时它会把整个 CLI 拖住不返回。
        # 超时抛 `TimeoutExpired` ⇒ 被下面 `except Exception` 收成"停止失败" +
        # `RC_FAILED`（安全方向：宁可报没停掉，也不假装停掉了）。
        subprocess.run(["taskkill", "/PID", str(pid), "/F"],
                       capture_output=True, timeout=10,
                       creationflags=_CREATE_NO_WINDOW)
    except Exception as e:         # noqa: BLE001
        print("停止失败：%s" % e)
        return RC_FAILED
    for _ in range(10):            # 确认真的退了（最多等 5 秒）
        if not _pid_alive(pid):
            break
        time.sleep(0.5)
    if _pid_alive(pid):
        print("已发出结束命令，但 PID %d 仍在运行，请手动确认。" % pid)
        return RC_FAILED
    try:
        os.remove(path)
    except OSError:
        pass
    print("已停止守望（PID %d）。" % pid)
    return RC_OK
def _ask_purge_confirm():
    """交互确认：要求输入**字面量 `PURGE`**（不是 y/n —— 少一个按键就少一次误触）。

    非交互环境（没有 stdin / stdin 不是终端）直接拒绝：脚本场景请显式加 `--yes`
    （服务卸载链路就是这么调的）。返回 `(输入内容, 错误说明)`，错误说明非空 = 没问成。
    """
    si = getattr(sys, "stdin", None)
    if si is None:
        return "", "没有可用的标准输入（非交互环境）"
    try:
        if not si.isatty():
            return "", "标准输入不是终端（非交互环境）"
    except Exception:                   # noqa: BLE001
        return "", "无法判断标准输入是不是终端"
    print("⚠ 这将**永久清除**已保存的账号与密码，且无法撤销。")
    print("  确认请输入字面量 PURGE（其它任何输入都会取消）：")
    try:
        line = si.readline()
    except Exception as e:              # noqa: BLE001
        return "", "读取确认失败：%r" % (e,)
    return (line or "").strip(), ""


def _stop_for_purge():
    """`--stop-first`：先停守望与服务，再清 —— 免得清完下一轮又被它们写回配置副本。"""
    print("   守望：已下发停止（rc=%d）" % cmd_watch_stop())
    try:
        from service import servicectl as SC
        st = SC.status()
        if st.get("installed") and st.get("state") == SC.WS.SERVICE_RUNNING:
            ok, msg = SC.stop()
            print("   服务：%s" % msg)
        else:
            print("   服务：没在运行（或没装）")
    except Exception as e:              # noqa: BLE001
        print("   服务：检查/停止失败（已忽略）：%r" % (e,))


def _ascii_safe_stdio():
    """**非 tty**（管道 / 重定向）时把 stdout/stderr 的编码错误策略改成 `replace`。

    为什么非要改（2026-10-05，UI 接「Clear credentials」时实测出来的）：

    UI 是用**子进程 + 捕获管道**调 `--purge-credentials` 的。此时 Python 用**区域
    编码**（简中 Windows = `gbk`）写 stdout，而本命令的成功/失败那几句里有
    `✓` / `✗`，检测到写者时还有 `⚠` —— 在 gbk 里都**编不出来** →
    `print` 抛 `UnicodeEncodeError` → `_cli()` 按"运行异常"处理 →
    返回 `RC_FAILED(3)`。

    后果很坏：**明明全清干净了却回 3**，界面只能如实报"未完成"（假失败），
    而真正的取消 `RC_SKIPPED(4)` 反倒像是"更成功"。既有 `db_unit` 的 D8 用不了
    这个 bug —— 它是**进程内**调用，stdout 是 Python 自己的 UTF-8 流。

    真实控制台不受影响：Windows 控制台下 Python 走 Unicode 控制台 API，
    且这里只在 `not isatty()` 时动手 —— 所以这一改只影响"被管道接住"的场景。
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and not stream.isatty():
                stream.reconfigure(errors="replace")
        except Exception:                                    # noqa: BLE001
            pass                    # 流被换过/不支持 reconfigure → 只是"没加成"


def cmd_purge_credentials(argv):
    """`--purge-credentials`：**彻底清除**已保存的账号与密码（P0-1）。

    清除范围（与 README / `database/purge.py` 同一份口径）：
      · data/config.json 与 data/config.json.bak  → 删除
      · campus.db 的 config 表                    → 清空（凭据镜像）
      · campus.db 的 events 表                    → 默认清空；`--keep-events` 保留
    **不碰** state.json / python_path.txt / 日志。

    退出码：RC_OK 清除完成；RC_SKIPPED 取消或非交互未确认（**一个文件都没动**）；
    RC_FAILED 有文件或表没清掉（逐项列出残留）。
    """
    # Phase 2：凭据清除经唯一数据网关 repository 转出（实体仍在 database/purge.py，
    # 网关按**原名**转发，所以这里也用原名，调用代码与迁移前逐字相同）。
    # 仍是**函数内**导入 —— purge 只在显式清除/卸载时才用，模块级导入会拖慢每次启动。
    _ascii_safe_stdio()          # 管道下的编码兜底，见函数 docstring（放在任何 print 之前）
    from database.repository import preview, purge_credentials, running_writers
    keep_events = "--keep-events" in argv
    assume_yes = "--yes" in argv
    stop_first = "--stop-first" in argv

    info = preview(keep_events=keep_events)
    print("=" * 60)
    print(" 清除已保存的账号与密码（--purge-credentials）")
    print("=" * 60)
    print(" 将要处理：")
    print("   data/config.json      : %s"
          % ("存在 → 删除" if info["config_json"] else "不存在（跳过）"))
    print("   data/config.json.bak  : %s"
          % ("存在 → 删除" if info["config_bak"] else "不存在（跳过）"))
    print("   campus.db config 表   : %d 行 → 清空" % info["db_config_rows"])
    print("   campus.db events 表   : %d 行 → %s"
          % (info["db_events_rows"],
             "**保留**（--keep-events）" if keep_events else "清空"))
    # 凭据硬化（2026-10-05）后，凭据管理器条目是认证的**主来源** —— 不列出来
    # 用户就不知道"清完这里是否真的没凭据了"。
    print("   系统凭据库条目        : %s"
          % ("存在（CampusLink/login）→ 删除" if info.get("wincred")
             else "不存在（跳过）"))
    print(" 不会碰：state.json / python_path.txt / 日志")
    print("")

    writers = running_writers()
    if writers and not stop_first:
        print("⚠ 检测到可能正在使用凭据的实例：%s" % "、".join(writers))
        print("  建议先停掉它们（加 --stop-first 由本命令代劳），否则清完可能被写回。")
        print("")

    if not assume_yes:
        answer, err = _ask_purge_confirm()
        if err:
            print("已取消（%s）：**一个文件都没动**。要非交互清除请加 --yes。" % err)
            return RC_SKIPPED
        if answer != "PURGE":
            print("确认字面量不是 PURGE（收到 %r），已取消：**一个文件都没动**。" % answer)
            return RC_SKIPPED

    if stop_first and writers:
        _stop_for_purge()

    res = purge_credentials(keep_events=keep_events, confirm=True)
    print("")
    print("结果：")
    print("   config.json           : %s" % ("已删除" if res["config_json"] else "未达成"))
    print("   config.json.bak       : %s" % ("已删除" if res["config_bak"] else "未达成"))
    print("   campus.db config 表   : %s（删了 %d 行）"
          % ("已清空" if res["db_config"] else "未达成", res["db_config_rows"]))
    print("   campus.db events 表   : %s"
          % (("已保留（现 %s 行）" % res["db_events"]) if keep_events
             else ("已清空（删了 %d 行）" % res["db_events_rows"])))
    print("   系统凭据库条目        : %s"
          % ("已删除" if res["wincred"] else "未达成"))
    if res["leftover"]:
        print("")
        print("✗ 没清干净，残留 %d 处：" % len(res["leftover"]))
        for item in res["leftover"]:
            print("   · %s" % item)
        return RC_FAILED
    print("")
    print("✓ 已彻底清除。要重新使用请再录一次账号：--set-password")
    return RC_OK
def cmd_api(argv):
    """`--api`：起 localhost HTTP 服务（Phase 4 新增）。

    **独立进程**，不进守望循环、不抢 `WATCH_MUTEX` ——
    所以它可以和正在跑的守望并存，两者互不干扰。

    `--api-port=N` 指定端口；不给就由内核自动分配（0 → 内核挑），
    启动后第一行日志就是实际地址，界面上直接读那一行即可。

    ⚠ 安全：只监听 `127.0.0.1`，且对浏览器发来的跨站请求做 `Origin` 校验。
       详见 `api/server.py` 的模块注释（四条硬性约束）。
    """
    port = 0
    for a in argv:
        if a.startswith("--api-port="):
            try:
                port = int(a.split("=", 1)[1])
            except (TypeError, ValueError):
                port = 0
    try:
        from api.server import API_PREFIX, serve_forever
    except Exception as e:                              # noqa: BLE001
        print("本地 API 模块导入失败：%r" % e)
        return RC_FAILED
    try:
        serve_forever(port=port)
    except OSError as e:
        print("本地 API 启动失败：%s" % e)
        return RC_FAILED
    return RC_OK


def _start_embedded_api(argv):
    """守望进程用**后台线程**承载同一个 localhost API（2026-10-05 启动链修复）。

    ## 为什么修在启动链（方案 A），而不是让界面自己起后端

    安装.bat 注册的 ONLOGON 任务只跑 `--watch`，而 API 此前只有一个**手动**入口
    `--api` —— 于是"装好 → 登录 → 双击界面"这条主链路上**没有任何东西写过
    `data/api.json`**，界面永远 Backend unavailable（v1.0.0 真实发布缺陷，
    发布冒烟没抓到是因为它先手动起了 `--api` 再开界面，隐含了"后端已在跑"）。

    这里**复用** `api.server.serve_forever`（不新写 server、不加端点、仍只绑
    127.0.0.1、Origin 校验不变），只是换了个宿主进程：

    * **防重复**：`claim_discovery` 的既有判据 —— 发现文件指向的端口仍有人听
      → 拒绝并抛 OSError → 线程退出、守望照跑。绝不出现第二个 API。
    * **失败隔离**：API 出任何问题都不许拖垮守望（daemon 线程 + 全捕获）。
    * **单实例语义不变**：`--watch` 的互斥体/pid 双闸在 `do_watch` 里，被占时
      照旧 `RC_SKIPPED` 退出；随身的 API 是 daemon 线程，随进程一起消失。
    * `--no-api` 显式关闭（离线单测 / 受限环境）。
    """
    if "--no-api" in argv:
        return None
    port = 0
    for a in argv:
        if a.startswith("--api-port="):
            try:
                port = int(a.split("=", 1)[1])
            except (TypeError, ValueError):
                port = 0
    try:
        from api.server import serve_forever as _api_serve
    except Exception as e:                                  # noqa: BLE001
        log("本地 API 模块导入失败，守望继续（本进程不提供界面后端）：%r" % e)
        return None
    stop = threading.Event()

    def _run():
        try:
            _api_serve(port=port, stop_event=stop)
        except OSError as e:              # 已有实例在跑（claim_discovery 拒绝）等
            log("本地 API 未随守望启动：%s" % e)
        except Exception as e:            # noqa: BLE001 —— API 崩了不许拖垮守望
            log("本地 API 线程异常退出：%r" % e)

    threading.Thread(target=_run, name="embedded-api", daemon=True).start()
    return stop


def cmd_live_verify():
    """`--live-verify`：**认证主链路真实验收**（Phase 0 的 0.1）。

    ⚠⚠ 这个命令会**真的向门户提交一次认证**。它是"发布前验收"，
    不是日常体检（日常用 `selftest.py` / `--status`，那些都不提交）。

    为什么需要它：自 Phase 1 起本项目做过六次架构改造，**全部离线**，
    而认证主链路在当前代码下**一次都没真实验证过** —— 这是产品化最大风险。
    这条命令把"验过了"变成一件可重复执行、有证据留档的事。

    产物：`evidence/live-verify.json` + `.txt`（原子写，中途被杀不留半截）。
    退出码：0 全过 / 3 有环节失败 / 4 环境不满足（**没测 ≠ 测过**）。
    """
    try:
        from application.live_verify import run_live_verify
    except Exception as e:                              # noqa: BLE001
        print("真实验收模块导入失败：%r" % e)
        return RC_FAILED
    rc, _text, _steps = run_live_verify()
    return rc


def main(argv):
    # Phase 3：先把命令行参数绑成进程级配置覆盖层，再做任何别的事。
    # 放在最前面是因为它只读 argv、不碰磁盘；而 `sweep_stale_tmp` / `ensure_ready`
    # 之后就会开始按配置干活（守望间隔、库路径都从这里取值）。
    _S.apply_cli(argv)

    if "--help" in argv or "-h" in argv:
        print(USAGE)
        return RC_OK

    if "--version" in argv:
        # 只读的产品版本。**输出裸版本号**（单行、无前缀）—— 安装脚本按行取值
        # 与 `data\version.txt`（上次安装版本）比对，识别 same/upgrade/downgrade。
        print(PRODUCT_VERSION)
        return RC_OK

    if "--settings" in argv:
        # 只读的配置总览：五项的值 + 来源 + 覆盖方式。放在 ensure_ready 之前，
        # 免得只想看一眼配置却顺手建了库（`--settings` 不该有任何副作用）。
        return cmd_settings()

    if "--set-setting" in argv or "--unset-setting" in argv:
        # 配置的**非交互写入口**（Phase 3-B MI-1）。与 `--settings` 同理放在
        # ensure_ready() 之前：它只读 argv + 写 config.json（经 save_conf），
        # 不需要建库、更不需要起守望 —— "库坏了就改不了配置"是最不该有的耦合。
        return cmd_write_settings(argv)

    if "--migrate-credential-authority" in argv:
        # 凭据权威迁移（Phase 3-B MI-2 Commit A：**只迁移**，不删凭据库、不改读序）。
        # 同样放在 ensure_ready() 之前：它只读凭据库 + 读写 config.json。
        return cmd_migrate_credential_authority()

    if "--live-verify" in argv:
        # ⚠ 会真的提交一次认证。放在 ensure_ready 之前不可行 —— 它要落状态，
        #   所以走的是 run_live_verify 内部的 application 编排（那里自带自举）。
        return cmd_live_verify()

    # 顺手清掉上次崩溃/被强杀留在数据目录里的原子写临时文件（见 sweep_stale_tmp）。
    # 放在最前面：届时本次运行还没开始写盘，不会被自己的临时文件干扰。
    sweep_stale_tmp()

    # SQLite 状态库的一次性初始化（建库 + 建表 + 首次从 state.json 迁移）。
    # 显式放在这里而不是塞进 load_state()：读操作要保持无副作用
    # （否则"只读探测"会变成写者，见 sqlite_store.load_state_db 的注释）。
    # Phase 2：改由 repository.ensure_ready() 走唯一数据网关（原先是内联
    # `from database import sqlite_store` —— 上层直连存储模块的最后一处）。
    ensure_ready()

    if "--set-password" in argv:
        return cmd_set_password()

    if "--watch-stop" in argv:
        return cmd_watch_stop()

    if "--api" in argv:
        # 本地 HTTP API（Phase 4）。放在 ensure_ready() 之后 —— API 启动后
        # 第一个请求多半就是 /api/status，那条路要读状态库，库得先建好。
        return cmd_api(argv)

    if "--purge-credentials" in argv:
        # 彻底清除已保存的账号密码（P0-1）。放在 load_conf() 之前：没配置时也要能跑。
        return cmd_purge_credentials(argv)

    if "--watch" in argv:
        # Phase 3：间隔改由配置中枢裁决（--interval=N 已由 apply_cli 收进覆盖层，
        # 这里再取一次就同时涵盖了 环境变量 / config.json 两层）。
        # ⚠ 保持与改造前**逐字相同**的语义：解析失败静默忽略、回落到 5（默认层），
        #   而不是报错退出 —— `--interval=abc` 不该让守望起不来。
        #   `get_setting` 内部对非法值也是降级+警告，不会抛。
        interval = _S.get_setting("watch.interval")
        # 双保险：中枢已保证 ≥1，这里再夹一次以防将来有人改了校验规则。
        try:
            interval = max(int(interval), 1)
        except (TypeError, ValueError):
            interval = WATCH_INTERVAL
        # 2026-10-05 启动链修复：守望进程**同时承载 localhost API**（方案 A）。
        # 在此之前没有任何东西在生产形态里启动 API —— 界面永远 Backend
        # unavailable（详见 _start_embedded_api 的 docstring）。
        _start_embedded_api(argv)
        return do_watch(interval)

    conf = load_conf()
    force = "--force" in argv
    src = conf.get("source_ip") or None

    if "--is-configured" in argv:
        u, p = get_credentials(conf)
        # D1：已配置=RC_OK、未配置=RC_NO_CREDENTIAL
        # （README / 安装.bat 按这个约定判定"要不要引导用户录账号"）
        return RC_OK if (u and p) else RC_NO_CREDENTIAL

    if "--dump-portal" in argv:
        base, params = resolve_portal(src)
        print("portal_base =", base)
        print("params      =", json.dumps(params, ensure_ascii=False))
        print("local_ip    =", local_ip())
        return RC_OK

    if "--net-health" in argv:
        # **只读**网络健康诊断（WiFi 状态 / SSID / IP / DNS / HTTPS 五项）：
        # 只探测、不提交、不改 state —— 零风险，随时可跑，用来核对"守望看到的
        # 网络到底什么样"。放在 check_online 之前，免得白探一次。
        health = diagnose()
        mark = {True: "通", False: "不通", None: "未测"}
        print("=" * 56)
        print(" 网络健康诊断（五项）")
        print("=" * 56)
        print("  WiFi 状态 : %s" % health.wifi_state)
        print("  SSID      : %s" % (health.ssid or "读不到"))
        print("  IP        : %s" % (health.ip or "无"))
        print("  DNS       : %s" % mark.get(health.dns_ok, "未测"))
        print("  HTTPS     : %s" % mark.get(health.https_ok, "未测"))
        print("  " + "-" * 52)
        print("  结论      : %s" % HEALTH_TEXT.get(health.verdict, health.verdict))
        if health.detail:
            print("  细节      : %s" % health.detail)
        # 0=公网可达 / 2=不可达（与 --check 同一套退出码口径）
        return RC_OK if health.verdict == HEALTH_ONLINE else RC_OFFLINE

    if "--status" in argv:
        # **运行状态汇总**：网络（WiFi/SSID/IP/网关）· 认证（门户状态/最近登录/OCR状态）·
        # 服务（Watch/数据库/开机自启）三组十项，一条命令看全。
        # `--no-probe` 走浅探测（不发网络请求、不起 netsh/PowerShell）——
        # 界面首屏与"只想看一眼本地状态"的场景用得上。
        # 退出码：0 = 基础就绪 / 3 = 有异常项（守望没跑 / 库坏了 / 没配自启 / OCR 不可用），
        # 与 `--check` 的 0/2 分开：那条问的是"网通不通"，这条问的是"这套东西是不是在正常工作"。
        # 放在 check_online 之前：深探测自己会诊断，不必先白探一次。
        from cli import status as status_mod
        deep = "--no-probe" not in argv
        report = status_mod.collect_status(deep=deep, source_ip=src)
        print(status_mod.render_status_text(report))
        bad = status_mod.status_health(report)
        if bad:
            print("")
            print("异常项（%d）：" % len(bad))
            for item in bad:
                print("  · %s" % item)
            return RC_FAILED
        return RC_OK

    if "--check" in argv:
        online_before, _portal_before = check_online(src)
        print("网络状态：%s" % ("已联网" if online_before else "未联网（需要认证）"))
        # D2：0=已联网 / 2=未联网（readonly_probe 与 安装.bat 只认这两种）
        return RC_OK if online_before else RC_OFFLINE

    # ---- 默认路径：确保在线（2026-10-02 Phase 1 起编排住在 application 层）----
    # 原登录段（校园护栏 → 凭据 → 等网络就绪 → 提交 → 收尾）已逐字迁往
    # application/login_manager.py::ensure_login；守望 worker 与未来的 serve/UI
    # 与本入口共用同一编排，CLI 只剩"参数解析 + 转调"。
    return ensure_login(conf, force=force, src=src)
def _cli():
    """`__main__` 的收尾壳：把"进程退出码"集中在一处，顺带让它可被离线单测。

    D9：以前这里兜底 `sys.exit(1)`，与 `RC_NO_CREDENTIAL(1)`（"没配账号密码"）
    **同值不同义** —— 用户看到 1 会去重新录密码，而真实情况是脚本崩了
    （只有 autologin.log 里有 traceback，没人会去看）。现在崩溃统一算
    `RC_FAILED(3)`（"未完成"），与 RC_TEXT / README / 界面同一张表。
    Ctrl+C 保留 130（POSIX 惯例，不是本项目的退出码表，故单独注释）。
    """
    try:
        return main(sys.argv[1:])
    except KeyboardInterrupt:
        return 130                    # SIGINT 惯例，见上（不属于 RC_* 表）
    except Exception:
        # pythonw.exe 没有控制台，异常必须落到日志里，否则是“静默失败”
        import traceback
        log("运行异常：\n%s" % traceback.format_exc())
        return RC_FAILED
if __name__ == "__main__":
    sys.exit(_cli())
