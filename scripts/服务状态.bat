@echo off
chcp 65001 >nul
if defined __CA_RL_SVC_STATUS goto __after_relaunch
set "__CA_RL_SVC_STATUS=1"
cmd /c ""%~f0" %*"
exit /b %ERRORLEVEL%
:__after_relaunch
setlocal
for %%i in ("%~dp0..") do set "ROOT=%%~fi"
rem   ROOT = 项目根（规范化绝对路径，不带 ..；写进服务注册表的正是它）。
cd /d "%~dp0"

rem 解释器唯一真相：resolve_python.bat（.venv -> python_path.txt -> 系统 py -3）
call "%~dp0resolve_python.bat" py --quiet
if not defined PYEXE (
  echo [X] 没找到 Python 3
  pause & exit /b 1
)
rem ---------------------------------------------------------------------------
rem 查看服务状态。**不需要管理员**（只申请 SC_MANAGER_CONNECT）。
rem 顺便把 data\service.log 末尾几行打出来 —— 服务起没起、为什么没起先看它。
rem ---------------------------------------------------------------------------
echo ==========================================================
echo   校园网自动登录 - 服务状态
echo ==========================================================
echo.

"%PYEXE%" -E "%ROOT%\src\service\servicectl.py" --status

echo.
echo ---- data\service.log 末尾 12 行 ----
if exist "%ROOT%\data\service.log" (
  powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-Content -LiteralPath '%ROOT%\data\service.log' -Tail 12 -Encoding UTF8"
) else (
  echo   （还没有 service.log —— 服务从没成功启动过）
)

echo.
pause
