@echo off
chcp 65001 >nul
if defined __CA_RL_SVC_RESTART goto __after_relaunch
set "__CA_RL_SVC_RESTART=1"
cmd /c ""%~f0" %*"
exit /b %ERRORLEVEL%
:__after_relaunch
setlocal
for %%i in ("%~dp0..") do set "ROOT=%%~fi"
rem   ROOT = 项目根（规范化绝对路径，不带 ..；写进服务注册表的正是它）。
cd /d "%~dp0"

rem ---- 需要管理员：没提权就请求提权（弹一次 UAC）----
rem `if errorlevel N` 的语义是 **≥ N**（项目 D10 禁令）；这里要的是
rem "非 0 即未提权"，所以用精确形式。此处在括号块之外，%ERRORLEVEL% 可安全直接展开。
net session >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
  echo 本操作需要管理员权限，正在请求提权（会弹一次 UAC）...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%~f0' -ArgumentList '%*' -Verb RunAs"
  exit /b
)
rem ---------------------------------------------------------------------------
rem 重启服务（改完 src/ 下的代码想让它生效，用这个）
rem 启停服务默认需要管理员（服务 ACL 只给管理员），所以这里也会请求提权。
rem ---------------------------------------------------------------------------

rem 解释器唯一真相：resolve_python.bat（.venv -> python_path.txt -> 系统 py -3）
call "%~dp0resolve_python.bat" py --quiet
if not defined PYEXE (
  echo [X] 没找到 Python 3
  pause & exit /b 1
)
echo ==========================================================
echo   校园网自动登录 - 重启服务
echo ==========================================================
echo.

"%PYEXE%" -E "%ROOT%\src\service\servicectl.py" --restart

echo.
pause
