# -*- coding: utf-8 -*-
"""统一配置系统（Phase 3）离线验收。

分八组：

  T1 四级优先级   ①CLI > ②环境变量 > ③config.json > ④默认值，**逐键**逐层验证。
                 还要验证"高层非法时降级到低层"（而不是崩、也不是整条链作废）。
  T2 取值/来源一致 `get()` 与 `source()` 必须说同一件事 —— 两者分家就会有一天
                 "值来自 A、来源写着 B"，排查时比没有还糟。
  T3 归一与容错   int/bool/level/path 四种类型的边界；config.json 坏掉 / 缺
                 settings 节 / 写成扁平或嵌套两种形状，都必须被正确处理。
  T4 **打桩兼容** 验收沙箱靠 `A.WATCH_INTERVAL = x` 改参数。配置中枢**绝不能**
                 在 import 期把默认值固化成自己的字面量 —— 否则全仓几十个用例
                 静默失效（测的是默认值，测不到被改过的值）。这组专门钉死它。
  T5 各层已迁移   portal.url / watch.interval / log.level / database.path /
                 service.enabled 五项**真的接上了**（改配置 → 行为跟着变）。
  T6 CLI 与契约   `--settings` 打印值 + 来源；`ui/contract.py` 的键名与
                 级别词表与实现逐值一致（设置页照契约写就不会缺项）。
  T7 副作用零     只读操作（get/source/explain）不建库、不写文件；非法值
                 **绝不抛异常**（配错不能害得校园网登不上）。
  T8 写通道       Phase 3-B MI-1：`--set-setting key=value` / `--unset-setting key`
                 是五项受管配置的**唯一非交互写入口**。按 A..F 六条验收
                 （合法 set / 合法 unset / 非法键 / 凭据键 / 写后 load_conf 可读 /
                 失败不破坏 config），外加归一化、嵌套清源、幂等、全有或全无。

全程离线、只写系统临时目录，不碰生产 `data/`。

用法：.venv\\Scripts\\python.exe -B tests\\harness\\settings_unit.py
"""
import io
import json
import os
import shutil
import sys
import tempfile

HARNESS = os.path.dirname(os.path.abspath(__file__))
PROD = os.path.dirname(os.path.dirname(HARNESS))
sys.path.insert(0, HARNESS)
sys.path.insert(0, os.path.join(PROD, "src"))

import sandbox_util as SB          # noqa: E402
from core import constants as C     # noqa: E402
from core import settings as S      # noqa: E402

CASES = []


def case(cid, title, ok, detail=""):
    CASES.append({"id": cid, "title": title, "ok": bool(ok), "detail": detail})
    print("[%s] %-6s %s\n        -> %s" % ("PASS" if ok else "FAIL", cid, title, detail))


KEYS = S.SETTINGS_KEYS


def main():
    tmp = tempfile.mkdtemp(prefix="calogin-settings-")
    try:
        return _run(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _run(tmp):
    conf_path = os.path.join(tmp, "config.json")

    def mkconf(obj):
        with open(conf_path, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False)

    def S_(argv=(), env=None):
        """造一个只读这份临时 config.json 的实例（隔离掉生产配置）。"""
        return S.Settings(argv=argv, env={} if env is None else env, conf_path=conf_path)

    # ================= T1 四级优先级 =================
    # ① CLI 最高
    inst = S_(argv=["--interval=8", "--portal-url=http://cli.test",
                    "--log-level=debug", "--database-path=cli.db",
                    "--service=0"], env={})
    case("T1.1", "① CLI 覆盖：五项全中", inst.snapshot() == {
        "portal.url": "http://cli.test", "watch.interval": 8, "log.level": "debug",
        "database.path": "cli.db", "service.enabled": False},
        "%s" % inst.snapshot())
    case("T1.2", "① CLI 覆盖时 source 全是 cli",
         all(r["source"] == "cli" for r in inst.explain()),
         str([r["source"] for r in inst.explain()]))

    # ② 环境变量压过 ③ config.json
    mkconf({"settings": {"watch": {"interval": 30}, "log": {"level": "warn"}}})
    inst = S_(env={"CAMPUS_WATCH_INTERVAL": "20", "CAMPUS_LOG_LEVEL": "error"})
    case("T1.3", "② 环境变量压过 ③ config.json",
         inst.get("watch.interval") == 20 and inst.get("log.level") == "error"
         and inst.source("watch.interval") == "env",
         "interval=%s(%s) level=%s(%s)"
         % (inst.get("watch.interval"), inst.source("watch.interval"),
            inst.get("log.level"), inst.source("log.level")))

    # ③ config.json 压过 ④ 默认值
    inst = S_(env={})
    case("T1.4", "③ config.json 压过 ④ 默认值",
         inst.get("watch.interval") == 30 and inst.source("watch.interval") == "config",
         "interval=%s(%s)" % (inst.get("watch.interval"),
                              inst.source("watch.interval")))

    # ④ 都没有 → 默认值
    mkconf({})
    inst = S_(env={})
    case("T1.5", "④ 四层皆无 → 回落默认值（与 constants 逐项相等）",
         inst.get("portal.url") == C.PORTAL_BASE
         and inst.get("watch.interval") == C.WATCH_INTERVAL
         and inst.get("log.level") == C.LOG_LEVEL
         and inst.get("service.enabled") == C.SERVICE_ENABLED
         and inst.get("database.path") == ""
         and all(r["source"] == "default" for r in inst.explain()),
         "portal=%s interval=%s level=%s db=%r svc=%s"
         % (inst.get("portal.url"), inst.get("watch.interval"),
            inst.get("log.level"), inst.get("database.path"),
            inst.get("service.enabled")))

    # 扁平写法与嵌套写法等价
    mkconf({"settings": {"watch.interval": 44, "log.level": "warn"}})
    flat = S_(env={})
    mkconf({"settings": {"watch": {"interval": 44}, "log": {"level": "warn"}}})
    nested = S_(env={})
    case("T1.6", "config.json 扁平写法与嵌套写法结果一致",
         flat.snapshot() == nested.snapshot(),
         "flat=%s / nested=%s" % (flat.snapshot()["watch.interval"],
                                  nested.snapshot()["watch.interval"]))

    # 高层非法 → 降级到低层，且**只降这一层**（不是整条链作废）
    mkconf({"settings": {"watch": {"interval": 30}}})
    inst = S_(argv=["--interval=abc"], env={"CAMPUS_WATCH_INTERVAL": "20"})
    case("T1.7", "① 非法时降级到 ②，② 的值仍然生效",
         inst.get("watch.interval") == 20 and inst.source("watch.interval") == "env",
         "got=%s(%s)" % (inst.get("watch.interval"), inst.source("watch.interval")))
    inst = S_(argv=["--interval=abc"], env={"CAMPUS_WATCH_INTERVAL": "0"})
    case("T1.8", "① ② 都非法 → 落到 ③ config.json",
         inst.get("watch.interval") == 30 and inst.source("watch.interval") == "config",
         "got=%s(%s) warns=%d"
         % (inst.get("watch.interval"), inst.source("watch.interval"),
            len(inst.warnings())))
    case("T1.9", "降级会留下可读的 warning（--settings 能列出来）",
         any("不是整数" in w for w in inst.warnings())
         and any("小于最小值" in w for w in inst.warnings()),
         "; ".join(inst.warnings()))

    # ================= T2 get 与 source 必须一致 =================
    inst = S_(argv=["--portal-url=http://x.test"], env={"CAMPUS_LOG_LEVEL": "warn"})
    mkconf({"settings": {"watch": {"interval": 9}}})
    inst2 = S_(argv=["--portal-url=http://x.test"], env={"CAMPUS_LOG_LEVEL": "warn"})
    rows = {r["key"]: r for r in inst2.explain()}
    # 用"改配置 → 值与来源一起变"来证明两者同源：每种来源各造一个实例，
    # 断言 (值, 来源) 这个**二元组**整体正确 —— 只对其中一个就可能放过"分家"。
    same, detail = True, []
    for src, want, a, e, conf in (
            ("cli", 3, ["--interval=3"], {}, {"settings": {"watch": {"interval": 99}}}),
            ("env", 3, [], {"CAMPUS_WATCH_INTERVAL": "3"},
             {"settings": {"watch": {"interval": 99}}}),
            ("config", 3, [], {}, {"settings": {"watch": {"interval": 3}}}),
            ("default", C.WATCH_INTERVAL, [], {}, {})):
        mkconf(conf)
        i2 = S_(argv=a, env=e)
        got_v, got_s = i2.get("watch.interval"), i2.source("watch.interval")
        if (got_v, got_s) != (want, src):
            same = False
            detail.append("%s→值%s/来源%s（期望 %s/%s）"
                          % (src, got_v, got_s, want, src))
    case("T2.1", "get() 与 source() 始终同源（四种来源各验一遍）", same,
         "；".join(detail) or "cli/env/config/default 四种来源均一致")
    case("T2.2", "explain() 每项字段齐（key/value/source/flag/env/default_from/doc）",
         all(set(rows) and all(f in r for f in
                               ("key", "value", "source", "flag", "env",
                                "default_from", "doc"))
             for r in rows.values()),
         "字段=%s" % sorted(rows["watch.interval"]))
    case("T2.3", "snapshot() 的键集合与 SETTINGS_KEYS 一致",
         set(inst2.snapshot()) == set(KEYS), str(list(inst2.snapshot())))
    try:
        inst2.get("no.such.key")
        case("T2.4", "问一个未受管的键要明确报错（而不是静默返回 None）", False, "没抛")
    except KeyError as e:
        case("T2.4", "问一个未受管的键要明确报错（而不是静默返回 None）", True, repr(e)[:80])

    # ================= T3 归一与容错 =================
    inst = S_(argv=["--interval=8.0"], env={})
    case("T3.1", "int 归一：'8.0' / ' 8 ' 都认", inst.get("watch.interval") == 8,
         "got=%r" % inst.get("watch.interval"))
    for bad in ("0", "-3", "abc", "", "1e"):
        inst = S_(argv=["--interval=%s" % bad], env={})
        if inst.get("watch.interval") != C.WATCH_INTERVAL:
            case("T3.2", "int 非法值 %r 必须降级到默认" % bad, False,
                 "got=%r" % inst.get("watch.interval"))
            break
    else:
        case("T3.2", "int 非法值（0/-3/abc/空串/1e）一律降级到默认", True, "5 个用例全过")
    for yes in ("1", "true", "YES", "on", "y", "是", "启用"):
        if S_(argv=["--service=%s" % yes], env={}).get("service.enabled") is not True:
            case("T3.3", "bool 真值写法 %r" % yes, False, "没认成 True")
            break
    else:
        case("T3.3", "bool 真值写法（1/true/YES/on/y/是/启用）全认", True, "7 个全过")
    for no in ("0", "false", "NO", "off", "n", "否", "禁用"):
        if S_(argv=["--service=%s" % no], env={}).get("service.enabled") is not False:
            case("T3.4", "bool 假值写法 %r" % no, False, "没认成 False")
            break
    else:
        case("T3.4", "bool 假值写法（0/false/NO/off/n/否/禁用）全认", True, "7 个全过")
    inst = S_(argv=["--log-level=WARN"], env={})
    case("T3.5", "level 大小写不敏感（WARN → warn）",
         inst.get("log.level") == "warn", "got=%r" % inst.get("log.level"))
    inst = S_(argv=["--log-level=loud"], env={})
    case("T3.6", "level 非法值降级到默认 info（不崩）",
         inst.get("log.level") == C.LOG_LEVEL, "got=%r" % inst.get("log.level"))
    inst = S_(argv=["--portal-url=  http://pad.test  "], env={})
    case("T3.7", "str 自动去首尾空白（配置里手写常带空格）",
         inst.get("portal.url") == "http://pad.test",
         "got=%r" % inst.get("portal.url"))

    # config.json 坏掉 / 形状不对 —— 一律当"没配"，绝不影响认证
    with open(conf_path, "w", encoding="utf-8") as fh:
        fh.write("{ this is not json")
    inst = S_(env={})
    case("T3.8", "config.json 是坏 JSON → 当没配，用默认值（不抛）",
         inst.get("watch.interval") == C.WATCH_INTERVAL, "got=%r" % inst.get("watch.interval"))
    mkconf({"settings": "not-a-dict"})
    inst = S_(env={})
    case("T3.9", "settings 节不是 dict → 当没配（不抛）",
         inst.get("watch.interval") == C.WATCH_INTERVAL, "got=%r" % inst.get("watch.interval"))
    mkconf({"settings": {"watch": "not-a-dict"}})
    inst = S_(env={})
    case("T3.10", "settings.watch 不是 dict → 跳过这一项（不抛）",
         inst.get("watch.interval") == C.WATCH_INTERVAL, "got=%r" % inst.get("watch.interval"))
    os.remove(conf_path)
    inst = S_(env={})
    case("T3.11", "config.json 不存在 → 当没配（不抛）",
         inst.get("watch.interval") == C.WATCH_INTERVAL, "got=%r" % inst.get("watch.interval"))

    # ================= T4 打桩兼容（Phase 3 最大的坑）=================
    # sandbox_util 靠 `A.WATCH_INTERVAL = 0` 改参数。配置中枢若在 import 期
    # 把默认值抄成自己的字面量，全仓几十个验收用例会**静默**失效。
    saved_wi, saved_pb, saved_ll = C.WATCH_INTERVAL, C.PORTAL_BASE, C.LOG_LEVEL
    try:
        C.WATCH_INTERVAL = 77
        C.PORTAL_BASE = "http://stubbed.test"
        C.LOG_LEVEL = "error"
        mkconf({})
        inst = S_(env={})
        case("T4.1", "改了 constants.WATCH_INTERVAL 之后默认值立刻跟着变（77）",
             inst.get("watch.interval") == 77, "got=%r" % inst.get("watch.interval"))
        case("T4.2", "改了 constants.PORTAL_BASE 之后 portal.url 跟着变",
             inst.get("portal.url") == "http://stubbed.test",
             "got=%r" % inst.get("portal.url"))
        case("T4.3", "改了 constants.LOG_LEVEL 之后 log.level 跟着变",
             inst.get("log.level") == "error", "got=%r" % inst.get("log.level"))
        # 高层覆盖仍要压过被改过的默认值
        case("T4.4", "被改过的默认值不会反咬高层覆盖（CLI 仍然赢）",
             S_(argv=["--interval=9"], env={}).get("watch.interval") == 9, "")
    finally:
        C.WATCH_INTERVAL, C.PORTAL_BASE, C.LOG_LEVEL = saved_wi, saved_pb, saved_ll

    # ================= T5 各层已迁移 =================
    A = SB.prepare()
    try:
        A = SB.load()
        # ⚠ 沙箱 load() 会把本项目模块从 sys.modules 整族清掉再从副本重导，
        #   所以**沙箱代码读的是沙箱那份 core.settings**，不是本文件顶部 import
        #   的生产那份。往单例注入覆盖层必须用沙箱那份，否则注入到了一个
        #   "没有任何生产代码会读的对象"上，测试会假绿。
        SAND = sys.modules["core.settings"]

        # -- portal.url：改配置 → resolve_portal 兜底地址跟着变
        SAND._instance().bind_argv([])               # 清掉可能残留的进程级 CLI 层
        base, _p = A.resolve_portal(probe=(False, None))
        case("T5.1", "portal.url 未配时 resolve_portal 兜底 = 默认值（与旧行为一致）",
             base == A.PORTAL_BASE, "base=%s PORTAL_BASE=%s" % (base, A.PORTAL_BASE))
        A.PORTAL_BASE = "http://stale.test"          # 模拟"改了常量"
        base, _p = A.resolve_portal(probe=(False, None))
        case("T5.2", "portal.url 走调用时解析：常量一改，兜底地址立刻跟着变",
             base == "http://stale.test", "base=%s" % base)
        A.PORTAL_BASE = C.PORTAL_BASE
        SAND._instance().bind_argv(["--portal-url=http://via-settings.test"])
        base, _p = A.resolve_portal(probe=(False, None))
        case("T5.3", "portal.url 可经配置链改（--portal-url 生效）",
             base == "http://via-settings.test", "base=%s" % base)
        SAND._instance().bind_argv([])

        # -- watch.interval：--interval=N 仍然生效（CLI 行为不得变）
        seen = {}

        def _fake_watch(iv=None, *a, **k):
            seen["iv"] = iv          # 每次都覆盖（setdefault 会保留首次值，测不出第二次）
            return 0

        A.do_watch = _fake_watch
        A.main(["--watch", "--interval=13"])
        case("T5.4", "watch.interval：`--watch --interval=13` 仍把 13 传下去（CLI 行为不变）",
             seen.get("iv") == 13, "do_watch(%r)" % seen.get("iv"))
        A.main(["--watch"])
        case("T5.5", "watch.interval：不给 --interval 时用默认值",
             seen.get("iv") == C.WATCH_INTERVAL, "do_watch(%r)" % seen.get("iv"))
        A.main(["--watch", "--interval=abc"])
        case("T5.6", "watch.interval：`--interval=abc` 静默回落默认值（不报错退出）",
             seen.get("iv") == C.WATCH_INTERVAL, "do_watch(%r)" % seen.get("iv"))
        A.main(["--watch", "--interval=0"])
        case("T5.7", "watch.interval：`--interval=0` 夹到最小值语义（回落默认）",
             seen.get("iv") == C.WATCH_INTERVAL, "do_watch(%r)" % seen.get("iv"))
        A.main(["--watch", "--interval=3.9"])
        case("T5.7b", "watch.interval：`--interval=3.9` 归一为 3（int 语义）",
             seen.get("iv") == 3, "do_watch(%r)" % seen.get("iv"))

        # -- log.level：debug 默认被丢弃，info 照旧；调成 debug 后 debug 才落盘
        # 走 `svc_log`（服务日志）而不是 `log`：沙箱的 `A.log` 被换成了静默桩
        # （quiet_log，见 sandbox_util），从那儿读文件会读到桩写出的内容。
        # 两路日志的级别过滤是**同一个** `log.level`，验哪一路都成立。
        A.LOG_LEVEL = "info"
        svc_path = os.path.join(A.BASE_DIR, "service.log")

        def svc_text():
            try:
                with open(svc_path, encoding="utf-8") as fh:
                    return fh.read()
            except OSError:
                return ""

        n0 = svc_text().count("\n")
        A.svc_log("__T5_probe_info__", echo=False)
        n1 = svc_text().count("\n")
        A.svc_log("__T5_probe_debug__", echo=False, level="debug")
        n2 = svc_text().count("\n")
        case("T5.8", "log.level=info 时 info 落盘、debug 被丢弃（只 +1 行不 +2）",
             n1 == n0 + 1 and n2 == n1, "%d → %d → %d 行" % (n0, n1, n2))
        A.LOG_LEVEL = "debug"
        A.svc_log("__T5_probe_debug2__", echo=False, level="debug")
        case("T5.9", "log.level=debug 时 debug 消息才落盘",
             "__T5_probe_debug2__" in svc_text(), "")
        A.LOG_LEVEL = "error"
        n0 = SB.read_log(A).count("\n")
        A.svc_log("__T5_probe_info2__", echo=False)
        case("T5.10", "log.level=error 时 info 消息被丢弃",
             SB.read_log(A).count("\n") == n0, "")
        A.LOG_LEVEL = "info"

        # -- database.path：没配时路径逐字不变；配了才改（注入进程级覆盖层）
        from database import sqlite_store as SQ
        case("T5.11", "database.path 未配时 db_path 与旧逻辑逐字相同",
             SQ.db_path() == os.path.join(SQ._C.BASE_DIR, SQ.DB_NAME), SQ.db_path())
        SAND._instance().bind_argv(["--database-path=custom.db"])
        case("T5.12", "database.path 配了相对名 → 按 BASE_DIR 解析（不跑偏到盘符根）",
             SQ.db_path() == os.path.join(SQ._C.BASE_DIR, "custom.db"), SQ.db_path())
        abs_db = os.path.join(A.BASE_DIR, "abs.db")
        SAND._instance().bind_argv(["--database-path=%s" % abs_db])
        case("T5.13", "database.path 配了绝对路径 → 直接采用",
             SQ.db_path() == abs_db, SQ.db_path())
        SAND._instance().bind_argv([])
        # -- service.enabled：关掉后拒绝安装，且说清配置来源
        # 注入方式：改**进程级单例的覆盖层**（模拟"配了 service.enabled=0"），
        # 而不是给 A.service_enabled 打桩 —— 后者要求 servicectl 走模块级
        # `from core.settings import service_enabled`，那会踩 Phase 2 那个
        # "绑定函数对象导致桩穿透不了"的坑（消费侧已统一改成 `_S.xxx()`）。
        from service import servicectl as SC
        try:
            SAND._instance().bind_argv(["--service=0"])
            ok, msg = SC.install()
            case("T5.14", "service.enabled=False 时拒绝安装服务并说明配置来源",
                 ok is False and "service.enabled=0" in msg,
                 msg.splitlines()[0] if msg else "(空消息)")
            # 放行侧：只验证"确实越过了这道闸"，**不许越到 SCM**。
            # 用 is_admin 打桩返回 False —— install() 的下一道关就是权限，
            # 它会立刻返回，既能证明闸门放行了，又不会有任何副作用
            # （真去建服务会动 SCM，沙箱里既没 exe 也没必要）。
            saved_admin = SC.is_admin
            try:
                SC.is_admin = lambda: False
                SAND._instance().bind_argv(["--service=1"])
                ok2, msg2 = SC.install()
                case("T5.15", "service.enabled=True 时越过这道闸（失败原因换成权限）",
                     ok2 is False and "service.enabled=0" not in msg2
                     and "管理员" in msg2,
                     msg2.splitlines()[0] if msg2 else "(空消息)")
            finally:
                SC.is_admin = saved_admin
        finally:
            SAND._instance().bind_argv([])
        A.main(["--watch"])          # 让 CLI 覆盖层复位
    finally:
        SB.cleanup()

    # ================= T6 CLI 与契约 =================
    from ui import contract as CT
    case("T6.1", "契约 SETTINGS_KEYS 与实现逐值一致",
         tuple(CT.SETTINGS_KEYS) == tuple(S.SETTINGS_KEYS),
         "%s vs %s" % (CT.SETTINGS_KEYS, S.SETTINGS_KEYS))
    case("T6.2", "契约 LOG_LEVELS 与实现逐值一致",
         tuple(CT.LOG_LEVELS) == tuple(S.LOG_LEVELS),
         "%s vs %s" % (CT.LOG_LEVELS, S.LOG_LEVELS))
    case("T6.3", "契约 SETTINGS_SOURCES 覆盖四级且顺序正确",
         tuple(CT.SETTINGS_SOURCES) == ("cli", "env", "config", "default"),
         str(CT.SETTINGS_SOURCES))
    case("T6.4", "契约 SETTINGS_FIELDS 与 explain() 实际字段一致",
         tuple(CT.SETTINGS_FIELDS) == tuple(sorted(S.Settings(env={}).explain()[0]))
         or set(CT.SETTINGS_FIELDS) == set(S.Settings(env={}).explain()[0]),
         str(CT.SETTINGS_FIELDS))
    # --settings 必须真的打印值 + 来源，且零副作用（不建库）
    A2 = SB.prepare()
    try:
        A2 = SB.load()
        rc = A2.main(["--settings"])
        case("T6.5", "`--settings` 退出码 0", rc == 0, "rc=%s" % rc)
        case("T6.6", "`--settings` 不把配置键写进 config.json（只读）",
             "settings" not in open(A2.CONF_PATH, encoding="utf-8").read(), "")
    finally:
        SB.cleanup()

    # ================= T7 副作用与不抛 =================
    guard = SB.prod_guard()
    os.environ.pop("CAMPUS_WATCH_INTERVAL", None)
    S._instance().bind_argv(["--interval=abc", "--log-level=nope",
                             "--service=maybe", "--database-path=",
                             "--portal-url="])
    try:
        S.get_setting("watch.interval")
        S.settings_explain()
        S.get_setting("service.enabled")
        case("T7.1", "五项全配成非法值时取值不抛异常（配错不能害得登不上网）", True, "")
    except Exception as e:                                      # noqa: BLE001
        case("T7.1", "五项全配成非法值时取值不抛异常（配错不能害得登不上网）", False,
             repr(e)[:120])
    after, diffs = SB.assert_prod_untouched(guard)
    owned, unexplained = SB.classify_prod_diffs(diffs)
    case("T7.2", "只读取配置全程未写生产文件",
         not unexplained, "守望自有=%s 未解释=%s" % (owned or "无", unexplained or "无"))
    S._instance().refresh().bind_argv([])

    # ================= T8 MI-1 非交互配置写通道 =================
    # `--set-setting key=value` / `--unset-setting key`（Phase 3-B MI-1）走
    # `load_conf() → 改 settings 节 → save_conf()`，只认五项受管键，凭据类键点名拒绝。
    A3 = SB.prepare()
    try:
        A3 = SB.load()
        SAND3 = sys.modules["core.settings"]
        CAND3 = sys.modules["core.constants"]
        # 来源断言必须与本机环境变量无关：把进程级单例换成"无环境层"的实例
        # （本机若设过 CAMPUS_WATCH_INTERVAL，source() 会是 env → 用例假红）。
        SAND3.SETTINGS = SAND3.Settings(argv=[], env={})
        conf3 = A3.CONF_PATH

        def _raw3():
            with open(conf3, "rb") as fh:
                return fh.read()

        def _conf3():
            return json.loads(_raw3().decode("utf-8"))

        def _sec3():
            s = _conf3().get("settings")
            return s if isinstance(s, dict) else {}

        def _val3(key):
            return SAND3._instance().get(key)

        def _src3(key):
            return SAND3._instance().source(key)

        def _cap(argv):
            """跑一条命令并**捕获它的输出** —— 用于判定"拒绝的理由"。

            只断言 rc≠0 是不够的：凭据类键就算不点名拒绝，也会被 `SETTINGS_KEYS`
            白名单挡下（结果一样是 rc≠0）。要证明"点名拒绝这条路真的在工作"，
            必须看它给出的**理由**是哪一条。
            """
            buf, old = io.StringIO(), sys.stdout
            sys.stdout = buf
            try:
                rc = A3.main(argv)
            finally:
                sys.stdout = old
            return rc, buf.getvalue()

        CRED_KEYS = ("username", "password", "password_dpapi",
                     "password_dpapi_machine", "source_ip")
        creds0 = {k: _conf3().get(k) for k in CRED_KEYS}

        # -- A：set 一个合法键；E：写后 load_conf 可读、来源变 config --
        rc = A3.main(["--set-setting", "watch.interval=8"])
        case("T8.1", "A：`--set-setting watch.interval=8` → rc=0、settings 节写入 int 8，"
                     "且**凭据类键一字未动**",
             rc == 0 and _sec3().get("watch.interval") == 8
             and {k: _conf3().get(k) for k in CRED_KEYS} == creds0,
             "rc=%s settings=%s" % (rc, _sec3()))
        case("T8.2", "E：写入后 `load_conf()` 读得到，`--settings` 的来源变 config.json",
             (A3.load_conf().get("settings") or {}).get("watch.interval") == 8
             and _val3("watch.interval") == 8 and _src3("watch.interval") == "config",
             "load_conf=%s 值=%s 来源=%s"
             % ((A3.load_conf().get("settings") or {}), _val3("watch.interval"),
                _src3("watch.interval")))

        # -- B：unset 一个合法键（回落默认层）--
        rc = A3.main(["--unset-setting", "watch.interval"])
        case("T8.3", "B：`--unset-setting watch.interval` → rc=0、该键消失、来源回默认值",
             rc == 0 and "watch.interval" not in _sec3()
             and _val3("watch.interval") == C.WATCH_INTERVAL
             and _src3("watch.interval") == "default",
             "rc=%s settings=%s 值=%s 来源=%s"
             % (rc, _sec3(), _val3("watch.interval"), _src3("watch.interval")))

        # -- C：未受管的键被拒（且不落盘），理由必须是"未受管" --
        raw0 = _raw3()
        rc, out_c = _cap(["--set-setting", "nope.key=1"])
        case("T8.4", "C：未受管的键（nope.key）→ rc=3（RC_FAILED）、理由说「未受管」、"
                     "config.json 逐字节未变",
             rc == 3 and _raw3() == raw0 and "未受管" in out_c,
             "rc=%s 未变=%s 理由含'未受管'=%s" % (rc, _raw3() == raw0, "未受管" in out_c))

        # -- D：凭据类键一律拒绝（set 与 unset 两条路都试），且理由必须是"凭据" --
        # ⚠ 只断言 rc≠0 是**不够**的：白名单本来也会挡下它们。要证明"点名拒绝"这条
        #   专门的分支在工作，必须看理由 —— 否则把点名拒绝删掉，用例照样绿（实测过）。
        bad_keys = []
        for ck in CRED_KEYS:
            r1, o1 = _cap(["--set-setting", "%s=XXX" % ck])
            r2, o2 = _cap(["--unset-setting", ck])
            why1 = "凭据" in o1 and "--set-password" in o1
            why2 = "凭据" in o2
            if r1 != 3 or r2 != 3 or not why1 or not why2 or _raw3() != raw0:
                bad_keys.append("%s(set rc=%s why=%s / unset rc=%s why=%s)"
                                % (ck, r1, why1, r2, why2))
        case("T8.5", "D：五个凭据类键 set/unset 全部被拒（rc=3）、理由点名「凭据类键」"
                     "并指向 --set-password、文件逐字节未变",
             not bad_keys, "异常项=%s" % (bad_keys or "无"))

        # -- F：失败不破坏 config（合法项 + 非法项混在一条命令里 → 全有或全无）--
        A3.save_conf({"username": "u-marker", "password_dpapi": "DP-MARKER",
                      "source_ip": "", "settings": {"log.level": "warn"}})
        raw1 = _raw3()
        creds1 = {k: _conf3().get(k) for k in CRED_KEYS}
        rc = A3.main(["--set-setting", "log.level=debug",
                      "--set-setting", "username=hacked"])
        case("T8.6", "F：一条命令里混入凭据键 → 整条拒绝（rc=3）、合法的 `log.level` "
                     "**也没被写**（全有或全无）、文件逐字节未变",
             rc == 3 and _raw3() == raw1 and _sec3().get("log.level") == "warn"
             and {k: _conf3().get(k) for k in CRED_KEYS} == creds1,
             "rc=%s 未变=%s settings=%s" % (rc, _raw3() == raw1, _sec3()))

        # -- 值校验复用读取侧判据（非法值一律拒绝、不落盘）--
        bad_vals = []
        for kv in ("log.level=loud", "watch.interval=0", "watch.interval=abc",
                   "service.enabled=maybe", "portal.url="):
            r = A3.main(["--set-setting", kv])
            if r == 0 or _raw3() != raw1:
                bad_vals.append("%s(rc=%s)" % (kv, r))
        case("T8.7", "非法值（级别不在 LOG_LEVELS / int<1 / 非数字 / bool 不认 / 空串）"
                     "全部拒绝且不落盘（判据与读取侧同一份）",
             not bad_vals, "异常项=%s" % (bad_vals or "无"))

        # -- 归一化：写入的就是读取侧认的类型/写法 --
        A3.main(["--set-setting", "service.enabled=1",
                 "--set-setting", "log.level=DEBUG",
                 "--set-setting", "database.path=x.db"])
        _s8 = _sec3()
        case("T8.8", "归一化：`service.enabled=1`→JSON true、`log.level=DEBUG`→\"debug\"、"
                     "`database.path` 原样",
             _s8.get("service.enabled") is True and _s8.get("log.level") == "debug"
             and _s8.get("database.path") == "x.db", "settings=%s" % _s8)
        case("T8.9", "多次写入后凭据类键仍逐字未变（username / password_dpapi / source_ip）",
             {k: _conf3().get(k) for k in CRED_KEYS} == creds1,
             "%s → %s" % (creds1, {k: _conf3().get(k) for k in CRED_KEYS}))

        # -- 嵌套写法必须被清掉（否则"写了但读到的是旧的"）--
        A3.save_conf({"username": "u-marker", "password_dpapi": "DP-MARKER",
                      "settings": {"watch": {"interval": 30}}})
        rc = A3.main(["--set-setting", "watch.interval=8"])
        case("T8.10", "预置嵌套写法 `{settings:{watch:{interval:30}}}`：set 后读到的必须是 8"
                      "（嵌套被清掉，不留双真源）",
             rc == 0 and _val3("watch.interval") == 8
             and not isinstance(_sec3().get("watch"), dict),
             "rc=%s 值=%s settings=%s" % (rc, _val3("watch.interval"), _sec3()))
        A3.save_conf({"username": "u-marker", "password_dpapi": "DP-MARKER",
                      "settings": {"watch": {"interval": 30}}})
        rc = A3.main(["--unset-setting", "watch.interval"])
        case("T8.11", "unset 同样能清嵌套写法（否则\"删了还在\"）→ 值回落默认层",
             rc == 0 and _val3("watch.interval") == C.WATCH_INTERVAL
             and not isinstance(_sec3().get("watch"), dict),
             "rc=%s 值=%s settings=%s" % (rc, _val3("watch.interval"), _sec3()))

        # -- 幂等 / 一次多项 / 参数形式错误 / 无新端点 / --help 可见 --
        A3.main(["--set-setting", "log.level=error"])
        _sec_a = dict(_sec3())
        A3.main(["--set-setting", "log.level=error"])
        case("T8.12", "幂等：同一条 set 连跑两次，settings 节内容不变",
             _sec3() == _sec_a, "首次=%s 再次=%s" % (_sec_a, _sec3()))

        A3.main(["--set-setting", "portal.url=http://a.test",
                 "--set-setting", "watch.interval=9"])
        rc = A3.main(["--set-setting", "log.level=debug",
                      "--unset-setting", "portal.url"])
        case("T8.13", "一次调用多项：set 与 unset 混合都生效",
             rc == 0 and _sec3().get("log.level") == "debug"
             and "portal.url" not in _sec3() and _sec3().get("watch.interval") == 9,
             "rc=%s settings=%s" % (rc, _sec3()))

        raw2 = _raw3()
        rc = A3.main(["--set-setting", "watch.interval"])
        case("T8.14", "`--set-setting` 缺 `=`（写成裸键）→ rc=3 且不落盘",
             rc == 3 and _raw3() == raw2, "rc=%s 未变=%s" % (rc, _raw3() == raw2))

        from api import router as _RT3
        _routes = {(r["method"], r["path"]) for r in _RT3.routes_view()}
        case("T8.15", "写通道不引入新端点：`POST /api/config` 仍不在路由表"
                      "（API 侧依然只有 GET）",
             ("POST", "/api/config") not in _routes, "路由数=%d" % len(_routes))

        case("T8.16", "`--help`（USAGE）里能看到 --set-setting 与 --unset-setting",
             "--set-setting" in (getattr(CAND3, "USAGE", "") or "")
             and "--unset-setting" in (getattr(CAND3, "USAGE", "") or ""), "")

        # -- 三处一致：config.json / --settings / GET /api/config 的 DTO --
        # （把"本机真实凭据"打成不存在：本组只关心配置项，不把真实凭据读进测试路径）
        sys.modules["database.config"].wincred.read_generic = lambda target: None
        from api.routes import config as _CFG3
        _dto = _CFG3.get_config()
        _item = [r for r in _dto["items"] if r["key"] == "watch.interval"][0]
        case("T8.17", "三处一致：config.json、`--settings`、`GET /api/config` 的 DTO "
                      "都显示刚写入的值（9）与来源=config.json",
             _item["value"] == 9 and _item["source"] == "config"
             and (A3.load_conf().get("settings") or {}).get("watch.interval") == 9,
             "dto=%s" % {k: _item[k] for k in ("key", "value", "source", "source_text")})
    finally:
        SB.cleanup()

    # ================= 小结 =================
    failed = [c for c in CASES if not c["ok"]]
    print("\n" + "=" * 70)
    print("settings_unit 小结：%d/%d 通过%s"
          % (len(CASES) - len(failed), len(CASES),
             "" if not failed else "；失败：" + ", ".join(c["id"] for c in failed)))
    print("=" * 70)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
