@echo off
chcp 65001 >nul
if defined __CA_RL_SVC_PACK goto __after_relaunch
set "__CA_RL_SVC_PACK=1"
cmd /c ""%~f0" %*"
exit /b %ERRORLEVEL%
:__after_relaunch
setlocal
for %%i in ("%~dp0..") do set "ROOT=%%~fi"
rem   ROOT = 项目根（规范化绝对路径，不带 ..；写进服务注册表的正是它）。
cd /d "%~dp0"
rem ---------------------------------------------------------------------------
rem 用 PyInstaller 打包 CampusAutoLoginService.exe（onedir，含 ddddocr/onnxruntime）。
rem 产物：dist\CampusAutoLoginService\CampusAutoLoginService.exe
rem 装服务时优先用它；没有它也能装（自动退回 .venv 的 python 跑 winservice.py）。
rem spec / build 中间产物都放进 dist\ 与 build\，不污染项目根。
rem ---------------------------------------------------------------------------

rem 解释器唯一真相：resolve_python.bat（.venv -> python_path.txt -> 系统 py -3）
call "%~dp0resolve_python.bat" py --quiet
if not defined PYEXE (
  echo [X] 没找到 Python 3
  pause & exit /b 1
)
echo ==========================================================
echo   打包 CampusAutoLoginService.exe（onedir，要几分钟）
echo ==========================================================
echo.

"%PYEXE%" -m PyInstaller --noconfirm --clean --onedir --console ^
  --name CampusAutoLoginService ^
  --distpath "%ROOT%\dist" --workpath "%ROOT%\build" --specpath "%ROOT%\dist" ^
  --paths "%ROOT%\src" ^
  --collect-all ddddocr ^
  --collect-all onnxruntime ^
  --exclude-module customtkinter ^
  --exclude-module darkdetect ^
  --hidden-import core --hidden-import database --hidden-import network ^
  --hidden-import portal --hidden-import service --hidden-import cli --hidden-import domain ^
  --hidden-import application --hidden-import application.login_manager ^
  --hidden-import application.watch_manager --hidden-import application.status_manager ^
  --hidden-import service.winservice --hidden-import service.servicectl ^
  "%ROOT%\src\service\winservice.py"

echo.
if exist "%ROOT%\dist\CampusAutoLoginService\CampusAutoLoginService.exe" (
  echo [OK] 已生成 dist\CampusAutoLoginService\CampusAutoLoginService.exe
  echo      接下来可以双击 安装服务.bat 装服务（会自动优先使用它）。
) else (
  echo [X] 打包失败，看上面的输出。
  echo     没有 exe 也不影响：安装服务.bat 会自动退回用 .venv 的 python 跑。
)

echo.
pause
