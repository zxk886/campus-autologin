@echo off
rem ---------------------------------------------------------------------------
rem 手动启动"自动守望"（无窗口，后台常驻）。
rem 守望做什么：只在 SSID 以「太谷农大-cucc」开头的无线网里盯着出口 IP；
rem             IP 一变（换 AP / 断线重连 / 从热点切进校园网）就自动跑一次认证。
rem 正常情况不需要手动开 —— 安装.bat 注册的计划任务会在开机登录后自动启动它。
rem   停止：双击「停止守望.bat」；看它在干什么：双击「查看日志.bat」
rem
rem ⚠ 为什么要在 chcp 之后"重新调用自己"（2026-10-01 修复）：
rem   cmd.exe 在 `chcp 65001` 之后是**按字节偏移续读**批处理文件的；文件里有中文
rem   （多字节 UTF-8）时读到的位置会错位，把中文片段当成命令去执行 ——
rem   现象就是满屏 `'xxx' is not recognized as an internal or external command`。
rem   chcp 之后用 cmd /c 重新跑一遍自己，子进程从头按 UTF-8 读就正常了。
rem   （安装.bat / 卸载.bat / 测试.bat 用的都是这套写法。）
rem ---------------------------------------------------------------------------
chcp 65001 >nul
rem ⚠ 子进程返回码必须显式传出（裸 `exit /b` 会把 rc 吞成 0）；原因见「安装.bat」头部。
if defined __CA_RL_WATCH_START goto __after_relaunch
set "__CA_RL_WATCH_START=1"
cmd /c ""%~f0" %*"
exit /b %ERRORLEVEL%
:__after_relaunch
setlocal
for %%i in ("%~dp0..") do set "ROOT=%%~fi\"
rem 解释器唯一真相：resolve_python.bat（方案 §25：.venv → python_path.txt → 系统 py -3）
call "%~dp0resolve_python.bat" pyw --quiet
if not defined PYW (
  echo [X] 没有找到可用的 Python（.venv / python_path.txt / 系统解释器都不行）。
  echo     请先双击「安装.bat」。
  pause
  exit /b 1
)

rem -E: 忽略外部注入的 PYTHONHOME/PYTHONPATH（守望用自带 .venv，不依赖环境变量）
start "" "%PYW%" -E "%ROOT%src\autologin.py" --watch

rem 启动后校验一次：守望起来后会写 watch.pid，读它并确认进程真的在。
rem 用 ping 代替 timeout：stdin 被重定向 / 没有控制台时 timeout 会直接报错。
rem （2026-10-01 复盘：以前 start 完就报"已启动"，失败也看不出来。）
ping -n 4 127.0.0.1 >nul
set "WPID="
if exist "%ROOT%data\watch.pid" set /p WPID=<"%ROOT%data\watch.pid"
if not defined WPID (
  echo [X] 守望似乎没起来：没找到 watch.pid（可能互斥体已存在，或解释器有问题）。
  echo     手动跑一次看报错： "%PYW%" -E "%ROOT%src\autologin.py" --watch
  pause
  exit /b 1
)
tasklist /FI "PID eq %WPID%" 2>nul | findstr /C:"%WPID%" >nul
rem findstr 的返回码不是 RC_*；精确形式（`if errorlevel N` 是 ≥ 语义）
if %ERRORLEVEL% NEQ 0 (
  echo [X] watch.pid 里记的进程 %WPID% 不在运行（可能刚退出）。
  echo     手动跑一次看报错： "%PYW%" -E "%ROOT%src\autologin.py" --watch
  pause
  exit /b 1
)
echo 已启动守望（PID %WPID%，无窗口后台运行）。日志见 autologin.log 里 [守望] 开头的行。
echo 停止请双击「停止守望.bat」（它会先核对命令行再结束进程）。
