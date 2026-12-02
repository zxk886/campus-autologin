> ⚠️ **历史档案（2026-10-03 归档）**：本文记录的是**写成当日**的状态与决策，**不再维护**，后续代码已多次变更。
> 现行文档与完整索引见 [`docs/README.md`](../README.md)。
> 文中若出现 `ui.py`、`验收证据/harness/`、`src/ui_contract.py` 等路径，属搬移前的旧布局。

# 优化审计报告（Phase 1 · 只分析不改代码）

> 日期：**2026-10-03** · 范围：`campus-autologin` 现状审计，为 Phase 2/3/4 的改动定基线
> **本轮没有修改任何生产代码**（只新增本文件）。
> 全部结论都带 `文件:行号`，均可现场复核；不确定的地方明确标了"未验证"。

## 进展（审计之后的实施状态）

| 编号 | 状态 |
|---|---|
| **F1** worker 结果被 `start()` 静默抹掉 | ✅ **已修**（`7bc300a`）：抽出 `_drain_worker()`，起新 worker 前再收一次结果；`watch_unit` 34 → 36，变异验证 fire 日志 2 vs **4** |
| **F2** 拿锁后加最终在线检查 | ✅ **已降级为不实施**（见 §8 的 F2 段：复核推翻初判 —— 离线复查循环就在锁之前，窗口是亚秒级；且 force 路径的排除是 `login_manager.py:166-168` 明确记录过的既有决定） |
| **F11** ProbeEvidence 三态内部模型 | ✅ **已做**：`ProbeEvidence` + `collect_probe_evidence()`，`check_online()` 变成兼容层；`unit_core` 95 → **101**，3 类变异全部转红 |
| **F10** `watch.pid` 原子抢占 | ✅ **本来就是**，未改动 |
| **F3** 体检 DNS/HTTPS 并发化 | ⛔ **不实施**（会改变判定语义） |
| F4 | ✅ **已做**（`1e5f3fe`，`unit_core` 101 → **110**）：`core/proc.py` 新增 `decode_console_output`（多编码 + latin-1 兜底）+ `run_windows_text`，四处调用点改用。⚠ 后续发现 `servicectl.py` 漏 import（`5b0a6a9` 补上） |
| F5 | ✅ **已做**：`last_manual_prompt` 补进 `_STATE_KEYS` 白名单；摘要算法下沉到 `database/digest.py`；写路径留漂移日志 + 漂移快照进 `history` 的 extra。`db_unit` 62 → **67** |
| F6 | ✅ **已做**（`ae84e89`）：`identity_changed()` / `takeover_backoff_seconds()`（同一身份仍 1800、**换身份清零**）；三处日志分流（`接管退避中（takeover backoff …）`）。`watch_unit` 36 → **37**、`unit_core` 101 → **115**，7 处变异全部转红 |
| F7 | ✅ **已做**（`c1659cf`）：`_LoginWorker` 加 `started_mono`/`finished_mono`（`time.monotonic`，全仓首例），`take()` 4 元组 → **5 元组**，`_fmt_elapsed()` 输出「x.x 秒（yyyy 毫秒）」/「耗时未知」。`watch_unit` 37 → **42** |
| F8 | ✅ **已做**（`3d461bf`）：`data/api.json` 端口发现（写在 `start()` 之后、拒绕用**真实 bind 试探**、只清自己那份）；原子写下沉 `core/atomic.py`；顺带删 `PORT_RANGE` 死代码 + 补 `_PROJECT_PKGS` 的 `"api"`。`api_unit` 53 → **58**，4 处变异全部转红 |
| F9 | ✅ **已做**：README **20 处** `py -3 autologin.py` → 加 `src\`、3 处 `python selftest.py`、3 处 `验收证据\harness\gate.py` → `tests\harness\`、`gate-results.json`、第五节「6 套 harness」→ **11 套**并删掉已随旧界面移除的 `ui_probe`；`docs/architecture-analysis-current.md:110` 同样补 `src\`。**历史报告（`docs/优化.md`、`docs/验收报告-2026-09-28.md`）刻意不动** —— 改它等于篡改历史 |
| **F12**（F5 执行时**新发现**） | ✅ **已做**（`959235d`）：唯一键 `(ts,result,ssid,reason)` → **`(ts,result)`** + `_retire_legacy_events_index()` 旧库自动去重；`drift_status` 改**子集语义**；`watch_unit` 纳入沙箱。存量已重建（备份 `archive/campus.db.bak-20261003-162812`），`drift_status()` 首次 `consistent=True` |
| **附** | ✅ 未用 import 清理（`core/proc.py` 114→96 行、`core/campus.py` 41→24 行）。⛔ 但**通用"未用 import"门禁不可行**：实测 22 个文件命中，其中 `autologin.py` 295 处、`core/constants.py` 40 处明显是**门面再导出** —— 「导入即契约」正是本项目的核心机制，门禁会把整个再导出层判死 |

## F12（✅ 已做，`959235d`）：`events` 表有重复事件 —— **根因与我最初写的不一样**

**症状**：F5 把顶层键那一类漂移修掉之后，`drift_status()` **仍然**恒报
`consistent=False`（生产与 db_unit 沙箱都复现）。

**⚠ 下面这段是修正后的结论**（只读 sqlite 复算 + 后续深挖）：

| 我最初写的 | 实际 |
|---|---|
| 「`INSERT OR IGNORE` 的唯一约束**没覆盖** `(ts,result)`」 | 唯一索引**存在**：`(ts, result, ssid, reason)` |
| 「`id` 不同序（跳到 18720）是根因」 | **无害**：`sqlite_sequence.seq=37595` 而只有 44 行 —— SQLite 对**被忽略的插入也消耗自增值**（每次 `save_state` 全量重写 20 条 history ⇒ 一次烧 ~19 个）。全仓**无任何代码依赖 `id` 数值** |
| — | **真根因**：`sqlite_store.py:314` `ssid = ev.get("ssid") or net_ssid` 在事件缺 ssid 时**回落到"写入当刻"的网络** ⇒ 同一条 `(ts,result)` 换网络后 `(ts,r,A,'')` 与 `(ts,r,B,'')` 是**两个不同的键** ⇒ 各插一行 |

⇒ 实测同一事件有 3 行：
```
('2026-09-28 09:23:34','online') 出现在 id 5 与 10924
('2026-09-28 09:45:58','online') 出现在 id 7 / 10926 / 12242
```
⇒ 旧事件被重复插到高 id ⇒ `load_state_db`（`sqlite_store.py:384`）的
`ORDER BY id DESC LIMIT 20` 捞到的是"最近被插入的"而非"最近的" ⇒ 与
`state.json` 的 20 条滚动窗口是**两批不同的事件** ⇒ 逐位比对必然不等。

**还有更深一层（比"唯一键"更根本）**：
DB 是**全量台账**、JSON 是 `record_event` 的 **20 条滚动窗口** ⇒ 两个窗口本就不同，
"摘要相等"等于要求"JSON 与 DB 一样长"，这与 `_canonical` 自己的注释
（"history 的权威在 events 表，JSON 侧本就是有损镜像"）**自相矛盾**。
⇒ 光修唯一键**不够**，`consistent` 永远不会变成 True。

**为什么长期没被发现**：`drift_status()` **零生产调用**（只有 `db_unit` 三条用例），
而读路径是 JSON 优先 ⇒ 这个诊断从来没人看。

**F5 做了什么、没做什么**：
- ✅ 修掉顶层键那一类（`last_manual_prompt` 不在 `_STATE_KEYS` 白名单）
- ✅ 写路径留证据（漂移时打一行含两个摘要的日志）+ 漂移快照进 `history` 的 `extra`
- ⛔ **没有**动 `_canonical` 的比对口径、**没有**动 events 表
  ⇒ 按"不擅自改变诊断契约"的纪律，只记录

**建议（待批准后单独做）**：
1. 给 `events` 加 `(ts, result)` 唯一约束（或改用 `INSERT … WHERE NOT EXISTS`）
   ⇒ 从此 `id` 与时间同序，`ORDER BY id DESC LIMIT 20` 才真的是"最近 20 条"
2. 存量 41 条里的重复项需一次性清理（**先备份 `campus.db`**）
3. 之后再评估 `_canonical` 是否改成"按 `t` 排序后比对"（顺序无关化）——
   这一条会改变诊断输出，属契约变更，要单独确认

---

## 0. 审计方法与自我约束

- 依据**实际源码**（不是 `代码库全览.md`），重点精读了：
  `service/watch.py`（单实例与 pid 抢占）、`application/watch_manager.py`（触发判定与 worker）、
  `application/login_manager.py`（认证编排与互斥）、`network/health.py`（五项体检）、
  `network/http.py`、`network/iface.py`、`portal/probe.py`、`database/store.py`、
  `api/server.py`、`core/proc.py`、`domain/*`
- 硬约束遵守情况：**结果词 6 个、退出码 5 个、`PROBE_URLS` 3 个、在线判定语义、
  `--force` 语义、校园网护栏、数据库网关、domain 纯净、可打桩机制** —— 本轮一律未动。
- 有一条建议我**主动不实施**并记录了理由（见 §7 的 F3），因为它会改变判定语义。

---

## 1. 当前真实执行链

### 1.1 一次认证（`ensure_login`）

```
cli/main.py::main()                       ← 命令行 / 守望 worker 的共同入口
 └ application/login_manager.py::ensure_login()
    L76  sweep_stale_tmp()                ① 清残留 tmp（属主 pid 已死 + 超龄）
    L77  ensure_ready()                   ② 建库 / 幂等迁移
    L79  check_online(src)                ③ 三探针并发 + 分级 deadline（1.2 / 3.0 秒）
    L87  current_ssid()                   ④ netsh 子进程（~131~280 ms）
    L88  campus_ssid_state(ssid)          ⑤ 护栏：OFF→skipped / UNKNOWN→留到 L137 再判
    L92  finish(skipped)                  ── 非校园网出口
    L96  finish(online)                   ── 已在线且非 force
    L98  get_credentials()                 ⑥ DPAPI 解出口令
    L106 finish(无凭据)                    ── rc=1
    L112~L117 backoff 闸门                 ⑦ next_attempt_at 未到 → skipped
    L125 resolve_portal(src, probe=…)      ⑧ 复用③的结果，不重探
    L126~L135 WAIT_NET 循环               墙钟 90 s 预算 / 5 s 步长
    L137~L140 UNKNOWN 时补读 SSID 再判护栏
    L168~L187 离线复查                    3 次 / 总预算 20 s（--force 跳过）
    L192  _NamedMutex(LOGIN_MUTEX, 0)     ⑨ 跨进程最终认证锁
    L201  net_identity(src, ssid)         ⑩ 记下动手前的网络身份
    L210~L216 for attempt in 1..3: do_login()  ⑪ 提交（内部另有取码 3 轮循环）
             L212 time.sleep(2.5)
             L217 check_online()          ⑫ 复查（结果留给下一轮复用）
    L218~L226 联网了但身份变了 → unconfirmed
    finish(...)                           ⑬ 统一收尾（结果/退避/快照/流水）
```

### 1.2 守望循环（`do_watch` → `run_watch_loop`）

```
service/watch.py::do_watch()
  L82  _single_instance(WATCH_MUTEX)     闸门① 命名互斥体
  L96  _claim_watch_pid()                 闸门② 原子抢占 watch.pid
  L115 run_watch_loop(...)
       启动：L225 worker.start("启动常规检查")
       每 5 秒一轮：
         L247 local_ip()                 纯 socket（~0 ms）
         L248 load_state()                ~0.02 ms
         L252 worker.take()               收上一轮结果 + L258 _watch_settle_ip
         L265~L270 按需 current_ssid()     首轮 / 每 6 轮 / IP 变了
         L274 watch_should_login()         触发路 A：IP 变化
         L278~L284 退避闸门（只记日志）
         L285~L317 触发路 B：五项体检     仅 n%12==0 且墙钟 ≥ health_interval
         L318 if worker.running:          认证中 → 只巡检
         L324 elif fire: worker.start()   ← 见 F1 的竞态
         L335~L339 心跳（墙钟每 15 s）
       收尾：L347 join 等 worker 收尾 → L119 摘 watch.pid
```

### 1.3 体检（`diagnose`）

```
wifi_status()        一次 netsh 同时拿 状态+SSID
  ├ disconnected → HEALTH_WIFI_DOWN（不发任何包）
  ├ 无 IP        → HEALTH_NO_IP（不发任何包）
  ├ probe_dns()  ← 线程 + join(3s)，上一轮未回则返回 None
  └ 仅当 dns_ok 为真 → probe_https()      ← 串行短路（见 F3）
```

---

## 2. 所有关键状态转换

### 2.1 守望阶段机（`_watch_phase` / `_log_phase` / `_PHASE_BY_RESULT`）

| 从 | 到 | 触发条件 | 位置 |
|---|---|---|---|
| STARTING | NETWORK_UNKNOWN | 没拿到 SSID 或 IP | `watch_manager.py:104` |
| — | NOT_CAMPUS | `campus_ssid_ok()` 为假 | `:105-106` |
| — | WAITING_BACKOFF | `why` 含"退避" | `:107-108` |
| — | OFFLINE | 校园网内、上次结果不是 online/login-ok | `:109-111` |
| — | AUTHENTICATING | worker 在跑 或 本轮触发 | `:320-326` |
| — | SUCCESS / ONLINE / UNCONFIRMED / FAILED | 收结果时按 `_PHASE_BY_RESULT` 映射 | `:126-132` |

**注意**：`TAKEOVER_NEED` 被映射成 `PHASE_FAILED`（`:131`）—— 语义上是"守望这边算没成"，合理。

### 2.2 认证结果 → 退避（`store.py:385-395`）

| `result` | `fail_streak` | `next_attempt_at` |
|---|---|---|
| `online` / `login-ok` / `unconfirmed` | **清零** | **清零** |
| `failed` | +1 | `now + next_backoff(streak)` → 5/15/60/300/**1800** |
| `takeover-need` | +1 | `now + TAKEOVER_BACKOFF` = **固定 1800** |
| `skipped` | 不动 | 不动（注释明确：非校园网不算失败） |

### 2.3 IP 基准推进（§31，`_watch_settle_ip:112-125`）

```
认证期间身份没变 → 基准推进到当前 IP
认证期间 IP 变了 → 保留触发时的基准（让下一轮立刻重新判断）
```

⚠ 这一条的正确性**依赖 `worker.take()` 被执行**—— 见 F1。

---

## 3. 所有跨线程 / 跨进程边界

| 边界 | 机制 | 位置 | 备注 |
|---|---|---|---|
| 守望主循环 ↔ 认证 worker | `threading.Thread(daemon=True, name="watch-login")` | `watch_manager.py:140` | **无锁**（见 F12） |
| 进程间最终认证锁 | `_NamedMutex("CampusNet-AutoLogin-Login")` | `login_manager.py:192` | `timeout=0`，拿不到即 skipped |
| 进程间单实例（守望） | `_NamedMutex("CampusNetAutoLogin-Watch")` | `watch.py:31-49` | **拿不到时放行**（"宁可真跑"）⇒ 必须有第二道闸门 |
| 状态写互斥 | `_NamedMutex(STATE_MUTEX)` + `STATE_LOCK_TIMEOUT` | `store.py::update_state` | 加锁→重读→改→原子写 |
| watch.pid 跨进程 | `O_CREAT|O_EXCL` + 改名式清理 | `watch.py:210-247` | **已原子**（见 F10） |
| 状态/配置读 | 直接读文件（无锁） | `store.py::load_state` | 靠原子替换保证读到的一定是完整文件 |
| API ↔ 前端 | 回环 HTTP + Origin 校验 | `api/server.py:94-119` | 双栈回环都认 |

**`STATE_MUTEX` 与 `LOGIN_MUTEX` 是两个不同的锁**（不是同一把）—— 认证期间写状态不会被
另一个进程的 `update_state` 挡超过 `STATE_LOCK_TIMEOUT`。

---

## 4. 所有网络探测边界

| 探测 | 实现 | 超时 | 失败语义 |
|---|---|---|---|
| `check_online` 三探针 | 并发线程 | **FAST 1.2 s / TOTAL 3.0 s**（每探针 socket 6 s） | 返回 `(False, None)` |
| `probe_dns` | 线程 + `join(3)`，**上一轮未回则不新起** | 3 s | `None` = 未测 |
| `probe_https` | 串行遍历 `HTTPS_PROBE_URLS` | `HTTPS_PROBE_TIMEOUT` | `False` |
| `current_ssid` / 网卡状态 | `netsh` 子进程 | 10 s | 读不到 → `None` / `unknown` |
| `default_gateway` | iphlpapi → 失败退 `route print` | 10 s | 空串 |
| 验证码图 | `http(GET, imgVerifyCode)` | `CAPTCHA_TIMEOUT=5` | `None` |
| OCR 子进程 | `ddddocr` 链 | **90 s** | `None` |
| 门户回执 | `http(POST, index.wlan)` | `PROBE_TIMEOUT=6` | 回执文本 |

**已核实的边界性质**：
- DNS 线程**不会无限堆积**（`_DNS_GUARD` + `is_alive()` 双重判断，`health.py:118-140`）✅
- `check_online` 的剩余探针线程**不会被取消**（阻塞 socket），但 daemon、不写共享状态 ✅

---

## 5. 所有持久化边界

```
读：state.json（权威）→ 读不到/损坏 → SQLite 兜底（store.py::load_state）
写：save_state() = SQLite 落库 → 再原子写 JSON 镜像（store.py:139-150）
事件：history 20 条（JSON） + events 全量台账（SQLite）
临时文件：<目标>.<pid>.<tid>.tmp，sweep_stale_tmp 按「pid 已死 + 超 300s」双条件清
```

⚠ **写路径不检查任何一侧的成败** —— 见 F5。

---

## 6. 所有可能重复认证的路径

| # | 路径 | 现有闸门 | 评估 |
|---|---|---|---|
| D1 | 守望连续两轮都判定"该认证" | `worker.running`（`:318`） | ✅ 同进程只允许一个 worker |
| D2 | 守望 + 界面/CLI 同时点 | `LOGIN_MUTEX`（`login_manager.py:192`） | ✅ 跨进程互斥，timeout=0 拿不到就 skipped |
| D3 | 认证失败后反复重发 | `next_attempt_at` 递增到 1800 s | ✅ 历史事故（曾每 60 s 重发错误密码整夜）的闸门 |
| D4 | **worker 完成后结果被下一次 start 覆盖 → 基准不推进 → 下一轮仍判"IP 变了"** | **无** | 🔴 **F1，真实** |
| D5 | `takeover-need` 后仍反复提交 | 固定 1800 s 退避 | ⚠ 偏保守（见 F6） |
| D6 | 健康体检与 IP 变化两条触发路同时为真 | 同一轮只 `fire` 一次（`:324`） | ✅ 天然合并 |

---

## 7. 所有可能错误判定 offline / online 的路径

| # | 路径 | 评估 |
|---|---|---|
| O1 | 只有 200/204 算强在线；弱证据（404/非门户 3xx）**不会**被当成在线 | ✅ 语义正确且有钉死断言（`unit_core` B4.18/B4.19） |
| O2 | 门户重定向 → 判"未联网" | ✅ |
| O3 | 三个探针全无响应 → 判未认证 | ✅ 但**信息被压成二值**（见 F11） |
| O4 | `wifi_state == unknown` 时不拦（仍可能触发认证） | ✅ 刻意取向（`health.py:191-193` 有注释） |
| O5 | 体检里 DNS 失败就**不探 HTTPS**，`https_ok` 记 `None` | ⚠ 少一个信号，但**不改变结论**（仍判 AUTH_LOST） |
| O6 | 认证中网络换了 → "能上网"可能来自另一个网络 | ✅ 判 `unconfirmed`（`login_manager.py:220-225`） |
| O7 | **守望阶段显示滞后**：按上次**记录**的结果推算，不是实时探测 | ⚠ 已知：11:36 实际已通、阶段仍显示 `OFFLINE` |
| O8 | 取得 LOGIN_MUTEX 后不再确认一次在线 | ✅ 复核后降级：离线复查循环就在锁之前，窗口亚秒级（见 F2） |

---

## 8. 所有 TOCTOU / race condition

### F1 🔴 worker 完成后未被取走就被下一次 start 覆盖（真实，可致重复认证）

- **位置**：`watch_manager.py:318-326` + `_LoginWorker.start():165-173` + `take():191-196`
- **机制**：
  1. worker 在主循环**本轮中途**结束 → `_run` 的 finally 按序置 `ip_after` →
     `running=False`（`:188`）→ `done=True`（`:189`）
  2. 主循环本轮已经在 `:252` 调过 `take()`（当时还没结束，返回 None）
  3. 走到 `:318` 读到 `running == False` → 若 `fire` 为真 → `:326` `worker.start(...)`
  4. `start()` 里 **`self.done = False`**（`:171`）→ **上一次的 `rc` / `ip_after` 被静默丢弃**
- **为什么窗口不小**：`:252` 之后到 `:326` 之间夹着 SSID 刷新（netsh ~131~280 ms）
  和**五项体检**（netsh + DNS 最多 3 s + HTTPS）—— 窗口可达**数秒**，不是理论上的毫秒级
- **后果**：① 没有"认证结束"日志与 rc；② **`_watch_settle_ip` 不执行** → IP 基准不推进
  → 下一轮 `watch_should_login` 仍看到"IP 变了" → **重复触发认证**（D4）
- **触发条件**：体检路触发（`fire` 来自"疑似认证失效"）且 worker 恰在体检窗口内结束
- **建议改法（最小）**：`start()` 之前先 `take()`；或 `start()` 里**拒绝覆盖未取走的结果**
  （置一个 `pending_result`）。**不要**引入线程锁（见 F12）
- **风险**：改错会影响"认证期间换网"的判定。必须补断言：连续两轮 `fire` 时，
  第一次的 `rc` 必须仍然出现在日志/状态里

### F2 ✅ 降级为"记录风险"，**建议不实施**（2026-10-03 复核后推翻初判）

- **初判（错）**：拿锁后没有最终在线确认，窗口"20~90 秒"。
- **复核结论**：**离线复查循环（`login_manager.py:170-187`）就在 `LOGIN_MUTEX` 之前**，
  它把网络状态一直刷新到最后一刻；最后一次探测之后**不再 sleep**（`:171-176` 的 sleep
  只在 `i` 非 0 时发生），所以"最后一次探测 → 拿锁 → 提交"之间的窗口是**亚秒级**
  （探测自身耗时 + `net_identity` 的 `local_ip()` + 锁获取）。
- **force 路径**：加检查会**直接改变 `--force` 的既有语义**，而代码注释
  （`login_manager.py:166-168`）**已经明确记录过这个决定**：
  > "强制模式下必须跳过这道复查闸门，否则已在线时会在这里直接返回 online，
  > `do_login` 一次都不会被调用 —— 用户以为认证过了，其实什么都没发生。"
  ⇒ 这条注释本身就是"项目已经考虑过并刻意排除"的**直接证据**。
- **另外，briefing §四 第 3 条"状态不确定 → 不提交"在本项目的证据模型里不成立**：
  `check_online()` 的返回**没有"不确定"这个取值** ——
  `(False, portal_url)` 是捕到门户（明确未认证），
  `(False, None)` 是外网探不通，而**这正是未认证的常态**（三个探针全是外网地址）。
  若按"不确定就不提交"实现，**认证会永远不发生**。
- **成本收益**：非 force 路径每次认证多花 0.1~1.2 秒，换一个亚秒级窗口的收窄；
  而 force 路径的收益与"改变契约"的风险完全不对等。
- **结论**：**不实施**。若将来仍想加固，正确的做法是"仅在非 force 路径加、且只收窄
  不改判定"，并配一条断言证明 force 路径行为**逐字不变**。

### F3 ⚠ 体检并发化会**改变判定语义** ⇒ 建议不实施，只记录

- **位置**：`health.py:206-212`（`if dns_ok:` 才探 HTTPS，串行）
- **若改为 DNS ∥ HTTPS**："DNS 失败但 HTTPS 通"这一情形会从
  `HEALTH_AUTH_LOST`（**触发认证**）变成 `HEALTH_ONLINE`（**不触发**）
- **代价**：并发化在 DNS 失败时还会**多发一个 HTTPS 请求**，与现有"省一个请求"的
  刻意取向相反
- **收益有限**：体检每 ~60 s 才跑一次，单次最坏耗时由 DNS 的 3 s 主导
- **结论**：按"不得为性能牺牲状态正确性 / 不改判定语义"的约束，**本轮不实施**。
  若仍要做，必须先决定"DNS 失败 + HTTPS 通"该判哪个

### F10 ✅ `watch.pid` 已经是真原子（briefing §六 的要求已满足，不建议改）

- `watch.py:233` 用 `os.open(path, O_CREAT|O_EXCL|O_WRONLY)` —— **创建文件本身**就是判定
- 陈旧清理用 **`os.replace` 改名**（`:241`）而不是删除 —— 同一文件只有一个进程能改名成功
- `_watch_pid_mid_write:183-209` 区分"别人正在写"与"崩溃残留"（内容能否读成正数 PID）
- **实测验证过**：同时起两个守望（间隔 ~0 ms），第二个被拦，日志写
  `已经有一个守望在运行，本次直接退出`；闸门② 也认得出另一个
- **残留小缺口**：`O_EXCL` 建的是**空文件**，PID 是之后才 `write` 的 ⇒ 中间有一个
  "文件存在但内容为空"的窗口，靠 `_watch_pid_mid_write` 的年龄宽限兜。
  该宽限只在"内容读不出正数 PID"时生效，逻辑正确，但**依赖文件 mtime**，极端情况下
  （时钟跳变）可能误判。属可接受，不建议改

### F12 ⚠ worker 状态无锁（评估：**不必加锁**）

- `running/done/rc/ip_after` 跨线程读写**没有任何同步**
- 但 CPython 下 `bool`/`None` 赋值原子，且 `done` **最后**置（`running=False` 在前）
  ⇒ 主循环不会读到"撕裂"的组合
- **真正的竞态是 F1**（逻辑竞态，不是内存竞态）⇒ 修 F1 即可，不需要锁

---

## 9. 所有可能重复启动 worker 的路径

| 路径 | 是否可能 | 依据 |
|---|---|---|
| 主循环在一轮内触发两次 | ❌ 不可能 | `if worker.running / elif fire` 是 if/elif |
| 两个守望进程各起 worker | ❌ 不可能 | 闸门①（互斥体）+ 闸门②（原子 pid）**双重**挡住，实测过 |
| worker 尚未 `join` 就再起 | ⚠ 可能 | `do_watch` 的 finally 会 `join(WATCH_JOIN_TIMEOUT)`；<br>但**主循环里不 join**，靠 `running` 标志。F1 场景下 `running` 已是 False → 会起新的 |
| `iterations` 用完退出后 | ❌ | 单测路径 |

---

## 10. 所有超时链路

| 环节 | 超时 | 位置 |
|---|---|---|
| 单次 HTTP 请求 | 5~8 s（各调用点传入） | `network/http.py:69` |
| `check_online` 总体 | **1.2 s / 3.0 s** | `portal/probe.py` |
| DNS 解析 | 3 s | `network/health.py:136` |
| netsh / route print | 10 s | `network/iface.py:56,156` |
| **taskkill（`--watch-stop`）** | **10 s** ✅ | `cli/main.py`（`cmd_watch_stop`） |
| schtasks 注销 | **20 s** ✅ | `servicectl.py`（`_try_remove_task`） |
| PowerShell/wmic 读命令行 | 20 s | `service/watch.py`（`_process_cmdline`） |
| tasklist 查 PID | **显式 `None` = 有意不设** ⚠ | `core/proc.py`（`_pid_alive`） |
| OCR 子进程 | 90 s | `portal/captcha.py` |
| WAIT_NET 墙钟 | 90 s | `login_manager.py:125` |
| 离线复查预算 | 20 s | `login_manager.py:168-187` |
| 认证重试 | 3 次 × (do_login + 2.5 s) | `login_manager.py:210` |
| 失败/接管退避 | 至 1800 s | `store.py:391,395` |
| worker 收尾等待 | `WATCH_JOIN_TIMEOUT` | `watch.py:347` |

✅ **2026-10-03 深夜已补**（实施记录见 `optimization-report-2026-10-03.md` §13）：
taskkill 补 `timeout=10`、schtasks 补 `timeout=20`；`tasklist` 仍不设超时，但现在
**显式写 `timeout=None`**（把"有意不设"从注释变成代码声明）。

⚠ **`tasklist` 为什么刻意不设超时**：它一旦超时，`_pid_alive` 会返回 `False`，
而 `cmd_watch_stop` 在 `_pid_alive` 为假时会**清掉 watch.pid**（当作"PID 已死、
文件是残留"）⇒ 会把**还活着的守望**的 pid 文件清掉，状态页从此显示"没在跑"。
`tasklist` 是本地命令、实测 < 100 ms，不设超时的风险远小于"误清"。
⇒ 这条也有机器门禁兜底：`unit_core` **B9.10** 要求 src/ 里每个会 spawn 子进程的
调用点都显式带 `timeout=`（`timeout=None` 算显式）。

---

## 11. 所有 retry / backoff 链路

```
取码失败（没识别出来）    do_login 内 3 轮，每轮换一张图
验证码错（门户说验证码）  do_login 内 continue，最多 3 轮
登录失败                  ensure_login 内 3 次 attempt，每次间隔 2.5 s
离线误判防护              3 次复查 / 总预算 20 s（force 跳过）
失败退避                  5 → 15 → 60 → 300 → 1800 s（封顶）
接管退避                  固定 1800 s
watch 触发冷却            WATCH_MIN_GAP = 60 s（距上次成功）
体检频率                  WATCH_OFFLINE_EVERY=12 轮 且 墙钟 ≥ WATCH_HEALTH_INTERVAL=60 s
```

**F6 ⚠ 两处退避的可观测性问题**：
1. `watch_manager.py:280,284` 把**接管退避也写成"失败退避中"** ⇒ 用户看不懂为什么等半小时
   （今天 11:41 就因此产生过疑问）
2. `store.py:395` 接管退避**固定 1800 s**，不随"网络身份是否变化"调整 ⇒ 今天 11:18 那次
   接管，11:36 门户已回"已在线"，但守望仍要等到 11:48 才可能再试

---

## 12. 现有测试覆盖

| 区域 | 覆盖情况 | 缺口 |
|---|---|---|
| 判定与解析（B4） | 95 项，含探测矩阵 B4.14~B4.24、门户回执 B4.25~B4.28 | — |
| 守望（W） | 34 项：触发判定、两道闸门、心跳余量、零 spawn | **F1 的"结果被覆盖"无断言** |
| 存储（DB） | 62 项：原子写、回退链、事件台账 | **双写分叉无断言** |
| 服务化 | 67 项：装机参数、SCM 字段、崩溃恢复 | — |
| 体检 | 34 项 | **DNS/HTTPS 串行短路无针对性断言** |
| 静态门禁 | 25 条 | — |
| 只读探测 | 9 项（已联网时 2 项标"不适用"） | — |
| **F2（锁后最终检查）** | **无** | 需新增 |
| **subprocess 编码** | 无（现状靠"恰好不出错"） | 需新增 |
| **API 端口发现** | 无（功能不存在） | 需新增 |

---

## 13. 本次准备修改的文件（Phase 2/3/4 计划）

| 阶段 | 文件 | 改动 | 对应风险 |
|---|---|---|---|
| P0 | `src/application/watch_manager.py` | F1：取走结果后再 `start()`，或禁止覆盖未取走的结果 | **中**：动认证触发节奏，可能影响"换网"判定 |
| — | `src/application/login_manager.py` | F2：**不实施**（窗口亚秒级 + force 语义约束） | 无 |
| P1 | `src/core/proc.py` · `src/service/watch.py` · `src/service/servicectl.py` | F4：统一 Windows 子进程输出处理 | **低**：但要保证"不硬编码 UTF-8" |
| P1 | `src/network/health.py` | F3：⚠ **不实施**（会改判定语义），只补注释说明为何串行 | 无 |
| P1 | `src/database/store.py` · `src/database/repository.py` | F5：写后记录 digest / divergence | **低**：只加诊断，不改读源 |
| P1 | `src/application/watch_manager.py` · `src/database/store.py` | F6：退避日志区分 takeover / failure | **低** |
| P1 | `src/application/watch_manager.py` | F7：worker 自记 `finished_at`（monotonic） | **低** |
| P2 | `src/api/server.py` | F8：`data/api.json` 原子写 + PID 校验（纯新增） | **低** |
| P2 | `docs/manual.md` | F9：12 处失效命令 | 无 |
| — | `src/portal/probe.py` | F11：`ProbeEvidence` 内部模型 + 保留 `check_online()` 兼容层 | **中**：判定路径是核心，必须配变异验证 |

**明确不改**：`PROBE_URLS` · 结果词 · 退出码 · `--force` 语义 · 护栏 · 网关 · domain ·
可打桩机制 · `watch.pid` 的原子实现 · HTTP 库 · SQLite / JSON 存储 · 服务实现。

---

## 14. 逐项修改对应的风险（含"我会拒绝做什么"）

| 项 | 风险 | 缓解 |
|---|---|---|
| F1 修结果覆盖 | 改了之后"认证结束"日志会变多（本来被吞掉的现在会出现）；可能让某些原本"恰好不再触发"的场景变成触发 | 先写断言钉住"结果必须出现"，再改；变异验证 |
| F2 锁后最终检查 | **已判定不实施** | 若将来加固：只在 not force 分支 + 断言证明 force 行为逐字不变 |
| F4 子进程编码 | 统一 helper 若硬编码编码，会在英文 Windows 上坏 | 用"bytes + 多编码尝试"（沿用 `iface.py` 现有做法），不硬编码 |
| F5 双写诊断 | 加诊断字段会改 state 的形状 → 可能影响 `canonical_digest` 与既有断言 | 诊断字段放独立键；跑 db_unit 全套 |
| F6 退避日志 | 只改文案，不改数值 | 纯文案 |
| F7 真实耗时 | `take()` 返回值多一个字段 → 影响 W19 等用例的解包 | 改完立刻跑 watch_unit |
| F8 API 发现 | 新增文件可能被 `readonly_probe` 的"生产文件未被改动"判红 | 纳入 `classify_prod_diffs` 的已知写者，或只在 `--api` 时写 |
| F11 ProbeEvidence | 判定路径是核心，改错就是"漏认证"或"误认证" | 必须配变异验证；保留兼容层；分两步（先加模型不改行为，再切换） |
| **F3 体检并发** | **会改变"DNS 失败 + HTTPS 通"的判定** | **不实施**，只记录 |

---

## 15. 未验证 / 需要现场确认的点

1. `service/servicectl.py:491` 的 schtasks 是否有 `text=True` 之外的编码问题（只看 returncode，风险低，未实测）
2. `pick_port` 的模块注释（`api/server.py:17`）说"默认从 8765 起试探"，而实现是
   **先让内核挑、拿不到才从 `PORT_RANGE` 试**（`:122-145`）—— 注释与实现不一致（仅文档）
3. F1 的实际发生概率未做压测（需要构造"体检窗口内 worker 结束"的时序）
4. 守望的稳态 CPU / IO 开销**未测量**（briefing §十八 要求 P50/P95/P99，本次未做基线）

---

## 16. 与 briefing 的对应关系（哪些已经是现状、哪些是缺口）

| briefing 要求 | 现状 | 结论 |
|---|---|---|
| §三 ProbeEvidence 三态内部模型 | `_classify_probe` 已产出四类证据，但外部仍是二值 | **部分已存在**，建议 P2 补齐 |
| §四 锁后最终在线检查 | 复查循环已在锁之前，窗口亚秒级；force 路径刻意排除 | ✅ **F2 建议不实施**（复核推翻初判） |
| §五 worker single-flight | `worker.running` 已挡重复；F1 是另一类问题 | ✅ 基本满足，**F1 需修** |
| §六 watch.pid 原子抢占 | **已实现**（O_CREAT\|O_EXCL + 改名） | ✅ **已满足，不改** |
| §七 体检受控并发 | DNS 线程已受控；DNS/HTTPS 串行 | ⚠ 并发化会改语义，**不实施** |
| §八 统一 subprocess 处理 | 3 处 `text=True` 无 encoding；`iface.py` 两处**已正确容错** | 🟡 **F4**（并纠正我先前的错误说法） |
| §九 NetworkIdentity 升级 | 现有 `(SSID, egress IP)` | 暂不动（增益主要是诊断） |
| §十 takeover backoff | 固定 1800 s；日志误称"失败退避" | 🟡 **F6** |
| §十一 真实耗时 | 5 秒轮询量化 | 🟡 **F7** |
| §十二 JSON/SQLite 一致性 | 写路径不检查；`drift_status` 已有诊断能力但未被写路径使用 | 🟡 **F5** |
| §十三 API 端口发现 | 无 | 🟡 **F8** |
| §十四 遗留清理 | README 12 处失效命令 | 🟡 **F9** |
