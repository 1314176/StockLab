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

rem 加载本地环境变量文件
if not exist ".env.local" (
    echo [错误] 未找到 .env.local 环境配置文件。
    echo 请在项目根目录创建 .env.local。
    pause
    exit /b 1
)

for /f "usebackq eol=# tokens=1,* delims==" %%A in (".env.local") do (
    set "%%A=%%B"
)

if not defined DEEPSEEK_API_KEY (
    echo [错误] .env.local 中没有配置 DEEPSEEK_API_KEY。
    pause
    exit /b 1
)

echo DeepSeek API Key 已成功加载。

python -c "import os; value=os.getenv('DEEPSEEK_API_KEY', ''); print('Python环境变量检查：', '成功' if value else '失败', '长度：', len(value))"

echo.
echo ========================================
echo   StockLab正在启动
echo   访问地址：http://127.0.0.1:8000
echo   接口文档：http://127.0.0.1:8000/docs
echo ========================================
echo.

python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

pause