@echo off
rem ---------------------------------------------------------------------------
rem 停止后台的"自动守望"。
rem 2026-10-01 起 --watch-stop 会先核对两件事再结束进程：
rem   ① watch.pid 里的 PID 是活的；② 该进程的命令行确实是 autologin.py --watch。
rem   （只按"进程名像 Python"就杀，遇到 PID 复用会误杀界面/其它 Python 程序。）
rem 想再开：双击「启动守望.bat」；计划任务里的守望会在下次开机登录时自动起来。
rem
rem ⚠ chcp 之后必须重新调用自己：cmd 会按字节偏移续读批处理文件，中文会读错位
rem   （现象是 'xxx' is not recognized…）。说明见「启动守望.bat」里的注释。
rem ---------------------------------------------------------------------------
chcp 65001 >nul
rem ⚠ 子进程返回码必须显式传出（裸 `exit /b` 会把 rc 吞成 0）；原因见「安装.bat」头部。
if defined __CA_RL_WATCH_STOP goto __after_relaunch
set "__CA_RL_WATCH_STOP=1"
cmd /c ""%~f0" %*"
exit /b %ERRORLEVEL%
:__after_relaunch
setlocal
for %%i in ("%~dp0..") do set "ROOT=%%~fi\"
rem 解释器唯一真相：resolve_python.bat（方案 §25：.venv → python_path.txt → 系统 py -3）
call "%~dp0resolve_python.bat" py --quiet
if not defined PYEXE (
  echo [X] 没有找到可用的 Python，无法调用 --watch-stop。
  pause
  exit /b 1
)

"%PYEXE%" -E "%ROOT%src\autologin.py" --watch-stop
echo.
pause
