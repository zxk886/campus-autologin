# -*- coding: utf-8 -*-
"""契约 ↔ 实现一致性核对（Phase 5）。

作为 `static_audit.py` 的一段被调用，也**可以单独跑**：

    .venv\\Scripts\\python.exe -B tests\\harness\\contract_check.py

## 它解决什么问题

「字段稳定」这四个字，写在文档里没用 —— 三个月后有人给 `/api/status`
加一个键，Flutter 侧按旧契约解析，那一格就是空白，而且**不会报错**。

所以稳定必须是**可检出的**。本模块做四件事：

1. **点号路径全表核对**：打桩后真调一次 API，把响应体的每个必填路径
   与 `ui/contract.py::STATUS_DTO_PATHS` 等表**逐项比对**，
   少一个键立刻报红。
2. **反向核对**：契约声明了、后端没给的路径也要报。
   （只查"后端给了契约没声明"会漏掉另一种漂移，方向反了同样有害。）
3. **端点清单一致**：`API_ENDPOINTS` ↔ `api.router.ROUTE_TABLE`。
4. **DTO 名可解析**：`API_RESPONSE_TYPES` 里的字符串必须真的能在契约模块
   里找到同名类 —— 否则前端按名字生成代码就会生成出一个不存在的类型。

只读：不发认证请求、不写生产数据。取数全部打桩。
"""

import json
import os
import re
import sys

PROD = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(PROD, "src"))


def _dig(obj, path):
    """按点号路径取值，取不到返回哨兵 `_MISSING`。"""
    cur = obj
    for part in str(path).split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return _MISSING
    return cur


class _Missing(object):
    """哨兵。**不能用 None** —— 后端真的给了 `null` 时无法与"没给"区分，
    而"给了 null"与"没给这个键"对前端是两件不同的事。"""

    __slots__ = ()

    def __repr__(self):
        return "<MISSING>"

    def __bool__(self):
        return False


_MISSING = _Missing()


def _dispatch(method, path, query=None, body=None):
    """调一次 API（走 router，不起 socket），返回 `(status, 解析后的 dict)`。"""
    from api import router
    st, _hd, raw = router.dispatch(method, path, query or {}, body, "contract-check")
    if isinstance(raw, (bytes, bytearray)):
        raw = bytes(raw).decode("utf-8", "replace")
    try:
        return st, (json.loads(raw) if isinstance(raw, str) else raw)
    except ValueError:
        return st, raw


def check_paths(payload, paths):
    """返回 `(缺失的路径, 契约里有但响应里值是 None 的路径)`。

    ⚠ 区分"缺键"与"值是 null"：前者是契约漂移（要报红），
    后者是合法取值（例如 `network.online` 在浅探测下就是 `null`）。
    """
    missing, nulls = [], []
    for p in paths:
        v = _dig(payload, p)
        if v is _MISSING:
            missing.append(p)
        elif v is None:
            nulls.append(p)
    return missing, nulls


def run(verbose=True):
    """跑全部核对。返回 `(ok, 明细列表)`；`明细` 是 `[(断言名, ok, 说明)]`。"""
    from ui import contract as C
    out = []

    def add(name, ok, detail):
        out.append((name, bool(ok), detail))

    # ---- 1. /api/status：点号路径全表 ----------------------------------
    st, payload = _dispatch("GET", "/api/status", {"deep": "0"})
    if st != 200 or not isinstance(payload, dict):
        add("api_contract_status_paths", False,
            "GET /api/status 返回 %s（%s）" % (st, str(payload)[:80]))
    else:
        missing, nulls = check_paths(payload, C.STATUS_DTO_PATHS)
        add("api_contract_status_paths", not missing,
            "必填路径 %d 条，缺 %d 条%s；合法 null 字段 %d 个（%s）"
            % (len(C.STATUS_DTO_PATHS), len(missing),
               ("：" + "、".join(missing[:8])) if missing else "",
               len(nulls), "、".join(nulls[:5]) if nulls else "无"))
        # 反向：后端顶层多给了契约没声明的键 → 也是漂移，报出来
        declared_top = set(C.STATUS_DTO_FIELDS)
        actual_top = set(payload)
        extra = actual_top - declared_top
        add("api_contract_status_no_extra", not extra,
            "响应顶层多出未声明的键：%s" % ("、".join(sorted(extra)) or "无"))
        # network.online 必须是三态（True/False/None），不能是别的
        online = _dig(payload, "network.online")
        add("api_contract_online_tristate", online is None or isinstance(online, bool),
            "network.online=%r（须为 True/False/null）" % online)
        # health.bad_items 必须是列表
        bad = _dig(payload, "health.bad_items")
        add("api_contract_bad_items_list", isinstance(bad, list),
            "health.bad_items 类型=%s" % type(bad).__name__)

    # ---- 2. /api/logs：LogEntry 的五个键 -------------------------------
    st, payload = _dispatch("GET", "/api/logs", {"lines": "20"})
    if st != 200 or not isinstance(payload, dict):
        add("api_contract_logs_fields", False,
            "GET /api/logs 返回 %s（%s）" % (st, str(payload)[:80]))
    else:
        miss, _n = check_paths(payload, C.LOGS_DTO_FIELDS)
        add("api_contract_logs_fields", not miss,
            "LogsDTO 必填 %d 项，缺 %s" % (len(C.LOGS_DTO_FIELDS),
                                          "、".join(miss) or "无"))
        entries = payload.get("entries")
        if not isinstance(entries, list):
            add("api_contract_log_entries", False,
                "entries 不是列表（%s）" % type(entries).__name__)
        else:
            e_miss = {}
            for e in entries:
                for k in C.LOG_ENTRY_FIELDS:
                    if not isinstance(e, dict) or k not in e:
                        e_miss[k] = e_miss.get(k, 0) + 1
            add("api_contract_log_entries", not e_miss,
                "解析出 %d 条 LogEntry，缺键统计：%s"
                % (len(entries), e_miss or "无"))
            bad_lv = sorted({e.get("level") for e in entries
                             if isinstance(e, dict)
                             and e.get("level") not in C.LOG_LEVEL})
            add("api_contract_log_level_closed", not bad_lv,
                "出现词表外的 level：%s（合法值 %s）"
                % (bad_lv or "无", "/".join(C.LOG_LEVEL)))

    # ---- 2b. /api/history：HistoryDTO + items[] 的白名单键集 ------------
    # `extra` 是自由 JSON（实测含内部摘要与门户回显文本）→ 契约要求 items[] 的
    # 键集**恰好**等于 `HISTORY_ITEM_FIELDS`：多一个键（= 有人把 extra 摊进来）
    # 就判红。这正是本块存在的意义。
    st, payload = _dispatch("GET", "/api/history", {"limit": "5"})
    if st != 200 or not isinstance(payload, dict):
        add("api_contract_history_fields", False,
            "GET /api/history 返回 %s（%s）" % (st, str(payload)[:80]))
    else:
        miss, _n = check_paths(payload, C.HISTORY_DTO_FIELDS)
        add("api_contract_history_fields", not miss,
            "HistoryDTO 必填 %d 项，缺 %s" % (len(C.HISTORY_DTO_FIELDS),
                                             "、".join(miss) or "无"))
        items = payload.get("items")
        if not isinstance(items, list):
            add("api_contract_history_items", False,
                "items 不是列表（%s）" % type(items).__name__)
        else:
            want = tuple(sorted(C.HISTORY_ITEM_FIELDS))
            bad = sorted({tuple(sorted(i.keys())) for i in items
                          if not isinstance(i, dict)
                          or tuple(sorted(i.keys())) != want})
            add("api_contract_history_items", not bad,
                "%d 条；键集不符：%s（必须**恰好**是 %s —— extra 不许出现）"
                % (len(items), bad or "无", list(want)))
            # 台账里可能有协议外的历史 result（老数据 / 将来新增词）→ 不判红，
            # 但 `result_text` 必须与 `result` 对应（未知词原样回传，不伪装）。
            bad_rt = [(i.get("result"), i.get("result_text"))
                      for i in items if isinstance(i, dict)
                      and i.get("result_text") != C.RUN_RESULT_TEXT.get(
                          i.get("result"), i.get("result") or "无记录")]
            add("api_contract_history_result_text", not bad_rt,
                "result_text 与词表不一致的条目：%s" % (bad_rt or "无"))

    # ---- 3. /api/config：ConfigDTO + ConfigItemDTO ---------------------
    st, payload = _dispatch("GET", "/api/config")
    if st != 200 or not isinstance(payload, dict):
        add("api_contract_config_fields", False,
            "GET /api/config 返回 %s" % st)
    else:
        miss, _n = check_paths(payload, C.CONFIG_DTO_FIELDS)
        add("api_contract_config_fields", not miss,
            "ConfigDTO 必填 %d 项，缺 %s" % (len(C.CONFIG_DTO_FIELDS),
                                             "、".join(miss) or "无"))
        items = payload.get("items") or []
        i_miss = {}
        for it in items:
            for k in C.CONFIG_ITEM_FIELDS:
                if not isinstance(it, dict) or k not in it:
                    i_miss[k] = i_miss.get(k, 0) + 1
        add("api_contract_config_items", not i_miss,
            "items %d 项，缺键统计：%s" % (len(items), i_miss or "无"))
        add("api_contract_config_items_count", len(items) == len(C.SETTINGS_KEYS),
            "items %d 项（应为 %d 项：%s）"
            % (len(items), len(C.SETTINGS_KEYS), "/".join(C.SETTINGS_KEYS)))
        bad_src = sorted({i.get("source") for i in items if isinstance(i, dict)}
                         - set(C.SETTINGS_SOURCES))
        add("api_contract_config_source_closed", not bad_src,
            "出现词表外的 source：%s" % (bad_src or "无"))
        # 凭据：只有布尔与说明，绝不出现值
        cred = payload.get("credentials") or {}
        c_miss, _n = check_paths(cred, C.CREDENTIALS_STATUS_FIELDS)
        add("api_contract_credentials_shape", not c_miss,
            "CredentialsStatus 缺 %s" % ("、".join(c_miss) or "无"))
        leak = [k for k in ("username", "password", "password_dpapi",
                            "password_dpapi_machine") if k in cred]
        add("api_contract_no_credential_leak", not leak,
            "credentials 里出现凭据键：%s" % (leak or "无"))

    # ---- 4. /api/login：按实现侧的真实嵌套路径 -------------------------
    # 不真调（会触发认证），改为**桩掉 application.login / ensure_login**
    # 再调 —— 这样既不联网，也能拿到真实响应体核对形状。
    from application import login_manager as LM
    saved = (LM.login, LM.ensure_login)
    LM.login = lambda conf=None, src=None: 0
    LM.ensure_login = lambda conf=None, force=False, src=None: 0
    try:
        st, payload = _dispatch("POST", "/api/login", body={"force": True})
        if st != 200 or not isinstance(payload, dict):
            add("api_contract_login_paths", False,
                "POST /api/login 返回 %s（%s）" % (st, str(payload)[:80]))
        else:
            miss, _n = check_paths(payload, C.LOGIN_RESPONSE_PATHS)
            add("api_contract_login_paths", not miss,
                "LoginResponse 必填路径 %d 条，缺 %s"
                % (len(C.LOGIN_RESPONSE_PATHS), "、".join(miss) or "无"))
            add("api_contract_login_rc_text", payload.get("rc_text") == "完成",
                "rc=%r rc_text=%r（rc_text 必须复用 CLI 的 RC_TEXT 表）"
                % (payload.get("rc"), payload.get("rc_text")))
            leak = [k for k in ("username", "password", "password_dpapi")
                    if k in payload]
            add("api_contract_login_no_credential", not leak,
                "响应里出现凭据键：%s" % (leak or "无"))
    finally:
        LM.login, LM.ensure_login = saved

    # ---- 5. 端点清单：契约 ↔ 路由表 ------------------------------------
    from api import router
    real = {(m, p) for (m, p) in ROUTE_PAIRS(router)}
    declared = {(e.method, e.path) for e in C.API_ENDPOINTS}
    add("api_contract_endpoints_match", real == declared,
        "契约 %d 个 / 路由表 %d 个；契约多 %s、路由多 %s"
        % (len(declared), len(real),
           sorted(declared - real) or "无", sorted(real - declared) or "无"))

    # ---- 6. DTO 名可解析（前端按名字生成代码）--------------------------
    bad_names = []
    for _m, _p, dname in C.API_RESPONSE_TYPES:
        cls = dname.split("[")[0]              # "ApiEndpoint[]" → "ApiEndpoint"
        if not hasattr(C, cls):
            bad_names.append(dname)
    add("api_contract_dto_names_resolve", not bad_names,
        "解析不到的 DTO 名：%s" % (bad_names or "无"))

    # ---- 7. 契约常量与实现常量一致 -------------------------------------
    from api import server as SV
    add("api_contract_host_match", C.API_BASE_HOST == SV.LOOPBACK,
        "契约 %r vs 实现 %r" % (C.API_BASE_HOST, SV.LOOPBACK))
    add("api_contract_prefix_match", C.API_PATH_PREFIX == SV.API_PREFIX,
        "契约 %r vs 实现 %r" % (C.API_PATH_PREFIX, SV.API_PREFIX))

    # ---- 8. 错误码封闭：契约列的 code 必须是实现里真会抛的 ----------
    # ⚠ 扫描范围是 `api/` **整个包**，不是只有 router.py：
    #   `not-found` / `method-not-allowed` 来自 router.py 的 HttpError，
    #   而 `bad-request` / `origin-rejected` / `non-loopback` /
    #   `cors-not-allowed` 是 server.py 的 `_reject()` 抛的，
    #   `internal` 是 dispatch 的兜底 —— 只扫 router 会误报"契约列了但找不到"。
    real_codes = set()
    api_dir = os.path.join(PROD, "src", "api")
    for dirpath, dirnames, filenames in os.walk(api_dir):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for fn in filenames:
            if not fn.endswith(".py"):
                continue
            text = open(os.path.join(dirpath, fn), encoding="utf-8").read()
            # HttpError(4xx, "code", …) 与 _reject(4xx, "code", …) 两种形态
            for m in re.finditer(r'(?:HttpError|_reject)\s*\(\s*[^,]+,\s*"([a-z0-9\-]+)"',
                                 text):
                real_codes.add(m.group(1))
            # error_response 的兜底分支：error_response(500, "internal", …)
            for m in re.finditer(r'error_response\s*\(\s*\d+\s*,\s*"([a-z0-9\-]+)"',
                                 text):
                real_codes.add(m.group(1))
    missing_codes = sorted(set(C.API_ERROR_CODES) - real_codes)
    extra_codes = sorted(real_codes - set(C.API_ERROR_CODES))
    # ---- 8. 凭据清除 CLI 缝（唯一允许界面调用的破坏性子进程）----
    _purge_cli_checks(add)

    add("api_contract_error_codes_exist", not missing_codes,
        "契约列了但 api/ 里找不到的 code：%s；实现里有但契约没列：%s"
        % (missing_codes or "无", extra_codes or "无"))

    if verbose:
        for name, ok, detail in out:
            print("[%s] %-38s %s" % ("OK" if ok else "FAIL", name, detail))
    return all(ok for _n, ok, _d in out), out


def _purge_cli_checks(add):
    """凭据清除 CLI 缝（UI「Clear credentials」调的那条路）—— **只做无副作用核对**。

    ⚠ 这里**绝不**带 `--yes` 真跑 purge：那会删掉当前用户真实的凭据（不是本套件
    该碰的东西）。核查方式改成两条**非破坏性**断言：

    1. 不带 `--yes`（stdin 也不是终端）→ 必须 `RC_SKIPPED`，且**生产配置一字未动**
       （sha256 前后一致）—— 这正是"默认安全行为没被 UI 需求改掉"的证据；
    2. 界面声明的那几个开关，逐个都能在 CLI 源码里找到（改名即红）。

    UI 侧那份常量（`PURGE_CLI_ARGS` 等）与这里同源：契约若与真实 CLI 分叉，本块先红。
    """
    import hashlib
    import subprocess

    from ui import contract as C          # 本模块在被 static_audit 调用时上下文不同，
    #                                       所以这里自己导入，不依赖调用方作用域。

    script = os.path.join(PROD, "src", "autologin.py")
    if not os.path.isfile(script):
        add("purge_cli_entry_exists", False, "找不到 CLI 入口：%s" % script)
        return
    add("purge_cli_entry_exists", True, "入口 %s" % script)

    conf_path = os.path.join(PROD, "data", "config.json")

    def _fp():
        if not os.path.isfile(conf_path):
            return None
        h = hashlib.sha256()
        with open(conf_path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    before = _fp()
    try:
        proc = subprocess.run(
            [sys.executable, "-B", script, C.PURGE_CLI_SENTINEL],
            cwd=PROD, stdin=subprocess.DEVNULL, capture_output=True, timeout=180)
        rc = proc.returncode
    except Exception as e:                                   # noqa: BLE001
        add("purge_cli_no_yes_is_skipped", False, "跑不起来：%r" % (e,))
        return
    add("purge_cli_no_yes_is_skipped", rc == C.ExitCode.SKIPPED,
        "不带 --yes → rc=%s（期望 %s = 取消且一个文件都不动）"
        % (rc, C.ExitCode.SKIPPED))
    after = _fp()
    add("purge_cli_no_yes_touches_nothing", before == after,
        "config.json 指纹 %s → %s（必须一致）"
        % (str(before)[:12], str(after)[:12]))

    try:
        with open(os.path.join(PROD, "src", "cli", "main.py"),
                  encoding="utf-8") as fh:
            cli_src = fh.read()
    except OSError as e:
        add("purge_cli_flags_present", False, "读不到 cli/main.py：%s" % e)
        return
    missing = [f for f in C.PURGE_CLI_ARGS if f not in cli_src]
    add("purge_cli_flags_present", not missing,
        "界面声明的开关 %s 都在 CLI 源码里（缺 %s）"
        % (list(C.PURGE_CLI_ARGS), missing or "无"))


def ROUTE_PAIRS(router_mod):
    """从路由表取出 `(method, path)` 对（惰性装配优先）。"""
    if not router_mod.ROUTE_TABLE:
        router_mod.build_routes()
    return list(router_mod.ROUTE_TABLE.keys())


if __name__ == "__main__":
    ok, rows = run()
    failed = [n for n, o, _d in rows if not o]
    print("\n" + "=" * 70)
    print("contract_check 小结：%d/%d 通过%s"
          % (len(rows) - len(failed), len(rows),
             "" if not failed else "；失败：" + "、".join(failed)))
    print("=" * 70)
    sys.exit(0 if ok else 1)
