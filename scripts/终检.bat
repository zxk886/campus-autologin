@echo off
chcp 65001 >nul
cd /d "%~dp0.."
".venv\Scripts\python.exe" -B "tools\annotator.py" --review --samples "evidence\ocr-benchmark-final-2026-10-04\samples" --labels "evidence\ocr-benchmark-final-2026-10-04\samples\labels.csv" --zoom 8 > "%TEMP%\annotator_review.log" 2>&1
type "%TEMP%\annotator_review.log"
pause
