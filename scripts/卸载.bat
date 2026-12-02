@echo off
chcp 65001 >nul
rem ASCII-only before the relaunch (same reason as the install script: after the
rem code-page switch cmd keeps reading by byte offsets and non-ASCII in this
rem region gets mis-parsed into "is not recognized" noise).
if defined __CA_RL_UNINSTALL goto __after_relaunch
set "__CA_RL_UNINSTALL=1"
cmd /c ""%~f0" %*"
exit /b %ERRORLEVEL%
:__after_relaunch
rem 哨兵名每个脚本独立（避免跨脚本继承误跳过）；:__after_relaunch 是单冒号真标签。
rem ⚠ 子进程返回码必须显式传出（裸 `exit /b` 会把 rc 吞成 0）；原因见「安装.bat」头部。
rem ⚠ 头部（本标签之前）必须保持纯 ASCII —— 原因同 安装.bat（chcp 中途切换代码页，
rem   cmd 按字节偏移错位续读，行尾被当命令执行）。
cd /d "%~dp0"
echo 正在移除计划任务 "CampusNet-AutoLogin" ...
schtasks /Delete /TN "CampusNet-AutoLogin" /F
rem schtasks 的返回码不是 RC_*；这里只要"非 0 即提示"，用精确形式（`if errorlevel N` 是 ≥ 语义）
if %ERRORLEVEL% NEQ 0 echo   提示：任务不存在或权限不足（"任务本来就没有"可忽略这句）。
echo.
echo 正在停止后台守望 ...
rem 2026-10-01 修复：以前只删计划任务 —— 正在跑的 pythonw --watch 会继续常驻并自动认证，
rem 用户以为卸载了，实际还在跑（还会继续写 state.json / autologin.log）。
rem --watch-stop 现在会先核对"命令行确实是 autologin.py --watch"再结束进程。
rem 解释器唯一真相：resolve_python.bat（方案 §25）；找不到就只跳过停止这一步。
call "%~dp0resolve_python.bat" py --quiet
if not defined PYEXE echo   提示：没找到可用的 Python，跳过"停止后台守望"这一步（必要时手动结束 pythonw）。
if defined PYEXE "%PYEXE%" -E "%~dp0..\src\autologin.py" --watch-stop
echo.
if exist "%~dp0..\data\python_path.txt" del "%~dp0..\data\python_path.txt"

rem ---------------------------------------------------------------------------
rem 界面（UI）设置与背景图缓存：%APPDATA%\CampusLink —— 与后端 data\ 是**两个东西**，
rem 以前的卸载脚本从来不提它。默认**保留**（重装后设置还在）；用户明确选择才清。
rem ⚠ 这里**不含**凭据：凭据在下面单独询问（--purge-credentials，现有确认/验证语义不变），
rem   "删界面缓存"与"清凭据"永远分开确认，绝不合并成一个按钮。
rem ---------------------------------------------------------------------------
set /p "UI_CACHE_ANSWER=是否同时删除界面设置与背景图缓存（%APPDATA%\CampusLink）？[y/N]: "
if /i "%UI_CACHE_ANSWER%"=="y" (
  if exist "%APPDATA%\CampusLink" (
    rmdir /s /q "%APPDATA%\CampusLink"
    echo   已删除 %APPDATA%\CampusLink（界面设置与背景图缓存）。
  ) else (
    echo   未发现 %APPDATA%\CampusLink（跳过）。
  )
) else (
  echo 已保留界面设置与背景图缓存（%APPDATA%\CampusLink）。
)

rem ---------------------------------------------------------------------------
rem 是否同时彻底清除已保存的账号密码（P0-1）。
rem 默认**不清**：非交互场景（被脚本调用、没有 stdin）时 set /p 读到 EOF，变量保持为空
rem → 走下面的默认分支，与本脚本原来的行为逐字一致。
rem 清除非交互执行，所以带 --yes（这里已经问过一次，不再让用户输第二遍 PURGE）。
rem ---------------------------------------------------------------------------
set "PURGE_ARG="
set /p "PURGE_ANSWER=是否同时彻底清除已保存的账号密码？[y/N]: "
if /i "%PURGE_ANSWER%"=="y" set "PURGE_ARG=--purge-credentials --yes"
if not defined PURGE_ARG goto __keep_cred
call "%~dp0resolve_python.bat" py --quiet
if not defined PYEXE (
  echo   提示：没找到可用的 Python，凭据**未**清除。
  goto __end_uninstall
)
"%PYEXE%" -E "%~dp0..\src\autologin.py" %PURGE_ARG%
goto __end_uninstall
:__keep_cred
echo 已保留 config.json 中保存的账号密码（如需清除：重跑本脚本并在提示处回答 y，或手动跑 autologin.py --purge-credentials）。
:__end_uninstall
echo.
echo 已卸载。
pause
