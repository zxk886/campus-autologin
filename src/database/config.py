"""database/config.py

数据持久层：JSON 状态/配置的原子读写、跨进程锁、残留临时文件清理。

由 src/autologin.py 机械搬移而来（2026-10-01 分层重构），
**函数体未做任何改写**；跨模块依赖由工具按 AST 引用自动生成。
"""

import base64
import json
import os
import shutil

from core import wincred                   # 2026-10-05：凭据管理器读取（安全硬化）
from core.atomic import CONF_LOCK_TIMEOUT, _NamedMutex, conf_mutex_name  # MI-4A：配置写锁
from core.constants import CONF_PATH
from core.crypto import dpapi_unprotect, dpapi_unprotect_machine
from core.logio import log
from database import sqlite_store          # 2026-10-01：配置镜像进 config 表
from database.store import _atomic_write_json, _load_json

#: UI 与后端**共用**的凭据条目名。
#: UI 侧同值：`credential_store.dart::loginTarget`（两边逐字对齐，改一处必须改两处）。
WINCRED_TARGET = "CampusLink/login"

#: 来源标记 → 日志文案（§18 允许的固定句式，**不含任何凭据内容**）。
_SOURCE_TEXT = {"wincred": "Windows Credential Manager", "dpapi": "DPAPI fallback",
                "none": "none（未配置）"}

#: 上次记录过的来源：**只在变化时**记一行，避免每次状态查询都刷屏。
_last_source = None


def load_conf():
    """读配置；读不到有效内容时**回退备份** `config.json.bak`（方案 §10）。

    备份由 `save_conf` 每次写盘前留一份，用于"配置被写坏 / 误改"时兜底。
    """
    conf = _load_json(CONF_PATH)
    if isinstance(conf, dict) and conf:
        return conf
    bak = _load_json(CONF_PATH + ".bak")
    if isinstance(bak, dict) and bak:
        log("config.json 读不到有效内容，已回退备份 config.json.bak")
        return bak
    # 第三道：SQLite 的 config 表（2026-10-01 存储升级）。
    # **读取顺序保持不变**（JSON → .bak → 这里），所以现有行为与验收用例一条未动；
    # 这一层只是多一个"两个 JSON 都没了"时的兜底 —— 账号不至于因为文件被误删就丢。
    db = sqlite_store.load_config_db()
    if isinstance(db, dict) and db:
        log("config.json 与 .bak 都读不到有效内容，已回退 SQLite config 表")
        return db
    return conf if isinstance(conf, dict) else {}
def save_conf(conf, lock=None):
    """**原子写** config.json；① 无条件清掉明文 `password`；② 写前留一份 `.bak`。

    原子写的理由（沿用）：以前是 `open(CONF_PATH, "w")` 直接写 —— "w" 一打开就把
    原文件清空，万一写到一半失败（磁盘满 / 文件被占用 / 进程被杀 / 杀软拦截），
    config.json 会变成**半截 JSON**：下次读不到账号密码，表现就是"密码失效了、
    要重新配置"，而且没有任何提示。临时文件 + `os.replace` 彻底避免这种中间状态。

    ① 为什么**无条件**清明文：界面以前只在"密码框非空"时才 pop，历史版本写过的
    明文 `password` 会一直留在文件里，而界面文案宣称"密码用 DPAPI 加密保存"（方案 §10）。

    ② 为什么备份**必须复制"清理后的内容"**（2026-10-01 P0 修正）：
    以前是 `shutil.copyfile(CONF_PATH, CONF_PATH + ".bak")` —— 复制的是**磁盘上的旧文件**，
    而 `pop("password")` 只改了内存。于是历史版本写过的明文口令会**永久留在 .bak 里**，
    而 `load_conf()` 的回退链（JSON → .bak → SQLite）**会去读它** —— 既泄密，又可能
    "回退成一份带明文的配置"。现在统一成：读旧配置 → 清明文 → 落 `.bak`；
    旧文件读不到就退回"即将写入的这份"当备份（原有的兜底语义不变）。
    不修这一步，`--purge-credentials` 永远清不干净（.bak 里的明文会一直躺在那儿）。

    ③ 2026-10-06 Phase 3-B MI-4A：整段"读旧值 → 落 .bak → 写 config.json →
    写 DB 镜像"现在是**一个跨进程临界区**（命名互斥体）。原因与前两条同源：
    有多个写者（`--set-password` / 服务安装的机器作用域迁移与 drop / 界面保存 /
    将来 MI-1 的 `--set-setting`），而每一条都是 `load_conf() → 改 → save_conf()` ——
    "读"发生在锁外时，后写者会拿旧副本覆盖前者的新键（与当年 state.json 丢失
    `last_ok` 是同一个形状）。原子写只防"半截 JSON"，防不住这种丢更新。

    ⚠ 单进程可观察行为**一字未变**：锁只引入"同目录的另一个进程正在写时要等"，
    等不到就抛 `OSError`（与 `_atomic_write_json` 的失败契约一致，调用方已有兜底）；
    拿不到锁的平台走 `degraded`（记一行日志继续写）。

    ④ 2026-10-07 Phase 3-B MI-3.2：**被撤销的机器作用域密文不许留在备份里**。
    `--drop-machine-scope`（`service/servicectl.py::drop_machine_scope_credential`，
    走的是 `load_conf → pop("password_dpapi_machine") → save_conf`）把主文件里那份
    删掉了，可 `.bak` 里那份**还在** —— 而 `load_conf()` 的回退链（JSON → .bak → DB）
    会去读它，于是"删了"只是表面现象（与 ② 的明文残留是同一个形状）。
    规则：**这次写入不含 machine 密文时，备份里的同名字段一并擦掉**；
    正常保存 / 机器作用域迁移（这次写入**含**它）时备份**原样保留** ——
    回滚点语义不变，擦的只是"已经被撤销的那一份"。

    ⑤ 2026-10-07 Phase 3-B MI-4B：**可选复用外部锁**（`lock` 参数）。
    `update_conf()` 已经把"读-改-写"整段关进配置写锁，它再调 `save_conf()` 时
    必须**复用同一把锁** —— 否则同一线程会再取一次锁。Windows 命名互斥体按线程
    归属、同线程二次 `WaitForSingleObject` 会立即成功（可重入），所以"再取一次"
    技术上不会自锁死；但**显式复用**不依赖这个平台语义，也让"锁覆盖整段"这件事
    在代码里一眼可见。
    ⚠ 对外语义一字未变：不传 `lock`（所有既有调用点）时行为与 MI-4A 之后**逐字相同**。
    """
    conf = dict(conf or {})
    # 锁名跟着**被保护的这份文件**走（同目录同名、异目录异名）—— 见
    # `core/atomic.py::conf_mutex_name()` 的理由（沙箱/多数据根不能互相阻塞）。
    own = lock is None
    if own:
        lock = _NamedMutex(conf_mutex_name(CONF_PATH), CONF_LOCK_TIMEOUT)
        if not lock.acquire():
            # 拿不到锁 = 另一个进程正在写同一份配置。**显式失败**，不静默继续：
            # 静默写下去正是"两个写者互相覆盖"那条路。
            raise OSError("配置写锁被占用（%s，等待 %.1fs 超时），本次不写 config.json"
                          % (lock.name, lock.timeout))
    try:
        conf.pop("password", None)     # 只认 password_dpapi，明文一律不留
        try:
            old = _load_json(CONF_PATH)
            if not isinstance(old, dict) or not old:
                old = dict(conf)
            old.pop("password", None)
            # MI-3.2：这次写入**不含**机器作用域密文 ⇒ 备份里那份是"已被撤销的凭据"，
            # 必须一并擦掉（否则 load_conf 的回退链还能把它端出来，"删了"是假的）。
            # ⚠ 只擦这一个键、且只在这个条件下 —— 不碰 username / source_ip /
            #   password_dpapi / settings（误删它们是数据事故，见 M3-C3 的断言）。
            if not conf.get("password_dpapi_machine"):
                old.pop("password_dpapi_machine", None)
            _atomic_write_json(CONF_PATH + ".bak", old, ensure_ascii=False, indent=2)
        except OSError as e:
            log("配置备份失败（继续写入）：%s" % e)
        _atomic_write_json(CONF_PATH, conf, ensure_ascii=False, indent=2)
        # 镜像进 SQLite 的 config 表（2026-10-01 存储升级）。
        # ⚠ 明文口令已在上方 `pop` 掉，入库内容与刚写的 config.json **逐字相同**
        #   （username / password_dpapi / source_ip …），不会多留一份明文口令。
        #   JSON 仍是配置的权威来源（可手工编辑），DB 侧是可查询的副本 + 兜底。
        # ⚠ 镜像也必须在锁内：JSON 与 DB 是同一份配置的两个落点，落在两次锁之间
        #   会让"文件是新的、库是旧的"（或反过来）—— 那正是 D6.2 断言的一致性。
        sqlite_store.save_config_db(conf)
    finally:
        if own:
            lock.release()
def update_conf(mutator):
    """**事务化配置更新**（2026-10-07 Phase 3-B MI-4B）：读-改-写整段进配置写锁。

    为什么需要它：`save_conf()` 从 MI-4A 起已经加锁，但**调用点的"读"仍在锁外** ——
    5 个调用点（`--set-setting` / `--migrate-credential-authority` / `--set-password` /
    服务迁移 / drop）都是 `load_conf() → 改内存 → save_conf()`。两个进程这样并发时，
    各自读到**同一份旧副本**，后写者把自己的整份写回去 ⇒ 前者的新键被抹掉
    （与当年 state.json 丢 `last_ok` 是同一形状）。原子写只防"半截 JSON"，防不住这个。

    流程（整段在**一个**跨进程临界区内）：

        加锁 → load_conf() → mutator(conf) → save_conf(conf, lock=同一把) → 释放

    ⚠ 锁必须覆盖 `load_conf()`：只把 `save_conf` 关进锁里，"读"仍可与别的写者交错，
      等于没解决 —— 这正是本函数存在的全部理由。

    `mutator(conf)` 只负责改字段，**不要自己写盘**。
    返回 `(changed, conf)`：

      · `mutator` 返回 **`False`**（严格是 `False`）⇒ 视为"本次无变更"：
        **不写盘**、不碰 `.bak` / 不碰 DB（供 `--migrate-credential-authority` 的
        幂等早返回使用，行为与旧代码逐字一致）→ `changed=False`；
      · 其它返回值 ⇒ 正常写盘 → `changed=True`。

    失败安全：拿不到锁 / `save_conf` 写失败 → 抛 `OSError`（与 `save_conf` 契约一致），
    锁一定在 `finally` 里释放；`mutator` 抛异常同样释放锁、且不产生任何部分写入
    （异常在 `save_conf` **之前**抛出 ⇒ 磁盘一个字节都没动）。
    """
    lock = _NamedMutex(conf_mutex_name(CONF_PATH), CONF_LOCK_TIMEOUT)
    if not lock.acquire():
        raise OSError("配置写锁被占用（%s，等待 %.1fs 超时），本次不更新 config.json"
                      % (lock.name, lock.timeout))
    try:
        conf = load_conf()
        conf = dict(conf) if isinstance(conf, dict) else {}
        changed = mutator(conf) is not False
        if changed:
            save_conf(conf, lock=lock)      # 复用同一把锁（见 save_conf ⑤）
        return changed, conf
    finally:
        lock.release()
def _note_source(source):
    """来源变化时记一行（固定句式，不含账号/口令）。首次解析也记。"""
    global _last_source
    if source != _last_source:
        _last_source = source
        log("Credential source: %s" % _SOURCE_TEXT.get(source, source))


def read_wincred():
    """读凭据管理器条目 → `(account, password)` / `None`。

    这是**缝对外的只读查询**：`get_credentials` 用它取主来源，状态接口
    （`credentials_status`）也用它 —— 否则状态会**谎报**"未配置"：
    实测「UI 只写过凭据库、从没跑过 --set-password」时，认证明明能成功，
    而只看 config 的状态接口会回 `configured=False` + "有账号但没有口令密文"。

    ⚠ 这里**再兜一层**：`core/wincred.py` 自己的约定是"绝不抛"，
    但凭据链上任何一环失败都不该让认证整条断掉 —— 兜住异常 = 直接走 DPAPI 回退。
    """
    try:
        return wincred.read_generic(WINCRED_TARGET)
    except Exception:                                        # noqa: BLE001
        return None


def get_credentials(conf, with_source=False):
    """取凭据：**config.json + DPAPI 是权威读源**（用户作用域 → 机器作用域），
    Windows 凭据管理器降级为**最后的兼容回退**（2026-10-06 Phase 3-B MI-2 Commit B）。

    为什么改顺序（原来凭据库优先）：

    - 凭据有多个来源时，"谁说了算"必须**唯一可判定**。界面（本阶段冻结）只写凭据库，
      若让它压过 config，就会出现"界面上明明改过密码、后端仍用旧密文"这种
      **取决于读序**的静默分歧 —— 改密码不生效正是它造成的；
    - 立 config 为权威后，配置写通道（`--set-password` / `--migrate-credential-authority`）
      与认证读路径才是同一条链：写完即生效、可验证；
    - 凭据库**仍然读**、仍然可用（服务 / LocalSystem 读不到用户凭据时的行为不变），
      只是不再压过 config 里那份明确写下的密文；明文仍只在内存里，不落盘、不进日志。

    ⚠ 本次只改**读取顺序**，写入路径一行未动（写仍只有 `--set-password` / 迁移命令 / 界面）。
    ⚠ 界面改过密码后需要把新口令刷进 config（重跑 `--migrate-credential-authority`）：
      这是"config 权威"的必然含义，迁移命令的输出里已写明。

    `with_source=True` 时返回 `(user, pwd, source)`，`source ∈ {"config","wincred","none"}`。
    存在的理由：状态接口（`credentials_status`）要回答"口令**从哪来**"，若让它自己再判
    一遍顺序，"值从哪来"迟早与读序分叉 —— 那正是 2026-10-05 修过一次的谎报来源。
    让归因与本函数**共用一份实现**，是唯一能长期不漂移的做法。
    """
    conf = conf if isinstance(conf, dict) else {}

    # ① 权威读源：config 层（用户作用域 → 机器作用域；legacy 明文自 MI-2 Commit C 起**不读**）
    user, pwd = _credentials_from_dpapi(conf)
    if pwd:
        _note_source("dpapi")
        return (user, pwd, "config") if with_source else (user, pwd)

    # ② 最后的兼容回退：Windows 凭据管理器
    got = read_wincred()
    if got and got[1]:
        _note_source("wincred")
        user = (got[0] or "").strip() or user
        return (user, got[1], "wincred") if with_source else (user, got[1])

    _note_source("none")
    return (user, "", "none") if with_source else (user, "")


def _credentials_from_dpapi(conf):
    """**config 层**读口令：用户作用域 → 机器作用域（legacy 明文自 Commit C 起**不读**）。

    ⚠ 本函数**不打来源日志**：来源判定与 `_note_source()` 都归 `get_credentials()`
      （读序变了之后，若这里还记一笔 "none"，就会出现"先 none 后 wincred"两条自相矛盾的
      来源行）。它只负责"把 config 里那份解出来"，解不开就返回空串。
    """
    user = (conf.get("username") or "").strip()
    # ⚠ **不再读明文**（2026-10-06 Phase 3-B MI-2 Commit C）：`config.json` 里那个
    #   legacy `password` 只是历史残留 —— 它不参与认证、不参与 fallback、也不参与状态判断。
    #   原先这里是 `pwd = conf.get("password") or ""`，它在"文件里有明文"的现场会**短路**
    #   下面两条 DPAPI 分支（实测取证：明文能压过 config 的密文、机器作用域，甚至压过凭据库，
    #   而状态接口还会因此谎报"已配置（口令来自后端 DPAPI 密文）"）。
    #   文件里那个字段本身**不删**（历史数据清理属 MI-3）；写侧 `save_conf()` 仍会顺手清掉它。
    pwd = ""
    if not pwd and conf.get("password_dpapi"):
        try:
            pwd = dpapi_unprotect(
                base64.b64decode(conf["password_dpapi"])).decode("utf-8")
        except Exception as e:
            log("密码解密失败：%s" % e)
    # 机器作用域回退（2026-10-01 服务化，**纯追加分支**）：
    # 只有服务以 LocalSystem 运行时才会有 `password_dpapi_machine` 这个字段
    # （安装时用 --allow-machine-scope 显式迁移生成；SYSTEM 解不开用户作用域密文）。
    # 用户作用域能解开时这段**永远走不到**，所以默认路径的行为一个字没变。
    if not pwd and conf.get("password_dpapi_machine"):
        try:
            pwd = dpapi_unprotect_machine(
                base64.b64decode(conf["password_dpapi_machine"])).decode("utf-8")
            log("已改用机器作用域口令（服务以 LocalSystem 运行时才需要）")
        except Exception as e:
            log("机器作用域口令解密失败：%s" % e)
    return user, pwd          # 来源日志由 get_credentials() 统一记（见本函数 docstring）
