@echo off
chcp 65001 >nul
rem 哨兵名每个脚本独立（避免跨脚本继承误跳过）；:__after_relaunch 是单冒号真标签。
rem ⚠ 子进程返回码必须显式传出（裸 `exit /b` 会把 rc 吞成 0）；原因见「安装.bat」头部。
if defined __CA_RL_SELFTEST goto __after_relaunch
set "__CA_RL_SELFTEST=1"
cmd /c ""%~f0" %*"
exit /b %ERRORLEVEL%
:__after_relaunch
cd /d "%~dp0"

echo ==========================================================
echo   校园网自动登录 - 自检
echo ==========================================================
echo.
echo 只检查，不会向门户提交任何东西。
echo 想顺便验证账号密码，用命令行跑： python selftest.py --login
echo.

rem 解释器唯一真相：resolve_python.bat（方案 §25：.venv → python_path.txt → 系统 py -3）
rem 以前这里自己抄了两份候选（含 python_path.txt 里的 pythonw 被当控制台用），已删除。
call "%~dp0resolve_python.bat" py --quiet
if not defined PYEXE (
  echo [X] 没找到 Python 3
  pause & exit /b 1
)

:run
"%PYEXE%" "%~dp0..\src\selftest.py" %*
echo.
pause
