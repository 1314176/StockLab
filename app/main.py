# -*- Coding = utf-8 -*-
# @Time: 2026/6/18 15:25
# @Author: MrWu
# @File: main.py
# @Software: PyCharm
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates


# app目录的绝对路径
BASE_DIR = Path(__file__).resolve().parent


# 创建FastAPI应用
app = FastAPI(
    title="StockLab",
    description="A股股东权益监控与分析系统",
    version="0.1.0",
)


# 挂载CSS、JavaScript和图片等静态资源
app.mount(
    "/static",
    StaticFiles(directory=BASE_DIR / "static"),
    name="static",
)


# 配置HTML模板目录
templates = Jinja2Templates(
    directory=BASE_DIR / "templates"
)


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    """StockLab首页。"""

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "page_title": "StockLab",
            "system_name": "A股股东权益监控系统",
            "version": "V0.1.0",
        },
    )


@app.get("/api/health")
async def health_check():
    """系统健康检查接口。"""

    return {
        "status": "ok",
        "message": "StockLab is running",
        "version": "0.1.0",
    }