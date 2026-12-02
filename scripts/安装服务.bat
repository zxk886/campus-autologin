@echo off
chcp 65001 >nul
if defined __CA_RL_SVC_INSTALL goto __after_relaunch
set "__CA_RL_SVC_INSTALL=1"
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
rem ============================================================================
rem 先确认你真的需要装服务：
rem   需求 A「用户登录 Windows 后开始认证」→ 用 安装.bat 的计划任务就够了。
rem     它用当前用户的交互令牌跑，不存任何凭据、**不需要任何密码**，
rem     所以账户没设密码也能用（Windows 默认策略 LimitBlankPasswordUse=1
rem     会拒绝空密码的服务登录，那种账户装服务必然失败）。
rem   需求 B「**没登录**也要自动认证」（半夜断线自己恢复）→ 才需要本脚本。
rem   两者不能并存：抢同一个命名互斥体，必有一个静默退出，
rem   所以本脚本安装时会注销计划任务 CampusNet-AutoLogin。
rem ============================================================================

rem 把"守望"装成 Windows 服务 CampusAutoLoginService。
rem
rem 默认以**你自己的 Windows 账户**运行（会提示输入该账户的登录密码）——
rem   这样 config.json 里现有的 DPAPI 口令直接可用，**认证流程一个字都不改**；
rem   服务跑在会话 0，所以"开机自启 + 用户未登录也运行"照常满足。
rem 想改成以 LocalSystem 运行（安装不用密码，但口令要改用机器作用域重新加密、
rem   保护强度下降），加参数：
rem     安装服务.bat --account system --allow-machine-scope
rem
rem 安装时会把旧的计划任务 CampusNet-AutoLogin 注销掉 —— 它和服务抢同一个
rem   命名互斥体，留着必有一个静默退出。不想动它加 --no-remove-task。
rem ---------------------------------------------------------------------------

rem 解释器唯一真相：resolve_python.bat（.venv -> python_path.txt -> 系统 py -3）
call "%~dp0resolve_python.bat" py --quiet
if not defined PYEXE (
  echo [X] 没找到 Python 3
  pause & exit /b 1
)
echo ==========================================================
echo   校园网自动登录 - 安装 Windows 服务
echo ==========================================================
echo.
echo 项目根：%ROOT%
echo.

"%PYEXE%" -E "%ROOT%\src\service\servicectl.py" --install --root "%ROOT%" %*

echo.
pause
