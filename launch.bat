@echo off
title S&P 500 Dashboard
echo ================================
echo   S&P 500 Stock Dashboard
echo ================================
echo.
echo Starting at http://localhost:8502
echo.
cd /d "%~dp0"
streamlit run app.py --server.port 8502
pause
