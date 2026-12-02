# 山西农业大学校园网自动登录

Windows 上的校园网自动认证工具。盯着无线网状态，需要认证时自动完成
「探测门户 → 取验证码 → OCR 识别 → RSA 加密 → 提交 → 判定结果」整条链路，
并把每一步的理由写进日志。

针对**中国联通校园宽带 / 亚信 AILK 门户**，SSID 前缀 `太谷农大-cucc`。

## 下载使用

**不用装 Python** —— 下载 [免安装便携版](https://github.com/zxk886/campus-autologin/releases/latest)：

1. 解压到固定位置（如 `D:\CampusLink-1.1.0`，别放桌面）
2. 双击 `ui\campus_net.exe`，在「连接」页填自己的宽带账号密码
3. 双击 `scripts\安装.bat` 注册开机自启（管理员权限，不保存 Windows 密码）

之后不用管：登录 Windows 自动开始守望，出口 IP 一变就自动认证，断线自动重试。

> 只对 SSID 以 `太谷农大-cucc` 开头的无线网生效，热点和家里网不会触发。
> 账号密码用 Windows DPAPI 加密存本机，不上传任何服务器。

## 从源码跑

```bash
# 后端（纯标准库，无需安装依赖）
python src/autologin.py --set-password   # 录入账号，DPAPI 加密
python src/autologin.py --watch          # 开始守望
python src/autologin.py --status         # 看运行状态
python src/autologin.py --help           # 全部用法

# 界面（需要 Flutter）
cd ui/campus_net_flutter && flutter pub get && flutter run -d windows
```

验证码识别是可选项：不装也能用，只是每次认证会弹浏览器让你手输。
装的话 `pip install -r requirements-release.txt`。

## 换到别的学校

这四项跟着学校走，改 `src/core/constants.py` 和 `src/domain/guard.py`：

| 项 | 位置 |
|---|---|
| 门户地址 | `PORTAL_BASE`，或 `--portal-url=` / `CAMPUS_PORTAL_URL` |
| SSID 前缀 | `guard.py::CAMPUS_SSID_PREFIXES` |
| BRAS/AC 参数 | `FALLBACK_PARAMS`（`wlanacname` / `wlanacip` / `ssid`） |
| RSA 公钥 | `RSA_PUB_B64`（门户 `script.js` 里那个，512bit SPKI 的 base64） |

改完 `python src/autologin.py --dump-portal` 核对。

## 开发

```bash
python tests/harness/gate.py     # 全套验收，12 步，约 60 秒
```

没有 `.venv` 也能跑（自动回落到当前解释器）；缺 Flutter 仓会如实报 FAIL 而不是跳过。

```
src/           后端：domain(纯规则) · core(常量/加密/日志) · portal · network
               · application · api(本地 HTTP) · service(守望/Windows 服务) · cli
ui/campus_net_flutter/   界面（Flutter）
tests/harness/           12 套验收 + gate 网关
scripts/                 安装 / 卸载 / 查看日志 等双击脚本
docs/                    架构与设计文档；详细操作手册见 docs/manual.md
```

## 许可

MIT，见 [LICENSE](LICENSE)。
