@echo off
chcp 65001 >nul
if defined __CA_RL_SVC_UNINSTALL goto __after_relaunch
set "__CA_RL_SVC_UNINSTALL=1"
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
rem 停止并删除服务 CampusAutoLoginService。
rem config.json / data/ 一律不动（口令、状态、日志都留着），只摘掉服务注册。
rem ---------------------------------------------------------------------------

rem 解释器唯一真相：resolve_python.bat（.venv -> python_path.txt -> 系统 py -3）
call "%~dp0resolve_python.bat" py --quiet
if not defined PYEXE (
  echo [X] 没找到 Python 3
  pause & exit /b 1
)
echo ==========================================================
echo   校园网自动登录 - 卸载 Windows 服务
echo ==========================================================
echo.

rem 是否同时彻底清除已保存的账号密码（P0-1）：默认**不清**。
rem 非交互场景（被脚本调用、没有 stdin）时 set /p 读到 EOF → 变量为空 → 走默认分支，
rem 与既有行为逐字一致；只有用户显式答 y 才追加 --purge-credentials。
rem 非交互清除由 servicectl 侧完成（confirm=True），不会在这里再问一次。
set "PURGE_ARG="
set /p "PURGE_ANSWER=是否同时彻底清除已保存的账号密码？[y/N]: "
if /i "%PURGE_ANSWER%"=="y" set "PURGE_ARG=--purge-credentials"

"%PYEXE%" -E "%ROOT%\src\service\servicectl.py" --uninstall %* %PURGE_ARG%

echo.
pause
