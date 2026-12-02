# -*- coding: utf-8 -*-
"""core/settings.py —— **配置系统的唯一中枢**（2026-10-02 Phase 3）。

## 要解决的问题

Phase 3 之前，同一个配置值散落在**四个地方**，谁想要就自己写死：

| 位置 | 例子 | 谁能改 |
|---|---|---|
| `core/constants.py` | `PORTAL_BASE` / `WATCH_INTERVAL` | 改代码 |
| `data/config.json` | `source_ip` / `username` | 手改文件 |
| 环境变量 | `CAMPUS_AUTOLOGIN_ROOT` | 启动前设 |
| CLI 参数 | `--interval=N` | 敲命令 |

于是「守望间隔到底是几秒」这件事，**答案取决于你问的是哪个模块**。这不是配置，
是四处各自为政的巧合。

## 统一后的规则

    唯一的优先级链（从高到低）：

        ① CLI 参数   --interval=8 / --portal-url=… / --log-level=…
        ② 环境变量   CAMPUS_WATCH_INTERVAL=8 / CAMPUS_PORTAL_URL=…
        ③ config.json  {"settings": {"watch": {"interval": 8}}}
        ④ 默认值      core/constants.py 里的字面量

五个受管配置项（本阶段范围，键名即 §④ 里取默认值的那个模块属性）：

| 键 | 类型 | ① CLI | ② 环境变量 | ④ 默认值来源 |
|---|---|---|---|---|
| `portal.url` | str | `--portal-url=` | `CAMPUS_PORTAL_URL` | `constants.PORTAL_BASE` |
| `watch.interval` | int | `--interval=` | `CAMPUS_WATCH_INTERVAL` | `constants.WATCH_INTERVAL` |
| `log.level` | str | `--log-level=` | `CAMPUS_LOG_LEVEL` | `constants.LOG_LEVEL` |
| `database.path` | str | `--database-path=` | `CAMPUS_DATABASE_PATH` | `constants.DB_NAME` |
| `service.enabled` | bool | `--service=0/1` | `CAMPUS_SERVICE_ENABLED` | `constants.SERVICE_ENABLED` |

## 三条硬约束（都是踩过才知道的，不是洁癖）

1. **默认值必须"调用时"从 `core.constants` 读，不能在 import 期固化成字面量。**
   验收沙箱靠 `A.WATCH_INTERVAL = 0` 这种**给模块属性赋值**的方式改参数
   （`autologin.py::_FacadeModule.__setattr__` 会广播到所有拥有该名字的模块）。
   ��果本模块在 import 时就把 `WATCH_INTERVAL` 抄成自己的字面量，全仓几十个
   验收用例会**静默**失效 —— 测的是默认值，测不到被改过的值。
   所以一律 `getattr(_C, "WATCH_INTERVAL")`，且**每层各自取**，不缓存。

2. **`config.json` 由本模块自己读，绝不 import `database.config`。**
   ① core 是最底层，`database` 在它上面（static_audit 的
   `core_no_upward_import` 会拦）；② 凭据解析（DPAPI 解密）在 `database.config`，
   配置中枢不需要口令，只需要那五项非敏感值 —— 少一层依赖也少一处
   "settings 触发了解密"的隐式开销。

3. **任何非法值一律降级到下一优先级 + 记一条 warning，绝不抛异常。**
   配错了 `CAMPUS_WATCH_INTERVAL=abc`，正确的表现是「按 5 秒跑 + 日志里一句提醒」，
   而不是**守望起不来、校园网登不上**。这条与 `sqlite_store` 的
   「坏库降级纯 JSON，绝不让库坏了登不上」是同一条底线。

## 两个不归本模块管的例外（门禁白名单，理由在 static_audit 里）

- `CAMPUS_AUTOLOGIN_ROOT`（`core/constants.py` 读）：**引导变量**。它决定
  `BASE_DIR`，而 `BASE_DIR` 决定 `config.json` 在哪 —— 让它来"读配置文件"是循环依赖。
- `os.environ[...] =`（`service/winservice.py` 写）：服务宿主必须在
  **import 任何 `core.*` 之前**把 `--root` 写进这个变量，晚一步 `data/` 就找错地方了。
  那一刻 `core.settings` 根本还不能被 import。
"""

import json
import os

from core import constants as _C

__all__ = [
    "Settings", "SETTINGS", "get_setting", "settings_explain", "apply_cli",
    "set_root_env", "system_root", "current_user", "parse_env_value",
    "validate_value", "CREDENTIAL_KEYS_IN_CONF",
    "SETTINGS_KEYS", "ENV_PREFIX", "LOG_LEVELS",
]

#: 环境变量前缀。与 `CAMPUS_AUTOLOGIN_ROOT` 同族，避免污染别的命名空间。
ENV_PREFIX = "CAMPUS_"

#: 日志级别词表（越靠前越啰嗦）。`log()` 只在不小于当前级别时才落盘。
LOG_LEVELS = ("debug", "info", "warn", "error")

#: `config.json` 里的**凭据类键**：它们不走配置系统，也永远不该经配置写通道进来
#: （2026-10-06 Phase 3-B MI-1 起，`--set-setting` 会显式点名拒绝它们，给出比
#: "未受管的键" 更清楚的理由）。
#:
#: ⚠ 这只是**文案级**的名单，不是安全边界 —— 真正的边界是 `SETTINGS_KEYS` 白名单
#:   （不在表里的键一律写不进去）。清除口径另有一份：`database/purge.py::CREDENTIAL_KEYS`
#:   （那里管"要清哪些"），两者用途不同，**不要合并**：合并会让"加一个受管配置项"
#:   和"扩大清除范围"变成同一件事。
CREDENTIAL_KEYS_IN_CONF = ("username", "password", "password_dpapi",
                           "password_dpapi_machine", "source_ip")

#: 真值 / 假值的接受写法。环境变量全是字符串，配置得容错。
_TRUTHY = ("1", "true", "yes", "on", "y", "t", "是", "开", "启用")
_FALSY = ("0", "false", "no", "off", "n", "f", "否", "关", "禁用")


# ---------------------------------------------------------------------------
# 键定义：一份表说清"键名 → 三种覆盖方式 → 默认值出处"
# ---------------------------------------------------------------------------
class _Key(object):
    """一个受管配置项的元数据。**只有 `_Key` 内部可改**，外部一律走 `Settings`。"""

    __slots__ = ("name", "env", "flag", "const", "kind", "doc")

    def __init__(self, name, env, flag, const, kind, doc):
        self.name = name        # "watch.interval"：对外唯一标识，也是 config.json 里的路径
        self.env = env          # "CAMPUS_WATCH_INTERVAL"
        self.flag = flag        # "--interval"
        self.const = const      # "WATCH_INTERVAL"：默认值取 core.constants 的这个属性
        self.kind = kind        # "int" / "str" / "bool" / "path" / "level"
        self.doc = doc

    def __repr__(self):
        return "<_Key %s>" % self.name


_KEYS = (
    _Key("portal.url", "CAMPUS_PORTAL_URL", "--portal-url", "PORTAL_BASE", "str",
         "门户基址（探测不到重定向时的兜底提交地址）"),
    _Key("watch.interval", "CAMPUS_WATCH_INTERVAL", "--interval", "WATCH_INTERVAL", "int",
         "守望轮询间隔（秒，最小 1）"),
    _Key("log.level", "CAMPUS_LOG_LEVEL", "--log-level", "LOG_LEVEL", "level",
         "日志级别：debug / info / warn / error"),
    _Key("database.path", "CAMPUS_DATABASE_PATH", "--database-path", "DB_NAME", "path",
         "SQLite 库路径；相对路径按 data/ 解析，留空 = 用默认值"),
    _Key("service.enabled", "CAMPUS_SERVICE_ENABLED", "--service", "SERVICE_ENABLED", "bool",
         "是否允许把本程序注册成 Windows 服务（0 = 拒绝安装）"),
)

#: 对外暴露的键名元组（`--settings` 打印 / 验收断言共用同一份口径）
SETTINGS_KEYS = tuple(k.name for k in _KEYS)

_BY_NAME = {k.name: k for k in _KEYS}
_BY_FLAG = {k.flag: k for k in _KEYS}


# ---------------------------------------------------------------------------
# 值解析：所有"字符串 → 目标类型"的转换都在这里，且**永不抛异常**
# ---------------------------------------------------------------------------
def parse_env_value(raw, kind):
    """把字符串按 `kind` 转成目标类型；转不了返回 `(None, 原因)`。

    为什么不抛：见模块注释约束③ —— 配置写错不能害得校园网登不上。
    返回 `(值, 错误说明)` 而不是抛异常，调用方把说明写进 warning 即可。
    """
    if raw is None:
        return None, "未设置"
    s = str(raw).strip()
    if s == "":
        return None, "是空串"
    low = s.lower()
    if kind == "int":
        try:
            n = int(float(s))          # 容忍 "8.0" / " 8 "
        except (TypeError, ValueError):
            return None, "不是整数"
        if n < 1:
            return None, "小于最小值 1"
        return n, ""
    if kind == "bool":
        if low in _TRUTHY:
            return True, ""
        if low in _FALSY:
            return False, ""
        return None, "不是布尔值（接受 1/0/true/false/yes/no/on/off）"
    if kind == "level":
        if low in LOG_LEVELS:
            return low, ""
        return None, "不是合法级别（%s）" % "/".join(LOG_LEVELS)
    if kind in ("str", "path"):
        return s, ""
    return s, ""                         # 未知 kind：原样返回，不猜


def validate_value(key, raw):
    """把**外部输入**（命令行 `--set-setting key=value`）按该键的 `kind` 归一。

    返回 `(值, 原因)`：合法时 `原因 == ""`，非法时 `值 is None`。**绝不抛**。

    为什么必须复用这里而不是在 CLI 里另写一套（2026-10-06 Phase 3-B MI-1）：
    配置有**两个方向** —— 读（`get()` 走 `parse_env_value`）与写（命令）。两套规则
    一旦分家，就会出现"命令高高兴兴写进去一个值，读的时候判它非法并降级"的
    自相矛盾（用户看到的是"写成功了但没生效"）。所以写入用的判据就是**读取时那份**
    `_Key.kind` + `LOG_LEVELS`，一个字都不重复定义。
    """
    k = _BY_NAME.get(key)
    if k is None:
        return None, "未受管的配置键（可用：%s）" % "、".join(SETTINGS_KEYS)
    return parse_env_value(raw, k.kind)


def _cli_overrides(argv):
    """从 argv 抽 `--key=value` 形式的覆盖。只认白名单里的五个 flag。"""
    out = {}
    for raw in (argv or ()):
        a = str(raw)
        if not a.startswith("--") or "=" not in a:
            continue
        flag, val = a.split("=", 1)
        k = _BY_FLAG.get(flag)
        if k is not None:
            out[k.name] = val
    return out


def _read_settings_section(path):
    """读 `config.json` 的 `settings` 节。**读不到就当没有**，绝不影响认证。

    两种写法都认（手写配置时哪种顺手用哪种）：
      嵌套：`{"settings": {"watch": {"interval": 8}}}`
      扁平：`{"settings": {"watch.interval": 8}}`
    """
    try:
        with open(path, encoding="utf-8") as fh:
            conf = json.load(fh)
    except (OSError, ValueError):
        return {}
    if not isinstance(conf, dict):
        return {}
    sec = conf.get("settings")
    if not isinstance(sec, dict):
        return {}
    out = {}
    for k in _KEYS:
        # 优先嵌套写法
        node = sec
        for part in k.name.split("."):
            node = node.get(part) if isinstance(node, dict) else None
            if node is None:
                break
        if node is not None and not isinstance(node, dict):
            out[k.name] = node
            continue
        # 再看扁平写法
        flat = sec.get(k.name)
        if flat is not None and not isinstance(flat, dict):
            out[k.name] = flat
    return out


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
class Settings(object):
    """配置中枢。

    实例**不缓存默认值**：`get()` 每一层都现取 `core.constants` 的当前值，
    这样验收沙箱改完 `A.WATCH_INTERVAL` 之后立刻生效（见模块注释约束①）。

    `config.json` 那一层按 `(路径, mtime, size)` 缓存 —— 它是唯一会读磁盘的层，
    而守望每几秒就要取一次值，不缓存等于每轮都开一次文件。
    """

    def __init__(self, argv=None, env=None, conf_path=None):
        # CLI 与环境变量在进程生命周期内基本不变（服务宿主会在 import 前设好
        # 环境变量再导入本项目），所以**在实例化时快照一次**；config.json 走缓存。
        self._cli = _cli_overrides(argv)
        self._env = dict(os.environ) if env is None else dict(env)
        self._conf_path = conf_path        # None = 调用时取 constants.CONF_PATH
        self._conf_cache = None           # (path, mtime, size) -> dict
        self._warnings = []                # 解析失败/降级记录，给人看的
        self._argv = list(argv or ())

    # ---------------------------------------------------------------- 基础设施
    def conf_path(self):
        """config.json 路径。**调用时**取 `constants.CONF_PATH`，保证打桩有效。"""
        return self._conf_path or getattr(_C, "CONF_PATH", "")

    def _conf(self):
        path = self.conf_path()
        try:
            st = os.stat(path)
            sig = (path, st.st_mtime_ns, st.st_size)
        except OSError:
            self._conf_cache = (path, None, None, {})
            return {}
        if self._conf_cache and self._conf_cache[:3] == sig:
            return self._conf_cache[3]
        data = _read_settings_section(path)
        self._conf_cache = (path, st.st_mtime_ns, st.st_size, data)
        return data

    def _warn(self, key, source, raw, why):
        self._warnings.append("%s：%s=%r %s（已回退到下一优先级）"
                              % (key, source, raw, why))

    def warnings(self):
        """历次解析失败的说明（CLI / env / config 三层都记）。"""
        return list(self._warnings)

    # ---------------------------------------------------------------- 取值
    def get(self, key):
        """按 ①CLI → ②env → ③config.json → ④constants 解析并返回**已归一**的值。

        解析不出来的层**跳过并降级**，不抛异常。
        """
        k = _BY_NAME.get(key)
        if k is None:
            raise KeyError("未受管的配置键：%r（可用：%s）"
                           % (key, "、".join(SETTINGS_KEYS)))
        # ① CLI
        if k.name in self._cli:
            v, why = parse_env_value(self._cli[k.name], k.kind)
            if v is not None:
                return v
            self._warn(k.name, k.flag, self._cli[k.name], why)
        # ② 环境变量
        env_raw = self._env.get(k.env)
        if env_raw is not None and str(env_raw).strip() != "":
            v, why = parse_env_value(env_raw, k.kind)
            if v is not None:
                return v
            self._warn(k.name, k.env, env_raw, why)
        # ③ config.json
        conf = self._conf()
        if k.name in conf:
            v, why = parse_env_value(conf[k.name], k.kind)
            if v is not None:
                return v
            self._warn(k.name, "config.json", conf[k.name], why)
        # ④ 默认值：现取 constants，且做一次归一（默认值本身就是字面量，
        #    但常量可能被验收改成一个非法值 —— 那时退回同类型的安全值而不是崩）
        raw_default = getattr(_C, k.const, None)
        v, why = parse_env_value(raw_default, k.kind)
        if v is not None:
            return v
        return {"int": 1, "bool": True}.get(k.kind, "")

    def source(self, key):
        """这个键当前的**生效来源**：`"cli"` / `"env"` / `"config"` / `"default"`。

        与 `get()` 走完全相同的判定顺序 —— 两者分家就会有一天"值来自 A、来源写着 B"。
        """
        k = _BY_NAME.get(key)
        if k is None:
            raise KeyError(key)
        if k.name in self._cli and parse_env_value(self._cli[k.name], k.kind)[0] is not None:
            return "cli"
        raw = self._env.get(k.env)
        if raw is not None and str(raw).strip() != "" \
                and parse_env_value(raw, k.kind)[0] is not None:
            return "env"
        conf = self._conf()
        if k.name in conf and parse_env_value(conf[k.name], k.kind)[0] is not None:
            return "config"
        return "default"

    def explain(self):
        """五项的 值 / 来源 / 覆盖方式 / 含义，一次看全（`--settings` 用）。"""
        rows = []
        for k in _KEYS:
            rows.append({
                "key": k.name,
                "value": self.get(k.name),
                "source": self.source(k.name),
                "flag": k.flag,
                "env": k.env,
                "default_from": "constants.%s" % k.const,
                "doc": k.doc,
            })
        return rows

    def refresh(self):
        """清缓存，下次取值重新读 config.json / 重扫 warnings。"""
        self._conf_cache = None
        self._warnings = []
        return self

    def bind_argv(self, argv):
        """**就地**换掉 CLI 覆盖层并清缓存。

        存在的理由：`cli/main.py` 是自己按 `if "--xxx" in argv` 分派的，
        拿不到一个"解析好的参数对象"。与其让它把 argv 传遍全局，
        不如让它在 `main()` 开头调一次 `apply_cli(argv)` —— 之后全进程
        （含服务、UI、验收沙箱）看到的都是同一份配置。
        """
        self._argv = list(argv or ())
        self._cli = _cli_overrides(argv)
        self._conf_cache = None
        return self

    def snapshot(self):
        """`{键: 值}`，给状态面板 / 验收断言用。"""
        return {k: self.get(k) for k in SETTINGS_KEYS}


#: 进程级单例。**刻意不在 import 期构造**：那时 `core.constants` 可能还没被
#: 沙箱重绑定（`sandbox_util.load()` 是先 import 完再改属性的），提前构造会
#: 把 CLI 层快照成空。改成惰性 —— 第一次真正取配置时才建。
SETTINGS = None


def _instance():
    global SETTINGS
    if SETTINGS is None:
        SETTINGS = Settings()
    return SETTINGS


def apply_cli(argv):
    """把命令行覆盖绑到进程级单例上。`cli/main.py` 在 `main()` 开头调一次。"""
    return _instance().bind_argv(argv)


def get_setting(key):
    """取一项配置：`get_setting("watch.interval")`。**最常用的入口。**"""
    return _instance().get(key)


def settings_explain():
    """五项的值与来源（`--settings` 命令的输出源）。"""
    return _instance().explain()


# ---------------------------------------------------------------------------
# 环境变量收口：Phase 3 要求"禁止新增 os.getenv() 的散落读取"，
# 于是连服务侧读 Windows 系统变量也一并归到这里 —— core/settings.py
# 成为**全仓唯一**读 os.environ 的模块（写入例外见模块注释）。
# ---------------------------------------------------------------------------
def system_root():
    """`%SystemRoot%`（退 `%WINDIR%`）。取不到返回空串，调用方自行决定怎么办。

    为什么不写死盘符：static_audit 的 `no_hardcoded_drive_letters` 断言会把
    本机盘符路径判红，而那条断言是有意留着的（它防的是"换台机器就坏"）。
    ⚠ 写这条注释时也别把示例盘符写出来 —— 注释同样在扫描范围内，
    Phase 1 已经在 `static_audit` 的 docstring 上踩过一次。
    """
    env = os.environ
    return env.get("SystemRoot") or env.get("WINDIR") or ""


def current_user():
    """当前登录用户名（服务以用户账户运行时要写进 `ObjectName`）。"""
    return os.environ.get("USERNAME") or ""


def set_root_env(root):
    """把项目根写进 `CAMPUS_AUTOLOGIN_ROOT`（服务宿主专用，**唯一允许写 env 的地方**）。

    ⚠ 调用时机早于任何 `core.*` 的导入 —— `core.constants` 在 import 期就读这个
    变量定位 `data/`，晚一步数据就写到 exe 旁边去了。所以它只能操作 `os.environ`
    本身，**不能**经由本模块的其它能力（比如它此时还没被 import）。
    """
    os.environ["CAMPUS_AUTOLOGIN_ROOT"] = str(root)


# ---------------------------------------------------------------------------
# 给各层用的便捷读取（省掉一次 getattr，且顺手处理"空值 = 用默认"）
# ---------------------------------------------------------------------------
def portal_base():
    """门户基址。**调用时**取值 → 打桩 `A.PORTAL_BASE = x` 立刻生效。"""
    return get_setting("portal.url")


def watch_interval():
    """守望轮询间隔（秒）。"""
    return get_setting("watch.interval")


def log_level():
    """当前日志级别。"""
    return get_setting("log.level")


def log_level_rank():
    """级别的数值序（越靠后越严重），便于比较。"""
    try:
        return LOG_LEVELS.index(log_level())
    except ValueError:
        return LOG_LEVELS.index("info")


def log_enabled(level):
    """该级别的消息要不要落盘。`log()` 的唯一开关。"""
    try:
        want = LOG_LEVELS.index(str(level).lower())
    except ValueError:
        want = LOG_LEVELS.index("info")
    return want >= log_level_rank()


def database_path():
    """SQLite 库路径。留空 = 用 `data/campus.db`（由 `sqlite_store` 兜底）。"""
    return get_setting("database.path")


def service_enabled():
    """是否允许注册成 Windows 服务。"""
    return get_setting("service.enabled")
