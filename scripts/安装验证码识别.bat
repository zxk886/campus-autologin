@echo off
chcp 65001 >nul
rem 哨兵名每个脚本独立（避免跨脚本继承误跳过）；:__after_relaunch 是单冒号真标签。
rem ⚠ 子进程返回码必须显式传出（裸 `exit /b` 会把 rc 吞成 0）；原因见「安装.bat」头部。
if defined __CA_RL_OCR goto __after_relaunch
set "__CA_RL_OCR=1"
cmd /c ""%~f0" %*"
exit /b %ERRORLEVEL%
:__after_relaunch
cd /d "%~dp0"

echo ==========================================================
echo   安装验证码识别组件 (ddddocr) —— 可选
echo ==========================================================
echo.
echo 只有门户开始要求验证码时才需要（正常情况下用不到）。
echo 组件较大（约 150MB），装在本目录的 .venv 里，不动系统 Python，
echo 也不会修改已注册的计划任务。
echo.

rem 基础解释器（用来建 .venv）也走唯一真相：本目录 .venv 还没建时会回落到系统 Python。
call "%~dp0resolve_python.bat" py --quiet
if not defined PYEXE (
  echo [X] 未找到 Python 3
  pause & exit /b 1
)
echo [1/3] 基础解释器: %PYEXE%

rem ⚠ 返回码检查必须是"顶层命令行"：`%ERRORLEVEL%` 写在括号块里会在**块解析时**提前展开，
rem   拿到的是进块之前的旧值（实测）。所以这里把两条分支摊平成标签，不用块内判断。
if exist "..\.venv\Scripts\python.exe" goto __ca_venv_ready
echo [2/3] 创建虚拟环境 .venv ...
"%PYEXE%" -m venv ..\.venv
if %ERRORLEVEL% NEQ 0 (
  echo [X] 创建虚拟环境失败
  pause & exit /b 1
)
goto __ca_venv_done
:__ca_venv_ready
echo [2/3] 复用已有虚拟环境 .venv
:__ca_venv_done

echo [3/3] 安装 ddddocr（清华镜像，约 150MB，请耐心等待）...
"..\.venv\Scripts\python.exe" -m pip install -U -i https://pypi.tuna.tsinghua.edu.cn/simple ddddocr
rem pip 的返回码不是 RC_*；精确形式（`if errorlevel N` 是 ≥ 语义）
if %ERRORLEVEL% NEQ 0 (
  echo.
  echo [X] 安装失败：检查网络后重试；若校园网要求先认证，请先连上网。
  pause & exit /b 1
)

echo.
echo 自检 ...
"..\.venv\Scripts\python.exe" -c "import ddddocr;ddddocr.DdddOcr(show_ad=False);print('  ddddocr 可用')"
rem 自检的返回码不是 RC_*；精确形式（`if errorlevel N` 是 ≥ 语义）
if %ERRORLEVEL% NEQ 0 (
  echo [X] 组件装上了但加载失败，可尝试重跑本脚本。
  pause & exit /b 1
)

echo.
echo [OK] 完成。autologin.py 检测到 .venv 后会自动用它识别验证码，无需其它设置。
pause
