@echo off
chcp 65001 >nul
title StockLab Development Server

if not exist ".venv\Scripts\python.exe" (
    echo [错误] 没有找到Python虚拟环境。
    echo 请先执行：py -m venv .venv
    pause
    exit /b 1
)

call .venv\Scripts\activate.bat

echo.
echo ========================================
echo   StockLab正在启动
echo   访问地址：http://127.0.0.1:8000
echo   接口文档：http://127.0.0.1:8000/docs
echo ========================================
echo.

python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

pause