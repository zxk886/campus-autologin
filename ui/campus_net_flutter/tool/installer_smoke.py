# -*- coding: utf-8 -*-
r"""Campus Link · Setup.exe 安装器冒烟（v1.0.1 installer round）。

对象：scripts/build_installer.ps1 产出的 **TestMode Setup**（AppId/TaskName/输出名
都用 smoke 变体），因此可以在这台机器上真实安装/升级/卸载，而**不触碰**生产计划任务
（CampusNet-AutoLogin）、生产数据与凭据。

覆盖矩阵（§二十六）：
  INSTALL-01 干净安装      INSTALL-07 后端未起（UI 不伪造连接 + 恢复）
  INSTALL-02 同版本重装    INSTALL-08 计划任务核验（XML 动作逐字）
  INSTALL-03 升级 1.0.0→1.0.1（数据保留）  INSTALL-09 动态端口
  INSTALL-04 降级检测（拒绝静默覆盖）      INSTALL-10 防重复后端
  INSTALL-05 中止（不改动）INSTALL-11 卸载
  INSTALL-06 启动 UI       INSTALL-12 数据保留（config/state/db/APPDATA 设置）

附加场景：
  · Program Files 默认路径安装 + **非管理员**（runas /trustlevel）真实写入 data\
    —— 验证 ACL 授予（普通用户运行期可写）
  · Setup.exe / 载荷 敏感扫描（真实账号、开发机路径不得出现）

用法：
  python tool/installer_smoke.py --backend <backend repo> --ui <ui repo> \
      [--python <interpreter>] [--setup <Setup.exe>] [--keep]

本机已知条件：机器上已跑着生产守望（占机器级 WATCH_MUTEX），任务形态守望会按产品
自身语义 RC_SKIPPED(4) 退出 —— 冒烟对此**如实标注**并用安装目录内的 --api 形态
完成 API/UI 链路验证（与 release_smoke 同一处理原则）。
"""
import argparse
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

PROD_TASK = "CampusNet-AutoLogin"
SMOKE_TASK = "CampusNet-AutoLogin-SMOKE"
# 发布物 / 日志里绝不允许出现的生产账号与开发机路径。
# 开源版本不内置真值 —— 打包前用环境变量传入即可保留这道检查：
#   set CAMPUS_REAL_ACCOUNT=你的账号
#   set CAMPUS_DEV_PATH_MARK=你的开发目录名
REAL_ACCOUNT = os.environ.get("CAMPUS_REAL_ACCOUNT", "").strip()
DEV_PATH_MARK = os.environ.get("CAMPUS_DEV_PATH_MARK", "").strip()
SENSITIVE_MARKS = [(m.encode(), label) for m, label in
                   ((REAL_ACCOUNT, "real_account"),
                    (DEV_PATH_MARK, "dev_path")) if m]
VERSION = "1.1.0"

#: OCR 运行时锁定版本（必须与 scripts/build_installer.ps1 的 $pins 一致）
OCR_PINS = {"ddddocr": "1.6.1", "onnxruntime": "1.30.0",
            "numpy": "2.5.3", "pillow": "12.3.0"}
OCR_BAT_HINT = "安装验证码识别.bat"
FW_RULE = "CampusLink-OCR-Smoke-Block"

#: 在**安装自带运行时**里执行的 OCR 自证（真 import / 真初始化 / 真识别）
OCR_VERIFY_SRC = r'''
import io as _io, json, os, sys, time, importlib.metadata as md
t0 = time.perf_counter()
import ddddocr
t1 = time.perf_counter()
import onnxruntime as ort
t2 = time.perf_counter()
eng = ddddocr.DdddOcr(show_ad=False)
t3 = time.perf_counter()
img_path = sys.argv[1] if len(sys.argv) > 1 else "-"
hold = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0
if img_path and img_path != "-" and os.path.isfile(img_path):
    img = open(img_path, "rb").read(); src = "fixture:" + os.path.basename(img_path)
else:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (120, 40), "white")
    ImageDraw.Draw(im).text((8, 8), "A1B2", fill="black")
    buf = _io.BytesIO(); im.save(buf, "PNG"); img = buf.getvalue(); src = "synthetic"
t4 = time.perf_counter()
res = eng.classification(img)
t5 = time.perf_counter()
print(json.dumps({
    "ddddocr": md.version("ddddocr"), "onnxruntime": ort.__version__,
    "numpy": md.version("numpy"), "pillow": md.version("pillow"),
    "providers": ort.get_available_providers(),
    "import_ddddocr_s": round(t1 - t0, 3), "init_s": round(t3 - t2, 3),
    "classify_s": round(t5 - t4, 3), "image": src, "result": repr(res)[:40],
    "site_packages": [p for p in sys.path if "site-packages" in p],
    "exe": sys.executable,
}, ensure_ascii=False))
if hold:
    time.sleep(hold)
'''


class InstallerSmoke:
    def __init__(self, backend, ui, python, setup, keep, out):
        self.backend = os.path.abspath(backend)
        self.ui = os.path.abspath(ui)
        self.python = os.path.abspath(python)
        self.setup = os.path.abspath(setup) if setup else None
        self.keep = keep
        self.out = os.path.abspath(out)
        self.results = []
        self.procs = []
        self.work = os.path.join(tempfile.gettempdir(), "ca_installer_smoke")
        self.app = os.path.join(self.work, "app")                       # 主隔离安装目录
        self.infos = []                                                 # 信息性记账（体积/耗时/内存）
        self.pf_app = r"C:\Program Files\Campus Link"                   # 默认路径场景
        self.apd = os.path.join(self.work, "appdata")                   # 隔离 APPDATA
        self.pf_done = False

    # ------------------------------------------------------------- helpers
    def check(self, name, ok, note=""):
        self.results.append((name, bool(ok), note))

    def run(self, cmd, cwd=None, env=None, timeout=300):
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
        return subprocess.run(["schtasks"] + args, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=60)

    @staticmethod
    def sha(path):
        if not os.path.isfile(path):
            return None
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    @staticmethod
    def procs_with(fragment):
        """命令行含 fragment 的进程（pid, cmdline）。"""
        import psutil
        found = []
        for p in psutil.process_iter(["pid", "cmdline"]):
            try:
                cl = " ".join(p.info["cmdline"] or [])
            except Exception:                                       # noqa: BLE001
                continue
            if fragment.lower() in cl.lower():
                found.append((p.info["pid"], cl))
        return found

    def kill_matching(self, fragment):
        import psutil
        killed = 0
        for pid, _cl in self.procs_with(fragment):
            try:
                psutil.Process(pid).terminate()
                killed += 1
            except Exception:                                       # noqa: BLE001
                pass
        return killed

    def kill_all(self):
        for p in self.procs:
            try:
                p.terminate()
                p.wait(8)
            except Exception:                                       # noqa: BLE001
                try:
                    p.kill()
                except Exception:                                   # noqa: BLE001
                    pass
        self.procs = []

    def install(self, app_dir, extra=()):
        """跑一次 TestMode Setup（静默）。返回 (rc, logpath)。

        ⚠ app_dir 允许是"故意非法"的目标（如已存在的文件）—— 此时不预先建目录。
        """
        self._seq = getattr(self, "_seq", 0) + 1
        logp = os.path.join(self.work, "setup-%02d.log" % self._seq)
        if not os.path.exists(app_dir):
            os.makedirs(app_dir, exist_ok=True)
        args = [self.setup, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                "/DIR=" + app_dir, "/LOG=" + logp] + list(extra)
        t0 = time.time()
        r = self.run(args, timeout=420)
        self.infos.append("install(#%02d, %s) took %.1fs (rc=%s)"
                          % (self._seq, os.path.basename(app_dir),
                             time.time() - t0, r.returncode))
        return r.returncode, logp

    def read_log(self, logp):
        if not os.path.isfile(logp):
            return ""
        with open(logp, encoding="utf-8", errors="replace") as fh:
            return fh.read()

    def task_action(self, task):
        r = self.schtasks(["/Query", "/TN", task, "/XML"])
        if r.returncode != 0:
            return None
        xml = r.stdout or ""
        import re as _re
        m = _re.search(r"<Command>(.*?)</Command>", xml, _re.S)
        n = _re.search(r"<Arguments>(.*?)</Arguments>", xml, _re.S)
        return (m.group(1).strip() if m else "", (n.group(1).strip() if n else ""), xml)

    def task_last_result(self, task):
        r = self.schtasks(["/Query", "/TN", task, "/V", "/FO", "LIST"])
        for line in (r.stdout or "").splitlines():
            if "Last Result" in line or "上次结果" in line:
                try:
                    return int(line.split(":", 1)[1].strip())
                except Exception:                                   # noqa: BLE001
                    return None
        return None

    def read_port(self, app_dir, timeout_s=40):
        aj = os.path.join(app_dir, "data", "api.json")
        for _ in range(int(timeout_s / 0.4)):
            if os.path.isfile(aj):
                try:
                    with open(aj, encoding="utf-8") as fh:
                        port = int(json.load(fh).get("port") or 0)
                    if port:
                        return port
                except Exception:                                   # noqa: BLE001
                    pass
            time.sleep(0.4)
        return None

    def api_requests(self, app_dir):
        log = os.path.join(app_dir, "data", "autologin.log")
        if not os.path.isfile(log):
            return 0
        with open(log, encoding="utf-8", errors="replace") as fh:
            return sum(1 for line in fh if ' api "' in line)

    def start_backend(self, app_dir, api_port=None):
        """用**安装自带的运行时**起 --api（等价产品入口；不设任何 CAMPUS_* 环境变量）。"""
        py = os.path.join(app_dir, "runtime", "python", "python.exe")
        script = os.path.join(app_dir, "src", "autologin.py")
        env = {k: v for k, v in os.environ.items()
               if not k.startswith("CAMPUS_")}
        env["CAMPUS_LOG_LEVEL"] = "debug"      # 只为让后端逐请求写日志（UI 连通取证）
        cmd = [py, "-E", script, "--api"]
        if api_port:
            cmd.append("--api-port=%d" % api_port)
        return self.popen(cmd, cwd=app_dir, env=env)

    def launch_ui(self, app_dir):
        ui_env = {k: v for k, v in os.environ.items()
                  if k not in ("CAMPUS_AUTOLOGIN_ROOT", "CAMPUS_LINK_API_URL",
                               "APPDATA", "LOCALAPPDATA", "USERPROFILE")}
        ui_env["APPDATA"] = self.apd
        ui_env["LOCALAPPDATA"] = self.apd
        exe = os.path.join(app_dir, "ui", "campus_net.exe")
        return self.popen([exe], cwd=os.path.join(app_dir, "ui"), env=ui_env)

    # ------------------------------------------------------------- ocr
    @staticmethod
    def dir_size(path):
        """返回 (MiB, 文件数)。"""
        tot = 0
        n = 0
        for root, _d, files in os.walk(path):
            for f in files:
                try:
                    tot += os.path.getsize(os.path.join(root, f))
                    n += 1
                except OSError:
                    pass
        return tot / 1048576.0, n

    def fw_block(self, program):
        """临时出站阻断（真离线证明，规则名固定，跑完即删）。"""
        r = self.run(["netsh", "advfirewall", "firewall", "add", "rule",
                      "name=%s" % FW_RULE, "dir=out", "action=block",
                      'program="%s"' % program, "enable=yes"], timeout=60)
        return r.returncode == 0

    def fw_unblock(self):
        self.run(["netsh", "advfirewall", "firewall", "delete", "rule",
                  "name=%s" % FW_RULE], timeout=60)

    def run_ocr_verify(self, app_dir, fixture=None, hold=0):
        """在**安装自带运行时**里跑 OCR 自证 → (rc, dict|None, raw)。"""
        rt = os.path.join(app_dir, "runtime", "python")
        prog = os.path.join(self.work, "ocr_verify_inline.py")
        with open(prog, "w", encoding="utf-8") as fh:
            fh.write(OCR_VERIFY_SRC)
        r = self.run([os.path.join(rt, "python.exe"), "-B", "-E", prog,
                      fixture or "-", str(hold)], cwd=app_dir, timeout=600)
        data = None
        for line in (r.stdout or "").strip().splitlines()[::-1]:
            try:
                data = json.loads(line)
                break
            except Exception:                                       # noqa: BLE001
                continue
        raw = (r.stdout or "").strip() + ("\n" + (r.stderr or "")[-400:]
                                          if r.stderr else "")
        return r.returncode, data, raw

    def python_ram_mib(self, exe, args, cwd=None, wait_s=12.0):
        """起一个进程、采样其内存峰值 → {"private_mib", "rss_mib"}。"""
        import psutil
        p = self.popen([exe] + list(args), cwd=cwd)
        time.sleep(wait_s)
        samples = []
        try:
            try:
                proc = psutil.Process(p.pid)
            except Exception:                                       # noqa: BLE001
                return None                    # 进程已自己退出（hold 不够长）
            for _ in range(8):
                try:
                    samples.append(proc.memory_info())
                except Exception:                                   # noqa: BLE001
                    break
                time.sleep(0.4)
        finally:
            try:
                p.terminate()
                p.wait(8)
            except Exception:                                       # noqa: BLE001
                try:
                    p.kill()
                except Exception:                                   # noqa: BLE001
                    pass
        if not samples:
            return None
        return {"private_mib": round(max(s.private for s in samples) / 1048576, 1),
                "rss_mib": round(max(s.rss for s in samples) / 1048576, 1)}

    @staticmethod
    def http_json(url, timeout=8):
        import urllib.request
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def scan_blob(self, path):
        """返回命中的敏感标记（真实账号 / 开发机目录名）。"""
        hits = []
        try:
            with open(path, "rb") as fh:
                blob = fh.read()
        except OSError:
            return hits
        for mark, label in SENSITIVE_MARKS:
            if mark in blob:
                hits.append(label)
        return hits

    def seed_data(self, app_dir, version, marker):
        """种入"旧版本已有用户数据"（纯粹为验证保留语义；不用任何真实凭据）。"""
        d = os.path.join(app_dir, "data")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "version.txt"), "w", encoding="utf-8") as fh:
            fh.write(version + "\n")
        with open(os.path.join(d, "config.json"), "w", encoding="utf-8") as fh:
            json.dump({"username": marker, "password_dpapi": "",
                       "settings": {"log": {"level": "info"}}}, fh)
        with open(os.path.join(d, "state.json"), "w", encoding="utf-8") as fh:
            json.dump({"network": {"ssid": marker}, "watch": {"last_tick": 1}}, fh)
        return d

    # ------------------------------------------------------------------ run
    def run_all(self):
        import shutil as _sh
        if os.path.isdir(self.work) and not self.keep:
            _sh.rmtree(self.work, ignore_errors=True)
        os.makedirs(self.work, exist_ok=True)
        os.makedirs(self.apd, exist_ok=True)
        # 隔离 APPDATA 里放一个"界面设置"标记，用于卸载保留断言
        ui_set = os.path.join(self.apd, "CampusLink")
        os.makedirs(ui_set, exist_ok=True)
        with open(os.path.join(ui_set, "settings.json"), "w", encoding="utf-8") as fh:
            fh.write('{"marker": "installer-smoke"}')

        sys.path.insert(0, os.path.join(self.backend, "src"))
        import core.wincred as WC                                    # noqa: E402

        # ================= 前置 =================
        pre = self.schtasks(["/Query", "/TN", PROD_TASK])
        self.check("前置：生产计划任务存在（全程不触碰）", pre.returncode == 0)
        prod_action = self.task_action(PROD_TASK)
        self.check("前置：凭据库条目为空（全程不触碰）",
                   WC.read_generic("CampusLink/login") is None)
        env_leak = [k for k in os.environ
                    if k in ("CAMPUS_LINK_API_URL", "CAMPUS_AUTOLOGIN_ROOT")]
        self.check("前置：本进程环境未设置 CAMPUS_LINK_API_URL / CAMPUS_AUTOLOGIN_ROOT",
                   not env_leak, str(env_leak))

        # ================= 构建 TestMode Setup =================
        if self.setup is None:
            r = self.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                          "-File", os.path.join(self.backend, "scripts", "build_installer.ps1"),
                          "-UiRoot", self.ui, "-TestMode"], timeout=900)
            if r.returncode != 0:
                print(r.stdout[-3000:])
                print(r.stderr[-2000:])
        self.setup = self.setup or os.path.join(
            self.backend, "release", "CampusLink-%s-Setup-smoke.exe" % VERSION)
        self.check("构建：TestMode Setup.exe 存在", os.path.isfile(self.setup),
                   self.setup)
        if not os.path.isfile(self.setup):
            return
        self.check("构建：Setup.exe 同名 .sha256 sidecar 存在",
                   os.path.isfile(self.setup + ".sha256"))

        # 载荷/Setup 敏感扫描（§十七/§二十）
        hits_setup = self.scan_blob(self.setup)
        self.check("安全：Setup.exe 不含真实账号 / 开发机目录名", not hits_setup,
                   str(hits_setup))
        layout = os.path.join(self.backend, "release", "CampusLink-" + VERSION)
        self.check("载荷：发布布局无预置 data\\api.json",
                   not os.path.exists(os.path.join(layout, "data")))

        # ================= INSTALL-01 干净安装 =================
        # 安装前：目录不存在 → 更不可能有 api.json（"不能靠预置 api.json 伪造成功"）
        pre_api = os.path.exists(os.path.join(self.app, "data", "api.json"))
        # §二十 真离线安装：给 Setup.exe 加**临时出站阻断**，装完立即解除
        fw_setup = self.fw_block(self.setup)
        rc1, log1 = self.install(self.app)
        self.fw_unblock()
        self.check("OCR-01 安装师自身不需要网络（Setup.exe 出站阻断下安装完成）",
                   fw_setup and rc1 in (0, 1), "fw=%s rc=%s" % (fw_setup, rc1))
        log1_txt = self.read_log(log1)
        self.check("INSTALL-01 Setup 退出码 ∈ {0,1}（1=自检未过；见下）",
                   rc1 in (0, 1), "rc=%s log=%s" % (rc1, os.path.basename(log1)))
        files_ok = all(os.path.isfile(os.path.join(self.app, p)) for p in (
            r"src\autologin.py", r"ui\campus_net.exe", r"runtime\python\python.exe",
            r"runtime\python\pythonw.exe", r"scripts\安装.bat", r"scripts\卸载.bat",
            "VERSION", "README_RELEASE.md", "RELEASE_MANIFEST.json"))
        self.check("INSTALL-01 程序文件齐全（src/ui/runtime/scripts/文档）", files_ok)
        ver = ""
        vp = os.path.join(self.app, "VERSION")
        if os.path.isfile(vp):
            ver = open(vp, encoding="utf-8").read().strip()
        self.check("INSTALL-01 VERSION == %s" % VERSION, ver == VERSION, ver)
        ppt = os.path.join(self.app, "data", "python_path.txt")
        ppts = open(ppt, encoding="utf-8").read().strip() if os.path.isfile(ppt) else ""
        self.check("INSTALL-01 python_path.txt 指向安装自带的 pythonw",
                   ppts.lower() == os.path.join(self.app, "runtime", "python",
                                                "pythonw.exe").lower(), ppts[-60:])
        vt = os.path.join(self.app, "data", "version.txt")
        vts = open(vt, encoding="utf-8").read().strip() if os.path.isfile(vt) else ""
        self.check("INSTALL-01 version.txt == %s" % VERSION, vts == VERSION, vts)
        pthp = os.path.join(self.app, "runtime", "python", "python313._pth")
        pth = open(pthp, encoding="utf-8", errors="replace").read() if os.path.isfile(pthp) else ""
        self.check("INSTALL-01 ._pth 已注入 <app>\\src（内嵌运行时可直接跑后端）",
                   os.path.join(self.app, "src").lower() in pth.lower(), repr(pth[:80]))
        self.check("INSTALL-01 安装日志：ACL 授予 data\\（rc=0）",
                   "acl grant on data: rc=0" in log1_txt)
        self.check("INSTALL-01 安装前不存在 api.json（禁止预置伪造连接）", not pre_api)

        # ---- 任务形态：任务存在 + 动作逐字 ----
        act = self.task_action(SMOKE_TASK)
        expect_pyw = os.path.join(self.app, "runtime", "python", "pythonw.exe")
        expect_script = os.path.join(self.app, "src", "autologin.py")

        def unq(s):
            s = (s or "").strip()
            return s[1:-1] if len(s) >= 2 and s[0] == '"' and s[-1] == '"' else s

        # ⚠ schtasks /TR 的写法会让 <Command> 带引号（生产任务由 安装.bat 创建，实测同样带）
        #   —— 这里按"去引号后逐字相等"核对，且要求与生产任务**同一结构**。
        task_ok = bool(act) and unq(act[0]).lower() == expect_pyw.lower() \
            and unq(act[1]) == '"%s" --watch' % expect_script \
            and "LogonTrigger" in act[2]
        self.check("INSTALL-08 计划任务：ONLOGON + 动作==\"<pyw>\" \"<app>\\src\\autologin.py\" --watch",
                   task_ok, str(act[:2])[:150] if act else "任务不存在")

        # ---- 守望是否真的跑起来（本机被生产互斥挡住 → 如实标注）----
        port_task = self.read_port(self.app, 20)
        last_res = self.task_last_result(SMOKE_TASK)
        watch_log = ""
        wlp = os.path.join(self.app, "data", "autologin.log")
        if os.path.isfile(wlp):
            watch_log = open(wlp, encoding="utf-8", errors="replace").read()
        mutex_case = (port_task is None) and (last_res == 4)
        if mutex_case:
            self.check("INSTALL-01 任务形态守望：被机器级单实例互斥挡住（本机已知条件，"
                       "生产守望在跑）→ 按产品自身退出码 RC_SKIPPED(4) 退出，如实标注",
                       "已经有一个守望在运行" in watch_log, "LastResult=%s" % last_res)
        else:
            self.check("INSTALL-01 任务形态守望：api.json 真生成（动态端口）",
                       port_task is not None, "port=%s last=%s" % (port_task, last_res))
        self.check("诚实性：自检失败 → Setup 退出码=1（不谎报成功）",
                   (port_task is not None and rc1 == 0)
                   or (port_task is None and rc1 == 1),
                   "rc=%s port=%s" % (rc1, port_task))
        self.check("INSTALL-01 安装器进程已退出（无常驻 setup 进程）",
                   not self.procs_with(os.path.basename(self.setup)),
                   str(self.procs_with(os.path.basename(self.setup))[:1]))
        self.check("§二十二 单实例：安装目录下后端进程数 ≤ 1",
                   len(self.procs_with(os.path.join(self.app, "src", "autologin.py"))) <= 1)

        # ================= OCR 运行时：完整离线（§七/§九/§二十/§二十一/§二十二/§二十四）=================
        rt = os.path.join(self.app, "runtime", "python")
        rpy = os.path.join(rt, "python.exe")
        sp = os.path.join(rt, "Lib", "site-packages")
        dd = os.path.join(sp, "ddddocr")
        self.check("OCR-12 安装树含完整 OCR 运行时（ddddocr/onnxruntime/numpy/PIL/cv2 桩）",
                   all(os.path.exists(p) for p in (
                       os.path.join(dd, "common_old.onnx"),
                       os.path.join(dd, "__init__.py"),
                       os.path.join(sp, "onnxruntime", "capi", "onnxruntime.dll"),
                       os.path.join(sp, "numpy"), os.path.join(sp, "PIL"),
                       os.path.join(sp, "cv2", "__init__.py"))))
        self.check("OCR-12 只带默认路径需要的模型（beta/det 模型应缺席）",
                   not os.path.exists(os.path.join(dd, "common.onnx"))
                   and not os.path.exists(os.path.join(dd, "common_det.onnx")))
        pyc_hits = []
        for root, _dirs, files in os.walk(rt):
            if os.path.basename(root) == "__pycache__":
                pyc_hits.append(root)
            for f in files:
                if f.endswith(".pyc"):
                    pyc_hits.append(os.path.join(root, f))
        self.check("OCR-12 安装树无 __pycache__/*.pyc（发布洁净度）", not pyc_hits,
                   str(pyc_hits[:2]))

        # 真离线：给运行时 python.exe 加临时出站阻断后再跑 OCR 自证
        fixture = os.path.join(self.backend, "evidence",
                               "ocr-benchmark-2026-10-04-expanded", "samples", "f001.jpg")
        fw_rt = self.fw_block(rpy)
        try:
            rc_v, v, raw_v = self.run_ocr_verify(self.app, fixture, hold=0)
        finally:
            self.fw_unblock()
        self.check("OCR-01 运行时时也 0 网络：出站阻断下完成 import+初始化+识别",
                   fw_rt and rc_v == 0, "fw=%s rc=%s" % (fw_rt, rc_v))
        self.infos.append("ocr verify raw: " + (raw_v or "")[:220].replace("\n", " "))
        if v:
            pin_ok = all(v.get(k) == OCR_PINS[k] for k in OCR_PINS)
            self.check("OCR-02/03/04/05 ddddocr+onnxruntime 导入、DdddOcr 初始化、模型加载（真机）",
                       rc_v == 0 and bool(v.get("result")) and "synthetic" not in v.get("image", ""),
                       "result=%s image=%s" % (v.get("result"), v.get("image")))
            res_txt = str(v.get("result") or "").strip().strip("'\"")
            self.check("OCR-06 离线夹具（真实验证码样本）识别成功且形态合法",
                       len(res_txt) >= 3 and all(c.isalnum() for c in res_txt),
                       str(v.get("result")))
            self.check("OCR-14 版本锁定一致（与 build_installer.ps1 的 pins 相同）", pin_ok,
                       {k: v.get(k) for k in OCR_PINS})
            provs = v.get("providers") or []
            self.check("OCR-09 ONNX Runtime 仅 CPU/Azure provider（无 CUDA/TensorRT）",
                       any("CPU" in p for p in provs)
                       and not any(("CUDA" in p or "TensorRT" in p or "Dml" in p) for p in provs),
                       str(provs))
            self.check("OCR-14 解释器隔离：site-packages 只来自安装目录（无系统/用户 site）",
                       bool(v.get("site_packages")) and all(
                           p.lower().startswith(self.app.lower()) for p in v["site_packages"]),
                       str(v.get("site_packages")))
            self.check("OCR-14 运行时解释器就是安装自带的 python.exe",
                       (v.get("exe") or "").lower() == rpy.lower(), str(v.get("exe")))
            self.infos.append("ocr timings: import=%ss init=%ss classify=%ss"
                              % (v.get("import_ddddocr_s"), v.get("init_s"),
                                 v.get("classify_s")))
            self.infos.append("ocr providers: %s" % provs)
        else:
            self.check("OCR-02/03/04/05 ddddocr+onnxruntime 导入、DdddOcr 初始化、模型加载（真机）",
                       False, "no json output")
        # cv2 瘦身桩：import 必须成功，用属性必须抛清晰错误（记录该限制）
        r = self.run([rpy, "-B", "-E", "-c",
                      "import cv2\ntry:\n    cv2.imread('x')\n    print('NO-RAISE')\n"
                      "except AttributeError as e:\n    print('RAISED', str(e)[:40])"],
                     cwd=self.app, timeout=60)
        self.check("OCR-12 cv2 为瘦身桩：import 成功、调用抛出清晰错误（classification 不用 cv2）",
                   r.returncode == 0 and "RAISED" in (r.stdout or ""),
                   (r.stdout or "").strip()[:80])

        # 体积记账（§十/§十一/§二十四）
        rt_mb, rt_n = self.dir_size(rt)
        sp_mb, sp_n = self.dir_size(sp)
        app_mb, app_n = self.dir_size(self.app)
        dd_mb, dd_n = self.dir_size(dd)
        self.infos.append("installed: program+runtime=%.1f MiB (%d files) | runtime=%.1f MiB"
                          " (%d files) | ocr site-packages=%.1f MiB (%d files) |"
                          " ddddocr=%.1f MiB (%d files)"
                          % (app_mb, app_n, rt_mb, rt_n, sp_mb, sp_n, dd_mb, dd_n))
        self.check("OCR-15 体积记账：OCR 运行时 ≥ 100 MiB 且 ≤ 200 MiB（真实测量）",
                   100 <= sp_mb <= 200, "ocr sp=%.1f MiB" % sp_mb)

        # 加载 OCR 的 RAM vs 不加载的基线（§二十二）
        ram_ocr = self.python_ram_mib(rpy, ["-B", "-E",
                                            os.path.join(self.work, "ocr_verify_inline.py"),
                                            fixture or "-", "40"], cwd=self.app)
        ram_base = self.python_ram_mib(rpy, ["-B", "-E", "-c", "import time; time.sleep(30)"],
                                       cwd=self.app)
        if ram_ocr and ram_base:
            self.infos.append("ram: python baseline private=%.1f MiB rss=%.1f MiB | "
                              "with OCR private=%.1f MiB rss=%.1f MiB | delta private=%.1f MiB"
                              % (ram_base["private_mib"], ram_base["rss_mib"],
                                 ram_ocr["private_mib"], ram_ocr["rss_mib"],
                                 ram_ocr["private_mib"] - ram_base["private_mib"]))
            self.check("OCR-22 OCR 运行时加载后内存增量已实测（记录，不设阈值）",
                       ram_ocr["private_mib"] > ram_base["private_mib"],
                       "delta=%.1f MiB" % (ram_ocr["private_mib"] - ram_base["private_mib"]))
        else:
            self.check("OCR-22 OCR 运行时加载后内存增量已实测（记录，不设阈值）", False,
                       "sampling failed")

        # 安装树敏感扫描（§二十五 的"最终产物"口径）
        hits = []
        for sub in ("src", "ui", "runtime", "scripts"):
            for root, _dirs, files in os.walk(os.path.join(self.app, sub)):
                for f in files:
                    p = os.path.join(root, f)
                    try:
                        with open(p, "rb") as fh:
                            blob = fh.read()
                    except OSError:
                        continue
                    if any(mark in blob for mark, _label in SENSITIVE_MARKS):
                        hits.append(os.path.relpath(p, self.app))
        self.check("OCR-13 安装树敏感扫描：无真实账号 / 开发机路径 / 测试数据", not hits,
                   str(hits[:3]))
        # 依赖可复现性：wheel 缓存必须与 pins 同名在场（构建侧证据）
        wheel_dir = os.path.join(self.backend, "release", "_build", "wheels")
        wh = []
        if os.path.isdir(wheel_dir):
            wh = os.listdir(wheel_dir)
        self.check("OCR-14 构建可复现：pin 住的 wheel 已缓存（release\\_build\\wheels）",
                   all(any(n.startswith("%s-%s-" % (k, OCR_PINS[k])) for n in wh)
                       for k in OCR_PINS), str(sorted(wh)[:4]))

        # ================= INSTALL-06/07/09/10：后端链路（--api 形态，安装自带运行时）=================
        # 先停掉任务形态可能留下的进程，再由冒烟亲自起 --api（不预置任何东西）
        self.kill_matching(os.path.join(self.app, "src", "autologin.py"))
        time.sleep(1)
        t_api = time.time()
        b1 = self.start_backend(self.app)
        port1 = self.read_port(self.app, 40)
        self.infos.append("backend --api ready in %.1fs (port=%s)"
                          % (time.time() - t_api, port1))
        self.check("后端：安装自带运行时 --api 真写 data\\api.json（动态端口）",
                   port1 is not None, "port=%s" % port1)
        aj = os.path.join(self.app, "data", "api.json")
        self.check("§二十三 动态 API：api.json 端口非固定值（>1024 且随机分配）",
                   bool(port1) and port1 > 1024, str(port1))

        # §十六：后端状态必须自报 OCR 可用（界面据此显示"可用"，不再提示装 BAT）
        svc = {}
        if port1:
            try:
                st = self.http_json("http://127.0.0.1:%d/api/status?deep=0" % port1,
                                    timeout=15)
                svc = st.get("service") or {}
            except Exception as e:                                  # noqa: BLE001
                self.infos.append("api/status failed: %r" % e)
        svc_txt = json.dumps(svc, ensure_ascii=False)
        self.check("OCR-16 后端自报 OCR ready（service.ocr_ok=True，不含装 BAT 提示）",
                   bool(svc.get("ocr_ok")) and OCR_BAT_HINT not in svc_txt,
                   "ocr_ok=%s ocr_text=%s" % (svc.get("ocr_ok"),
                                              str(svc.get("ocr_text"))[:70]))

        # UI：隔离 APPDATA、不设环境变量 → 靠"exe 目录/上一级"发现
        ui = self.launch_ui(self.app)
        time.sleep(8)
        self.check("INSTALL-06 UI 启动并存活（安装目录 ui\\campus_net.exe）", ui.poll() is None)
        base = self.api_requests(self.app)
        grew = False
        for _ in range(180):
            if self.api_requests(self.app) > base:
                grew = True
                break
            time.sleep(0.5)
        self.check("INSTALL-06 UI↔后端连通（不设环境变量，日志取证）", grew,
                   "请求数 %d → %d" % (base, self.api_requests(self.app)))

        # INSTALL-07 后端不可用：杀掉后端 → UI 不崩溃；重启后端 → UI 自动恢复
        b1.terminate()
        try:
            b1.wait(10)
        except Exception:                                           # noqa: BLE001
            b1.kill()
        time.sleep(2)
        self.check("INSTALL-07 后端停止后 UI 仍存活（不崩溃、不伪造连接）", ui.poll() is None)
        os.remove(aj) if os.path.isfile(aj) else None
        b2 = self.start_backend(self.app)
        port2 = self.read_port(self.app, 40)
        self.check("INSTALL-09 重启：api.json 换端口（动态）",
                   port2 is not None and port2 != port1, "%s → %s" % (port1, port2))
        base2 = self.api_requests(self.app)
        grew2 = False
        for _ in range(180):
            if self.api_requests(self.app) > base2:
                grew2 = True
                break
            time.sleep(0.5)
        self.check("INSTALL-07/09 UI 自动重新发现新端口（不沿用旧端口）", grew2,
                   "请求数 %d → %d" % (base2, self.api_requests(self.app)))

        # INSTALL-10 防重复：第二个 --api 被拒；第二个 --watch 单实例退出
        dup_api = self.run([os.path.join(self.app, "runtime", "python", "python.exe"),
                            "-E", os.path.join(self.app, "src", "autologin.py"), "--api"],
                           cwd=self.app, timeout=120)
        self.check("INSTALL-10 第二个 --api → 被拒（rc≠0），api.json 端口不变",
                   dup_api.returncode != 0 and self.read_port(self.app, 3) == port2,
                   "rc=%s" % dup_api.returncode)
        dup_watch = self.run([os.path.join(self.app, "runtime", "python", "python.exe"),
                              "-E", os.path.join(self.app, "src", "autologin.py"), "--watch"],
                             cwd=self.app, timeout=120)
        self.check("INSTALL-10 第二个守望（--watch）→ RC_SKIPPED(4) 单实例退出",
                   dup_watch.returncode == 4, "rc=%s" % dup_watch.returncode)
        self.check("§二十二 单实例：此刻安装目录后端进程数 == 1",
                   len(self.procs_with(os.path.join(self.app, "src", "autologin.py"))) == 1)

        # 停掉 UI 与后端，进入升级/卸载矩阵（避免文件占用）
        try:
            ui.terminate()
            ui.wait(10)
        except Exception:                                           # noqa: BLE001
            ui.kill()
        self.kill_matching(os.path.join(self.app, "src", "autologin.py"))
        time.sleep(1)

        # ================= INSTALL-02 同版本重装（数据保留）=================
        cfg = os.path.join(self.app, "data", "config.json")
        stj = os.path.join(self.app, "data", "state.json")
        with open(cfg, "w", encoding="utf-8") as fh:
            fh.write('{"username": "smoke-reinstall", "password_dpapi": ""}')
        with open(stj, "w", encoding="utf-8") as fh:
            fh.write('{"network": {"ssid": "smoke-reinstall"}}')
        cfg_sha, stj_sha = self.sha(cfg), self.sha(stj)
        rc2, log2 = self.install(self.app)
        self.check("INSTALL-02 同版本重装：Setup 成功（rc ∈ {0,1}）", rc2 in (0, 1),
                   "rc=%s" % rc2)
        self.check("INSTALL-02 重装识别为 same version（日志取证）",
                   "version: same (%s)" % VERSION in self.read_log(log2),
                   [l for l in self.read_log(log2).splitlines()
                    if "version:" in l][:1])
        self.check("INSTALL-02 重装后 config.json / state.json 字节不变",
                   self.sha(cfg) == cfg_sha and self.sha(stj) == stj_sha)

        # ================= INSTALL-03 升级 1.0.0 → 1.0.1 =================
        self.seed_data(self.app, "1.0.0", "smoke-upgrade")
        cfg_sha, stj_sha = self.sha(cfg), self.sha(stj)
        rc3, log3 = self.install(self.app)
        log3_txt = self.read_log(log3)
        self.check("INSTALL-03 升级安装成功（rc ∈ {0,1}）", rc3 in (0, 1), "rc=%s" % rc3)
        self.check("INSTALL-03 识别为 upgrade 1.0.0 → %s（日志取证）" % VERSION,
                   "version: upgrade 1.0.0 -> %s" % VERSION in log3_txt)
        self.check("INSTALL-03 升级后 version.txt == %s" % VERSION,
                   open(vt, encoding="utf-8").read().strip() == VERSION)
        self.check("INSTALL-12 升级保留 config.json / state.json（字节指纹不变）",
                   self.sha(cfg) == cfg_sha and self.sha(stj) == stj_sha)
        self.check("INSTALL-12 升级保留 campus.db",
                   os.path.isfile(os.path.join(self.app, "data", "campus.db")))
        self.check("OCR-10 升级后 OCR 运行时随新版本就位（用户无需再跑任何 BAT）",
                   os.path.isfile(os.path.join(self.app, "runtime", "python", "python.exe"))
                   and os.path.isfile(os.path.join(self.app, "runtime", "python", "Lib",
                                                   "site-packages", "ddddocr",
                                                   "common_old.onnx")))

        # ================= INSTALL-04 降级检测 =================
        self.seed_data(self.app, "9.9.9", "smoke-downgrade")
        cfg_sha = self.sha(cfg)
        rc4, log4 = self.install(self.app)
        log4_txt = self.read_log(log4)
        # 降级中止走 Inno 的 PrepareToInstall 失败路径（退出码 1，且**未复制任何文件**）
        self.check("INSTALL-04 降级（installed=9.9.9 → target=%s）：拒绝静默覆盖（Setup 非 0 退出）"
                   % VERSION, rc4 != 0, "rc=%s" % rc4)
        self.check("INSTALL-04 日志含 DOWNGRADE + refused + 明确提示文案（不伪装支持降级）",
                   "DOWNGRADE" in log4_txt and "refused - aborting" in log4_txt
                   and "Downgrade is not supported automatically" in log4_txt
                   and "/ALLOWDOWNGRADE=1" in log4_txt)
        self.check("INSTALL-04 中止后未改动已装版本（version.txt 仍 9.9.9；config 字节不变）",
                   open(vt, encoding="utf-8").read().strip() == "9.9.9"
                   and self.sha(cfg) == cfg_sha)
        rc5, log5 = self.install(self.app, extra=["/ALLOWDOWNGRADE=1"])
        self.check("INSTALL-04 /ALLOWDOWNGRADE=1 显式放行后降级安装成功",
                   rc5 in (0, 1)
                   and "downgrade allowed by /ALLOWDOWNGRADE=1" in self.read_log(log5)
                   and open(vt, encoding="utf-8").read().strip() == VERSION,
                   "rc=%s" % rc5)

        # ================= INSTALL-05 中止（不改动）=================
        import os as _os
        tmp_plain = os.path.join(self.work, "plain.txt")
        with open(tmp_plain, "w", encoding="utf-8") as fh:
            fh.write("x")
        rc6, _log6 = self.install(tmp_plain)      # /DIR 指向一个已存在的**文件**
        self.check("INSTALL-05 非法目标目录 → Setup 中止且不改动（rc≠0，文件仍是文件）",
                   rc6 != 0 and os.path.isfile(tmp_plain), "rc=%s" % rc6)

        # ================= INSTALL-11/12 卸载（主隔离安装）=================
        self.seed_data(self.app, VERSION, "smoke-uninstall")
        cfg_sha, stj_sha = self.sha(cfg), self.sha(stj)
        unins = os.path.join(self.app, "unins000.exe")
        r = self.run([unins, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"],
                     cwd=self.app, timeout=420)
        self.check("INSTALL-11 卸载器退出码=0", r.returncode == 0, "rc=%s" % r.returncode)
        time.sleep(1)
        gone = [p for p in (r"src\autologin.py", r"ui\campus_net.exe",
                            r"runtime\python\python.exe", "unins000.exe")
                if os.path.exists(os.path.join(self.app, p))]
        self.check("INSTALL-11 程序文件已删除（src/ui/runtime/uninstaller）", not gone, str(gone))
        self.check("INSTALL-11 计划任务已删除",
                   self.schtasks(["/Query", "/TN", SMOKE_TASK]).returncode != 0)
        kept = [p for p in (r"data\config.json", r"data\state.json", r"data\campus.db",
                            "data\\version.txt")
                if os.path.isfile(os.path.join(self.app, p))]
        self.check("INSTALL-11 data\\ 用户数据默认保留（config/state/db/version）",
                   len(kept) == 4, str(kept))
        self.check("INSTALL-12 卸载后 config.json / state.json 字节不变",
                   self.sha(cfg) == cfg_sha and self.sha(stj) == stj_sha)
        self.check("INSTALL-11 python_path.txt 已删除（与 卸载.bat 同语义）",
                   not os.path.exists(ppt))
        self.check("INSTALL-12 卸载默认保留 APPDATA 界面设置",
                   os.path.isfile(os.path.join(ui_set, "settings.json")))
        self.check("INSTALL-11 卸载默认不清凭据（凭据库仍空，未被静默处理）",
                   WC.read_generic("CampusLink/login") is None)

        # ================= Program Files 默认路径 + 非管理员写入（ACL）=================
        rc7, log7 = self.install(self.pf_app)
        self.pf_done = True
        self.check("PF 场景：安装到默认路径 C:\\Program Files\\Campus Link（rc ∈ {0,1}）",
                   rc7 in (0, 1), "rc=%s" % rc7)
        pf_data = os.path.join(self.pf_app, "data")
        self.check("PF 场景：data\\ 目录已创建", os.path.isdir(pf_data))
        self.check("PF 场景：OCR 运行时随包落到 Program Files（ddddocr 就位）",
                   os.path.isfile(os.path.join(self.pf_app, "runtime", "python", "Lib",
                                               "site-packages", "ddddocr",
                                               "common_old.onnx")))
        # 非管理员（runas /trustlevel:0x20000 = 普通用户令牌）真实写入 data\
        probe = os.path.join(pf_data, "smoke-nonadmin-probe.txt")
        if os.path.isfile(probe):
            os.remove(probe)
        r = self.run(["runas", "/trustlevel:0x20000",
                      'cmd /c echo acl-probe > "%s"' % probe], timeout=60)
        time.sleep(3)
        self.check("PF 场景：非管理员令牌可写 data\\（ACL 授予生效，运行期无需管理员）",
                   os.path.isfile(probe), "runas rc=%s" % r.returncode)
        if os.path.isfile(probe):
            os.remove(probe)
        # 非管理员起 --api（等价运行期；验证 ACL + 内嵌运行时 + Program Files 路径）
        if os.path.isfile(os.path.join(self.pf_app, "runtime", "python", "python.exe")):
            api_log = os.path.join(self.work, "pf-api.out")
            cmdline = ('cmd /c ""%s" -E "%s" --api > "%s" 2>&1"'
                       % (os.path.join(self.pf_app, "runtime", "python", "python.exe"),
                          os.path.join(self.pf_app, "src", "autologin.py"), api_log))
            self.run(["runas", "/trustlevel:0x20000", cmdline], timeout=60)
            pf_port = self.read_port(self.pf_app, 40)
            self.check("PF 场景：非管理员起的后端真写 C:\\Program Files\\...\\data\\api.json",
                       pf_port is not None, "port=%s" % pf_port)
            self.kill_matching(os.path.join(self.pf_app, "src", "autologin.py"))
        else:
            self.check("PF 场景：运行时存在", False)
        # 卸载 PF 安装并清理残留（测试自作自受的清理，不是产品行为）
        pf_unins = os.path.join(self.pf_app, "unins000.exe")
        if os.path.isfile(pf_unins):
            self.run([pf_unins, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"],
                     cwd=self.pf_app, timeout=420)
            time.sleep(1)
        self.check("PF 场景：卸载后计划任务已删",
                   self.schtasks(["/Query", "/TN", SMOKE_TASK]).returncode != 0)
        shutil.rmtree(self.pf_app, ignore_errors=True)
        self.check("PF 场景：冒烟残留已清理（%s）" % self.pf_app,
                   not os.path.exists(self.pf_app))

        # ================= 收尾安全 =================
        self.kill_matching(os.path.join(self.app, "src", "autologin.py"))
        self.kill_all()
        prod_action2 = self.task_action(PROD_TASK)
        self.check("后置：生产计划任务仍在且动作未变",
                   prod_action2 is not None and prod_action2[:2] == prod_action[:2])
        self.check("后置：凭据库条目仍为空",
                   WC.read_generic("CampusLink/login") is None)
        # 安装日志不得含真实账号 / 凭据词汇
        bad_logs = []
        for lp in (log1, log2, log3, log4, log5, log7):
            t = self.read_log(lp)
            if (REAL_ACCOUNT and REAL_ACCOUNT in t) or "--set-password" in t:
                bad_logs.append(os.path.basename(lp))
        self.check("§二十 安装日志不含账号/口令痕迹", not bad_logs, str(bad_logs))
        self.check("§九 安装器从不调用 --set-password（源码级：.iss 内无该串）",
                   "--set-password" not in open(
                       os.path.join(self.backend, "scripts", "installer",
                                    "campus_link.iss"), encoding="utf-8").read())

    # ---------------------------------------------------------------- 汇总
    def report(self):
        print("\n===== INSTALLER SMOKE =====")
        failed = 0
        for name, ok, note in self.results:
            flag = "[OK]  " if ok else "[FAIL]"
            if not ok:
                failed += 1
            line = "  %s %s" % (flag, name)
            if note:
                line += "    " + str(note)[:120]
            print(line)
        print("结论：%s（%d/%d）"
              % ("全部通过" if failed == 0 else "%d 项失败" % failed,
                 len(self.results) - failed, len(self.results)))
        if self.infos:
            print("---- 记账（信息性，不参与判定）----")
            for line in self.infos:
                print("  " + line)
        return failed == 0

    def cleanup(self):
        self.kill_all()
        self.kill_matching(os.path.join(self.app, "src", "autologin.py"))
        self.fw_unblock()          # 兜底：任何路径异常离开时都不留防火墙规则
        if not self.keep:
            shutil.rmtree(self.work, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", required=True)
    ap.add_argument("--ui", required=True)
    ap.add_argument("--python", required=True)
    ap.add_argument("--setup", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--keep", action="store_true")
    a = ap.parse_args()
    s = InstallerSmoke(a.backend, a.ui, a.python, a.setup, a.keep,
                       a.out or tempfile.gettempdir())
    try:
        s.run_all()
    finally:
        ok = s.report()
        s.cleanup()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
