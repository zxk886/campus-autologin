# -*- coding: utf-8 -*-
"""契约 ↔ Flutter DTO 一致性门禁（Phase 2-C / G-1）。

作为 `gate.py` 的一步被调用，也**可以单独跑**：

    .venv\\Scripts\\python.exe -B tests\\harness\\flutter_contract_check.py
    .venv\\Scripts\\python.exe -B tests\\harness\\flutter_contract_check.py --ui "E:\\...\\campus_net_flutter"

## 它解决什么问题（G-1）

后端↔契约有机器门禁（`tests/harness/contract_check.py`：必填路径逐项核对 +
顶层多键报红），契约↔**Flutter DTO** 却只有**人工两份列表**。于是这类漂移谁都拦不住：

  · 后端给 DTO 加/改一个键 ⇒ Flutter 按旧契约解析，那一格空白，或者**直接抛**
    （`lib/data/api/json_reader.dart` 是**缺键即抛**，不给默认值兜底）；
  · Flutter 读一个后端根本不发的键 ⇒ 同样在运行期抛 `ApiContractError`。

任何一侧单独漂移，现有套件都发现不了。本模块把它变成机器检查。

## 怎么比（双向 + 路径级）

1. **Flutter 读、契约没声明**（`flutter_only`）⇒ 报 —— "运行期崩点"方向：
   契约没声明 = 后端没承诺必给，UI 却按必给解析。
2. **契约声明、Flutter 没读**（`contract_only`）⇒ 报 —— "老 UI 无感"方向：
   ADR v1.1 §4.3 R-C 允许**纯追加**（UI 冻结期忽略未知键），但必须是**登记过**的追加，
   不能是悄悄漂移。
3. **路径一致**：比较的是**端点相对的点号路径**（`network.ssid`、`items[].ts`），
   不是裸字段名 —— 同一个 `id` 在 `items[]` 里和在顶层是完全不同的承诺。

## 怎么解析（不做 grep）

Dart 侧是**词法级解析**：

  · 先剥注释（`//` / `/* */`，且**不碰字符串内部**的斜杠）；
  · 按 `factory X.fromJson(...)` 切**作用域**（块体按花括号配对，表达式体按 `;` 收口）；
  · 作用域内收集 `const p = 'network'` 这类**路径常量**，用它解析实参里的变量；
  · 逐个读取调用解析**实参列表**（跳过字符串、按括号配对切顶层逗号）：
    取 `readX(obj, 'key', path)` 的第二实参为字段名、第三实参为路径；
  · `readMap(json['network'], 'network')` 这类**索引访问**：第二实参就是该容器自己的
    路径（`readMap(status['watch'], 'status.watch')`），记容器路径；
    `readMap(e, 'history.items[]')`（元素取图，不是字段）不记。
  · `readDynamic(json, 'value')` 的签名**没有** path 参数 ⇒ 回落到作用域内**唯一**的
    路径常量；解析不出来的调用记 `UNRESOLVED` 并**报红**（宁可红，不要"读不懂就当通过"）。

## 登记表（`KNOWN_DIVERGENCES`）—— 豁免的唯一入口，且有反腐烂断言

登记必须逐条写清：方向 · 路径 · 理由 · 退出条件 · 证据。检查器会打印全表，并断言
**每一条登记都仍然真的存在差异**（差异消失了 ⇒ 报红要求删条目）—— 登记表因此不会
退化成"僵尸豁免"。

只读：不写生产文件、不发网络请求、不导入 Flutter。退出码 0 = 全绿。
"""

import os
import re
import sys

PROD = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(PROD, "src"))

from ui import contract as C          # noqa: E402  （纯声明包：零 import、零 IO）

#: Flutter 仓默认位置。开源版本不再写死某台机器的绝对路径：
#: 依次尝试 `<repo>/ui/campus_net_flutter`、与后端同级的 `ui/campus_net_flutter`、
#: 以及同级 `campus_net_flutter`；都没有就返回空串（调用方据此报 FAIL）。
#: 任何情况下 `--ui` / `CAMPUS_UI_ROOT` 优先。
def _default_ui_root():
    for rel in (("ui", "campus_net_flutter"),
                ("..", "ui", "campus_net_flutter"),
                ("..", "ui 1", "campus_net_flutter"),   # 历史目录名，保留兼容
                ("..", "campus_net_flutter")):
        p = os.path.abspath(os.path.join(PROD, *rel))
        if os.path.isdir(os.path.join(p, "lib", "data", "api", "dto")):
            return p
    return ""


UI_ROOT_DEFAULT = _default_ui_root()

#: 会被识别的读取函数。**未识别到的函数名会被数出来并报"未知函数"**，
#: 而不是静默漏掉 —— 漏一个函数 = 少查一个字段，正是本门禁最怕的事。
READ_FUNCS = ("readString", "readInt", "readBool", "readBoolOrNull",
              "readStringList", "readMap", "readList", "readDynamic")
#: 索引访问型（`readMap(json['x'], 'x')`）= 容器路径。
CONTAINER_FUNCS = ("readMap", "readList")
#: 签名里**没有** path 参数（见 `json_reader.dart`）⇒ 路径回落到作用域常量。
NO_PATH_FUNCS = ("readDynamic",)
#: `json_reader.dart` 里全部 `read*` 函数（用于检出"出现了未识别的读取函数"）。
KNOWN_READER_FUNCS = set(READ_FUNCS) | {"readMap", "readList", "readStringList",
                                        "readDynamic", "readMapOrNull"}


# --------------------------------------------------------------------------
# 登记表：已知差异（豁免的唯一入口）
#
# ⚠ 每条都必须写"退出条件"：差异一旦消失（契约补登记 / UI 解冻后消费了新字段），
#    反腐烂断言 A7 会报红要求删条目。
# --------------------------------------------------------------------------
KNOWN_DIVERGENCES = (
    # v1.1 GAP-12：`network.wifi` / `network.gateway` / `network.detail` 三条豁免
    # 已按它们自己的**退出条件**删除 —— 契约补登记完成（`ui/contract.py` 的
    # `NetworkStatusDTO` + `NETWORK_DTO_FIELDS` + `STATUS_DTO_PATHS`），
    # 现在这三条是"双向登记一致"的正常路径，不再需要豁免。
    # （保留这段说明是为了让后来者知道它们**曾经**是欠账、以及为什么消失。）
    {
        "endpoint": "status",
        "direction": "contract_only",
        "path": "network.probe_ms",
        "reason": "**Phase 2-A 纯追加**（commit 57bc019）：契约声明 `network.probe_ms` = "
                  "口径 B 门户探测耗时（可空 int）。UI 处于冻结期（ADR v1.1 §4.3 R-C），"
                  "老 DTO 不读未知键 ⇒ 这是**被批准的追加**，不是漂移。",
        "exit": "UI 解冻并在 `status_dto.dart` 消费 `probe_ms` 后删除本条。",
        "evidence": "ui/contract.py::STATUS_DTO_PATHS；docs/phase2a-probe-ms-2026-10-06.md",
    },
    {
        "endpoint": "login",
        "direction": "flutter_only",
        "path": "status.watch.watch_phase",
        "reason": "实现侧的 `status.watch` **确实有 3 个键**（`watch_running` / `watch_text` / "
                  "`watch_phase`，见 `login_result_dto.dart` 头部说明），Flutter 三个都读；"
                  "而契约的 `LOGIN_RESPONSE_PATHS` 只登记了前两个 —— 属**契约侧漏登记**。",
        "exit": "Phase 6 契约补登记 `status.watch.watch_phase` 后删除本条。",
        "evidence": "ui/contract.py::LOGIN_RESPONSE_PATHS；login_result_dto.dart:70",
    },
)

# --------------------------------------------------------------------------
# 端点 → (Dart 文件, 参与的 factory, 路径重写)
#
# 为什么按 **factory 名** 选而不是按文件选：`CredentialsStatusDto` 被两个文件复用
# （config 响应里位于 `credentials` 段；login 响应里位于**顶层** `credentials`）。
# 按文件选会把 config 的 `items[]` 也拖进 login 的比较。
# --------------------------------------------------------------------------
ENDPOINTS = {
    "status": {
        "sources": [("status_dto.dart",
                     ("StatusDto", "NetworkDto", "PortalDto", "ServiceDto",
                      "WatchDto", "HealthDto", "MetaDto"))],
        "rewrite": (),
    },
    "history": {
        "sources": [("history_dto.dart", ("HistoryDto", "HistoryItemDto"))],
        "rewrite": (),
    },
    "config": {
        "sources": [("config_dto.dart",
                     ("ConfigDto", "ConfigItemDto", "CredentialsStatusDto"))],
        "rewrite": (),
    },
    "logs": {
        "sources": [("logs_dto.dart", ("LogsDto", "LogEntryDto"))],
        "rewrite": (),
    },
    "login": {
        "sources": [("login_result_dto.dart", ("LoginResultDto",)),
                    ("config_dto.dart", ("CredentialsStatusDto",))],
        # login 响应的凭据段在**顶层**：把共享 DTO 在 config 侧的路径搬过来。
        "rewrite": (("config.credentials.", "credentials."),),
    },
}


# --------------------------------------------------------------------------
# 契约侧：每端点的"必给路径"集合 —— 全部取自 contract 声明，不在这里另写一份字面量
# （两份真源必然漂移，这正是本门禁要防的病，不能自己先得）。
# --------------------------------------------------------------------------
def _with_prefix(prefix, fields):
    """`("items[]", ("id","ts")) → {"items[].id", "items[].ts"}`。"""
    return {"%s.%s" % (prefix, f) for f in fields}


def contract_paths():
    """返回 `{端点: set(端点相对点号路径)}`（契约声明侧）。"""
    return {
        "status": set(C.STATUS_DTO_PATHS),
        "history": set(C.HISTORY_DTO_PATHS) | _with_prefix("items[]", C.HISTORY_ITEM_FIELDS),
        "config": (set(C.CONFIG_DTO_FIELDS)
                   | _with_prefix("items[]", C.CONFIG_ITEM_FIELDS)
                   | _with_prefix("credentials", C.CREDENTIALS_STATUS_FIELDS)),
        "logs": set(C.LOGS_DTO_FIELDS) | _with_prefix("entries[]", C.LOG_ENTRY_FIELDS),
        # 共享子 DTO：`credentials` 段在 login 响应里带**整份**凭据状态
        # （`log_manager.credentials_status()` 就是 `CREDENTIALS_STATUS_FIELDS` 那 6 项），
        # 而 `LOGIN_RESPONSE_PATHS` 只为门禁列了其中两条 ⇒ 这里按字段表取并集。
        "login": (set(C.LOGIN_RESPONSE_PATHS)
                  | _with_prefix("credentials", C.CREDENTIALS_STATUS_FIELDS)),
    }


# --------------------------------------------------------------------------
# Dart 侧：剥注释 → 切作用域 → 解析读取实参
# --------------------------------------------------------------------------
def _skip_string(text, i):
    """`text[i]` 是引号起点，返回字符串结束后的下标（含三引号）。"""
    quote = text[i]
    if text[i:i + 3] in ("'''", '"""'):
        end = text.find(quote * 3, i + 3)
        return len(text) if end < 0 else end + 3
    j = i + 1
    while j < len(text):
        if text[j] == "\\":
            j += 2
            continue
        if text[j] == quote:
            return j + 1
        j += 1
    return len(text)


def strip_comments(text):
    """剥掉注释，**保留字符串原样**（字符串里的 `//` 不是注释）。"""
    out, i, n = [], 0, len(text)
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch in "'\"":
            j = _skip_string(text, i)
            out.append(text[i:j])
            i = j
            continue
        if ch == "/" and nxt == "/":
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


_FACTORY_RE = re.compile(r"factory\s+(\w+)\.fromJson\s*\([^)]*\)\s*(=>|\{)")


def dart_scopes(text):
    """产出 `(factory 名, 作用域源码)`；块体按花括号配对，表达式体按 `;` 收口。"""
    for m in _FACTORY_RE.finditer(text):
        name, i = m.group(1), m.end()
        if m.group(2) == "{":
            depth, start = 1, i
            while i < len(text) and depth:
                if text[i] in "'\"":
                    i = _skip_string(text, i)
                    continue
                if text[i] == "{":
                    depth += 1
                elif text[i] == "}":
                    depth -= 1
                i += 1
            yield name, text[start:i - 1]
        else:
            depth, start = 0, i
            while i < len(text):
                ch = text[i]
                if ch in "'\"":
                    i = _skip_string(text, i)
                    continue
                if ch in "([{":
                    depth += 1
                elif ch in ")]}":
                    depth -= 1
                elif ch == ";" and depth <= 0:
                    break
                i += 1
            yield name, text[start:i]


_LIT_RE = re.compile(r"^\s*r?([\"'])(.*)\1\s*$", re.S)
_IDX_RE = re.compile(r"^\s*\w+\s*\[\s*r?([\"'])(.*?)\1\s*\]\s*$", re.S)
#: 长名在前：否则 `readString` 会先吃掉 `readStringList` 的位置（虽然回溯能救回来，
#: 但显式排序更好读）。
_CALL_RE = re.compile(r"\b(%s)\s*\(" % "|".join(
    sorted(READ_FUNCS, key=len, reverse=True)))
#: 任何 `readXxx(`（用于发现"出现了本门禁不认识的读取函数"）。
_ANY_READ_CALL_RE = re.compile(r"\b(read[A-Z]\w*)\s*\(")
_CONST_RE = re.compile(r"\bconst\s+(\w+)\s*=\s*(r?[\"'][^\"']*[\"'])\s*;")


def _lit(expr):
    """字符串字面量 → 内容；不是字面量返回 None。"""
    m = _LIT_RE.match(expr or "")
    return m.group(2) if m else None


def dart_args(src, open_idx):
    """解析实参列表（`src[open_idx] == '('`）：跳过字符串、按括号配对切顶层逗号。"""
    depth, i, cur, args = 1, open_idx + 1, [], []
    while i < len(src) and depth:
        ch = src[i]
        if ch in "'\"":
            j = _skip_string(src, i)
            cur.append(src[i:j])
            i = j
            continue
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth == 0:
                break
        elif ch == "," and depth == 1:
            args.append("".join(cur).strip())
            cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    args.append("".join(cur).strip())
    return args


def _qualify(base, leaf):
    """`('network','ssid') → 'network.ssid'`；`('$','ok') → 'ok'`。"""
    b = (base or "").strip()
    b = b[2:] if b.startswith("$.") else ("" if b == "$" else b)
    return "%s.%s" % (b, leaf) if b else leaf


def parse_dart_file(path):
    """解析一个 DTO 文件 → `{factory: {paths, unresolved, unknown, calls}}`。"""
    text = strip_comments(open(path, encoding="utf-8", errors="replace").read())
    result = {}
    for factory, scope in dart_scopes(text):
        consts = {m.group(1): _lit(m.group(2)) for m in _CONST_RE.finditer(scope)}
        vals = {v for v in consts.values() if v is not None}
        default_path = vals.pop() if len(vals) == 1 else None
        paths, unresolved, unknown, calls = set(), [], [], 0
        for m in _CALL_RE.finditer(scope):
            func, args = m.group(1), dart_args(scope, m.end() - 1)
            calls += 1
            site = "%s::%s(%s)" % (os.path.basename(path), factory,
                                   ", ".join(a[:36] for a in args))
            if func in CONTAINER_FUNCS:
                idx = _IDX_RE.match(args[0]) if args else None
                if not idx:                 # `readMap(e, 'history.items[]')`：元素取图，不是字段
                    continue
                base = _lit(args[1]) if len(args) > 1 else None
                if base is None:
                    unresolved.append(site + " [容器路径无法判定]")
                    continue
                paths.add(base)
                continue
            if len(args) < 2:
                unresolved.append(site + " [实参不足]")
                continue
            field = _lit(args[1])
            if field is None:
                unresolved.append(site + " [字段名不是字面量]")
                continue
            if func in NO_PATH_FUNCS:
                base = default_path
            else:
                expr = args[2].strip() if len(args) > 2 else ""
                base = _lit(expr) if expr else None
                if base is None and expr:
                    base = consts.get(expr)
                if base is None and not expr:
                    base = default_path
            if base is None:
                unresolved.append(site + " [路径无法判定]")
                continue
            paths.add(_qualify(base, field))
        # 未识别的读取函数（例如将来 `readMapOrNull`）：数出来，让人来加规则
        for m in _ANY_READ_CALL_RE.finditer(scope):
            if m.group(1) not in READ_FUNCS:
                unknown.append("read%s" % m.group(1)[4:])
        result[factory] = {"paths": paths, "unresolved": unresolved,
                           "unknown": sorted(set(unknown)), "calls": calls}
    return result


def _rel(endpoint, path):
    """剥掉 Dart 路径里可能带的**端点名前缀**（`history.items[].id` → `items[].id`）。"""
    if path == endpoint:
        return path
    pre = endpoint + "."
    return path[len(pre):] if path.startswith(pre) else path


def collect_flutter(endpoint, cfg, dto_dir):
    """端点 → `(路径集, 元信息)`；路径已端点相对化 + 重写。解析结果按 (文件) 缓存。"""
    paths, unresolved, unknown, calls, found, missing = set(), [], set(), 0, {}, []
    for fname, factories in cfg["sources"]:
        fp = os.path.join(dto_dir, fname)
        if not os.path.isfile(fp):
            missing.append(fp)
            continue
        parsed = parse_dart_file(fp)
        for fac in factories:
            info = parsed.get(fac)
            if info is None:
                missing.append("%s::%s" % (fname, fac))
                continue
            found[fac] = info
            unresolved += info["unresolved"]
            unknown |= set(info["unknown"])
            calls += info["calls"]
            for p in info["paths"]:
                q = _rel(endpoint, p)
                for a, b in cfg["rewrite"]:
                    if q.startswith(a):
                        q = b + q[len(a):]
                paths.add(q)
    return paths, {"unresolved": unresolved, "unknown": sorted(unknown),
                   "calls": calls, "factories": found, "missing": missing}


def implied_containers(flutter_only, declared):
    """契约用 `a.b` 声明就蕴含 `a` ⇒ 裸容器路径不算差异（但要计数报出来）。"""
    return {p for p in flutter_only
            if any(d.startswith(p + ".") or d.startswith(p + "[]") for d in declared)}


# --------------------------------------------------------------------------
def main():
    argv = sys.argv[1:]
    ui = os.environ.get("CAMPUS_UI_ROOT", UI_ROOT_DEFAULT)
    for i, a in enumerate(argv):
        if a == "--ui" and i + 1 < len(argv):
            ui = argv[i + 1]
    dto_dir = os.path.join(ui, "lib", "data", "api", "dto")

    print("=" * 78)
    print("契约 ↔ Flutter DTO 一致性检查（Phase 2-C / G-1）")
    print("契约   : %s" % os.path.join(PROD, "src", "ui", "contract.py"))
    print("Flutter: %s" % dto_dir)
    print("=" * 78)

    if not os.path.isdir(dto_dir):
        print("[FAIL] 找不到 Flutter DTO 目录：%s" % dto_dir)
        print("       缺依赖**不算通过**（'没测' ≠ '测过'）。"
              "用 --ui / CAMPUS_UI_ROOT 指定 Flutter 仓。")
        print("\nContract Flutter Check FAIL")
        return 1

    checks = []

    def check(name, ok, detail):
        checks.append((name, bool(ok), detail))

    declared_all = contract_paths()
    dart = {}
    for endpoint, cfg in ENDPOINTS.items():
        dart[endpoint] = collect_flutter(endpoint, cfg, dto_dir)

    rows = []
    for endpoint in ENDPOINTS:
        fl, meta = dart[endpoint]
        declared = declared_all[endpoint]
        f_only = fl - declared
        implied = implied_containers(f_only, declared)
        f_only_real = f_only - implied
        c_only = declared - fl
        reg_f = {k["path"] for k in KNOWN_DIVERGENCES
                 if k["endpoint"] == endpoint and k["direction"] == "flutter_only"}
        reg_c = {k["path"] for k in KNOWN_DIVERGENCES
                 if k["endpoint"] == endpoint and k["direction"] == "contract_only"}
        unreg = sorted((f_only_real - reg_f) | (c_only - reg_c))
        check("A1 %s：DTO 源齐全（%d factory / %d 处读取调用）"
              % (endpoint, len(meta["factories"]), meta["calls"]),
              not meta["missing"],
              "缺：%s" % ("; ".join(meta["missing"]) if meta["missing"] else "无"))
        check("A2 %s：无未登记差异" % endpoint, not unreg,
              "未登记：%s" % ("、".join(unreg) if unreg else "无")
              + "；已登记命中 %d 条" % (len(reg_f & f_only_real) + len(reg_c & c_only)))
        rows.append((endpoint, declared, fl, sorted(f_only_real), sorted(c_only),
                     sorted(implied), meta))

    # ---- 任务书点名的覆盖点：逐项钉住 ----
    st_declared = declared_all["status"]
    st_flutter = dart["status"][0]
    check("A3 status：契约声明 network.online / network.ssid / network.probe_ms",
          {"network.online", "network.ssid", "network.probe_ms"} <= st_declared,
          "契约 status 共 %d 条路径" % len(st_declared))
    check("A4 status：Flutter 读 network.online / network.ssid",
          {"network.online", "network.ssid"} <= st_flutter,
          "Flutter 解析出 %d 条路径" % len(st_flutter))
    check("A5 status：network.probe_ms 是**已登记**的 contract_only（Phase 2-A 追加）",
          any(k["endpoint"] == "status" and k["direction"] == "contract_only"
              and k["path"] == "network.probe_ms" for k in KNOWN_DIVERGENCES),
          "见登记表（退出条件：UI 解冻并消费后删除）")

    for endpoint, prefix, fields, label in (
            ("history", "items[]", C.HISTORY_ITEM_FIELDS, "history items[] 8 字段"),
            ("config", "items[]", C.CONFIG_ITEM_FIELDS, "config items[] 8 字段"),
            ("config", "credentials", C.CREDENTIALS_STATUS_FIELDS, "config credentials 6 字段"),
            ("logs", "entries[]", C.LOG_ENTRY_FIELDS, "logs entries[] 5 字段")):
        decl = _with_prefix(prefix, fields)
        fl = dart[endpoint][0]
        check("A6 %s：契约与 Flutter 一一对应" % label,
              decl <= fl,
              "契约 %d 条 / Flutter 命中 %d 条%s"
              % (len(decl), len(decl & fl),
                 "" if decl <= fl else "；Flutter 缺 %s" % "、".join(sorted(decl - fl))))

    # ---- 反腐烂：登记表每条都必须**仍然真的存在差异** ----
    stale = []
    for k in KNOWN_DIVERGENCES:
        ep, d, p = k["endpoint"], k["direction"], k["path"]
        if ep not in ENDPOINTS:
            stale.append("%s/%s/%s（端点不在检查范围）" % (ep, d, p))
            continue
        declared = declared_all[ep]
        fl = dart[ep][0]
        f_only_real = (fl - declared) - implied_containers(fl - declared, declared)
        exists = (p in f_only_real) if d == "flutter_only" else (p in (declared - fl))
        if not exists:
            stale.append("%s/%s/%s" % (ep, d, p))
    check("A7 登记表无僵尸条目（每条登记都仍存在真实差异）", not stale,
          "需删除的条目：%s" % ("、".join(stale) if stale else "无"))

    unresolved = [s for _e, _c in ENDPOINTS.items() for s in dart[_e][1]["unresolved"]]
    unknown = sorted({u for _e in ENDPOINTS for u in dart[_e][1]["unknown"]})
    check("A8 Dart 解析无未决调用（读不懂就报红，不静默跳过）", not unresolved,
          "未决 %d 条" % len(unresolved))
    check("A9 无未识别的读取函数（新 readXxx 必须登记进 READ_FUNCS）", not unknown,
          "未识别：%s" % ("、".join(unknown) if unknown else "无"))

    # ---- 打印 ----
    print("\n[端点双向差异]")
    for endpoint, declared, fl, f_only, c_only, implied, meta in rows:
        print("  %-8s 契约 %3d 条 · Flutter %3d 条 | flutter_only %d · contract_only %d"
              " | 隐含容器 %d" % (endpoint, len(declared), len(fl), len(f_only),
                                  len(c_only), len(implied)))
        for p in f_only:
            print("      · Flutter 读、契约未声明：%s" % p)
        for p in c_only:
            print("      · 契约声明、Flutter 未读：%s" % p)
    print("\n[已知差异登记表] %d 条（豁免的唯一入口；每条带退出条件）"
          % len(KNOWN_DIVERGENCES))
    for k in KNOWN_DIVERGENCES:
        print("  · [%s/%s] %s" % (k["endpoint"], k["direction"], k["path"]))
        print("      理由：%s" % k["reason"])
        print("      退出：%s" % k["exit"])
        print("      证据：%s" % k["evidence"])
    if unresolved:
        print("\n[未决解析]")
        for s in unresolved:
            print("  ! %s" % s)

    failed = [c for c in checks if not c[1]]
    print("\n断言（契约↔Flutter）：%d 项，通过 %d，失败 %d"
          % (len(checks), len(checks) - len(failed), len(failed)))
    for name, ok, detail in checks:
        if not ok:
            print("  [FAIL] %s —— %s" % (name, detail))
    print("  · 端点：%s" % "、".join(ENDPOINTS))
    print("  · 契约路径合计 %d 条；读取调用 %d 处；未决 %d 条；未识别函数 %s"
          % (sum(len(v) for v in declared_all.values()),
             sum(dart[e][1]["calls"] for e in ENDPOINTS), len(unresolved),
             "、".join(unknown) or "无"))
    print("\nContract Flutter Check %s" % ("PASS" if not failed else "FAIL"))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
