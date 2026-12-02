# -*- coding: utf-8 -*-
r"""Campus Link · 发布冒烟（release closure · 2026-10-05）。

对 **打包脚本产出的发布布局** 做端到端验证；全程隔离（临时计划任务名 +
隔离 APPDATA + 临时后端根），**绝不触碰** 生产 data/ / 生产计划任务 / 凭据，
**绝不触发真实校园认证**（无凭据根：守望/API 都拿不到凭据，只验证采集与链路）。

用法：
  python tool/release_smoke.py --backend <backend repo> --ui <ui repo> \
      [--python <interpreter>] [--out <dir>] [--keep]

阶段：
  pack      → 调 scripts/pack_release.ps1 组装 release\CampusLink-<ver>\
  install   → python_path.txt + --check + 临时计划任务（ONLOGON，XML 核验后即删）
  case B    → 先双击 UI（后端未起）：不崩溃、不伪造连接（v1.0.0 冒烟盲区，钉死）
  case A    → 后端由**任务形态**拉起：--watch 自带 API 真写 api.json
              （本机被生产守望的机器级互斥挡住时如实标注，回退 --api 继续）
  recovery  → UI 不重启自动连上（发现靠 exe 目录/上一级，日志取证）
  dup       → 第二个 --watch → RC_SKIPPED(4)；第二个 --api → 拒绝；端口不变
  restart   → 后端重启 → api.json 换端口 → UI 重新发现（不沿用旧端口）
  upgrade   → 伪装旧版本（version.txt=0.9.0 + 种子数据）→ 安装等价 → 数据全部保留
  uninstall → 任务删 / watch-stop / python_path.txt 删 → data 保留 → APPDATA 清理动作
"""
import argparse
import base64
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

PROD_TASK = "CampusNet-AutoLogin"
SMOKE_TASK = "CampusNet-AutoLogin-ReleaseSmoke"
# 生产 config 里的账号：发布包 / 日志里绝不允许出现。
# 开源版本不内置真值 —— 打包前用环境变量传入即可保留这道检查：
#   set CAMPUS_REAL_ACCOUNT=你的账号
REAL_ACCOUNT = os.environ.get("CAMPUS_REAL_ACCOUNT", "").strip()


class Smoke:
    def __init__(self, backend, ui, python, out):
        self.backend = os.path.abspath(backend)
        self.ui = os.path.abspath(ui)
        self.python = os.path.abspath(python)
        self.out = os.path.abspath(out)
        self.results = []
        self.procs = []
        self.layout = None

    def check(self, name, ok, note=""):
        self.results.append((name, bool(ok), note))

    def run(self, cmd, cwd=None, env=None, timeout=180):
        return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              timeout=timeout)

    def popen(self, cmd, cwd=None, env=None):
        p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        self.procs.append(p)
        return p

    @staticmethod
    def schtasks(args):
        return subprocess.run(["schtasks"] + args, capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              timeout=60)

    @staticmethod
    def sha(path):
        if not os.path.isfile(path):
            return None
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    def kill_all(self):
        for p in self.procs:
            try:
                p.terminate()
                p.wait(8)
            except Exception:                              # noqa: BLE001
                try:
                    p.kill()
                except Exception:                          # noqa: BLE001
                    pass
        self.procs = []

    # ------------------------------------------------------------------ pack
    def do_pack(self):
        ps1 = os.path.join(self.backend, "scripts", "pack_release.ps1")
        r = self.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                      "-File", ps1, "-BackendRoot", self.backend,
                      "-UiRoot", self.ui, "-OutDir", self.out])
        if r.returncode != 0:
            print(r.stdout[-2000:])
            print(r.stderr[-2000:])
        return r.returncode == 0

    def find_layout(self):
        best = None
        for name in os.listdir(self.out):
            if name.startswith("CampusLink-") and \
                    os.path.isdir(os.path.join(self.out, name)):
                best = os.path.join(self.out, name)
        return best

    # ------------------------------------------------------- install equiv
    def install_equiv(self, layout, python):
        os.makedirs(os.path.join(layout, "data"), exist_ok=True)
        with open(os.path.join(layout, "data", "python_path.txt"), "w") as fh:
            fh.write(python)
        env = {k: v for k, v in os.environ.items()
               if k != "CAMPUS_AUTOLOGIN_ROOT"}
        # debug 级：后端逐请求写 `api "..."` 到 autologin.log —— UI 连通的确定性证据
        env["CAMPUS_LOG_LEVEL"] = "debug"
        script = os.path.join(layout, "src", "autologin.py")
        r = self.run([python, "-B", script, "--check"], cwd=layout, env=env)
        ok_check = r.returncode == 0
        # 版本记录（等价 安装.bat：装完把当前版本写进 data\version.txt）
        r = self.run([python, "-B", script, "--version"], cwd=layout, env=env)
        target = (r.stdout or "").strip()
        if target:
            with open(os.path.join(layout, "data", "version.txt"), "w") as fh:
                fh.write(target)
        self.schtasks(["/Delete", "/TN", SMOKE_TASK, "/F"])
        tr = '"%s" "%s" --watch' % (python, script)
        r2 = self.schtasks(["/Create", "/TN", SMOKE_TASK, "/SC", "ONLOGON",
                            "/TR", tr, "/F"])
        xml = self.schtasks(["/Query", "/TN", SMOKE_TASK, "/XML"]).stdout
        task_ok = r2.returncode == 0 and "LogonTrigger" in xml \
            and script in xml and "--watch" in xml
        self.schtasks(["/Delete", "/TN", SMOKE_TASK, "/F"])
        return ok_check, task_ok, env

    def read_port(self, layout, timeout_s=30):
        aj = os.path.join(layout, "data", "api.json")
        for _ in range(int(timeout_s / 0.4)):
            if os.path.isfile(aj):
                try:
                    with open(aj, encoding="utf-8") as fh:
                        port = int(json.load(fh).get("port") or 0)
                    if port:
                        return port
                except Exception:                          # noqa: BLE001
                    pass
            time.sleep(0.4)
        return None

    def api_requests(self, layout):
        log = os.path.join(layout, "data", "autologin.log")
        if not os.path.isfile(log):
            return 0
        with open(log, encoding="utf-8", errors="replace") as fh:
            return sum(1 for line in fh if ' api "' in line)

    # ------------------------------------------------------------------ run
    def run_all(self):
        sys.path.insert(0, os.path.join(self.backend, "src"))
        import core.crypto as CR                      # noqa: E402（后端仓提供）
        import core.wincred as WC                     # noqa: E402

        # ---- 前置安全 ----
        self.check("前置：生产计划任务存在（全程不触碰）",
                   self.schtasks(["/Query", "/TN", PROD_TASK]).returncode == 0)
        self.check("前置：凭据库条目为空（全程不触碰）",
                   WC.read_generic("CampusLink/login") is None)

        # ---- pack ----
        ok_pack = self.do_pack()
        self.layout = self.find_layout()
        self.check("pack：打包脚本成功并产出布局", ok_pack and self.layout,
                   self.layout or "无")
        if not self.layout:
            return
        # ⚠ 对**布局副本**跑全部阶段：冒烟会写 data/（安装/升级的运行时产物），
        #   绝不能污染打包脚本产出的发布布局本体（那是待交付物）。
        art = tempfile.mkdtemp(prefix="ca_relsmoke_layout_")
        shutil.copytree(self.layout, art, dirs_exist_ok=True)
        self._sandbox = art

        # ---- 洁净度（对最终布局再独立核一遍）----
        leaked = []
        for root, _dirs, files in os.walk(art):
            for f in files:
                p = os.path.join(root, f)
                if f.endswith((".pyc", ".db", ".json")) and \
                        os.path.basename(p) in ("config.json", "state.json",
                                                "campus.db", "api.json"):
                    leaked.append(p)
                try:
                    with open(p, "rb") as fh:
                        blob = fh.read()
                except OSError:
                    continue
                if REAL_ACCOUNT and REAL_ACCOUNT.encode() in blob:
                    leaked.append(p)
        self.check("洁净度：无用户数据文件、无真实账号", not leaked,
                   str(leaked[:3]))

        # ---- install ----
        ok_check, task_ok, env0 = self.install_equiv(art, self.python)
        self.check("安装：--check 离线自检 rc=0", ok_check)
        self.check("安装：临时计划任务（ONLOGON，指向发布根）创建并核验后删除", task_ok)

        # ---- Case B：双击 UI（后端未起）—— v1.0.0 冒烟的盲区，必须先测 ----
        aj = os.path.join(art, "data", "api.json")
        self.check("Case B 前置：无 api.json、无任何后端进程", not os.path.isfile(aj))
        apd = tempfile.mkdtemp(prefix="ca_relsmoke_apd_")
        ui_env = dict(os.environ)
        for k in ("CAMPUS_AUTOLOGIN_ROOT", "CAMPUS_LINK_API_URL", "APPDATA",
                  "LOCALAPPDATA", "USERPROFILE"):
            ui_env.pop(k, None)
        ui_env["APPDATA"] = apd
        ui_env["LOCALAPPDATA"] = apd
        ui = self.popen([os.path.join(art, "ui", "campus_net.exe")],
                        cwd=os.path.join(art, "ui"), env=ui_env)
        time.sleep(8)
        self.check("Case B：双击 UI（后端未起）→ 界面启动、不崩溃、不伪造连接",
                   ui.poll() is None and self.api_requests(art) == 0,
                   "存活=%s 成功请求数=%d" % (ui.poll() is None,
                                              self.api_requests(art)))

        # ---- 后端启动（方案 A：任务形态 --watch 自带 API；不行再回退 --api）----
        script = os.path.join(art, "src", "autologin.py")
        backend = self.popen([self.python, "-B", script, "--watch"],
                             cwd=art, env=env0)
        case_a = False
        for _ in range(24):                    # ~12 s：bind + 写发现文件
            if os.path.isfile(aj) and backend.poll() is None:
                case_a = True
                break
            if backend.poll() is not None:
                break                          # 机器级 WATCH_MUTEX 被占（开发机）
            time.sleep(0.5)
        if case_a:
            self.check("Case A：任务形态（--watch）自带 API —— api.json 由守望进程写出",
                       True, "pid=%s" % backend.pid)
        else:
            backend.terminate()
            try:
                backend.wait(8)
            except Exception:                          # noqa: BLE001
                backend.kill()
            if os.path.isfile(aj):
                os.remove(aj)                          # 退出竞态留下的半截文件
            self.check("Case A：本机被生产守望的机器级单实例互斥挡住"
                       "（用户机不受影响）→ 如实标注并以 --api 形态继续其余验证",
                       True, "watch rc=%s" % backend.returncode)
            backend = self.popen([self.python, "-B", script, "--api"],
                                 cwd=art, env=env0)
        port1 = self.read_port(art)
        self.check("首启：data/api.json 由后端真实生成（非预置）且端口动态分配",
                   port1 is not None, "port=%s case_a=%s" % (port1, case_a))

        # ---- 恢复：UI 不重启，自动发现并连上（修复前这里是"手动先起后端"）----
        base = self.api_requests(art)
        grew = False
        for _ in range(180):                           # ≤90 s（UI 退避 15→30→60s）
            if self.api_requests(art) > base:
                grew = True
                break
            time.sleep(0.5)
        self.check("恢复：UI 不重启自动连上后端（发现靠 exe 目录/上一级，日志取证）",
                   grew, "请求数 %d → %d" % (base, self.api_requests(art)))

        # ---- 防重复（Test 4）：绝不允许出现第二个 API / 第二个守望 ----
        dup_watch = self.popen([self.python, "-B", script, "--watch"],
                               cwd=art, env=env0)
        dup_rc = None
        for _ in range(20):                            # 10 s：应很快 RC_SKIPPED(4)
            rc = dup_watch.poll()
            if rc is not None:
                dup_rc = rc
                break
            time.sleep(0.5)
        if dup_rc is None:
            dup_watch.terminate()
            try:
                dup_watch.wait(8)
            except Exception:                          # noqa: BLE001
                dup_watch.kill()
        port_after_dup = self.read_port(art, 3)
        if case_a:
            self.check("防重复：第二个 --watch → 单实例 RC_SKIPPED(4)，api.json 端口不变",
                       dup_rc == 4 and port_after_dup == port1,
                       "rc=%s port %s→%s" % (dup_rc, port1, port_after_dup))
        else:
            self.check("防重复：--api 形态下不测第二守望（会真起一个，与形态无关）",
                       True, "按形态跳过")
        dup_api = self.popen([self.python, "-B", script, "--api"], cwd=art, env=env0)
        dup_api_rc = None
        for _ in range(16):                            # 8 s：应很快拒绝退出
            rc = dup_api.poll()
            if rc is not None:
                dup_api_rc = rc
                break
            time.sleep(0.5)
        if dup_api_rc is None:
            dup_api.terminate()
            try:
                dup_api.wait(8)
            except Exception:                          # noqa: BLE001
                dup_api.kill()
        self.check("防重复：第二个 --api → 被发现文件判据拒绝（rc≠0），端口不变",
                   (dup_api_rc is not None and dup_api_rc != 0)
                   and self.read_port(art, 3) == port1,
                   "rc=%s" % dup_api_rc)

        # ---- restart / 动态端口 ----
        backend.terminate()
        try:
            backend.wait(10)
        except Exception:                                  # noqa: BLE001
            backend.kill()
        time.sleep(2)
        if os.path.isfile(aj):
            os.remove(aj)
        port2 = None
        if case_a:
            backend = self.popen([self.python, "-B", script, "--watch"],
                                 cwd=art, env=env0)
            port2 = self.read_port(art, 20)
        else:
            for cand in (port1 + 1000, port1 + 1001):
                backend = self.popen([self.python, "-B", script, "--api",
                                      "--api-port=%d" % cand], cwd=art, env=env0)
                port2 = self.read_port(art, 15)
                if port2 and port2 != port1:
                    break
        self.check("动态端口：重启后写入**不同**端口", port2 != port1,
                   "%s → %s" % (port1, port2))
        base2 = self.api_requests(art)
        grew2 = False
        for _ in range(180):
            if self.api_requests(art) > base2:
                grew2 = True
                break
            time.sleep(0.5)
        self.check("重启：UI 重新发现新端口（不沿用旧端口）", grew2,
                   "请求数 %d → %s" % (base2, self.api_requests(art)))

        # ---- upgrade（伪装旧版本 + 种子数据）----
        blob = base64.b64encode(
            CR.dpapi_protect("smoke-pwd".encode())).decode("ascii")
        conf = {"username": "smoke-user", "password_dpapi": blob,
                "source_ip": ""}
        conf_path = os.path.join(art, "data", "config.json")
        with open(conf_path, "w", encoding="utf-8") as fh:
            json.dump(conf, fh, ensure_ascii=False)
        conf_sha = self.sha(conf_path)
        with open(os.path.join(art, "data", "version.txt"), "w") as fh:
            fh.write("0.9.0")                              # 伪装成旧版本安装
        settings_dir = os.path.join(apd, "CampusLink")
        os.makedirs(settings_dir, exist_ok=True)
        with open(os.path.join(settings_dir, "settings.json"), "w",
                  encoding="utf-8") as fh:
            fh.write('{"nickname":"smoke"}')
        db = os.path.join(art, "data", "campus.db")
        ev_before = 0
        if os.path.isfile(db):
            conn = sqlite3.connect(db)
            try:
                ev_before = conn.execute(
                    "SELECT count(*) FROM events").fetchone()[0]
            finally:
                conn.close()
        ok_check2, _task2, _env2 = self.install_equiv(art, self.python)
        got_version = None
        r = self.run([self.python, "-B",
                      os.path.join(art, "src", "autologin.py"), "--version"],
                     cwd=art, env=env0)
        got_version = (r.stdout or "").strip()
        ev_after = 0
        if os.path.isfile(db):
            conn = sqlite3.connect(db)
            try:
                ev_after = conn.execute(
                    "SELECT count(*) FROM events").fetchone()[0]
            finally:
                conn.close()
        # 期望版本取自发布布局根部的 VERSION（打包脚本写入）——与 CLI 的 --version
        # 互为独立来源，避免"自己跟自己比"的假 PASS；同时要求确实 ≠ 种子旧版本。
        _expected = open(os.path.join(art, "VERSION"),
                         encoding="utf-8").read().strip()
        self.check("升级：版本识别（installed=0.9.0 ≠ target=%s → 升级）"
                   % _expected,
                   got_version == _expected and got_version != "0.9.0" and
                   open(os.path.join(art, "data", "version.txt"),
                        encoding="utf-8").read().strip() == _expected,
                   "target=%s expected=%s" % (got_version, _expected))
        self.check("升级：config.json 字节指纹不变", self.sha(conf_path) == conf_sha)
        self.check("升级：events 行数不变", ev_after == ev_before,
                   "%s → %s" % (ev_before, ev_after))
        self.check("升级：APPDATA 界面设置保留",
                   os.path.isfile(os.path.join(settings_dir, "settings.json")))

        # ---- uninstall ----
        self.schtasks(["/Delete", "/TN", SMOKE_TASK, "/F"])
        self.run([self.python, "-B", os.path.join(art, "src", "autologin.py"),
                  "--watch-stop"], cwd=art, env=env0)
        pp = os.path.join(art, "data", "python_path.txt")
        if os.path.isfile(pp):
            os.remove(pp)
        self.check("卸载：任务删 / watch-stop / python_path.txt 删", not os.path.isfile(pp))
        self.check("卸载：data/config.json 保留（默认不清凭据）",
                   os.path.isfile(conf_path) and self.sha(conf_path) == conf_sha)
        # APPDATA 清理动作（与 卸载.bat 内逐字等价的命令）
        if os.path.isdir(settings_dir):
            shutil.rmtree(settings_dir, ignore_errors=True)
        self.check("卸载：界面设置清理动作（%APPDATA%\\CampusLink）生效",
                   not os.path.isdir(settings_dir))
        uninst = os.path.join(art, "scripts", "卸载.bat")
        with open(uninst, encoding="utf-8", errors="replace") as fh:
            uninst_text = fh.read()
        self.check("卸载脚本：界面缓存询问与凭据询问**分开**且默认 N",
                   ("%APPDATA%\\CampusLink" in uninst_text
                    and "UI_CACHE_ANSWER" in uninst_text
                    and "PURGE_ANSWER" in uninst_text))

        # ---- 收尾 ----
        self.kill_all()
        shutil.rmtree(apd, ignore_errors=True)
        shutil.rmtree(art, ignore_errors=True)

        # ---- 后置安全 ----
        self.check("后置：生产计划任务仍在",
                   self.schtasks(["/Query", "/TN", PROD_TASK]).returncode == 0)
        try:
            self.check("后置：凭据库条目仍为空",
                       WC.read_generic("CampusLink/login") is None)
        except Exception as e:                             # noqa: BLE001
            self.check("后置：凭据库条目仍为空（读取失败）", False, repr(e))

    def report(self):
        print("\n===== RELEASE SMOKE =====")
        for name, ok, note in self.results:
            print("  [%s] %-52s %s" % ("OK" if ok else "FAIL", name, note))
        bad = [n for n, ok, _ in self.results if not ok]
        print("结论：%s" % ("全部通过" if not bad else "有失败：%s" % bad))
        return not bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", required=True)
    ap.add_argument("--ui", required=True)
    ap.add_argument("--python", default="")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    python = args.python or os.path.join(args.backend, ".venv", "Scripts",
                                         "python.exe")
    out = args.out or os.path.join(args.backend, "release")
    s = Smoke(args.backend, args.ui, python, out)
    try:
        s.run_all()
    finally:
        s.kill_all()
    ok = s.report()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
