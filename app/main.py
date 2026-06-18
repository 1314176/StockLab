# -*- Coding = utf-8 -*-
# @Time: 2026/6/18 15:25
# @Author: MrWu
# @File: main.py
# @Software: PyCharm


from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates


# 当前 app 文件夹的绝对路径
BASE_DIR = Path(__file__).resolve().parent


# 创建 FastAPI 应用
app = FastAPI(
    title="StockLab",
    description="A股股东收益监控与分析系统",
    version="0.4.0",
)


# 加载 CSS、JavaScript 等静态文件
app.mount(
    "/static",
    StaticFiles(directory=str(BASE_DIR / "static")),
    name="static",
)


# 加载 HTML 模板
templates = Jinja2Templates(
    directory=str(BASE_DIR / "templates")
)

# 股票明细演示数据
STOCK_DETAIL_DATA = [
    {
        "code": "600519",
        "name": "贵州茅台",
        "industry": "白酒",
        "price": 1468.20,
        "change_percent": 0.82,
        "cost_100": 146820,
        "benefit_value": 980,
        "recommendation": "强烈推荐",
    },
    {
        "code": "000858",
        "name": "五粮液",
        "industry": "白酒",
        "price": 126.35,
        "change_percent": -0.43,
        "cost_100": 12635,
        "benefit_value": 430,
        "recommendation": "推荐",
    },
    {
        "code": "000568",
        "name": "泸州老窖",
        "industry": "白酒",
        "price": 118.20,
        "change_percent": 1.18,
        "cost_100": 11820,
        "benefit_value": 385,
        "recommendation": "推荐",
    },
    {
        "code": "600809",
        "name": "山西汾酒",
        "industry": "白酒",
        "price": 97.30,
        "change_percent": 0.65,
        "cost_100": 9730,
        "benefit_value": 320,
        "recommendation": "观察",
    },
    {
        "code": "002594",
        "name": "比亚迪",
        "industry": "汽车",
        "price": 93.50,
        "change_percent": 1.56,
        "cost_100": 9350,
        "benefit_value": 345,
        "recommendation": "强烈推荐",
    },
    {
        "code": "601888",
        "name": "中国中免",
        "industry": "旅游",
        "price": 79.20,
        "change_percent": -0.76,
        "cost_100": 7920,
        "benefit_value": 280,
        "recommendation": "观察",
    },
    {
        "code": "000333",
        "name": "美的集团",
        "industry": "家电",
        "price": 64.80,
        "change_percent": 0.94,
        "cost_100": 6480,
        "benefit_value": 230,
        "recommendation": "推荐",
    },
    {
        "code": "000538",
        "name": "云南白药",
        "industry": "医药",
        "price": 58.30,
        "change_percent": -0.38,
        "cost_100": 5830,
        "benefit_value": 260,
        "recommendation": "推荐",
    },
    {
        "code": "601318",
        "name": "中国平安",
        "industry": "金融",
        "price": 48.91,
        "change_percent": 0.56,
        "cost_100": 4891,
        "benefit_value": 185,
        "recommendation": "观察",
    },
    {
        "code": "600276",
        "name": "恒瑞医药",
        "industry": "医药",
        "price": 46.20,
        "change_percent": 1.22,
        "cost_100": 4620,
        "benefit_value": 170,
        "recommendation": "推荐",
    },
    {
        "code": "000651",
        "name": "格力电器",
        "industry": "家电",
        "price": 41.80,
        "change_percent": -0.52,
        "cost_100": 4180,
        "benefit_value": 195,
        "recommendation": "推荐",
    },
    {
        "code": "600085",
        "name": "同仁堂",
        "industry": "医药",
        "price": 41.20,
        "change_percent": 0.31,
        "cost_100": 4120,
        "benefit_value": 215,
        "recommendation": "强烈推荐",
    },
    {
        "code": "603288",
        "name": "海天味业",
        "industry": "食品",
        "price": 38.20,
        "change_percent": -1.08,
        "cost_100": 3820,
        "benefit_value": 120,
        "recommendation": "暂缓",
    },
    {
        "code": "300908",
        "name": "仲景食品",
        "industry": "食品",
        "price": 31.72,
        "change_percent": -0.28,
        "cost_100": 3172,
        "benefit_value": 180,
        "recommendation": "推荐",
    },
    {
        "code": "002557",
        "name": "洽洽食品",
        "industry": "食品",
        "price": 29.80,
        "change_percent": 0.73,
        "cost_100": 2980,
        "benefit_value": 145,
        "recommendation": "观察",
    },
]

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    """StockLab 首页。"""

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "page_title": "StockLab",
            "system_name": "A股股东收益监控系统",
            "version": "V0.4.0",
        },
    )


@app.get("/api/health")
async def health_check():
    """系统健康检查接口。"""

    return {
        "status": "ok",
        "message": "StockLab is running",
        "version": "0.4.0",
    }


@app.get("/api/dashboard/summary")
async def dashboard_summary():
    """
    首页顶部行情和核心指标数据。

    当前使用模拟数据，
    后面再替换成真实股票行情。
    """

    return {
        "status": "ok",
        "updated_at": datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        ),
        "tickers": [
            {
                "code": "000001",
                "name": "平安银行",
                "price": 11.58,
                "change_percent": 1.31,
            },
            {
                "code": "600519",
                "name": "贵州茅台",
                "price": 1468.20,
                "change_percent": 0.82,
            },
            {
                "code": "000858",
                "name": "五粮液",
                "price": 126.35,
                "change_percent": -0.43,
            },
            {
                "code": "600887",
                "name": "伊利股份",
                "price": 27.46,
                "change_percent": 1.16,
            },
            {
                "code": "300908",
                "name": "仲景食品",
                "price": 31.72,
                "change_percent": -0.28,
            },
            {
                "code": "601318",
                "name": "中国平安",
                "price": 48.91,
                "change_percent": 0.56,
            },
        ],
        "metrics": [
            {
                "key": "stock_count",
                "label": "股票池数量",
                "value": 55,
                "unit": "只",
                "description": "当前监控标的",
                "trend": 3.8,
            },
            {
                "key": "total_cost",
                "label": "全部买入成本",
                "value": 139070,
                "unit": "元",
                "description": "每只股票购买100股",
                "trend": 1.6,
            },
            {
                "key": "average_cost",
                "label": "平均入场成本",
                "value": 2528,
                "unit": "元",
                "description": "单只股票平均成本",
                "trend": -0.5,
            },
            {
                "key": "minimum_cost",
                "label": "最低入场门槛",
                "value": 170,
                "unit": "元",
                "description": "最低100股成本",
                "trend": -1.2,
            },
            {
                "key": "recommended_count",
                "label": "推荐股票",
                "value": 40,
                "unit": "只",
                "description": "推荐及强烈推荐",
                "trend": 5.3,
            },
        ],
    }


@app.get("/api/dashboard/charts")
async def dashboard_charts():
    """
    首页第一组图表数据。

    当前为演示数据，后续会替换成数据库和真实股票池数据。
    """

    return {
        "status": "ok",

        # 成本与收益价值散点图
        "scatter": [
            {
                "code": "300908",
                "name": "仲景食品",
                "industry": "食品",
                "cost": 3172,
                "benefit_value": 180,
            },
            {
                "code": "600887",
                "name": "伊利股份",
                "industry": "食品",
                "cost": 2746,
                "benefit_value": 160,
            },
            {
                "code": "002557",
                "name": "洽洽食品",
                "industry": "食品",
                "cost": 2980,
                "benefit_value": 145,
            },
            {
                "code": "603288",
                "name": "海天味业",
                "industry": "食品",
                "cost": 3820,
                "benefit_value": 120,
            },
            {
                "code": "000858",
                "name": "五粮液",
                "industry": "白酒",
                "cost": 12635,
                "benefit_value": 430,
            },
            {
                "code": "000568",
                "name": "泸州老窖",
                "industry": "白酒",
                "cost": 11820,
                "benefit_value": 385,
            },
            {
                "code": "600809",
                "name": "山西汾酒",
                "industry": "白酒",
                "cost": 9730,
                "benefit_value": 320,
            },
            {
                "code": "000333",
                "name": "美的集团",
                "industry": "家电",
                "cost": 6480,
                "benefit_value": 230,
            },
            {
                "code": "000651",
                "name": "格力电器",
                "industry": "家电",
                "cost": 4180,
                "benefit_value": 195,
            },
            {
                "code": "600690",
                "name": "海尔智家",
                "industry": "家电",
                "cost": 2680,
                "benefit_value": 135,
            },
            {
                "code": "600276",
                "name": "恒瑞医药",
                "industry": "医药",
                "cost": 4620,
                "benefit_value": 170,
            },
            {
                "code": "000538",
                "name": "云南白药",
                "industry": "医药",
                "cost": 5830,
                "benefit_value": 260,
            },
            {
                "code": "600085",
                "name": "同仁堂",
                "industry": "医药",
                "cost": 4120,
                "benefit_value": 215,
            },
            {
                "code": "601888",
                "name": "中国中免",
                "industry": "旅游",
                "cost": 7920,
                "benefit_value": 280,
            },
            {
                "code": "600054",
                "name": "黄山旅游",
                "industry": "旅游",
                "cost": 1260,
                "benefit_value": 110,
            },
            {
                "code": "002707",
                "name": "众信旅游",
                "industry": "旅游",
                "cost": 720,
                "benefit_value": 75,
            },
            {
                "code": "601633",
                "name": "长城汽车",
                "industry": "汽车",
                "cost": 2380,
                "benefit_value": 155,
            },
            {
                "code": "002594",
                "name": "比亚迪",
                "industry": "汽车",
                "cost": 9350,
                "benefit_value": 345,
            },
        ],

        # 行业分布环形图
        "industry_distribution": [
            {"name": "食品", "value": 10},
            {"name": "医药", "value": 8},
            {"name": "白酒", "value": 5},
            {"name": "家电", "value": 6},
            {"name": "旅游", "value": 5},
            {"name": "汽车", "value": 7},
            {"name": "科技", "value": 8},
            {"name": "其他", "value": 6},
        ],

        # 成本区间柱状图
        "cost_ranges": {
            "categories": [
                "500元以下",
                "500-1000元",
                "1000-2000元",
                "2000-3000元",
                "3000元以上",
            ],
            "values": [4, 9, 15, 13, 14],
        },
    }

@ app.get("/api/dashboard/advanced-charts")
async def dashboard_advanced_charts():
    """
    首页第二组图表数据。

    当前先建立接口结构，
    后续逐项添加成本排名、推荐等级、
    行业趋势和行业雷达数据。
    """

    return {
        "status": "ok",

        "cost_ranking": [
            # 15只股票数据
    {
        "rank": 1,
        "code": "600519",
        "name": "贵州茅台",
        "industry": "白酒",
        "cost": 146820,
        "benefit_value": 980,
    },
    {
        "rank": 2,
        "code": "000858",
        "name": "五粮液",
        "industry": "白酒",
        "cost": 12635,
        "benefit_value": 430,
    },
    {
        "rank": 3,
        "code": "000568",
        "name": "泸州老窖",
        "industry": "白酒",
        "cost": 11820,
        "benefit_value": 385,
    },
    {
        "rank": 4,
        "code": "600809",
        "name": "山西汾酒",
        "industry": "白酒",
        "cost": 9730,
        "benefit_value": 320,
    },
    {
        "rank": 5,
        "code": "002594",
        "name": "比亚迪",
        "industry": "汽车",
        "cost": 9350,
        "benefit_value": 345,
    },
    {
        "rank": 6,
        "code": "601888",
        "name": "中国中免",
        "industry": "旅游",
        "cost": 7920,
        "benefit_value": 280,
    },
    {
        "rank": 7,
        "code": "000333",
        "name": "美的集团",
        "industry": "家电",
        "cost": 6480,
        "benefit_value": 230,
    },
    {
        "rank": 8,
        "code": "000538",
        "name": "云南白药",
        "industry": "医药",
        "cost": 5830,
        "benefit_value": 260,
    },
    {
        "rank": 9,
        "code": "601318",
        "name": "中国平安",
        "industry": "金融",
        "cost": 4891,
        "benefit_value": 185,
    },
    {
        "rank": 10,
        "code": "600276",
        "name": "恒瑞医药",
        "industry": "医药",
        "cost": 4620,
        "benefit_value": 170,
    },
    {
        "rank": 11,
        "code": "000651",
        "name": "格力电器",
        "industry": "家电",
        "cost": 4180,
        "benefit_value": 195,
    },
    {
        "rank": 12,
        "code": "600085",
        "name": "同仁堂",
        "industry": "医药",
        "cost": 4120,
        "benefit_value": 215,
    },
    {
        "rank": 13,
        "code": "603288",
        "name": "海天味业",
        "industry": "食品",
        "cost": 3820,
        "benefit_value": 120,
    },
    {
        "rank": 14,
        "code": "300908",
        "name": "仲景食品",
        "industry": "食品",
        "cost": 3172,
        "benefit_value": 180,
    },
    {
        "rank": 15,
        "code": "002557",
        "name": "洽洽食品",
        "industry": "食品",
        "cost": 2980,
        "benefit_value": 145,
    },
    ],

        "recommendation_distribution": [
    {
        "name": "强烈推荐",
        "value": 16,
        "description": "收益价值高、兑现稳定",
    },
    {
        "name": "推荐",
        "value": 24,
        "description": "综合表现较好，可重点关注",
    },
    {
        "name": "观察",
        "value": 10,
        "description": "部分指标需要继续观察",
    },
    {
        "name": "暂缓",
        "value": 5,
        "description": "成本或兑现风险相对较高",
    },
    ],

        "industry_activity": {
    "months": [
        "1月",
        "2月",
        "3月",
        "4月",
        "5月",
        "6月",
        "7月",
        "8月",
        "9月",
        "10月",
        "11月",
        "12月",
    ],
    "series": [
        {
            "name": "食品",
            "data": [
                5,
                4,
                6,
                7,
                8,
                9,
                7,
                8,
                12,
                10,
                11,
                15,
            ],
        },
        {
            "name": "白酒",
            "data": [
                8,
                6,
                5,
                7,
                10,
                12,
                8,
                9,
                14,
                11,
                12,
                16,
            ],
        },
        {
            "name": "旅游",
            "data": [
                3,
                4,
                6,
                8,
                10,
                12,
                15,
                16,
                10,
                9,
                5,
                4,
            ],
        },
        {
            "name": "家电",
            "data": [
                6,
                5,
                8,
                9,
                11,
                10,
                9,
                8,
                10,
                12,
                14,
                13,
            ],
        },
        {
            "name": "医药",
            "data": [
                7,
                6,
                8,
                9,
                8,
                7,
                9,
                10,
                11,
                9,
                8,
                10,
            ],
        },
    ],
    },

            "industry_radar": {
        "indicators": [
            {
                "name": "收益价值",
                "max": 100,
            },
            {
                "name": "成本友好",
                "max": 100,
            },
            {
                "name": "关注热度",
                "max": 100,
            },
            {
                "name": "历史兑现",
                "max": 100,
            },
            {
                "name": "季节活跃",
                "max": 100,
            },
        ],
        "series": [
            {
                "name": "食品",
                "values": [
                    82,
                    78,
                    74,
                    88,
                    86,
                ],
            },
            {
                "name": "白酒",
                "values": [
                    92,
                    42,
                    90,
                    84,
                    93,
                ],
            },
            {
                "name": "旅游",
                "values": [
                    76,
                    85,
                    68,
                    72,
                    95,
                ],
            },
            {
                "name": "家电",
                "values": [
                    79,
                    72,
                    70,
                    82,
                    75,
                ],
            },
            {
                "name": "医药",
                "values": [
                    84,
                    63,
                    80,
                    86,
                    69,
                ],
            },
        ],
    },

}

@app.get("/api/stocks")
async def get_stocks(
    keyword: str = Query(default=""),
    industry: str = Query(default="全部"),
    recommendation: str = Query(default="全部"),
):
    """
    获取股票明细列表。

    支持按股票名称、股票代码、
    行业和推荐等级进行筛选。
    """

    result = STOCK_DETAIL_DATA

    # 去掉搜索词两侧多余空格
    clean_keyword = keyword.strip().lower()

    # 按股票代码或股票名称搜索
    if clean_keyword:
        result = [
            stock
            for stock in result
            if clean_keyword in stock["code"].lower()
            or clean_keyword in stock["name"].lower()
        ]

    # 按行业筛选
    if industry != "全部":
        result = [
            stock
            for stock in result
            if stock["industry"] == industry
        ]

    # 按推荐等级筛选
    if recommendation != "全部":
        result = [
            stock
            for stock in result
            if stock["recommendation"] == recommendation
        ]

    return {
        "status": "ok",
        "total": len(result),
        "items": result,
    }