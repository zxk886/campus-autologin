@echo off
chcp 65001 >nul
if defined __CA_RL_STATUS goto __after_relaunch
set "__CA_RL_STATUS=1"
cmd /c ""%~f0" %*"
exit /b %ERRORLEVEL%
:__after_relaunch
setlocal
for %%i in ("%~dp0..") do set "ROOT=%%~fi"
cd /d "%~dp0"

rem 解释器唯一真相：resolve_python.bat（.venv -> python_path.txt -> 系统 py -3）
call "%~dp0resolve_python.bat" py --quiet
if not defined PYEXE (
  echo [X] 没找到 Python 3
  pause & exit /b 1
)
rem ---------------------------------------------------------------------------
rem 运行状态面板：网络 / 认证 / 服务 三组十项（读 data\state.json 与 campus.db）。
rem **只读**：最多发几个探测请求，绝不提交认证。
rem 想要更快、纯本地、一个请求都不发：   状态面板.bat --no-probe
rem ---------------------------------------------------------------------------
echo ==========================================================
echo   校园网自动登录 - 运行状态
echo ==========================================================
echo.

"%PYEXE%" -E "%ROOT%\src\autologin.py" --status %*

echo.
pause
