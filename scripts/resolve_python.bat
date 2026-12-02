@echo off
rem ---------------------------------------------------------------------------
rem Single source of truth for "which interpreter" (plan section 25).
rem Priority: project .venv  ->  python_path.txt  ->  system python (py -3).
rem
rem NOTE: this file is intentionally ASCII-only and has NO chcp. cmd.exe re-reads
rem a batch file by byte offset after `chcp 65001`, so Chinese comments in a
rem chcp-65001 script can be mis-parsed as commands. Keeping this file ASCII
rem means every launcher can `call` it from anywhere (no self-relaunch needed).
rem
rem Usage:
rem   call "%~dp0resolve_python.bat" [py^|pyw] [--quiet^|--print]
rem     py    (default) -> console interpreter    (python.exe)
rem     pyw             -> windowless interpreter (pythonw.exe)
rem     --quiet         -> do not echo the summary line
rem     --print         -> write ONLY the resolved value to stdout
rem
rem Sets (plain names, so callers keep their existing style):
rem   PYEXE       console interpreter    (python.exe)
rem   PYW         windowless interpreter (pythonw.exe)
rem   CA_PY       resolved value for the requested flavour
rem   CA_PY_KIND  venv | file | system
rem Returns: 0 = something usable found, 1 = nothing found (all vars cleared).
rem
rem Harness hook: define CA_ROOT_OVERRIDE (with a trailing backslash) to test the
rem priority order without touching the real .venv.
rem ---------------------------------------------------------------------------
setlocal
set "CA_FLAVOR=py"
set "CA_MODE="
rem 2026-10-01 restructure: this file now lives in scripts\, and
rem   CA_ROOT is the PROJECT ROOT (the .venv and data dirs sit under it).
rem   Keep this file PURE ASCII: every other launcher invokes it through
rem   the shell, and a non-ASCII byte here can be mis-decoded on another
rem   code page.
for %%i in ("%~dp0..") do set "CA_ROOT=%%~fi\"
if defined CA_ROOT_OVERRIDE set "CA_ROOT=%CA_ROOT_OVERRIDE%"

if /i "%~1"=="pyw" set "CA_FLAVOR=pyw"
if /i "%~1"=="--quiet" set "CA_MODE=--quiet"
if /i "%~2"=="--quiet" set "CA_MODE=--quiet"
if /i "%~1"=="--print" set "CA_MODE=--print"
if /i "%~2"=="--print" set "CA_MODE=--print"

set "CA_PYEXE="
set "CA_PY_KIND="

rem 1) project venv
set "CA_CAND=%CA_ROOT%.venv\Scripts\python.exe"
if exist "%CA_CAND%" set "CA_PYEXE=%CA_CAND%"
if exist "%CA_CAND%" set "CA_PY_KIND=venv"
if defined CA_PYEXE goto __ca_have_base

rem 2) interpreter recorded at install time (kept per decision D-D4)
if exist "%CA_ROOT%data\python_path.txt" for /f "usebackq delims=" %%i in ("%CA_ROOT%data\python_path.txt") do if exist "%%i" set "CA_PYEXE=%%i"
if defined CA_PYEXE set "CA_PY_KIND=file"
if defined CA_PYEXE goto __ca_have_base

rem 3) system python launchers
for /f "delims=" %%i in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do set "CA_PYEXE=%%i"
if defined CA_PYEXE set "CA_PY_KIND=system"
if defined CA_PYEXE goto __ca_have_base

for /f "delims=" %%i in ('python -c "import sys;print(sys.executable)" 2^>nul') do set "CA_PYEXE=%%i"
if defined CA_PYEXE set "CA_PY_KIND=system"
if defined CA_PYEXE goto __ca_have_base

where py >nul 2>nul && set "CA_PYEXE=py -3"
if defined CA_PYEXE set "CA_PY_KIND=system"
if defined CA_PYEXE goto __ca_have_base

where python >nul 2>nul && set "CA_PYEXE=python"
if defined CA_PYEXE set "CA_PY_KIND=system"

:__ca_have_base
if not defined CA_PYEXE goto __ca_none

rem NORMALISE the recorded path to the console flavour: python_path.txt holds
rem pythonw.exe (the installer writes the windowless one), and the old TEST.bat
rem used that value as PYEXE. If the normalised file is missing, keep what we got.
set "CA_CONSOLE=%CA_PYEXE%"
if /i not "%CA_CONSOLE%"=="py -3" if /i not "%CA_CONSOLE%"=="python" set "CA_CONSOLE=%CA_CONSOLE:pythonw.exe=python.exe%"
if /i not "%CA_CONSOLE%"=="py -3" if /i not "%CA_CONSOLE%"=="python" if not exist "%CA_CONSOLE%" set "CA_CONSOLE=%CA_PYEXE%"
set "CA_PYEXE=%CA_CONSOLE%"

rem windowless flavour: same interpreter, python.exe -> pythonw.exe
set "CA_PYW=%CA_PYEXE%"
if /i "%CA_PYEXE%"=="py -3" set "CA_PYW=pyw -3"
if /i "%CA_PYEXE%"=="python" set "CA_PYW=pythonw"
if /i not "%CA_PYW%"=="pyw -3" if /i not "%CA_PYW%"=="pythonw" set "CA_PYW=%CA_PYW:python.exe=pythonw.exe%"
if /i not "%CA_PYW%"=="pyw -3" if /i not "%CA_PYW%"=="pythonw" if not exist "%CA_PYW%" set "CA_PYW=%CA_PYEXE%"

set "CA_PY=%CA_PYEXE%"
if /i "%CA_FLAVOR%"=="pyw" set "CA_PY=%CA_PYW%"

if /i "%CA_MODE%"=="--print" echo(%CA_PY%
if /i "%CA_MODE%"=="--quiet" goto __ca_done
if /i "%CA_MODE%"=="--print" goto __ca_done
echo [resolve_python] %CA_PY_KIND%: %CA_PY%

:__ca_done
endlocal & set "PYEXE=%CA_PYEXE%" & set "PYW=%CA_PYW%" & set "CA_PY=%CA_PY%" & set "CA_PY_KIND=%CA_PY_KIND%" & exit /b 0

:__ca_none
endlocal & set "PYEXE=" & set "PYW=" & set "CA_PY=" & set "CA_PY_KIND=not-found" & exit /b 1
