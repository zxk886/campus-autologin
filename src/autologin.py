# -*- coding: utf-8 -*-
"""校园网自动登录 · **兼容门面**（facade）。

2026-10-01 分层重构后，真正的实现在：

    core/      常量 · 日志 · 加密 · 进程 · 校园网判定   （不依赖本项目其它层）
    database/  状态与配置的原子读写 · 跨进程锁 · 残留临时文件清理
    network/   带源地址绑定的 HTTP · 网卡与 SSID 查询
    portal/    AILK 门户探测 · RSA 加密 · 验证码 OCR · 登录提交
    service/   守望常驻骨架 · 单实例 · Windows 服务
    application/ 应用层：登录编排 · 守望业务 · 统一状态查询（2026-10-02 Phase 1）
    ui/        UI ↔ 后端接口契约（只声明不实现）
    cli/       命令行入口 · 退出码

本文件**不含任何业务逻辑**，只做三件事：

1. 把上面各层的名字**原样再导出**，于是所有旧调用方继续按 `autologin.X` 使用、
   一行都不用改 —— 包括 `.bat` 脚本、`selftest.py`、`tests/harness/`，
   以及计划任务里的 `python src/autologin.py --watch`。
2. `__main__` 时转交 `cli.main._cli()`，命令行行为与重构前完全一致。
3. 提供**属性写入广播**兼容层（见文末 `_FacadeModule`）。

要改业务行为，请改各层模块，**不要改这里**。
"""

import base64
import ctypes
import ctypes.wintypes as wt
import http.client as _httpclient
import http.cookiejar as _cookiejar
import json
import os
import random
import re
import shutil
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import sys as _sys
import types as _types

# ---- 各层再导出（含下划线私有名：验收 harness 直接用它们）----
from core.constants import (
    USAGE, CONF_PATH, LOG_PATH, STATE_PATH, PORTAL_BASE, RSA_PUB_B64, FALLBACK_PARAMS,
    PROBE_URLS, UA, MANUAL_PROMPT_COOLDOWN, WAIT_NET_MAX, WAIT_NET_STEP, PROBE_TIMEOUT,
    WAIT_NET_PROBE_TIMEOUT, PROBE_FAST_DEADLINE, PROBE_TOTAL_DEADLINE,
    CAPTCHA_TIMEOUT, CAPTCHA_CODE_DIGITS, OCR_RETRY_COOLDOWN, OFFLINE_CONFIRM_TRIES,
    OFFLINE_CONFIRM_STEP, OFFLINE_CONFIRM_BUDGET, DETERMINISTIC_FAIL_HINTS,
    CAMPUS_SSID_PREFIXES, CAMPUS_IP_HINTS, CAMPUS_ON, WATCH_SSID_PREFIX, WATCH_INTERVAL,
    WATCH_MIN_GAP, WATCH_OFFLINE_EVERY, WATCH_SSID_REFRESH, WATCH_HEARTBEAT_INTERVAL, WATCH_MUTEX,
    WATCH_PID_FILE, WATCH_PID_STALE_GRACE, WATCH_JOIN_TIMEOUT, PHASE_STARTING,
    PHASE_NETWORK_UNKNOWN, PHASE_NOT_CAMPUS, PHASE_ONLINE, PHASE_OFFLINE,
    PHASE_WAITING_BACKOFF, PHASE_AUTHENTICATING, PHASE_SUCCESS, PHASE_UNCONFIRMED,
    PHASE_FAILED, BACKOFF_STEPS, TAKEOVER_BACKOFF, STATE_MUTEX, LOGIN_MUTEX,
    STATE_LOCK_TIMEOUT, SCHEMA_VERSION, RC_OK, RC_NO_CREDENTIAL, RC_OFFLINE, RC_FAILED,
    RC_SKIPPED, RC_TEXT, RESULT_ONLINE, RESULT_LOGIN_OK, RESULT_UNCONFIRMED,
    RESULT_TAKEOVER_NEED, RESULT_FAILED, RESULT_SKIPPED, RESULT_TEXT, RESULT_TO_RC,
    RESULT_ALWAYS_RECORD, _CREATE_NO_WINDOW, BASE_DIR, ROOT_DIR, CAMPUS_OFF, CAMPUS_UNKNOWN,
    # 2026-10-01 服务化新增：服务日志路径与旧计划任务名
    SERVICE_LOG_PATH, TASK_NAME,
    # 2026-10-01 网络健康诊断新增
    WATCH_HEALTH_INTERVAL, DNS_PROBE_HOSTS, DNS_PROBE_TIMEOUT,
    HTTPS_PROBE_URLS, HTTPS_PROBE_TIMEOUT,
)
from core.logio import (
    MANUAL_TAG, LOG_ROTATE_BYTES, set_manual_tag, log, rotate_log, clear_logs,
    # 2026-10-01 服务化新增：服务生命周期日志（与守望日志分开、同在 data/ 下）
    SERVICE_LOG_ROTATE_BYTES, svc_log, _format_line, _write_log_line,
)
from core.mask import (
    # 2026-10-01 P0-2 新增：账号（手机号）脱敏的唯一实现
    MASK, MOBILE_RE, mask_account, mask_text,
)
from core.proc import (
    _pid_alive,
    # 2026-10-03 F4：Windows 控制台命令的统一执行 + 多编码解码。
    # 登记进来是为了让验收沙箱能读到它们、并用 A.<名> = <桩> 打桩
    # （B9.8/B9.9 靠这个打桩 run_windows_text，从而**零 spawn** 地验证调用点）。
    decode_console_output, run_windows_text,
)
from core.campus import (
    campus_ssid_state, campus_ssid_ok, campus_ip_hint,
)
# 2026-10-02 Phase 3：配置中枢。**默认值仍住在 core/constants**（上面那份
# `from core.constants import (...)` 一个字没动），settings 只负责"四层优先级裁决"。
# 再导出这些名字是给固定消费者用的：验收 harness 打桩、未来的界面设置页、selftest。
from core.settings import (
    Settings, SETTINGS_KEYS, ENV_PREFIX, LOG_LEVELS,
    get_setting, settings_explain, apply_cli, parse_env_value,
    portal_base, watch_interval, log_level, log_enabled,
    database_path, service_enabled, system_root, current_user,
)
from core.crypto import (
    RSA_N, _der_read_len, parse_rsa_pubkey, rsa_pkcs1v15_encrypt, encrypt_password, RSA_E,
    _Blob, _blob, dpapi_protect, dpapi_unprotect,
    # 2026-10-01 服务化新增：机器作用域（仅服务以 LocalSystem 运行时用）
    CRYPTPROTECT_LOCAL_MACHINE, _dpapi, dpapi_protect_machine, dpapi_unprotect_machine,
)
from database.store import (
    STALE_TMP_AGE, TMP_NAME_RE, _load_json, load_state, _atomic_write_json, save_state,
    sweep_stale_tmp, record_event, next_backoff, _NamedMutex, update_state, _watch_health,
    finish,
    # 2026-10-03 F6：接管退避按网络身份重置的两个纯函数（登记进来才能被
    # `A.<名> = <桩>` 广播打桩 ⇒ W9.2 才能在离线单测里驱动它们）
    takeover_backoff_seconds, identity_changed,
)
from database.config import (
    load_conf, save_conf, get_credentials,
)
# 2026-10-02 Phase 2：**唯一数据网关**。上层（service/cli/application/portal）
# 一律从这里取状态与事件能力，不再直连 database.store / database.sqlite_store。
# 上面的 `from database.store import (...)` 保留不动 —— 那是**兼容再导出**
# （旧调用方 / 验收 harness 仍按 `autologin.load_state` 用），不是第二条数据路径。
from database.repository import (
    StateRepository, REPO, get_history, ensure_ready, db_status, drift_status,
    export_state, import_state, canonical_digest,
)
from database.purge import (
    # 2026-10-01 P0-1 新增：凭据清除（--purge-credentials 与卸载链路共用的唯一实现）
    CREDENTIAL_KEYS, preview as purge_preview, running_writers as purge_running_writers,
    purge_credentials,
)
from network.health import (
    WIFI_CONNECTED, WIFI_DISCONNECTED, WIFI_UNKNOWN, HEALTH_ONLINE, HEALTH_AUTH_LOST,
    HEALTH_WIFI_DOWN, HEALTH_NO_IP, HEALTH_TEXT, NetworkHealth, wifi_status, probe_dns,
    probe_https, diagnose,
)
from network.http import (
    _OPENER_CACHE, _OPENER_LOCK, _NoRedirect, _SourceHTTPHandler, _opener, http,
)
from network.iface import (
    local_ip, current_ssid, net_identity, _ident_str, _ssid_for_record,
    wlan_interfaces_text,
    # 2026-10-01 状态面板新增：默认网关（纯 ctypes，不起子进程）
    default_gateway,
)
from portal.probe import (
    _PORTAL_RE, _params_from_url, check_online, resolve_portal, portal_index_url,
    # 2026-10-01 状态面板新增：门户状态（在线/待认证/不可达）
    portal_state,
    # 2026-10-03 审计 F11：探测的**内部证据模型**（三态）+ 收集器。
    # `check_online()` 仍在，已变成证据模型之上的兼容层（外部语义逐字不变）。
    # 登记进来是为了让验收沙箱能直接读它、并在需要时打桩。
    ProbeEvidence, collect_probe_evidence, _pick_evidence,
    PROBE_ONLINE, PROBE_CAPTIVE_PORTAL, PROBE_UNKNOWN,
)
from portal.captcha import (
    _ocr_engine, _ocr_failed_at, _OCR_SNIPPET, _CODE_RE, get_captcha_token, get_captcha_image,
    _looks_like_code, _normalize_python_exe, _read_python_path_hint,
    # 2026-10-03 新增：**本门户验证码的形态**校验（与上面的反垃圾 _looks_like_code
    # 分工不同，见 captcha.py 注释）。登记进这里是为了沙箱能读到它并打桩。
    _looks_like_portal_code, _CODE_DIGITS_RE,
    _ocr_interpreter_candidates, _ocr_with_bundled_venv, _call_engine, ocr_captcha,
    # 2026-10-01 状态面板新增：OCR 可用性快照（只看装没装，不跑子进程）
    ocr_status, _ddddocr_in_interpreter,
)
from portal.login import (
    _MSG_RE, _TAG_RE, _TAKEOVER_MARKERS, extract_msg, needs_takeover, _submit_login, do_login,
    prompt_manual_login,
)
from service.watch import (
    _PHASE_BY_RESULT, parse_ts, watch_should_login, _single_instance, watch_pid_path,
    _log_phase, _watch_phase, _watch_settle_ip, _login_worker_thread, _LoginWorker, do_watch,
    _process_cmdline, _pid_is_watcher, _other_watcher_pid, _watch_pid_mid_write,
    _claim_watch_pid,
    # 2026-10-01 状态面板新增：守望运行状态快照
    watch_status,
)
from service.servicectl import (
    # 2026-10-01 状态面板新增：开机自启现状（服务 + 旧计划任务，不需要管理员）
    task_status, autostart_status,
)
from cli.status import (
    # 2026-10-01 状态面板新增：三组十项汇总 / 渲染 / 健康判定
    STATUS_ITEMS, WIFI_TEXT, collect_status, render_status_text, status_health,
)
from cli.main import (
    cmd_set_password, cmd_watch_stop, cmd_purge_credentials, cmd_settings,
    cmd_api, cmd_live_verify, main, _cli,
)
# 2026-10-02 Phase 1：应用层（登录编排 / 守望业务 / 统一状态查询）
from application.login_manager import ensure_login, login
from application.watch_manager import (run_watch_loop, _drain_worker,
                                       # 2026-10-03 F6：退避文案的**唯一**产地
                                       # （抽成模块级才能被单测断言真实输出）
                                       _backoff_reason,
                                       # 2026-10-03 F7：真实耗时的格式化（唯一产地）
                                       _fmt_elapsed)
# 2026-10-02 Phase 4：应用层新增"日志与凭据状态只读查询"（API 层的依赖面之一）
from application.log_manager import (credentials_status, log_path, log_paths,
                                     read_log_tail)
from application import login_manager, log_manager, status_manager, watch_manager
# 2026-10-02 Phase 0 的 0.1：认证主链路真实验收（--live-verify）
from application.live_verify import run_live_verify
# 2026-10-02 Phase 4：localhost HTTP API（只绑 127.0.0.1 · 只依赖 application 层）
from api import router as api_router
from api.server import (LOOPBACK as API_LOOPBACK, API_PREFIX, ApiServer,
                        build_server as build_api_server, check_origin,
                        is_loopback_peer, pick_port, serve_forever as serve_api,
                        # 2026-10-03 F8：端口发现文件（data/api.json）的路径。
                        # 登记进契约的 `Backend.api_discovery_path` ⇒ 界面按契约读它，
                        # 不用自己拼路径、也不用去解析日志。
                        api_discovery_path)


# ---------------------------------------------------------------------------
# 属性写入广播：维持「单一可打桩命名空间」这一既有契约
# ---------------------------------------------------------------------------
# 背景：`tests/harness/sandbox_util.py` 靠 `A.BASE_DIR = <沙箱目录>`、
# `A.check_online = <桩>` 这类**给模块属性赋值**的方式钉路径、替网络。拆包前全程序
# 只有一个模块，赋值天然对全程序生效；拆包后各模块用
# `from core.constants import CONF_PATH` 各自拿到自己的绑定，只改门面的话被测代码
# 读到的仍是旧值 → 96 个验收用例会**静默**失效（最危险的那种失效）。
#
# 因此这里给门面换一个模块类：`autologin.X = v` 会**同时**写进所有「拥有 X 这个名字」
# 的本项目模块，精确复现拆包前的语义。
#
# 移除条件：验收网改用显式补丁接口（如 `sandbox_util.patch("CONF_PATH", v)`）之后，
# 本段连同 `_FacadeModule` 一起删掉即可。
# ---------------------------------------------------------------------------
_PROJECT_PKGS = ("autologin", "api", "application", "core", "database", "domain",
                 "network", "portal", "service", "cli", "ui")
# ⚠ 2026-10-03 F8 补上 `"api"`：**"新增包要登记四处"里漏的第三处**。
#   ①②（`sandbox_util.COPY_TREES` / `static_audit.PKG_DIRS`）早就有 `api`。
#   漏掉它的后果很具体：验收沙箱靠 `A.BASE_DIR = <沙箱>` **广播**重定向数据目录，
#   广播的判据是「名字在该模块 `__dict__` 里」⇒ `api.server` 收不到，
#   于是 `api/server.py` 里的路径常量会指向**生产** `data/`（api_unit 之所以安全，
#   是它自己 purge 后重新 import 才碰巧拿到沙箱值 —— 那个顺序依赖很脆）。
#   ⚠ 2026-10-03 验收更正：上面原写"①②④ 早就有 api 了"是**错的** ——
#   ④ `scripts/打包服务.bat` 的 `--hidden-import` 13 项里**没有 `api`**（`ui` 也没有）。
#   当前服务入口 `winservice.py` 不 import api，所以尚未爆雷；
#   但 `static_audit::project_pkgs_complete` **只比对 ①②**，给的是"已覆盖"的假安全感。


def _project_modules():
    """本项目自己的全部已加载模块（门面 + 各层子模块）。"""
    out = []
    for mod_name, mod in list(_sys.modules.items()):
        if mod is None:
            continue
        if mod_name.split(".")[0] in _PROJECT_PKGS:
            out.append(mod)
    return out


class _FacadeModule(_types.ModuleType):
    def __setattr__(self, name, value):
        super().__setattr__(name, value)
        for mod in _project_modules():
            if mod is not self and name in mod.__dict__:
                try:
                    setattr(mod, name, value)
                except Exception:                      # 只读属性等，忽略
                    pass


_sys.modules[__name__].__class__ = _FacadeModule


if __name__ == "__main__":
    sys.exit(_cli())
