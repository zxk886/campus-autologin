# -*- coding: utf-8 -*-
"""UI ↔ 后端 接口契约（**只声明，不实现**）。

这个文件是「新界面要照着写」的合同，本身**不含任何逻辑**：
只有枚举、字面量类型、数据类、Protocol 和常量表。新 UI 里的每一处取值、
每一条数据形状、每一个后端调用，都应该能在这里找到出处。

配套事实：真正的实现在 `autologin.py`（无界面依赖，可独立运行），
本文件的取值与它**必须一致**；`tests/harness/unit_core.py` 负责把两者对上。

------------------------------------------------------------------------------
一、三层结构（新 UI 只许依赖中间这层）
------------------------------------------------------------------------------

    autologin.py        实现层：网络探测 / 门户认证 / 配置 / 状态 / 日志
          ▲
          │  只通过本文件描述的接口调用
          │
    ui_contract.py      ← 契约层（本文件）
          ▲
          │
    新界面              表现层：布局 / 动画 / 交互

硬规矩：
1. 界面**不得**直接 import autologin 之外的任何后端实现，也不得自己实现网络逻辑。
2. 界面**不得**自己拼 config.json / state.json 的字段名，一律用本文件的数据类。
3. 界面**不得**自己造返回码或结果文案，一律用本文件的 `ExitCode` / `RunResult`。

------------------------------------------------------------------------------
二、线程与阻塞约定（最容易踩的地方）
------------------------------------------------------------------------------

- `Backend` 里的**探测与认证类**方法都会**阻塞**（`probe_online` 最坏约 3 秒 /
  2026-10-02 起三探针并发 + deadline 收口）：
  `probe_online` / `resolve_portal` / `run_login` / `run_diagnose`。
  **必须放到后台线程**，回来时用 `after()` 切回 Tk 主线程改控件。
- **读写状态类**方法很快（本地 JSON，<10ms），可以在主线程直接调：
  `load_conf` / `save_conf` / `get_credentials` / `load_state` / `read_log_tail`。
- `run_login` 内部有**全局互斥锁**（`LOGIN_MUTEX`），同一时刻只允许一个认证：
  界面连点「立即登录」不会并发提交，第二次会拿到 `ExitCode.SKIPPED` 或直接排队。
  界面仍应自己做「点击 → 禁用按钮」的防抖，这是体验问题，不是正确性问题。
- 界面**不得**启动任何端口 / HTTP 服务；也**不得**自己起子进程去认证，
  唯一合法入口是 `run_login(force=...)`。
  ⚠ **唯一的例外**：凭据清除（`Clear credentials`）—— 它**不是**认证，而是用户
  显式要求的破坏性操作，且**必须复用后端 CLI 的同一份实现**（见文件末尾
  `PURGE_CLI_*`）。界面不得自建第二套删除逻辑，也不得只删主来源就宣称"已清除"。

------------------------------------------------------------------------------
三、耗时参考（2026-10-02 复测，用于设计 loading 态）
------------------------------------------------------------------------------

    probe_online()    在线 → ~0.17s；离线 → 最坏 3.0s
                      （三探针**并发**：拿到强证据/门户证据立刻返回；
                       全无响应时 1.2s 收口；已有弱证据才等满 3.0s）
    run_login()       取码 + OCR + 提交 → 约 1~3s（不含网络等待；实测一次 4s）
    read_log_tail()   <5ms（本地读文件）
    load_state()      <5ms
    collect_status(deep=False)  <30ms（纯本地；`verify_watch_cmdline=True` 时
                                要多一次 PowerShell 约 0.5s，浅探测默认跳过）
    collect_status(deep=True)   在线 ~1s；离线约 4s（DNS+HTTPS+门户探测各自有上限）

所以：进状态页先渲染「检测中…」再异步探测；不要同步等。
状态页的推荐节奏：同步 `collect_status(deep=False)` 先把本地项画出来，
再在后台线程跑 `collect_status(deep=True)`，回来用 `after()` 覆盖那几行。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Literal, Mapping, Optional, Protocol, Sequence, runtime_checkable

__all__ = [
    # 词汇表
    "ExitCode", "RunResult", "RUN_RESULT_TEXT", "RESULT_TO_EXIT",
    "RESULT_ALWAYS_RECORD", "Phase",
    # 数据形状
    "Credentials", "AppConfig", "NetworkStatus", "PortalTarget",
    "HistoryEvent", "NetworkSnapshot", "WatchHealth", "RunState",
    "StatusItem", "StatusGroup", "STATUS_GROUPS",
    # 能力
    "Backend", "UiPage",
    # 常量
    "TASK_NAME", "LOGIN_MUTEX", "WATCH_PID_FILE", "PROBE_URLS",
    "PORTAL_BASE", "DIAG_CHECKS", "DiagCheck", "PAGE_IDS",
    # Phase 3 配置系统（设置页）
    "SETTINGS_KEYS", "SETTINGS_SOURCES", "SETTINGS_FIELDS", "LOG_LEVELS",
    # Phase 5 HTTP API 契约（跨进程前端：Flutter / WebView2）
    "ApiContract", "ApiEndpoint",
    "StatusDTO", "NetworkStatusDTO", "PortalStatusDTO", "WatchStatusDTO",
    "ServiceStatusDTO", "HealthDTO", "StatusMetaDTO",
    "LoginRequest", "LoginResponse", "ConfigDTO", "ConfigItemDTO",
    "LogsDTO", "LogEntry", "CredentialsStatus",
    "HistoryDTO", "HistoryItemDTO",
    "API_BASE_HOST", "API_PATH_PREFIX", "API_CONTRACT_VERSION",
    "API_CONTENT_TYPE", "API_ERROR_CODES", "API_ERROR_FIELDS",
    "API_ENDPOINTS", "API_RESPONSE_TYPES",
    "PURGE_CLI_SENTINEL", "PURGE_CLI_ARGS", "PURGE_CLI_ENTRY_RELPATH",
    "PURGE_CLI_INTERPRETER_RELPATHS", "PURGE_CLI_PYTHON_HINT_RELPATH",
    "PURGE_CLI_REQUIRED_CREDENTIAL_FIELDS",
    "API_LONG_TIMEOUT_SEC", "API_DEFAULT_TIMEOUT_SEC", "LOG_LEVEL",
    "STATUS_DTO_FIELDS", "STATUS_DTO_PATHS", "NETWORK_DTO_FIELDS",
    "PORTAL_DTO_FIELDS", "WATCH_DTO_FIELDS", "SERVICE_DTO_FIELDS",
    "HEALTH_DTO_FIELDS", "META_DTO_FIELDS",
    "LOGIN_REQUEST_FIELDS", "LOGIN_RESPONSE_FIELDS", "LOGIN_RESPONSE_PATHS",
    "CONFIG_DTO_FIELDS", "CONFIG_ITEM_FIELDS", "LOGS_DTO_FIELDS",
    "HISTORY_DTO_FIELDS", "HISTORY_ITEM_FIELDS", "HISTORY_DTO_PATHS",
    "LOG_ENTRY_FIELDS", "CREDENTIALS_STATUS_FIELDS", "API_ENDPOINT_FIELDS",
]


# ===========================================================================
# 1. 词汇表 —— 界面显示文案的唯一来源
# ===========================================================================

class ExitCode(IntEnum):
    """进程退出码 / `run_login()` 的返回值。

    `autologin.py:201-205` 是唯一定义处；README、各 .bat、自检、界面都按这张表。
    """

    OK = 0              # 已在线 / 认证成功
    NO_CREDENTIAL = 1   # 没配账号密码，或拿不到 wlanuserip（环境问题）
    OFFLINE = 2         # 仅 --check 语义：当前未联网
    FAILED = 3          # 登录失败 / 需要接管
    SKIPPED = 4         # 本轮跳过：非校园网 / 未知网络 / 已有认证在跑 / 退避中


RunResult = Literal[
    "online",          # 已在线，脚本没动手
    "login-ok",        # 脚本自动认证成功
    "unconfirmed",     # 认证中网络被切换，无法确认（既不算成功也不算失败）
    "takeover-need",   # 账号在别处在线，等用户确认
    "failed",          # 登录失败
    "skipped",         # 本轮跳过（未满足认证条件）
]
"""`state.json` 的 `last_result` 与 `history[].r` 取值域。

⚠ 这是**封闭集合**：出现集合外的值说明写入方出了 bug，界面应按「未知」兜底
（显示原样字符串，不要抛异常）—— 实测过历史数据里存在未知值的情况。
"""

RUN_RESULT_TEXT: Mapping[RunResult, str] = {
    "online": "已在线，脚本没动手",
    "login-ok": "脚本自动认证成功",
    "unconfirmed": "认证中网络被切换，无法确认",
    "takeover-need": "账号在别处在线，等确认",
    "failed": "登录失败",
    "skipped": "本轮跳过（未满足认证条件）",
}
"""结果 → 中文文案。界面「上一轮」摘要与自检报告共用这一张表。"""

RESULT_TO_EXIT: Mapping[RunResult, ExitCode] = {
    "online": ExitCode.OK,
    "login-ok": ExitCode.OK,
    "unconfirmed": ExitCode.OK,        # 不是失败：无法确认 ≠ 失败，但也别当成功
    "skipped": ExitCode.SKIPPED,
    "takeover-need": ExitCode.FAILED,
    "failed": ExitCode.FAILED,
}

RESULT_ALWAYS_RECORD: Sequence[RunResult] = ("login-ok", "failed", "takeover-need")
"""这些结果**每次都记流水**；其余结果与上一条相同时只留一条，避免刷屏。"""


Phase = Literal[
    "IDLE", "NOT_CAMPUS", "WAIT_NET", "PROBING", "AUTHENTICATING",
    "ONLINE", "FAILED", "BACKOFF", "TAKEOVER_NEED", "STOPPED",
]
"""守望进程的当前阶段（`state.json` → `watch.phase`）。

界面可直接把 `watch.phase` 当「服务诊断」的细节展示；未在集合内的值按原样显示。
"""


# ===========================================================================
# 2. 数据形状 —— 界面只认这些字段，不认 JSON 里的其它键
# ===========================================================================

@dataclass(frozen=True)
class Credentials:
    """一对已解密的宽带凭据（`get_credentials()` 的返回）。

    ⚠ 明文口令只在内存里存在；**绝不允许**写进日志、state.json 或任何文件。
    """

    username: str
    password: str        # 已由 DPAPI 解密；未配置时为空串


@dataclass(frozen=True)
class AppConfig:
    """`data/config.json` 的形状。

    磁盘上只允许出现 `password_dpapi`（Base64 的 DPAPI 密文，仅当前 Windows
    用户可解密）。明文字段 `password` 即使历史上被写过，也会在下次 `save_conf`
    时被无条件清掉 —— 界面不要读它。
    """

    username: str = ""
    password_dpapi: str = ""       # Base64(DPAPI 密文)
    source_ip: str = ""            # 可选：多网卡时指定出口 IP
    password_plain_forbidden: str = ""   # 仅用于文档说明：永远为空，界面勿用


@dataclass(frozen=True)
class NetworkStatus:
    """一次探测的结果（`probe_online()` 的返回）。"""

    online: bool                   # 是否已联网
    portal_url: Optional[str] = None   # 未联网时捕获到的门户重定向 URL
    ssid: str = ""                 # 当前 Wi-Fi 名（读不到为空串）
    local_ip: str = ""             # 本机 IP（读不到为空串）


@dataclass(frozen=True)
class PortalTarget:
    """门户地址与认证参数（`resolve_portal()` 的返回）。

    `params` 形如 `{"wlanuserip": ..., "wlanacname": ..., "nasip": ..., ...}`，
    随门户下发的 URL 变化，**不要假设固定键集**。
    """

    portal_base: str               # 形如 http://218.26.145.168:8090
    params: Mapping[str, str]


@dataclass(frozen=True)
class HistoryEvent:
    """`state.json` → `history[]` 的一条流水。"""

    t: str                         # "YYYY-MM-DD HH:MM:SS"
    r: str                         # RunResult（按 run_result 取值，但可能是未知值）
    reason: str = ""               # 可选，如 "not-campus"
    ssid: str = ""                 # 可选，当时连的 Wi-Fi 名


@dataclass(frozen=True)
class NetworkSnapshot:
    """`state.json` → `network`，最后一次认证时的网络身份。"""

    ssid: str = ""
    ip: str = ""
    last_seen_at: int = 0          # Unix 秒


@dataclass(frozen=True)
class WatchHealth:
    """`state.json` → `watch`，守望进程自报的健康度。

    界面判断「守望是否在跑」应**同时**看这里和 `watch.pid` 对应进程是否存在：
    进程被杀时这段 JSON 会停止更新，单看 `running=true` 会误判。
    """

    pid: int = 0
    started_at: int = 0            # Unix 秒
    last_tick: int = 0             # Unix 秒；超过 max(6×interval, 60) 秒没动即可视为卡死
    interval: int = 5              # 巡检间隔（秒）
    running: bool = False          # ⚠ 进程被强杀时该值会残留为 True
    last_trigger: int = 0
    phase: str = ""                # Phase 之一
    authenticating: bool = False


@dataclass(frozen=True)
class RunState:
    """`data/state.json` 的形状（`schema_version = 2`）。

    ⚠ 读取时必须对每个字段做类型兜底：实测历史数据里出现过
    `login_count` 是字符串、`last_ok` 是数字、整个 state 是 list 的情况。
    """

    schema_version: int = 2
    last_result: str = ""          # RunResult
    last_error: str = ""           # 失败原因（成功类结果会清空）
    last_ok: str = ""              # 最后一次**运行**的时间（不管成功失败）
    last_login_ok: str = ""        # 最后一次**认证成功**的时间 ← 界面显示"最近认证"用这个
    login_count: int = 0           # 累计自动认证成功次数
    fail_streak: int = 0           # 连续失败次数（退避用）
    next_attempt_at: int = 0       # Unix 秒；到这个点之前不会再提交
    network: NetworkSnapshot = field(default_factory=NetworkSnapshot)
    watch: WatchHealth = field(default_factory=WatchHealth)
    history: Sequence[HistoryEvent] = ()


# ===========================================================================
# 2.5 状态面板的形状 —— 「网络 / 认证 / 服务」三组十项
# ===========================================================================
#
# 这是状态页的**唯一布局来源**：界面按 `STATUS_GROUPS` 的顺序与标题渲染，
# 每一项的显示名用 `label`，值取 `collect_status()` 结果里 `key` 指示的路径。
# 界面**不要**自己写死"WiFi/SSID/IP/网关"这类字面量 —— 后端加一项时这里同步加，
# `tests/harness/static_audit.py` 会核对契约与后端（`cli/status.py::STATUS_ITEMS`）
# 的组、标题、显示名、顺序完全一致，并对每条 `key` 做真实取值检查。

@dataclass(frozen=True)
class StatusItem:
    """状态面板上的一行。

    `key` 是 `collect_status()` 结果里的**取值路径**（点号分隔，如 `network.ssid`）；
    该路径上取到的一定是**可以直接显示的字符串**（后端已经把枚举/布尔译成中文，
    界面不需要再维护一份文案表）。取不到值时按"—"显示。
    """

    key: str
    label: str                    # 显示名
    source: str                   # 数据来源（后端函数名 / state 字段），仅供排障
    blocking: bool = False        # True = 该行的取值会发网络请求（必须放后台线程）


@dataclass(frozen=True)
class StatusGroup:
    """状态面板的一组（标题 + 若干行）。"""

    key: str                      # `collect_status()` 结果里的一级键
    title: str
    items: Sequence[StatusItem]


STATUS_GROUPS: Sequence[StatusGroup] = (
    StatusGroup("network", "网络", (
        StatusItem("network.wifi_text", "WiFi", "network.health.wifi_status"),
        StatusItem("network.ssid", "SSID", "network.iface.wlan_interfaces_text"),
        StatusItem("network.ip", "IP", "network.iface.local_ip"),
        StatusItem("network.gateway_text", "网关", "network.iface.default_gateway"),
    )),
    StatusGroup("auth", "认证", (
        StatusItem("auth.portal_text", "门户状态", "portal.probe.portal_state", True),
        StatusItem("auth.last_login", "最近登录", "state.json: last_login_ok/login_count"),
        StatusItem("auth.ocr_text", "OCR状态", "portal.captcha.ocr_status"),
    )),
    StatusGroup("service", "服务", (
        StatusItem("service.watch_text", "Watch运行状态", "service.watch.watch_status"),
        StatusItem("service.db_text", "数据库状态", "database.repository.db_status"),
        StatusItem("service.autostart_text", "自动启动状态", "service.servicectl.autostart_status"),
    )),
)
"""三组十项。`blocking=True` 的那一行（门户状态）在 `deep=True` 时才会真的发请求；
`collect_status(deep=False)` 下所有行都是"本地即时可得的"，整页可以同步渲染。"""


# ===========================================================================
# 3. 后端能力 —— 新界面允许调用的全部方法，一个不多
# ===========================================================================

@runtime_checkable
class Backend(Protocol):
    """界面视角下的后端。实现体是 `autologin.py`（模块级的函数集合）。

    本 Protocol 只声明**界面确实需要**的那部分；`autologin.py` 里还有大量
    内部函数（RSA、OCR、HTTP 细节）**不属于**契约，界面不要碰。
    """

    # ---- 3.1 网络探测（阻塞，须放后台线程）----
    def probe_online(self, source_ip: Optional[str] = None,
                     timeout: float = 6) -> NetworkStatus:
        """探测是否已联网；未联网时带回门户重定向 URL。"""
        ...

    def resolve_portal(self, source_ip: Optional[str] = None,
                       probe: Optional[NetworkStatus] = None
                       ) -> PortalTarget:
        """解析门户地址与认证参数。

        `probe` 传入已经拿到的探测结果可省一次探测（离线时那次探测最坏约 3 秒），
        界面「检测 → 立即登录」这条链路务必把结果透传下去。
        """
        ...

    # ---- 3.2 环境信息（阻塞但很快）----
    def current_ssid(self) -> str:
        """当前 Wi-Fi 名；读不到返回空串（不抛异常）。"""
        ...

    def local_ip(self) -> str:
        """本机 IP；读不到返回空串。"""
        ...

    # ---- 3.3 凭据（主线程可用）----
    def load_conf(self) -> AppConfig:
        """读配置；读不到有效内容时自动回退 `config.json.bak`。"""
        ...

    def save_conf(self, conf: AppConfig) -> None:
        """原子写配置（临时文件 + os.replace），写前留一份 `.bak`。

        ⚠ 会**无条件清掉**明文 `password` 字段；界面只要交 `username` 与
        `password_dpapi` 即可，加密由 `protect_password()` 负责。
        """
        ...

    def get_credentials(self, conf: AppConfig) -> Credentials:
        """取账号 + 解密后的口令。解密失败时口令为空串（会写日志，不抛异常）。"""
        ...

    def protect_password(self, plain: str) -> str:
        """明文口令 → Base64(DPAPI 密文)。仅在用户点「保存账号」时调用。"""
        ...

    # ---- 3.4 认证（阻塞，须放后台线程；内部有全局互斥）----
    def run_login(self, force: bool = False) -> ExitCode:
        """跑一次完整认证流程，返回 ExitCode。

        `force=True` 表示用户手动点的（跳过"已在线"的短路，但仍保留
        "动手前复查"）；`force=False` 表示自动巡检。
        界面严禁自己起子进程认证 —— 这里已经是唯一入口。
        """
        ...

    def set_manual_tag(self, tag: str) -> None:
        """给本轮日志打标记（如 `"UI手动"`），用于事后区分手动与计划任务。

        ⚠ 全局状态，调用后记得复位（`set_manual_tag("")`）。
        """
        ...

    # ---- 3.4b 状态汇总（状态页的唯一取数入口）----
    def collect_status(self, deep: bool = True,
                       source_ip: Optional[str] = None) -> Mapping[str, object]:
        """「网络 / 认证 / 服务」三组十项的运行状态（形状见 `STATUS_GROUPS`）。

        `deep=False` → **不发任何网络请求、不起 netsh/PowerShell**，只读本地
        （本机 IP、默认网关、state.json、campus.db、watch.pid、服务/计划任务注册状态）。
        界面**首屏先渲染 `deep=False`**，再在后台线程里跑一次 `deep=True` 把探测项补上。

        `deep=True` → 会阻塞：一次 netsh + DNS（≤3s）+ HTTPS（≤6s），公网不通时
        最多再发 3 次 HTTP 探门户（每次 ≤6s）。**必须放后台线程**。

        取到的都是**可直接显示的字符串**（后端已把状态码译成中文）；缺值显示"—"。
        """
        ...

    # ---- 3.4c 配置（Phase 3：设置页的唯一取数入口）----
    def settings_snapshot(self) -> Mapping[str, object]:
        """五项受管配置的**生效值 + 来源**（形状见 `SETTINGS_KEYS` / `SETTINGS_FIELDS`）。

        每项是 `{"key","value","source","flag","env","default_from","doc"}`：
          · `value`  已按 ①CLI > ②环境变量 > ③config.json > ④默认值 裁决完
          · `source` `"cli"` / `"env"` / `"config"` / `"default"` —— **谁定的**
        设置页要同时显示这两项：只显示值的话，用户改了配置却不生效、
        界面上还写着旧值，根本看不出是哪一层压住了哪一层。

        ⚠ **只读**：不写盘、不改进程内覆盖层。改配置请写 `config.json`
        （`save_conf`），或让用户改环境变量 / 命令行。
        """
        ...

    # ---- 3.5 状态与日志（主线程可用）----
    def load_state(self) -> RunState:
        """读 `state.json`。文件缺失 / 损坏时返回默认值，不抛异常。"""
        ...

    def read_log_tail(self, max_lines: int = 800) -> str:
        """读日志末尾若干行（UTF-8）。

        超过上限时应在开头插入一行省略提示。具体行数上限由界面决定，
        800 是历史沿用的取值。
        """
        ...

    def clear_logs(self, include_archive: bool = False) -> None:
        """清空日志（可选连带删掉 512KB 轮转归档 `.old`）。"""
        ...

    def log_path(self) -> str:
        """日志文件的绝对路径（界面只用来显示，不要自己拼路径）。"""
        ...

    def api_discovery_path(self) -> str:
        """本地 API「端口发现文件」的绝对路径（`data/api.json`，F8 新增）。

        **API 没起时该文件不存在** —— 界面要先判存在再读。读到后按里面的
        `port` / `address` / `prefix` 拼 URL，**不要去解析日志**（日志是全局追加流，
        早就几十 KB 了，"第一行就是地址"只在刚启动完那一刻成立）。
        """
        ...


# ===========================================================================
# 4. 页面契约 —— 新界面每个页都要满足
# ===========================================================================

PageId = Literal["status", "logs", "settings", "about", "diag"]
PAGE_IDS: Sequence[PageId] = ("status", "logs", "settings", "about")
"""产品的**必需**页面。`"diag"`（诊断中心）是可选扩展 —— v2 设计里加过，
新界面若保留，按下面的 `DiagCheck` 契约实现即可。"""


@runtime_checkable
class UiPage(Protocol):
    """一个页面必须提供的能力。

    生命周期约定（顺序固定）：
        build(parent)  → 只建一次，创建控件与画布 item
        layout(w, h)   → 尺寸变化时重排；必须可重入（会被反复调）
        show()         → 切到本页；应刷新数据 + 启动本页动画
        hide()         → 切走；应**停掉全部定时器**（动画/自动刷新），否则后台空转

    两条硬性要求：
    1. `layout()` 必须在窗口被缩到最小尺寸时也不越界（历史上反复出过
       "值列被窗口右边缘裁掉" 的 bug）。
    2. `hide()` 之后不得再有 `after()` 回调在跑 —— 泄漏的定时器会让
       关窗时报 TclError，也会让 CPU 悄悄涨上去。
    """

    def build(self, parent: object) -> None: ...
    def layout(self, width: int, height: int) -> None: ...
    def show(self) -> None: ...
    def hide(self) -> None: ...


# ===========================================================================
# 5. 诊断项的契约（可选扩展页）
# ===========================================================================

@dataclass(frozen=True)
class DiagCheck:
    """一条诊断项。界面只负责展示，判定逻辑由后端提供。"""

    key: str                # 唯一标识
    group: str              # 分组标题：网络诊断 / 认证诊断 / 服务诊断
    label: str              # 显示名
    backend_call: str       # 对应 Backend 上的方法名（空串 = 纯本地检查）
    blocking: bool = False  # 是否会阻塞（True 则必须放后台线程）


DIAG_CHECKS: Sequence[DiagCheck] = (
    DiagCheck("wifi",     "网络诊断", "WiFi 连接",    "current_ssid"),
    DiagCheck("ssid",     "网络诊断", "SSID",         "current_ssid"),
    DiagCheck("ip",       "网络诊断", "IP 获取",      "local_ip"),
    DiagCheck("internet", "网络诊断", "Internet 访问", "probe_online",  True),
    DiagCheck("portal",   "认证诊断", "门户访问",      "resolve_portal", True),
    DiagCheck("params",   "认证诊断", "参数获取",      "resolve_portal", True),
    DiagCheck("dpapi",    "认证诊断", "DPAPI 加密",   "protect_password"),
    DiagCheck("ocr",      "认证诊断", "OCR 识别",      ""),
    DiagCheck("watch",    "服务诊断", "守望进程",      ""),
    DiagCheck("task",     "服务诊断", "计划任务",      ""),
    DiagCheck("db",       "服务诊断", "状态数据库",    "load_state"),
)
"""11 条检查项。每组语义：
   网络诊断   —— 现在这台机器能不能上网
   认证诊断   —— 真要去认证的话，链路是否齐全（不提交认证）
   服务诊断   —— 后台是否在正常工作（守望 / 计划任务 / 状态库）
"""


# ===========================================================================
# 6. 常量 —— 界面需要的少量固定值
# ===========================================================================

TASK_NAME = "CampusNet-AutoLogin"
"""Windows 计划任务名。守望与开机自动认证都挂在它下面。"""

LOGIN_MUTEX = "CampusNetAutoLogin-Login"
"""全局认证互斥锁名。同一时刻只允许一个认证在跑。"""

WATCH_PID_FILE = "watch.pid"
"""守望进程 PID 文件名（位于数据目录下）。"""

PORTAL_BASE = "http://218.26.145.168:8090"
"""门户兜底地址。正常路径下应使用 `resolve_portal()` 解析出的真实地址。

⚠ Phase 3 起这是 **`portal.url` 的默认值**，不是配置本体：实际生效值走
`settings_snapshot()` 的四级优先级链（CLI > 环境变量 > config.json > 这里）。
"""

# ---------------------------------------------------------------------------
# 配置系统（Phase 3）—— 设置页的形状声明
# ---------------------------------------------------------------------------
SETTINGS_KEYS: Sequence[str] = (
    "portal.url", "watch.interval", "log.level", "database.path", "service.enabled",
)
"""五项受管配置的键名，**顺序即设置页的显示顺序**，不要自行增删或调序。"""

SETTINGS_SOURCES: Sequence[str] = ("cli", "env", "config", "default")
"""`source` 字段的合法取值（从高优先级到低优先级）。"""

LOG_LEVELS: Sequence[str] = ("debug", "info", "warn", "error")
"""`log.level` 的合法取值。选 `debug` 会显著增加日志量（默认 `info`）。"""

SETTINGS_FIELDS: Sequence[str] = (
    "key", "value", "source", "flag", "env", "default_from", "doc",
)
"""`settings_snapshot()` 每项的字段名。`flag`/`env` 是"怎么覆盖它"的提示文案，
`default_from` 指向内置默认值的出处（便于界面显示"当前用的是默认值"）。"""

PROBE_URLS: Sequence[str] = (
    "http://connect.rom.miui.com/generate_204",   # 标准 204 探针，最快
    "http://223.5.5.5/",                          # 阿里 DNS，兜底
    "http://www.baidu.com/",                      # 最后兜底
)
"""联网探测的三个地址，按顺序试。前两个不通时最坏要走完三个，约 18 秒。"""

DIAG_TIMEOUT_PROBE = 6      # 单次联网探测超时（秒）
DIAG_TIMEOUT_PORTAL = 3     # 门户可达性探测超时（秒）
WATCH_INTERVAL_DEFAULT = 5  # 守望默认巡检间隔（秒）
WATCH_MIN_GAP = 60          # 两次真实认证之间的最小间隔（秒）


# ===========================================================================
# 7. HTTP API 契约 —— 跨进程前端（Flutter Desktop / WebView2）的对接形状
# ===========================================================================
#
# 前面 1~6 节是「**同进程**界面」的契约（Python 直接 import 后端）。
# 本节是「**跨进程**界面」的契约：前端通过 `http://127.0.0.1:<自动端口>/api/*`
# 与后端说话，两边**不共享内存、不共享类型**，所以形状必须在这里写死成
# 「字段名 + 类型 + 取值范围」三件事，各自各写一份必然漂移。
#
# 实现侧对应 `src/api/`（纯标准库 `http.server`），启动方式：
#
#     python src/autologin.py --api            # 端口自动分配
#     python src/autologin.py --api-port=8788  # 指定端口
#
# 实际地址看 `data/autologin.log` 第一行（`本地 API 已启动：http://…`）。
#
# ---- 两条给前端的事实（都是本项目的既有裁定，不是建议）------------------
#
# ① **没有任何端点返回用户名或口令。** 连 DPAPI 密文也不返回。
#    需要提示用户"还没配账号"时读 `ConfigDTO.credentials`（只有布尔 + 一句说明）。
#    任何"把凭据通过 HTTP 取出来"的设计在本项目里是**被禁止**的 ——
#    浏览器里任意脚本都能打这个端口。
#
# ② **端点全部只读或"触发一次动作"，没有"改配置"的入口。**
#    `POST /api/config` 不存在，且将来也不会有。
#    需要改配置走 `--set-password` / 手改 `config.json` / 改环境变量。
#
# ---- 字段稳定性保证 --------------------------------------------------
#
# 下面这一组 `*_FIELDS` / `*_PATHS` 表是**必填字段的唯一真相**。
# `tests/harness/static_audit.py` 的 `api_contract_matches_backend` 会
# 打桩后真调一次 API，把响应体的键与这些表**逐项对齐** ——
# 契约多写一个字段而后端没给，或后端多给一个字段而契约没声明，都会立刻报红。
#
# 约定：
#   · **必填**（在 `*_FIELDS` / `*_PATHS` 里）—— 后端保证一定给，
#     前端**不要**写默认值兜底（那会让"后端漏给"变成"界面显示默认值"，看不出来）；
#   · 新增字段只能往后加，且必须给默认值（这样旧前端不会因缺字段而崩）。
#     **删改已有字段名 = 破坏性变更**，必须同时升 `API_CONTRACT_VERSION`。


API_BASE_HOST = "127.0.0.1"
"""API 唯一允许绑定/连接的地址。**没有**"局域网访问"这个概念。

前端把它写死是对的：真要连别的地址，先想清楚"把能触发认证的接口暴露出去"意味着什么。
"""

API_PATH_PREFIX = "/api/"
"""所有端点的共同前缀。`GET /api/` 本身是**自述端点**，返回端点清单。"""

API_CONTRACT_VERSION = 1
"""契约版本。**只在破坏性变更时 +1**（删字段 / 改字段名 / 改类型 / 改语义）。

加可选字段、加快照端点都**不算**破坏性变更，别动它 ——
一动就要前端跟着改版本号，而"为什么突然要改"往往没人记得住。
"""

API_CONTENT_TYPE = "application/json; charset=utf-8"
"""响应类型。注意带 `charset=utf-8` —— 日志与状态里全是中文，
按 GBK 解会乱码，而乱码在 Flutter 里表现为"一堆问号"，很难联想到编码。
"""

API_ERROR_CODES: Sequence[str] = (
    "not-found",            # 404：没有这个路径
    "method-not-allowed",   # 405：路径存在但方法不对（detail.allowed 列出可用方法）
    "bad-request",          # 400：请求体不是合法 JSON / 不是对象；413：超过 4KB
    "origin-rejected",      # 403：浏览器跨站请求（Sec-Fetch-Site / Origin 不合）
    "non-loopback",         # 403：对端不是回环地址
    "cors-not-allowed",     # 405：OPTIONS 预检（本 API 有意不支持跨域）
    "internal",             # 500：处理函数抛异常（**细节只进日志，不回显**）
)
"""错误体的 `code` 取值（封闭词表）。

⚠ `internal` **刻意不携带异常文本**：异常里可能有路径、配置片段甚至口令片段。
   排查要看 `data/autologin.log`，不是看 HTTP 响应。
"""

API_ERROR_FIELDS: Sequence[str] = ("ok", "code", "message", "detail")
"""所有错误响应体的字段（`detail` 可选）。`ok` 恒为 `false`。"""


@dataclass(frozen=True)
class CredentialsStatus:
    """凭据**是否可用**（`/api/config` 与 `POST /api/login` 都带这个）。

    ⚠⚠ 这里**只有布尔与说明**，没有用户名、没有口令、没有密文 ——
    这不是"暂时没返回"，是**永久不会有**：跨进程 HTTP 通道上绝不外送凭据。
    界面要判断"要不要提示用户去配账号"，读 `configured` 与 `detail` 即可。
    """

    configured: bool = False     # 用户名与可解密的口令都在
    has_username: bool = False   # 配了账号
    has_password: bool = False   # 有口令密文
    dpapi_ok: bool = False       # 密文能解开（换了 Windows 账户会变 false）
    source_ip: str = ""          # 多网卡时指定的出口 IP
    detail: str = ""             # 一句中文说明，可直接显示

CREDENTIALS_STATUS_FIELDS: Sequence[str] = (
    "configured", "has_username", "has_password", "dpapi_ok", "source_ip", "detail",
)
"""`CredentialsStatus` 的字段名（必填，全部）。"""


@dataclass(frozen=True)
class LogEntry:
    """一条结构化日志（`GET /api/logs` → `entries[]` 的一项）。

    格式由后端 `core/logio.py::_format_line` 产生，前端**不要**自己拆时间戳。
    """

    ts: str = ""           # "YYYY-MM-DD HH:MM:SS"；解析不出时为空串
    level: str = "info"    # LOG_LEVEL 之一（封闭词表，见下）
    tag: str = ""          # 行首方括号里的标签（如 "守望" / "UI手动"）；没有则空
    text: str = ""         # 正文（已去掉时间戳与标签，可直接显示）
    raw: str = ""          # 原始整行。**永远保留**：解析将来改进时，
                           # 老前端靠它仍能显示完整内容而不出错

LOG_LEVEL: Sequence[str] = ("debug", "info", "warn", "error")
"""`LogEntry.level` 的**封闭**取值表。新增级别属于破坏性变更。

前端**不要**用 `switch` 的 default 分支去兜未知级别 —— Dart 的强类型
switch 遇到未知值会编译失败，而后端加级别是很自然的事。正确做法：
用 `ListView.builder` 里的一列映射表，未知值统一按 `info` 渲染。
"""

LOG_ENTRY_FIELDS: Sequence[str] = ("ts", "level", "tag", "text", "raw")
"""`LogEntry` 的字段名（全部必填，值可能为空串但键一定在）。"""


@dataclass(frozen=True)
class NetworkStatusDTO:
    """`StatusDTO.network` 的形状 —— 全部是**已译成中文的字符串**，前端直接显示。

    ⚠ 不要在前端再做"把 `wifi_state` 代码映射成文案"这类事 ——
    后端已经翻好，界面再维护一份映射表，就等于有两个人负责同一件事。
    """

    #: 无线网卡状态的**内部码**（`connected` / `disconnected` / `unknown` / `""`）。
    wifi: str = ""

    wifi_text: str = ""      # "已连接" / "未连接（网卡没连上）" / "读不到（未知）" / "未检测"
    ssid: str = ""           # Wi-Fi 名；读不到为 "读不到" 或 "未检测"
    ip: str = ""             # 本机 IP；无则 "无"
    dns: str = ""            # "通" / "不通" / "未测"
    https: str = ""          # "通" / "不通" / "未测"

    #: 默认网关的**原值**（点分十进制；读不到为空串）。展示串是同段落的 `gateway_text`
    #: （读不到时后端写 `读不到`）。登记它（GAP-12）同 `wifi`：后端恒下发，契约此前漏登记。
    gateway: str = ""

    gateway_text: str = ""   # 默认网关；读不到为 "读不到"
    online: Optional[bool] = None    # 三态：True / False / **None=没测**
    verdict: str = ""        # 诊断结论：online / auth-maybe-lost / wifi-down / no-ip

    #: 网络体检的**一句现场说明**（`network.health.Health.detail`，可直接显示）。
    #: 深探测给具体原因（如"WiFi/IP 正常但公网不可达"），**浅探测为空串**
    #: （本轮没做体检）—— 与 `online` 的三态同一个道理：空 = 本轮没测，不是"没问题"。
    detail: str = ""
    #: 2026-10-06 Phase 2-A 新增（口径 B）。**门户探测耗时**（毫秒）。
    #:
    #: ⚠ 与"客户端 HTTP 往返"（`client.rtt_ms`，口径 A）是**两个量，严禁混用**
    #:（ADR v1.1 §5.2 / D-8）。口径 B 的含义：后端一轮门户三探针从起线程到收口的
    #: 墙钟，**含** DNS/TCP/TLS/HTTP 首包与收口等待，**不含**凭据解密与门户参数解析。
    #:
    #: `None` = **本轮没有做门户探测**，与 `online` 的三态同一个道理：
    #: 浅探测（`?deep=0`，零网络请求）、health 短路（已在线 / 网卡没连 / 没 IP）
    #: 都**不发**门户请求 ⇒ 必须是 `null`，**不能是 0**（0 与"测得极快"无法区分）。
    #: 后端口径见 `portal/probe.py::ProbeEvidence.elapsed_ms`。
    probe_ms: Optional[int] = None

NETWORK_DTO_FIELDS: Sequence[str] = (
    "wifi", "wifi_text", "ssid", "ip", "dns", "https", "gateway", "gateway_text",
    "online", "verdict", "detail",
    # 2026-10-06 Phase 2-A：后端**保证一定给**该键（未探测时为 null），
    # 与 `online` 同属"可空"字段。追加而非改语义 ⇒ 不升契约版本。
    "probe_ms",
)
"""`NetworkStatusDTO` 的必填字段。`online` 是**三态布尔**，不是二态；
`probe_ms` 是**可空整数**（毫秒，口径 B），未做门户探测时为 `null`。

v1.1 GAP-12：补登记 `wifi` / `gateway` / `detail` —— 后端深浅两条分支**恒下发**这三个键
（`status_manager._collect_network`），Flutter 也一直在按必给解析，此前只是**契约侧漏登记**
（`flutter_contract_check.KNOWN_DIVERGENCES` 里那三条已按"退出条件"删除）。"""


@dataclass(frozen=True)
class PortalStatusDTO:
    """`StatusDTO.portal` 的形状 —— 门户捕获情况。"""

    portal: str = ""            # need-auth / online / unreachable / unknown
    portal_text: str = ""       # 一句中文，可直接显示
    portal_base: str = ""       # 门户基址；未捕获到为空串
    portal_has_params: bool = False   # 是否拿到了 wlanuserip 等参数

PORTAL_DTO_FIELDS: Sequence[str] = (
    "portal", "portal_text", "portal_base", "portal_has_params",
)
"""`PortalStatusDTO` 的必填字段。"""


@dataclass(frozen=True)
class WatchStatusDTO:
    """`StatusDTO.watch` 的形状 —— 守望进程状态。

    ⚠ `watch_running` 的判据是「PID 存活 **且** 命令行确实是守望」，
    不是 `state.json` 里的 `watch.running`（进程被强杀时那个字段会**残留 true**）。
    深探测才做命令行核对（要起一次 PowerShell 约 0.5 秒），
    浅探测下 `watch_text` 可能带"未核对命令行"的说明 —— 原样显示即可。
    """

    watch_running: bool = False
    watch_text: str = ""        # 一句中文，如 "运行中（PID 3896，阶段 ONLINE）"
    watch_pid: int = 0          # 0 = 没有有效 pid 文件
    watch_phase: str = ""       # Phase 之一；未读到为空串
    watch_last_tick: int = 0    # Unix 秒
    watch_stale: bool = False   # 心跳停太久（疑似卡死）

WATCH_DTO_FIELDS: Sequence[str] = (
    "watch_running", "watch_text", "watch_pid", "watch_phase",
    "watch_last_tick", "watch_stale",
)
"""`WatchStatusDTO` 的必填字段。"""


@dataclass(frozen=True)
class ServiceStatusDTO:
    """`StatusDTO.service` 的形状 —— 服务侧健康度 + 上次认证结果。

    ⚠ 认证相关信息（`last_login*` / `ocr_*`）也在这段里：它们回答的是
    "这套东西现在正不正常"，与"服务有没有配好自启"是同一类问题。
    """

    db_ok: bool = False
    db_text: str = ""           # "正常（128 条事件记录，52 KB）" / "异常：…"
    db_path: str = ""
    db_events: int = 0
    autostart_ok: bool = False
    autostart_text: str = ""    # "已就绪（Windows 服务）" 等
    autostart_mode: str = ""    # service / task / none
    last_login: str = ""        # 上次认证的人可读描述
    last_login_at: str = ""     # "YYYY-MM-DD HH:MM:SS"；从未成功为空串
    login_count: int = 0
    last_result: str = ""       # RunResult
    last_result_text: str = ""  # 一句中文
    last_error: str = ""
    ocr_ok: bool = False
    ocr_text: str = ""          # "可用 —— …" / "不可用 —— …"
    ocr_detail: str = ""

SERVICE_DTO_FIELDS: Sequence[str] = (
    "db_ok", "db_text", "db_path", "db_events",
    "autostart_ok", "autostart_text", "autostart_mode",
    "last_login", "last_login_at", "login_count",
    "last_result", "last_result_text", "last_error",
    "ocr_ok", "ocr_text", "ocr_detail",
)
"""`ServiceStatusDTO` 的必填字段。"""


@dataclass(frozen=True)
class HealthDTO:
    """`StatusDTO.health` —— 异常项汇总。

    **别自己 diff 四段数据算健康**：后端已经算好了，而且判定口径
    （"待认证"是正常态、不算故障）与界面直觉不同，自己算必然算错。
    """

    ok: bool = True                  # False = 至少有一项异常
    bad_items: Sequence[str] = ()    # 中文说明列表，可直接逐条显示

HEALTH_DTO_FIELDS: Sequence[str] = ("ok", "bad_items")
"""`HealthDTO` 的必填字段。`bad_items` 可能为空列表（**不是缺键**）。"""


@dataclass(frozen=True)
class StatusMetaDTO:
    """`StatusDTO.meta` —— 这份快照的元信息。

    ⚠ 别丢掉它：`deep` 决定「这份数据到底测没测过」，
    `generated_at` 决定「它有多旧」。深探测离线时最坏 25 秒，
    前端必须显示"检测中"而不是把上一份旧数据当现状渲染。
    """

    deep: bool = False          # False = 浅探测（零网络请求，秒回）
    generated_at: str = ""      # "YYYY-MM-DD HH:MM:SS"
    source_ip: str = ""         # 本次探测用的出口 IP

META_DTO_FIELDS: Sequence[str] = ("deep", "generated_at", "source_ip")
"""`StatusMetaDTO` 的必填字段。"""


@dataclass(frozen=True)
class StatusDTO:
    """`GET /api/status` 的响应体。

    四段固定：`network` / `portal` / `service` / `watch`，
    外加 `health` 与 `meta`。**这四段是接口契约**，
    不是后端内部的 `auth`/`service` 分组 —— 后端怎么分组是它自己的事，
    不该逼着前端跟着改（这正是 `api/routes/status.py` 里做了一次显式
    重排的原因，见该文件 docstring）。
    """

    ok: bool = True                     # 等价于 health.ok，冗余一份方便直接读
    network: NetworkStatusDTO = field(default_factory=NetworkStatusDTO)
    portal: PortalStatusDTO = field(default_factory=PortalStatusDTO)
    service: ServiceStatusDTO = field(default_factory=ServiceStatusDTO)
    watch: WatchStatusDTO = field(default_factory=WatchStatusDTO)
    health: HealthDTO = field(default_factory=HealthDTO)
    meta: StatusMetaDTO = field(default_factory=StatusMetaDTO)

STATUS_DTO_FIELDS: Sequence[str] = (
    "ok", "network", "portal", "service", "watch", "health", "meta",
)
"""`StatusDTO` 的必填字段（顶层七项，一个都不能少）。"""

STATUS_DTO_PATHS: Sequence[str] = (
    # 顶层
    "ok", "network", "portal", "service", "watch", "health", "meta",
    # network
    "network.wifi", "network.wifi_text", "network.ssid", "network.ip", "network.dns",
    "network.https", "network.gateway", "network.gateway_text", "network.online",
    "network.verdict", "network.detail",
    # 2026-10-06 Phase 2-A：门户探测耗时（毫秒，口径 B）。声明在此 = **必给**
    # （未探测时为 null）⇒ "后端漏给"会立刻报红，这正是要的可检出力。
    "network.probe_ms",
    # portal
    "portal.portal", "portal.portal_text", "portal.portal_base",
    "portal.portal_has_params",
    # service
    "service.db_ok", "service.db_text", "service.db_path", "service.db_events",
    "service.autostart_ok", "service.autostart_text", "service.autostart_mode",
    "service.last_login", "service.last_login_at", "service.login_count",
    "service.last_result", "service.last_result_text", "service.last_error",
    "service.ocr_ok", "service.ocr_text", "service.ocr_detail",
    # watch
    "watch.watch_running", "watch.watch_text", "watch.watch_pid",
    "watch.watch_phase", "watch.watch_last_tick", "watch.watch_stale",
    # health
    "health.ok", "health.bad_items",
    # meta
    "meta.deep", "meta.generated_at", "meta.source_ip",
)
"""`StatusDTO` 的**必填点号路径**全表 —— 门禁 `api_contract_matches_backend`
逐项核对用。一级用不带点的键（如 `"ok"`），二级用 `"段.键"`。

**新增字段必须往这里加一行**，否则后端给了、契约里没声明，门禁会报红。
"""


@dataclass(frozen=True)
class LoginRequest:
    """`POST /api/login` 的请求体。

    ⚠ **同步阻塞**：认证最坏要等 90 秒网络就绪。调用方**必须**设超时
    （建议 `API_LONG_TIMEOUT_SEC`），否则请求会在客户端挂着，
    而用户看到的是"点了没反应"。

    请求体是**可选**的 —— 不带 body（`Content-Length: 0`）等价于 `{"force": true}`。
    """

    force: bool = True     # True = 忽略在线状态，强制重新提交一次（等价 --force）

LOGIN_REQUEST_FIELDS: Sequence[str] = ("force",)
"""`LoginRequest` 的字段（只有一个，且后端带默认值）。"""


@dataclass(frozen=True)
class LoginResponse:
    """`POST /api/login` 的响应体。

    `rc` / `rc_text` 复用 `ExitCode` / `RC_TEXT`（**与命令行同一张表**），
    所以界面不需要另建一套"成功/失败"文案 —— 那种表早晚会和
    `data/autologin.log` 里的说法对不上。
    """

    ok: bool = False
    rc: int = 0                     # ExitCode 之一
    rc_text: str = ""               # 一句中文，可直接显示
    force: bool = True
    credentials: CredentialsStatus = field(default_factory=CredentialsStatus)
    watch_running: bool = False     # 认证后的守望状态（省一次 /api/status）
    watch_text: str = ""
    last_login: str = ""
    last_result: str = ""

LOGIN_RESPONSE_FIELDS: Sequence[str] = (
    "ok", "rc", "rc_text", "force", "credentials",
    "watch_running", "watch_text", "last_login", "last_result",
)
"""`LoginResponse` 的**拍平**字段（给前端看的形状，已好用）。

⚠ 实现侧 `/api/login` 把守望状态放在 `status.watch` 子对象里，而这里是
   拍平的 —— 中间的重排由 `api/routes/login.py` 负责。改动时两边都要动。
   门禁核对的是下面那张 `LOGIN_RESPONSE_PATHS`（描述真实嵌套位置）。
"""

LOGIN_RESPONSE_PATHS: Sequence[str] = (
    "ok", "rc", "rc_text", "force",
    "credentials.configured", "credentials.detail",
    "status.watch.watch_running", "status.watch.watch_text",
    "status.last_login", "status.last_result",
)
"""`LoginResponse` 的必填点号路径 —— **按实现侧的真实 JSON 结构**，门禁用。"""


@dataclass(frozen=True)
class ConfigItemDTO:
    """`GET /api/config` → `items[]` 的一项 —— 一项配置的生效值与来源。

    ⚠ **必须同时显示 `value` 与 `source`**：只显示值的话，用户改了配置
    却不生效、界面还写着旧值，根本看不出是哪一层压住了哪一层。
    """

    key: str = ""                       # 如 "watch.interval"
    value: object = None                # 类型随 key 变（str/int/bool）→ Dart 侧用 dynamic
    source: str = ""                    # SETTINGS_SOURCES 之一
    source_text: str = ""               # "命令行" / "环境变量" / "config.json" / "默认值"
    flag: str = ""                      # 怎么用命令行覆盖：--interval=
    env: str = ""                       # 怎么用环境变量覆盖：CAMPUS_WATCH_INTERVAL
    default_from: str = ""              # 默认值出处：constants.WATCH_INTERVAL
    doc: str = ""                       # 一句中文说明

CONFIG_ITEM_FIELDS: Sequence[str] = (
    "key", "value", "source", "source_text", "flag", "env", "default_from", "doc",
)
"""`ConfigItemDTO` 的必填字段。`value` 是**多态**的，Dart 侧按 `key` 解析。"""


@dataclass(frozen=True)
class ConfigDTO:
    """`GET /api/config` 的响应体。**只读**。"""

    ok: bool = True
    items: Sequence[ConfigItemDTO] = ()   # 恰好 5 项，顺序见 SETTINGS_KEYS
    credentials: CredentialsStatus = field(default_factory=CredentialsStatus)
    note: str = ""                         # 怎么改配置的说明文案

CONFIG_DTO_FIELDS: Sequence[str] = ("ok", "items", "credentials", "note")
"""`ConfigDTO` 的必填字段。`items` 长度**恒为 5**，顺序与 `SETTINGS_KEYS` 一致。"""


@dataclass(frozen=True)
class LogsDTO:
    """`GET /api/logs` 的响应体。

    同时给 `entries`（结构化）与 `text`（整段原文）：
    前者用于渲染，后者用于"复制整段贴到 issue 里"。
    """

    ok: bool = True
    which: str = "main"                   # "main" / "service"
    lines: int = 800                      # 请求的行数（已被夹到 1..5000）
    omitted: int = 0                      # 被截断掉的行数；0 = 完整
    truncated: bool = False               # == omitted > 0，冗余一份省前端判断
    entries: Sequence[LogEntry] = ()      # 结构化条目，**可能为空列表**（不是缺键）
    text: str = ""                        # 整段原文
    error: str = ""                       # 读不到时的原因；正常为空串

LOGS_DTO_FIELDS: Sequence[str] = (
    "ok", "which", "lines", "omitted", "truncated", "entries", "text", "error",
)
"""`LogsDTO` 的必填字段。"""


@dataclass(frozen=True)
class HistoryItemDTO:
    """`GET /api/history` → `items[]` 的一条台账（`events` 表的一行）。

    ⚠ **刻意不含 `extra`**：那一列是自由 JSON（实测含内部一致性摘要 `drift` 与
    门户回显文本），历史 API 不暴露它 —— 白名单见
    `docs/BACKEND-CONTRACT-history-2026-10-05.md` 的敏感信息审计。
    ⚠ `network_state` 是**自由字符串**（实测 `on` / `not-campus`），**不是封闭
    词表** —— 调用方不得用穷尽 `switch` 处理。
    """

    id: int = 0                  # events.id；**同时是分页游标**
    ts: str = ""                 # "YYYY-MM-DD HH:MM:SS"
    network_state: str = ""      # 写入当刻的校园网判定（自由值）
    ssid: str = ""               # 写入当刻的 SSID，可为空串
    ip: str = ""                 # 写入当刻的本机 IP，可为空串
    result: str = ""             # RunResult 六词表
    result_text: str = ""        # 后端给的中文（未知值原样回传，不伪装）
    reason: str = ""             # 细分原因词，可为空串

HISTORY_ITEM_FIELDS: Sequence[str] = (
    "id", "ts", "network_state", "ssid", "ip", "result", "result_text", "reason",
)
"""`HistoryItemDTO` 的必填字段（**八个**，一个不多）。"""


@dataclass(frozen=True)
class HistoryDTO:
    """`GET /api/history` 的响应体（**只读**，最新在前）。

    分页是**游标**而非 offset：`before_id` 左开右闭（`id < before_id`），
    `has_more=true` 时把 `next_before_id` 原样回传即得下一页，不重不漏。
    """

    ok: bool = True
    order: str = "newest_first"       # 固定值：排序由后端定，调用方不得重排
    total: int = 0                    # 台账总行数（与 limit 无关）
    limit: int = 50                   # 本次生效的 limit（已夹到 1..500）
    returned: int = 0                 # items 的长度
    has_more: bool = False            # 是否还有更旧的行
    next_before_id: int = 0           # 本页最小 id（空页为 0）；翻页游标
    items: Sequence[HistoryItemDTO] = ()

HISTORY_DTO_FIELDS: Sequence[str] = (
    "ok", "order", "total", "limit", "returned", "has_more", "next_before_id",
    "items",
)
"""`HistoryDTO` 的必填字段。"""

HISTORY_DTO_PATHS: Sequence[str] = (
    "ok", "order", "total", "limit", "returned", "has_more", "next_before_id",
    "items",
    "items[].id", "items[].ts", "items[].network_state", "items[].ssid",
    "items[].ip", "items[].result", "items[].result_text", "items[].reason",
)
"""`HistoryDTO` 的点号路径全表（契约核对用，含 `items[]` 的每一项）。"""


@dataclass(frozen=True)
class ApiEndpoint:
    """一个端点的描述（`GET /api/` 自述端点返回的就是这个列表）。

    前端可以拿它做"接口自检"：启动时挨个打一遍，全通才显示"后端已连接"。
    """

    method: str = "GET"        # GET / POST（**只有这两种**）
    path: str = ""             # 如 "/api/status"
    doc: str = ""              # 一句中文说明

API_ENDPOINT_FIELDS: Sequence[str] = ("method", "path", "doc")
"""`ApiEndpoint` 的字段（`GET /api/` 返回的三项）。"""


#: 端点清单（**与 `api/router.py::ROUTE_TABLE` 必须一致**，门禁逐条核对）。
#: 自述端点 `GET /api/` 不在此列 —— 它是发现机制本身。
API_ENDPOINTS: Sequence[ApiEndpoint] = (
    ApiEndpoint("GET", "/api/status", "运行状态（网络/门户/服务/守望）；?deep=0 走浅探测"),
    ApiEndpoint("POST", "/api/login", "触发一次认证（**同步阻塞，调用方须设超时**）"),
    ApiEndpoint("GET", "/api/logs", "日志末尾 N 行；?lines= &which=main|service"),
    ApiEndpoint("GET", "/api/config", "五项配置的值与来源（只读，**不返回任何凭据**）"),
    ApiEndpoint("GET", "/api/history", "连接事件台账（只读，最新在前）；?limit=50&before_id=N"),
)

API_LONG_TIMEOUT_SEC = 120
"""`/api/login` 建议的超时（秒）。⚠ 该端点内部 `WAIT_NET_MAX` 是 90 秒，
再加最多三次门户探测（各 6 秒），120 秒是留了余量的。

`GET /api/status` 不带 `deep=0` 时最坏 25 秒，**同样**建议用这个值。
"""

API_DEFAULT_TIMEOUT_SEC = 10
"""常规端点的建议超时（秒）。`/api/logs` 读 5000 行文件也在这个量级内。"""


@runtime_checkable
class ApiContract(Protocol):
    """**跨进程前端**要实现的接口形状（Flutter / WebView2 侧）。

    与 `Backend`（第 3.3 节，同进程 Python 界面用）并列，两者**互不替代**：
    进程内界面调 `Backend`，跨进程界面调本协议描述的 HTTP 端点。
    两条路的**数据形状最终一致** —— 两者都落到同一份 DTO 上，
    所以"同一套渲染逻辑，两种前端"是可行的。

    ⚠ 本协议是**给前端看的**（照着实现一个 `ApiClient`），不是给后端实现的：
       后端侧的实现是 `src/api/`，它不"实现"这个 Protocol。
    """

    # ---- 生命周期 ----
    def base_url(self) -> str:
        """`http://127.0.0.1:<端口>`（**不带** `/api/` 后缀）。

        端口是自动分配的，前端要么读 `data/autologin.log` 第一行，
        要么启动时用 `--api-port=N` 固定。两种做法都不冲突。
        """
        ...

    def contract_version(self) -> int:
        """`API_CONTRACT_VERSION`。不匹配时前端应**拒绝解析**而不是猜。"""
        ...

    # ---- 四个业务端点 ----
    def get_status(self, deep: bool = True,
                   timeout_sec: Optional[int] = None) -> Mapping[str, object]:
        """`GET /api/status[?deep=0|1]` → `StatusDTO` 的形状（JSON 对象）。

        `deep=True` 最坏 25 秒（DNS + HTTPS + 3 次门户探测），
        **必须**在 isolate / 后台线程里调，不要阻塞 UI 线程。
        """
        ...

    def post_login(self, force: bool = True,
                   timeout_sec: Optional[int] = None) -> Mapping[str, object]:
        """`POST /api/login` → `LoginResponse` 的形状。

        ⚠ **同步阻塞**，默认超时取 `API_LONG_TIMEOUT_SEC`。
        """
        ...

    def get_logs(self, lines: int = 800, which: str = "main",
                 timeout_sec: Optional[int] = None) -> Mapping[str, object]:
        """`GET /api/logs?lines=&which=` → `LogsDTO` 的形状。"""
        ...

    def get_config(self, timeout_sec: Optional[int] = None
                   ) -> Mapping[str, object]:
        """`GET /api/config` → `ConfigDTO` 的形状。**只读**。"""
        ...

    # ---- 发现与诊断（建议实现，用于"后端连上了吗"的自检）----
    def describe_api(self, timeout_sec: Optional[int] = None
                     ) -> Mapping[str, object]:
        """`GET /api/` → `{ok, name, prefix, endpoints: [...]}`，**不含凭据**。"""
        ...


#: `(method, path, DTO 名)` 三元组 —— **这个 URL 该按哪个 DTO 解析**的唯一来源。
#: DTO 名与本文件里的类名**逐字对应**。
API_RESPONSE_TYPES: Sequence[tuple] = (
    ("GET", "/api/status", "StatusDTO"),
    ("POST", "/api/login", "LoginResponse"),
    ("GET", "/api/logs", "LogsDTO"),
    ("GET", "/api/config", "ConfigDTO"),
    ("GET", "/api/history", "HistoryDTO"),
    ("GET", "/api/", "ApiEndpoint[]"),
)
"""⚠ 用**字符串**而不是类引用：这份表要在文档 / 验收里被当**数据**比对，
引用类对象会让"契约对不上"变成"运行时才知道"的问题。
"""


# ---------------------------------------------------------------------------
# 凭据清除（UI「Clear credentials」→ 后端 CLI）—— 唯一的破坏性子进程缝
# ---------------------------------------------------------------------------
# 为什么**没有** `/api/credentials` 之类的端点：本项目禁止任何"把凭据经 HTTP
# 取出/写入"的设计（见上面的两条裁定）。删除同样不给端点 —— 界面要清凭据时，
# 调用的是**后端 CLI 的同一份实现**（`database/purge.py::purge_credentials`）。
# 这样"清除语义"全项目只有一处实现：界面不可能只删主来源就宣称"已清除"。
#
# 界面调用形态（**逐字，顺序固定**）：
#
#     <解释器> -E <root>/src/autologin.py --purge-credentials --yes --keep-events
#
# * `--yes` 的语义**不是**新模式，而是"用户已在界面上完成二次确认"；
#   不带它的默认行为（交互式要求字面量 `PURGE`；非 tty 直接 `RC_SKIPPED`
#   且**一个文件都不动**）逐字未变 —— `contract_check` 会真跑一次来钉住它。
# * `--keep-events`：连接历史与凭据无关，界面不清它（`preview()` 会列出来）。
# * **argv 永不携带任何秘密**（本命令本来也不接受凭据参数，见 §安全性）。
# * 退出码用 `ExitCode`，**不解析 stdout 文本猜结果**；而且退出码 0 也**不足以**
#   判定成功 —— 界面必须随后重读 `GET /api/config` 的 `credentials`：
#   `configured/has_username/has_password` 全为 false 才算真清掉了。
PURGE_CLI_SENTINEL: str = "--purge-credentials"
"""命令行里标识"凭据清除"的那一个开关（UI 与验收共用同一字面量）。"""

PURGE_CLI_ARGS: Sequence[str] = ("--purge-credentials", "--yes", "--keep-events")
"""界面调用时**追加**在脚本路径之后的参数（顺序固定；`--yes` 只代表已二次确认）。"""

PURGE_CLI_ENTRY_RELPATH: str = "src/autologin.py"
"""CLI 入口相对后端根目录的路径（安装布局：`<root>\\src\\autologin.py`）。"""

PURGE_CLI_INTERPRETER_RELPATHS: Sequence[str] = (
    ".venv/Scripts/python.exe", ".venv/Scripts/pythonw.exe",
)
"""解释器候选（相对根目录）。与 `scripts/resolve_python.bat` 的第一优先级一致。"""

PURGE_CLI_PYTHON_HINT_RELPATH: str = "data/python_path.txt"
"""安装时写下的解释器路径（`安装.bat` 写入；首条非空行，可能是 `pythonw.exe`）。"""

PURGE_CLI_REQUIRED_CREDENTIAL_FIELDS: Sequence[str] = (
    "configured", "has_username", "has_password",
)
"""清除成功必须全为 false 的三个字段（取自 `GET /api/config` 的 `credentials`）。"""
