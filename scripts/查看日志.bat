@echo off
rem ---------------------------------------------------------------
rem  View autologin.log correctly.
rem  The log is written as UTF-8, while the console defaults to GBK(936),
rem  so plain "type" shows garbled text. This switches the console to
rem  UTF-8 (65001) first, then prints the file.
rem ---------------------------------------------------------------
chcp 65001 >nul
setlocal
set "LOG=%~dp0..\data\autologin.log"
if not exist "%LOG%" (
    echo autologin.log not found.
    pause
    exit /b 1
)
type "%LOG%"
echo.
pause
