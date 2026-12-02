@echo off
chcp 65001 >nul
cd /d "%~dp0.."
".venv\Scripts\python.exe" -B "tools\annotator.py" --samples "evidence\ocr-benchmark-final-2026-10-04\samples" --labels "evidence\ocr-benchmark-final-2026-10-04\samples\labels.csv" --zoom 8 > "%TEMP%\annotator_run.log" 2>&1
type "%TEMP%\annotator_run.log"
pause
