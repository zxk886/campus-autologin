"""
校园网自动登录（中国联通校园宽带 / 亚信 AILK 门户）

适配门户：http://218.26.145.168:8090/index.wlan
认证接口：POST /portalLogin.wlan
密码字段：userPwd = base64( base64( RSA_PKCS1v15(明文, 512bit 公钥) ) )
          （与门户前端 encodeBase64(encrypt(pwd)) 完全一致）

纯标准库实现，无需安装任何第三方库。

用法：
    python autologin.py                 # 检测并登录（已在线则直接退出）
    python autologin.py --force         # 忽略在线状态，强制登录一次
    python autologin.py --watch         # 守望：常驻盯 SSID+IP，IP 一变就自动认证；
                                        #   本进程同时提供 localhost API（--no-api 关），
                                        #   界面/外部工具从 data/api.json 发现端口
    python autologin.py --watch-stop    # 停掉后台守望（按 watch.pid）
    python autologin.py --set-password  # 录入账号密码（DPAPI 加密存储，不落明文）
    python autologin.py --migrate-credential-authority   # 把凭据库里的口令迁进 config.json
                                        #   （只迁移：不删凭据库条目、不改运行时读序）
    python autologin.py --check         # 只检测网络状态
    python autologin.py --net-health    # 只读网络体检（WiFi 状态/SSID/IP/DNS/HTTPS 五项）
    python autologin.py --status        # 运行状态汇总（网络/认证/服务 三组十项）
    python autologin.py --status --no-probe  # 同上，但不发网络请求（只看本地）
    python autologin.py --live-verify   # **认证主链路真实验收**（会真的提交一次认证）
    python autologin.py --settings      # 配置总览：五项配置的值 + 来源（只读）
    python autologin.py --set-setting watch.interval=8    # 写一项配置进 config.json
    python autologin.py --unset-setting watch.interval    # 撤销该写入（回落环境变量/默认值）
    python autologin.py --api           # 本地 HTTP API（只监听 127.0.0.1，端口自动选）
    python autologin.py --dump-portal   # 打印探测到的门户参数
    python autologin.py --is-configured # 是否已配置账号（0=已配置）
    python autologin.py --version       # 产品版本（裸版本号，供安装/打包脚本取值）
    python autologin.py --purge-credentials   # 彻底清除已保存的账号密码（要输入 PURGE 确认）
    python autologin.py --purge-credentials --yes --keep-events  # 非交互清除，保留事件流水
    python autologin.py --help          # 显示这份用法

配置（2026-10-02 Phase 3 新增，优先级从高到低）：
    ① 命令行参数  ② 环境变量  ③ data/config.json 的 settings 节  ④ 内置默认值
    五项受管配置（每一项都能用上面四层中的任意一层改）：

      键                命令行              环境变量              默认值
      portal.url        --portal-url=       CAMPUS_PORTAL_URL     http://218.26.145.168:8090
      watch.interval    --interval=         CAMPUS_WATCH_INTERVAL 5（秒）
      log.level         --log-level=        CAMPUS_LOG_LEVEL      info
      database.path     --database-path=    CAMPUS_DATABASE_PATH  data/campus.db
      service.enabled   --service=0/1       CAMPUS_SERVICE_ENABLED 1

    例：CAMPUS_WATCH_INTERVAL=30 python autologin.py --watch
        写进 config.json：{"settings": {"watch": {"interval": 30}}}
    配错了不会导致启动失败 —— 该项自动降级到下一优先级，并在 --settings 里列出。
    用 `python autologin.py --settings` 可以看到每一项当前**由哪一层**决定。

    写配置（2026-10-06 Phase 3-B MI-1 新增，也是唯一的非交互写入口）：
        python autologin.py --set-setting log.level=debug      # 可重复，多条一起写
        python autologin.py --unset-setting log.level          # 撤销该键的 config 层
    只写上面五项；**凭据类键**（username / password* / source_ip）一律拒绝，
    它们走 `--set-password`（DPAPI 加密）或界面。值是**全有或全无**地写：
    任一项不合法就整条拒绝、不落盘。

凭据模型（2026-10-06 Phase 3-B MI-2 起，读序唯一可判定）：
    ① config.json 的用户作用域密文 password_dpapi   （权威）
    ② config.json 的机器作用域密文 password_dpapi_machine（服务以 LocalSystem 运行时才需要）
    ③ Windows 凭据管理器条目 CampusLink/login        （最后的兼容回退）
    历史遗留的明文 password **不参与认证**（写盘时无条件清掉；字段本身不删）。
    凭据写入口只有 `--set-password`、`--migrate-credential-authority` 与界面（界面侧冻结）。

配置写入（2026-10-06 Phase 3-B MI-4 起）：
    所有配置写入都经 `update_conf()` —— 读-改-写整段在同一把**跨进程锁**内完成，
    两个进程同时改配置不会互相覆盖（"读在锁外"才会丢更新）。`config.json` 与
    campus.db 的 config 表**逐键一致**（镜像；表里多余的键会同步删掉）。

关于 --live-verify（认证主链路真实验收，2026-10-02 新增）：
    **会真的向门户提交一次认证**。它是"发布前验收"，不是日常体检
    （日常用 selftest.py / --status，那些都不提交认证）。

    跑七个环节并逐项判定：凭据 → 网络 → 门户参数 → 验证码 → 加密提交
    → 结果判定（含复查联网）→ 落状态。产物写 evidence/live-verify.{json,txt}。

    退出码：0 七个环节全过 / 3 有环节失败 / 4 环境不满足
    ⚠ 4 **不是"通过"**：在非校园网 / 没配账号时它会明确说"未完成"，
      绝不假装验过了 —— 一个"在宿舍路由上也能全绿"的验收工具比没有更危险。

关于 --api（本地 HTTP 接口，2026-10-02 新增）：
    起一个**只监听 127.0.0.1** 的小服务，给未来 WebView2 界面 / 脚本用：

        GET  /api/status   → network / portal / service / watch / health / meta
        POST /api/login    → 触发一次认证（同步，rc 语义与命令行一致）
        GET  /api/logs     → 日志末尾 N 行（?lines=800&which=main|service）
        GET  /api/config   → 五项配置的值与来源（**不返回任何凭据**）

    端口默认由系统自动分配（起动日志第一行就是实际地址），
    要固定就加 --api-port=8788。
    安全：只绑 127.0.0.1，且会校验浏览器的 Origin/Sec-Fetch-Site
    —— 网页里的脚本跨域调不动它。`--api` 独立运行，不影响守望。

关于 --watch（自动守望）：
    只认 SSID 以 "太谷农大-cucc" 开头的无线网；在这些网里，只要**出口 IP 变了**
    （换 AP / 断线重连 / 从热点切进校园网），就立刻跑一次认证流程（先查在线，
    已在线不会白提交）。启动时先做一次常规认证，之后默认每 5 秒看一次；
    `--interval=N` 可改间隔。单实例：重复启动会直接退出。
    任何异常都不会让它退出 —— 常驻进程靠这个活着。

注意：脚本由计划任务 CampusNet-AutoLogin 在**每次开机登录时静默调用**
（安装.bat 现在注册的是 `autologin.py --watch`，即开机后开始守望），
正常情况下你不需要手动运行它。
"""

# 说明：本模块是**常量与路径的唯一宿主**。验收沙箱通过给模块属性赋值来改路径/参数
# （sandbox_util），门面 autologin.py 会把这类赋值广播回本模块，因此这里必须始终是
# `X = 字面量` 形式的模块级全局。

import base64
import json
import os
import sys

# ---------------------------------------------------------------------------
# 2026-10-02 阶段 1：**纯业务规则**已搬进 `domain/` 包，这里只做再导出。
# ---------------------------------------------------------------------------
# 搬走的是「给同样输入永远给同样输出、不碰外部世界」的那几类：结果词表、退避曲线、
# 校园网判定、门户回执判定。留下的全是**这一层的本职**（路径 / 超时 / 端口 /
# 互斥体名 / 协议参数），也就是"必须随本机环境变化"的东西。
#
# 为什么保留再导出而不是改全部调用点：`core.constants` 是常量与路径的唯一宿主，
# 验收沙箱靠 `A.X = v` 广播打桩，而广播的判据是"该名字在本模块 `__dict__` 里" ——
# 直接 `from domain.x import Y` 同样满足，所以可打桩性一点没丢，而调用方
# （cli / application / portal / service / 11 套 harness）一行都不用改。
#
# 分层方向：core → domain 是**向下**依赖（domain 更基础、更纯），不是越层。
from domain.backoff import (BACKOFF_STEPS, OFFLINE_CONFIRM_BUDGET,
                            OFFLINE_CONFIRM_STEP, OFFLINE_CONFIRM_TRIES,
                            TAKEOVER_BACKOFF)
from domain.guard import (CAMPUS_IP_HINTS, CAMPUS_OFF, CAMPUS_ON,
                          CAMPUS_SSID_PREFIXES, CAMPUS_UNKNOWN)
from domain.policy import DETERMINISTIC_FAIL_HINTS
from domain.results import (RC_FAILED, RC_NO_CREDENTIAL, RC_OK, RC_OFFLINE,
                            RC_SKIPPED, RC_TEXT, RESULT_ALWAYS_RECORD,
                            RESULT_FAILED, RESULT_LOGIN_OK, RESULT_ONLINE,
                            RESULT_SKIPPED, RESULT_TAKEOVER_NEED, RESULT_TEXT,
                            RESULT_TO_RC, RESULT_UNCONFIRMED)



# 打包成独立 exe（PyInstaller --onefile）后，__file__ 会指向临时解包目录 _MEIPASS，
# 那里不可写且退出即清空。因此“读写配置文件”必须放到 exe 所在目录（sys.executable 旁边）。
#
# 源码态（2026-10-01 目录重组后）：脚本位于 <root>/src/，运行数据统一落在 <root>/data/，
# 于是根目录只留 README 与打包 spec，源码 / 脚本 / 数据 / 文档各归各位。
# frozen 态维持原样：exe 旁边就是数据目录，ROOT_DIR 与 BASE_DIR 同值。
# `CAMPUS_AUTOLOGIN_ROOT` 是**显式覆盖**（2026-10-01 服务化新增）：打包出的
# CampusAutoLoginService.exe 与项目数据不在同一棵树里（exe 在 dist/，而 data/ 在项目根），
# 所以服务宿主会在导入本项目任何模块**之前**把 `--root <项目根>` 写进这个环境变量。
# 不设这个变量时行为与以前完全一致（源码态上溯 3 级 / frozen 态取 exe 所在目录）。
_ENV_ROOT = os.environ.get("CAMPUS_AUTOLOGIN_ROOT")
if getattr(sys, "frozen", False):
    ROOT_DIR = _ENV_ROOT or os.path.dirname(os.path.abspath(sys.executable))
else:
    # 本文件位于 <root>/src/core/constants.py —— 比原来的 <root>/src/autologin.py
    # 深一层，所以上溯 3 级才是项目根。
    ROOT_DIR = _ENV_ROOT or os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))))
# 运行数据**统一落在 <root>/data/**，frozen 态也一样 —— 服务化后"日志统一进 data 目录"
# 是硬要求，不能再让 exe 旁边冒出一个 data。
BASE_DIR = os.path.join(ROOT_DIR, "data")
os.makedirs(BASE_DIR, exist_ok=True)
USAGE = __doc__
CONF_PATH = os.path.join(BASE_DIR, "config.json")
LOG_PATH = os.path.join(BASE_DIR, "autologin.log")
# 服务生命周期日志（2026-10-01 服务化）：与守望日志分开，便于分别排查。
# 守望可能因为"已在线"整轮不写日志，而"服务起没起、为什么没起"必须始终有地方看。
SERVICE_LOG_PATH = os.path.join(BASE_DIR, "service.log")
STATE_PATH = os.path.join(BASE_DIR, "state.json")
# ⚠ 下面这个 `PORTAL_BASE` 从 2026-10-02 Phase 3 起是 **`portal.url` 的默认值**，
#   不是"配置本体"：真值走 `core/settings.py` 的四级优先级链
#   （CLI > 环境变量 > config.json > 这里的字面量）。想改门户地址，
#   改配置或加 `--portal-url=`，**不要**改这里。
#   保留它作为模块级字面量是为了维持既有约定：验收沙箱靠
#   `A.PORTAL_BASE = x` 打桩，而 static_audit 逐值核对契约副本。
PORTAL_BASE = "http://218.26.145.168:8090"
RSA_PUB_B64 = (
    "MFwwDQYJKoZIhvcNAQEBBQADSwAwSAJBAMjBaX3B98m+JKYNQCEp1D/oqgPGrrhU"
    "MWuTubamILsaNxOkZJsCovfvtQd8vLNAIkSEcHUqxBdePTnsLxFpzjcCAwEAAQ=="
)
FALLBACK_PARAMS = {
    "wlanacname": "SXJZ-TG-ME60-B1",
    "wlanacip": "60.223.0.229",
    "ssid": "CUCC-SXXY",
}
PROBE_URLS = [
    "http://connect.rom.miui.com/generate_204",
    "http://223.5.5.5/",
    "http://www.baidu.com/",
]
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
MANUAL_PROMPT_COOLDOWN = 1800
WAIT_NET_MAX = 90
WAIT_NET_STEP = 5
PROBE_TIMEOUT = 6
WAIT_NET_PROBE_TIMEOUT = 3
# ---- 探测收口时限（2026-10-02：三探针改为并发后新增）----
# 语义：`PROBE_TIMEOUT` 是**每个探针自己的 socket 超时**，它不再决定
# `check_online()` 的总时长 —— 总时长由下面两个 deadline 封顶，与探针个数**解耦**
# （以后再加探针，最坏耗时不变）。实测（未认证时三个地址的包被静默丢弃）：
# 串行 3×6 = 18.02 秒 → 并发 + 下面这对 deadline = 1.2 秒。
PROBE_FAST_DEADLINE = 1.2     # 强证据(200/204)/门户证据的等待窗口（秒）
PROBE_TOTAL_DEADLINE = 3.0    # 已拿到「弱证据」(有真实响应但下不了结论)时的兜底上限（秒）
CAPTCHA_TIMEOUT = 5
# 本门户验证码的位数（**4 位数字**）。实测 4/4 例：`4412` / `3027` / `3334` / `1381`。
# 用途：在**提交前**拦掉明显不对的 OCR 结果（实测出现过 `06z` —— 3 位还带字母），
#   不提交、直接换一张图重识别，省掉一次白提交与门户的一次失败计数。
# ⚠ 它只是"像不像本门户的码"的**软**判据：`do_login` 在最后一轮仍会照提交，
#   所以即使门户哪天改了位数，也只是回到"多试一次"的旧行为，不会卡死不提交。
CAPTCHA_CODE_DIGITS = 4
OCR_RETRY_COOLDOWN = 600
# ↙ OFFLINE_CONFIRM_TRIES / _STEP / _BUDGET 已搬去 domain/backoff.py
# ↙ DETERMINISTIC_FAIL_HINTS 已搬去 domain/policy.py
# ↙ CAMPUS_SSID_PREFIXES / CAMPUS_IP_HINTS / CAMPUS_ON / _OFF / _UNKNOWN 已搬去 domain/guard.py
#   （三者都在文件上方的再导出块里，名字照旧可用）
WATCH_SSID_PREFIX = CAMPUS_SSID_PREFIXES[0]
WATCH_INTERVAL = 5            # 轮询间隔（秒）
WATCH_MIN_GAP = 60            # 两次触发之间至少隔这么久，避免连环提交
# 网络健康诊断（WiFi 状态 / SSID / IP / DNS / HTTPS 五项）的两个门槛（2026-10-01 新增）：
#   ① WATCH_OFFLINE_EVERY —— 轮次门槛：每这么多轮才做一次体检（12×5s ≈ 60 秒）；
#   ② WATCH_HEALTH_INTERVAL —— **墙钟下限**：两次体检至少隔这么多秒。
# 为什么要有②：`--interval=N` 可以把轮询调到 1 秒，那时①就退化成 12 秒一次 ——
# 而"不要增加高频请求"是硬要求，所以再用墙钟兜一层，保证真实周期不短于 60 秒。
WATCH_OFFLINE_EVERY = 12      # 每隔这么多轮做一次"网络健康诊断"（默认 12×5=60 秒）
WATCH_HEALTH_INTERVAL = 60    # 两次网络健康诊断之间的最小间隔（秒，按墙钟算）
WATCH_SSID_REFRESH = 6
# 守望心跳：往 state.json 的 `watch.last_tick` 写一次"我还活着"的间隔（**秒，按墙钟算**）。
#
# ⚠ 2026-10-03 修：这里原先是 `WATCH_HEALTH_EVERY = 6`（**按轮数**，名字还取错了 ——
#   它管的是心跳，不是健康诊断）。而 `service/watch.py` 的卡死判据是
#   `(now - last_tick) > max(3 × interval, 30)`（**按墙钟秒**）。两个口径不一致，
#   结果实测：心跳间隔 **31 秒**（6 轮 × 每轮实际 5.2 秒）**大于**阈值 30 秒
#   → 余量为负：每 31 秒里有约 1 秒的窗口会**误报"守望卡死"**（进程其实活着），
#   平时状态页上的心跳时间戳也总显得"二十多秒前"、看起来像不敏感。
#   根因是"按轮数"的心跳会被每轮的巡检耗时（netsh ~0.13~0.28 s）拖长，
#   而 `--interval` 一改它还会跟着漂。改成**墙钟口径**后与轮造价解耦。
WATCH_HEARTBEAT_INTERVAL = 15  # 每这么多秒写一次心跳（墙钟）；远小于下面的卡死阈值
# ---- 网络健康诊断用的探测参数 ----
DNS_PROBE_HOSTS = ("www.baidu.com", "www.qq.com")
DNS_PROBE_TIMEOUT = 3         # getaddrinfo 没有超时参数，靠线程 join 框住
HTTPS_PROBE_URLS = ("https://www.baidu.com/", "https://www.qq.com/")
HTTPS_PROBE_TIMEOUT = 6
WATCH_MUTEX = "CampusNetAutoLogin-Watch"      # 单实例用的命名互斥体
WATCH_PID_FILE = "watch.pid"  # 记录守望进程号，方便 --watch-stop
WATCH_PID_STALE_GRACE = 10
WATCH_JOIN_TIMEOUT = 30
# 旧的开机自启方式（Windows 计划任务）。2026-10-01 服务化后改用 Windows 服务，
# 安装服务时会把这个计划任务注销掉 —— 留着它俩会抢同一个命名互斥体
# （WATCH_MUTEX），必有一个静默退出。名字同时出现在 selftest.py / 安装.bat /
# ui/contract.py 里（历史遗留的多份声明），这里作为服务侧的唯一引用源。
TASK_NAME = "CampusNet-AutoLogin"
# 产品版本（2026-10-05 发布收口引入；2026-10-06 v1.0.1 发布基线）：后端侧**唯一**来源。
# 打包脚本（scripts\pack_release.ps1）打包时与 UI `pubspec.yaml` 的 version 核对一致；
# `--version` 输出它；安装脚本写进 `data\version.txt` 作为"当前安装版本"，供覆盖式
# 重装/升级时识别。
# ⚠ 改这里必须同步 `pubspec.yaml`（打包脚本会先核对，不一致直接拒绝打包）。
PRODUCT_VERSION = "1.1.0"
PHASE_STARTING = "STARTING"
PHASE_NETWORK_UNKNOWN = "NETWORK_UNKNOWN"      # 读不到 SSID：不猜，不自动提交
PHASE_NOT_CAMPUS = "NOT_CAMPUS"
PHASE_ONLINE = "ONLINE"
PHASE_OFFLINE = "OFFLINE"
PHASE_WAITING_BACKOFF = "WAITING_BACKOFF"
PHASE_AUTHENTICATING = "AUTHENTICATING"
PHASE_SUCCESS = "SUCCESS"
PHASE_UNCONFIRMED = "UNCONFIRMED"
PHASE_FAILED = "FAILED"
# ↙ BACKOFF_STEPS / TAKEOVER_BACKOFF 已搬去 domain/backoff.py（见上方再导出块）
# ↙ 全部 RC_* / RESULT_* / RC_TEXT / RESULT_TEXT / RESULT_TO_RC / RESULT_ALWAYS_RECORD
#   已搬去 domain/results.py（见上方再导出块）
STATE_MUTEX = "CampusNetAutoLogin-State"   # 状态写入口：读-改-写期间独占
LOGIN_MUTEX = "CampusNetAutoLogin-Login"   # 全局认证锁：同一时刻只允许一个认证
STATE_LOCK_TIMEOUT = 2.0                   # 抢状态锁最多等多久（秒），拿不到就放弃本次写入
SCHEMA_VERSION = 2
_CREATE_NO_WINDOW = 0x08000000

# ---------------------------------------------------------------------------
# Phase 3 配置系统（2026-10-02）新增的三个默认值
# ---------------------------------------------------------------------------
# 下面这三行是 `core/settings.py` 五键表里 `default_from` 指向的属性。
# 与上面所有常量一样，它们是**默认值**，不是配置本体 ——
# 实际生效值走 ①CLI > ②环境变量 > ③config.json > ④这里的优先级链。
#
# 同样必须保持「`X = 字面量` 的模块级全局」形式：验收沙箱给模块属性赋值时
# 靠的就是这个形状（见文件头注释），写成推导式就会失去可打桩性。
LOG_LEVEL = "info"         # log.level 默认值：debug / info / warn / error
SERVICE_ENABLED = True     # service.enabled 默认值：是否允许注册成 Windows 服务
# DB_NAME 不在本模块：库文件名归 `database/sqlite_store.py` 独管（它还要拿它拼
# 坏库隔离名 `campus.db.corrupt-<时间戳>`）。settings 只在"用户显式配了
# database.path"时才介入，没配就返回空串让 sqlite_store 走原路径 —— 零行为变化。
