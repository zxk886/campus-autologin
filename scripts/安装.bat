@echo off
chcp 65001 >nul
rem ASCII-only before the relaunch (mandatory). cmd switches the console code
rem page on the line above, then keeps reading this file by byte offsets - once
rem multi-byte text is parsed the line boundaries no longer match and line tails
rem get executed as commands ("'xx' is not recognized" noise, seen 2026-10-05).
rem Keep every line in this region pure ASCII; the Chinese notes for this header
rem live right after :__after_relaunch, where the relaunched instance parses the
rem whole file as UTF-8 from byte 0 (no mid-file transition, no mojibake).
if defined __CA_RL_INSTALL goto __after_relaunch
set "__CA_RL_INSTALL=1"
cmd /c ""%~f0" %*"
exit /b %ERRORLEVEL%
:__after_relaunch
rem ⚠ 头部（本标签之前）必须保持纯 ASCII：chcp 在文件读取中途切换代码页，cmd
rem   之后按字节偏移续读，多字节内容会让行边界错位、行尾被当成命令执行
rem   （2026-10-05 实测症状：'xx' is not recognized）。中文注释一律放本标签之后
rem   —— 重启后的实例从字节 0 起按 65001 解析整个文件，无中途切换 → 无乱码。
rem ⚠ chcp 之后必须重新调用自己：上面的哨兵 + cmd /c 重启就是为此。
rem   哨兵名每个脚本独立，避免互相继承误跳过；:__after_relaunch 必须是
rem   **单冒号真标签**（:: 伪标签 goto 找不到）。
rem ⚠ 子进程返回码必须显式传出：裸 `exit /b` 会把 rc 吞成 0，而调用方（其它脚本 /
rem   未来的界面）用 `p.returncode == 0` 判成败 → 安装失败会被报成「执行完成（返回码 0）」。
setlocal EnableDelayedExpansion
cd /d "%~dp0"
for %%i in ("%~dp0..") do set "ROOT=%%~fi\"
rem   ROOT = 项目根。计划任务里必须写规范化的绝对路径，
rem   不能带 ".."（Task Scheduler 对相对段的解析不可靠）。
rem ---------------------------------------------------------------------------
rem 本脚本注册**计划任务**：登录 Windows 后开始守望。这是默认该走的路 ——
rem   · 用当前用户的交互令牌跑（LogonTrigger + InteractiveToken），
rem     **不保存任何凭据、不需要任何密码**；
rem   · 所以「账户没设密码」也照样能用（而装服务那条路对空密码账户走不通）。
rem 什么时候才需要 Windows 服务（安装服务.bat）：只有你要「**没登录**也自动认证」
rem   （半夜断线自己恢复）。服务跑在会话 0，必须由 SCM 替该账户做一次登录，
rem   所以要求该账户设了登录密码；而 Windows 默认策略 LimitBlankPasswordUse=1
rem   会拒绝空密码的非控制台登录。
rem 两者不能并存：抢同一个命名互斥体，必有一个静默退出。下面第 [3/3] 步会检测。
rem ---------------------------------------------------------------------------


echo ==========================================================
echo   校园网自动登录 - 安装
echo ==========================================================
echo.

rem ---------- 1. 定位 Python ----------
rem 解释器唯一真相：resolve_python.bat（方案 §25：.venv → python_path.txt → 系统 py -3）
rem 它导出 PYEXE(控制台) / PYW(无窗口)，并统一处理 python.exe ↔ pythonw.exe 与失效路径。
call "%~dp0resolve_python.bat" py --quiet
if not defined PYEXE (
  echo [X] 没有找到 Python 3，请先安装 Python 并勾选 "Add python.exe to PATH"
  echo     下载: https://www.python.org/downloads/windows/
  pause
  exit /b 1
)
echo [1/3] Python: !PYEXE!
if not exist "%ROOT%data" mkdir "%ROOT%data"
(echo !PYW!)>"%ROOT%data\python_path.txt"

rem ---------- 版本识别（2026-10-05 发布收口）----------
rem target = 本次要装的版本（--version 输出裸版本号）；installed = 上次安装写入
rem data\version.txt 的版本。只做"识别 + 明确提示"（same / 版本变化），**不阻止**
rem 覆盖式安装 —— 用户数据（config/state/台账/凭据）按既有设计全部保留。
rem 降级没有单独分支：脚本明确提示"若这是降级安装请先确认"，避免静默覆盖的观感。
rem ⚠ 版本捕获用"重定向到临时文件 + set /p"，**不用 for /f 反引号**：反引号里的
rem   命令由新开的子 cmd 执行（延迟展开关闭 + 引号解析差异），实测永远拿到空
rem   （2026-10-05 隔离冒烟发现；直接重定向则稳定）。
set "TARGET_VERSION="
"%PYEXE%" -E "%ROOT%src\autologin.py" --version > "%TEMP%\campus_link_version.txt" 2>nul
set /p TARGET_VERSION=<"%TEMP%\campus_link_version.txt" 2>nul
set "INSTALLED_VERSION="
if exist "%ROOT%data\version.txt" set /p INSTALLED_VERSION<"%ROOT%data\version.txt" 2>nul
if defined INSTALLED_VERSION if defined TARGET_VERSION (
  if /i "!INSTALLED_VERSION!"=="!TARGET_VERSION!" (
    echo [i] 版本一致：!TARGET_VERSION!（覆盖式重装，用户数据全部保留）
  ) else (
    echo [i] 检测到版本变化：!INSTALLED_VERSION! → !TARGET_VERSION!（覆盖式安装，用户数据保留；
    echo     若这是**降级**安装，请先确认是有意回退，必要时先备份 data\ 目录）
  )
)

rem ---------- 2. 自检 ----------
echo.
echo [2/3] 网络自检（不登录）:
"!PYEXE!" "%ROOT%src\autologin.py" --check
rem --check 只会返回 0（已联网）/ 2（未联网），这里按"恰好 = 2"写：
rem `if errorlevel N` 的语义是 **≥ N**，将来退出码表扩容（已有 4 = 本轮跳过）时会被误判。
if %ERRORLEVEL% EQU 2 echo       ^>^> 当前未认证，符合预期，登录脚本会在断网时自动认证。

rem ---------- 3. 注册计划任务 ----------
echo.
echo [3/3] 注册计划任务 "CampusNet-AutoLogin"（开机登录后开始守望：IP 一变就自动认证）...
rem 先看现在是什么自启形态。服务与计划任务抢同一个命名互斥体，并存时必有一个
rem **静默退出** —— 那是最难排查的一种失败（进程没了、日志却没有报错）。
rem 判定与文案都在 servicectl.py 的 autostart_conflict_warning() 里：批处理解析
rem 中文多行输出太脆，而那段判定放在 Python 侧才能被离线断言钉住。
rem 这里只提醒、不擅自替你改：该留哪个取决于需求。
"!PYEXE!" -E "%ROOT%src\service\servicectl.py" --autostart-check
echo.

rem --watch = 常驻守望：先做一次常规认证，之后每 5 秒盯一次「IP 变化」，
rem          只在 SSID 为「太谷农大-cucc…」开头的无线网里触发。
schtasks /Create /TN "CampusNet-AutoLogin" /TR "\"!PYW!\" \"%ROOT%src\autologin.py\" --watch" /SC ONLOGON /F
rem schtasks 的返回码不是 RC_*（0 = 成功）；用精确形式，避免 `if errorlevel N` 的 ≥ 语义
if %ERRORLEVEL% NEQ 0 (
  echo [X] 注册失败。请右键“以管理员身份运行”本脚本后重试。
  pause
  exit /b 1
)
schtasks /Run /TN "CampusNet-AutoLogin" >nul 2>&1
echo [OK] 计划任务已创建并立即执行了一次。
if defined TARGET_VERSION (echo !TARGET_VERSION!)>"%ROOT%data\version.txt"

rem ---------- 4. 凭据（2026-10-05 起安装不触碰）----------
rem 安装**不**读取/写入任何凭据、不触发登录 —— 校园网账号密码由用户在
rem Campus Link 界面（连接页）配置，保存在 Windows 凭据库；后端认证时自行读取。
rem CLI 的凭据入口（--set-password / --purge-credentials）保留给管理员维护、
rem 脚本与测试使用，安装链路不再调用。

echo.
echo ==========================================================
echo  安装完成：计划任务 CampusNet-AutoLogin 已注册并立即跑了一次。
echo.
echo  它做什么：登录 Windows 后启动**常驻守望** ——
echo    先做一次常规认证，然后每 5 秒筛一遍「出口 IP 变没变」，
echo    只在 SSID 以「太谷农大-cucc」开头的校园网里触发认证；
echo    锁屏不影响它，只要没注销就一直在跑。
echo  它不需要任何 Windows 密码，也没有把你的 Windows 密码存到任何地方。
echo  校园网账号密码不在这里配置 —— 首次使用请打开 Campus Link
echo  （ui\campus_net.exe），在连接页面填写并保存（存入 Windows 凭据库）。
echo.
echo  想要「没登录也自动认证」（半夜断线自己恢复）？
echo    那才需要装 Windows 服务：先双击 卸载.bat，再跑 安装服务.bat。
echo    注意服务要求该账户设了登录密码，否则走不通。
echo.
echo  日志: %ROOT%data\autologin.log
echo  卸载: 双击 卸载.bat
echo ==========================================================
pause
