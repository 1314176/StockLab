# -*- Coding = utf-8 -*-
# @Time: 2026/6/18 15:25
# @Author: MrWu
# @File: main.py
# @Software: PyCharm

# Python 标准库
import json
from datetime import (
    date,
    datetime,
    timedelta,
)
from pathlib import Path
from threading import Lock

# 第三方库
from fastapi import (
    Depends,
    FastAPI,
    HTTPException,
    Query,
    Request,
)
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import (
    case,
    func,
    or_,
    select,
)
from sqlalchemy.orm import Session

# 项目内部模块
from app.database import get_db
from app.models import (
    MarketDailyReview,
    SectorDailyReview,
    Stock,
    StockDailyReview,
)
from app.services.deepseek_analysis_service import (
    analyze_hot_sector_limit_reasons,
    analyze_market_turnover,
)
from app.services.hot_stock_kline_service import (
    HOT_KLINE_COVERAGE_VERSION,
    HOT_KLINE_SECTOR_LIMIT,
    build_hot_stock_kline_payload,
    load_hot_stock_kline_cache,
)
from app.services.hot_stock_selection_service import (
    HOT_STOCK_DISPLAY_LIMIT_PER_SECTOR,
    HOT_STOCK_MAX_PRICE,
    HOT_STOCK_SECTOR_LIMIT,
    HOT_STOCK_SELECTION_VERSION,
    select_ranked_hot_stocks_by_sector,
)
from app.services.hot_stock_data_enrichment_service import (
    clean_company_text,
    fetch_with_retry,
    load_eastmoney_company_profile,
    should_refresh_company_profile,
)
from app.services.market_review_service import (
    build_limit_sector_details,
)


# 当前 app 文件夹的绝对路径
BASE_DIR = Path(__file__).resolve().parent
EASTMONEY_UPDATE_CHECKPOINT_FILE = (
    BASE_DIR.parent
    / "data"
    / "eastmoney_full_update_checkpoint.json"
)

hot_stock_kline_request_lock = Lock()

## 增加配置常量
# 每日市场复盘展示的热点行业数量。
MARKET_TOP_SECTOR_LIMIT = (
    HOT_STOCK_SECTOR_LIMIT
)

# 每个热点行业展示的股票数量。
MARKET_TOP_STOCK_LIMIT_PER_SECTOR = (
    HOT_STOCK_DISPLAY_LIMIT_PER_SECTOR
)

# 涨停、跌停行业分布展示的行业数量。
LIMIT_DISTRIBUTION_SECTOR_LIMIT = 9

# 每个涨停、跌停行业最多展示的股票数量。
LIMIT_DISTRIBUTION_STOCK_LIMIT_PER_SECTOR = 20


# 今日市场复盘股票明细分类。
MARKET_REVIEW_STOCK_CATEGORY_TITLES = {
    "limit_up": "涨停股票",
    "second_board": "二连板股票",
    "high_board": "三连板及以上股票",
    "limit_down": "跌停股票",
}


# 构建接口使用的公司主营资料字段。
def build_company_profile_payload(
    stock_record: Stock | None,
) -> dict[str, str | None]:
    """
    返回清洗后的主营业务和主要产品。
    """

    if stock_record is None:
        return {
            "main_business": None,
            "main_products": None,
        }

    return {
        "main_business": clean_company_text(
            stock_record.main_business
        ),

        "main_products": clean_company_text(
            stock_record.main_products
        ),
    }


# 按需补充齐市场复盘股票的公司主营资料。
def enrich_company_profiles_for_market_rows(
    database_session: Session,
    result_rows: list,
) -> None:
    """
    为弹窗股票明细补充齐主营业务和主要产品。
    """

    profile_check_time = datetime.now()
    touched_codes: set[str] = set()
    has_database_change = False

    for (
        review,
        company_stock,
    ) in result_rows:
        if (
            company_stock is None
            or company_stock.code
            in touched_codes
        ):
            continue

        touched_codes.add(
            company_stock.code
        )

        if not should_refresh_company_profile(
            stock_record=company_stock,
            current_time=profile_check_time,
        ):
            continue

        company_profile_data = fetch_with_retry(
            label=(
                "东方财富公司资料 "
                f"{review.code}"
            ),
            callback=(
                lambda current_code=review.code:
                load_eastmoney_company_profile(
                    current_code
                )
            ),
            attempts=1,
        )

        if not company_profile_data:
            continue

        new_main_business = clean_company_text(
            company_profile_data.get(
                "main_business"
            )
        )

        new_main_products = clean_company_text(
            company_profile_data.get(
                "main_products"
            )
        )

        existing_main_business = clean_company_text(
            company_stock.main_business
        )

        existing_main_products = clean_company_text(
            company_stock.main_products
        )

        profile_changed = False

        if (
            new_main_business
            and new_main_business
            != existing_main_business
        ):
            company_stock.main_business = (
                new_main_business
            )
            profile_changed = True

        if (
            new_main_products
            and new_main_products
            != existing_main_products
        ):
            company_stock.main_products = (
                new_main_products
            )
            profile_changed = True

        company_stock.company_profile_checked_at = (
            profile_check_time
        )

        if profile_changed:
            company_stock.company_profile_updated_at = (
                profile_check_time
            )
            company_stock.updated_at = (
                profile_check_time
            )

        has_database_change = True

    if has_database_change:
        database_session.commit()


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

# 渲染首页并根据查询参数选择展示主题。
@app.get("/", response_class=HTMLResponse)
async def home(
    request: Request,
    theme: str = Query("tech"),
):
    """StockLab 首页。"""

    selected_theme = (
        theme
        if theme in {
            "tech",
            "simple",
        }
        else "tech"
    )

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "page_title": "StockLab",
            "system_name": "A股股东收益监控系统",
            "version": "V0.4.0",
            "theme": selected_theme,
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


# 返回东方财富全量更新任务的实时进度和心跳。
@app.get("/api/tasks/eastmoney-update")
async def get_eastmoney_update_progress():
    """返回东方财富全量更新任务的实时进度和心跳。"""

    if not (
        EASTMONEY_UPDATE_CHECKPOINT_FILE
        .exists()
    ):
        return {
            "status": "idle",
            "stage": "idle",
            "stage_label": "尚未启动",
            "percent": 0.0,
            "current": 0,
            "total": 0,
            "stalled": False,
            "message": (
                "东方财富全量更新任务尚未启动"
            ),
        }

    try:
        checkpoint = json.loads(
            EASTMONEY_UPDATE_CHECKPOINT_FILE
            .read_text(
                encoding="utf-8"
            )
        )
    except (
        OSError,
        json.JSONDecodeError,
    ) as error:
        raise HTTPException(
            status_code=503,
            detail="更新任务进度文件暂时不可读。",
        ) from error

    stage = str(
        checkpoint.get(
            "stage",
            "initializing",
        )
    )

    if stage == "history":
        current = int(
            checkpoint.get(
                "history_current",
                checkpoint.get(
                    "history_offset",
                    0,
                ),
            )
        )
        total = int(
            checkpoint.get(
                "history_total",
                checkpoint.get(
                    "master_result",
                    {},
                ).get(
                    "source_total",
                    0,
                ),
            )
        )
    elif stage == "profiles":
        current = int(
            checkpoint.get(
                "profile_current",
                checkpoint.get(
                    "profile_offset",
                    0,
                ),
            )
        )
        total = int(
            checkpoint.get(
                "profile_total",
                0,
            )
        )
    else:
        current = int(
            checkpoint.get(
                "history_current",
                checkpoint.get(
                    "history_offset",
                    0,
                ),
            )
        )
        total = int(
            checkpoint.get(
                "history_total",
                checkpoint.get(
                    "master_result",
                    {},
                ).get(
                    "source_total",
                    0,
                ),
            )
        )

    percent = float(
        checkpoint.get(
            "percent",
            (
                round(
                    current / total * 100,
                    2,
                )
                if total
                else 0.0
            ),
        )
    )
    heartbeat_text = checkpoint.get(
        "heartbeat_at"
    )
    heartbeat_age_seconds = None

    if heartbeat_text:
        try:
            heartbeat_time = (
                datetime.fromisoformat(
                    heartbeat_text
                )
            )
            heartbeat_age_seconds = max(
                int(
                    (
                        datetime.now()
                        - heartbeat_time
                    ).total_seconds()
                ),
                0,
            )
        except ValueError:
            heartbeat_age_seconds = None

    status = str(
        checkpoint.get(
            "status",
            (
                "completed"
                if checkpoint.get(
                    "completed"
                )
                else "running"
            ),
        )
    )
    stalled = (
        status == "running"
        and (
            heartbeat_age_seconds is None
            or heartbeat_age_seconds > 120
        )
    )
    eta_seconds = checkpoint.get(
        "eta_seconds"
    )
    estimated_completion = None

    if (
        isinstance(
            eta_seconds,
            (
                int,
                float,
            ),
        )
        and eta_seconds >= 0
    ):
        estimated_completion = (
            datetime.now()
            + timedelta(
                seconds=float(
                    eta_seconds
                )
            )
        ).isoformat(
            sep=" ",
            timespec="seconds",
        )

    return {
        "status": (
            "stalled"
            if stalled
            else status
        ),
        "stage": stage,
        "stage_label":
            checkpoint.get(
                "stage_label",
                "更新任务",
            ),
        "percent":
            max(
                0.0,
                min(percent, 100.0),
            ),
        "current": current,
        "total": total,
        "success_total":
            int(
                checkpoint.get(
                    "success_total",
                    0,
                )
            ),
        "failed_total":
            int(
                checkpoint.get(
                    "failed_total",
                    0,
                )
            ),
        "current_code":
            checkpoint.get(
                "current_code"
            ),
        "current_name":
            checkpoint.get(
                "current_name"
            ),
        "heartbeat_at":
            heartbeat_text,
        "heartbeat_age_seconds":
            heartbeat_age_seconds,
        "stalled": stalled,
        "eta_seconds": eta_seconds,
        "estimated_completion":
            estimated_completion,
        "message":
            checkpoint.get(
                "message",
                "",
            ),
        "error_type":
            checkpoint.get(
                "error_type"
            ),
    }


# 查询首页实时行情和核心指标汇总。
@app.get("/api/dashboard/summary")
async def dashboard_summary(
    db: Session = Depends(get_db),
):
    """
    首页顶部行情和核心指标数据。
    """

    stock_pool_condition = (
        Stock.recommendation != "待分析"
    )

    ticker_statement = (
        select(Stock)
        .where(
            stock_pool_condition,
            Stock.latest_price.is_not(None),
            Stock.latest_price > 0,
            Stock.change_percent.is_not(None),
        )
        .order_by(
            Stock.change_percent.desc(),
            Stock.amount.desc(),
            Stock.code.asc(),
        )
        .limit(20)
    )

    top_tickers = db.scalars(
        ticker_statement
    ).all()

    positive_cost_conditions = (
        stock_pool_condition,
        Stock.cost_100.is_not(None),
        Stock.cost_100 > 0,
    )

    stock_count = (
        db.scalar(
            select(func.count())
            .select_from(Stock)
        )
        or 0
    )

    total_cost = (
        db.scalar(
            select(func.sum(Stock.cost_100))
            .where(*positive_cost_conditions)
        )
        or 0
    )

    average_cost = (
        db.scalar(
            select(func.avg(Stock.cost_100))
            .where(*positive_cost_conditions)
        )
        or 0
    )

    minimum_cost = (
        db.scalar(
            select(func.min(Stock.cost_100))
            .where(*positive_cost_conditions)
        )
        or 0
    )

    recommended_count = (
        db.scalar(
            select(func.count())
            .select_from(Stock)
            .where(
                Stock.recommendation.in_(
                    [
                        "强烈推荐",
                        "推荐",
                    ]
                )
            )
        )
        or 0
    )

    return {
        "status": "ok",
        "updated_at": datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        ),
        "tickers": [
            {
                "code": stock.code,
                "name": stock.name,
                "price": stock.latest_price,
                "change_percent":
                    stock.change_percent,
            }
            for stock in top_tickers
        ],
        "metrics": [
            {
                "key": "stock_count",
                "label": "股票池数量",
                "value": stock_count,
                "unit": "只",
                "description": "股票池全部股票",
                "trend": 0,
            },
            {
                "key": "total_cost",
                "label": "全部买入成本",
                "value": round(total_cost),
                "unit": "元",
                "description": "每只股票购买100股",
                "trend": 0,
            },
            {
                "key": "average_cost",
                "label": "平均入场成本",
                "value": round(average_cost),
                "unit": "元",
                "description": "单只股票平均成本",
                "trend": 0,
            },
            {
                "key": "minimum_cost",
                "label": "最低入场门槛",
                "value": round(minimum_cost),
                "unit": "元",
                "description": "最低100股成本",
                "trend": 0,
            },
            {
                "key": "recommended_count",
                "label": "推荐股票",
                "value": recommended_count,
                "unit": "只",
                "description": "推荐及强烈推荐",
                "trend": 0,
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


# 返回首页第二组高级图表数据
@app.get("/api/dashboard/advanced-charts")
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

# 返回热点股票K线，优先复用当日有效缓存。
@app.get(
    "/api/market-review/hot-stock-klines"
)
def get_market_review_hot_stock_klines(
    days: int = Query(
        default=20,
        ge=10,
        le=60,
    ),
    db: Session = Depends(get_db),
):
    """
    批量返回热点行业股票日K线。

    默认返回最近20个交易日。
    """

    latest_trade_date = db.scalar(
        select(
            MarketDailyReview.trade_date
        )
        .order_by(
            MarketDailyReview
            .trade_date
            .desc()
        )
        .limit(1)
    )

    if latest_trade_date is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "暂无市场复盘数据，"
                "请先生成每日市场复盘。"
            ),
        )

    try:
        with hot_stock_kline_request_lock:
            cached_payload = (
                load_hot_stock_kline_cache()
            )

            cache_has_usable_items = (
                cached_payload is not None
                and (
                    int(
                        cached_payload.get(
                            "requested_count",
                            0,
                        )
                    )
                    == 0
                    or int(
                        cached_payload.get(
                            "success_count",
                            0,
                        )
                    )
                    > 0
                )
            )
            cache_is_current = (
                    cached_payload is not None

                    and cached_payload.get(
                "trade_date"
            )
                    == latest_trade_date.isoformat()

                    and int(
                cached_payload.get(
                    "days",
                    0,
                )
            )
                    == days

                    and cached_payload.get(
                "coverage_version"
            )
                    == HOT_KLINE_COVERAGE_VERSION

                    and int(
                cached_payload.get(
                    "sector_limit",
                    0,
                )
            )
                    >= HOT_KLINE_SECTOR_LIMIT

                    and cache_has_usable_items
            )

            if cache_is_current:
                return cached_payload

            return (
                build_hot_stock_kline_payload(
                    database_session=db,
                    trade_date=(
                        latest_trade_date
                    ),
                    days=days,
                )
            )

    except RuntimeError as error:
        raise HTTPException(
            status_code=502,
            detail=str(error),
        ) from error

## 历史成交额趋势接口
@app.get("/api/market-review/history")
def get_market_review_history(
    days: int = Query(
        default=110,
        ge=5,
        le=500,
    ),
    db: Session = Depends(get_db),
):
    """
    返回最近若干个交易日的市场复盘趋势。

    包含：
    1. 两市成交额
    2. 较上一个交易日变化
    3. 5日平均成交额
    4. 10日平均成交额
    5. 涨跌停和连板数量
    """

    review_rows = list(
        db.scalars(
            select(MarketDailyReview)
            .order_by(
                MarketDailyReview
                .trade_date
                .desc()
            )
            .limit(days)
        ).all()
    )

    if not review_rows:
        raise HTTPException(
            status_code=404,
            detail="暂无历史市场复盘数据。",
        )

    # 数据库查询为日期倒序，
    # 图表需要从旧日期到新日期。
    review_rows.reverse()

    turnover_history: list[float] = []
    history_items = []

    for review in review_rows:
        total_turnover_yi = round(
            float(
                review.total_turnover
                or 0.0
            )
            / 100_000_000,
            2,
        )

        turnover_history.append(
            total_turnover_yi
        )

        ma5 = None
        ma10 = None

        if len(turnover_history) >= 5:
            ma5 = round(
                sum(
                    turnover_history[-5:]
                )
                / 5,
                2,
            )

        if len(turnover_history) >= 10:
            ma10 = round(
                sum(
                    turnover_history[-10:]
                )
                / 10,
                2,
            )

        turnover_change_yi = (
            round(
                float(
                    review.turnover_change
                )
                / 100_000_000,
                2,
            )
            if review.turnover_change
            is not None
            else None
        )

        turnover_change_percent = (
            round(
                float(
                    review
                    .turnover_change_percent
                ),
                2,
            )
            if review
            .turnover_change_percent
            is not None
            else None
        )

        if turnover_change_percent is None:
            turnover_status = "暂无比较"
        elif turnover_change_percent >= 3:
            turnover_status = "明显放量"
        elif turnover_change_percent > 0:
            turnover_status = "温和放量"
        elif turnover_change_percent <= -3:
            turnover_status = "明显缩量"
        elif turnover_change_percent < 0:
            turnover_status = "温和缩量"
        else:
            turnover_status = "基本持平"

        history_items.append(
            {
                "trade_date":
                    review.trade_date
                    .isoformat(),

                "total_turnover":
                    review.total_turnover,

                "total_turnover_yi":
                    total_turnover_yi,

                "previous_turnover":
                    review.previous_turnover,

                "previous_turnover_yi": (
                    round(
                        float(
                            review
                            .previous_turnover
                        )
                        / 100_000_000,
                        2,
                    )
                    if review
                    .previous_turnover
                    is not None
                    else None
                ),

                "turnover_change":
                    review.turnover_change,

                "turnover_change_yi":
                    turnover_change_yi,

                "turnover_change_percent":
                    turnover_change_percent,

                "turnover_status":
                    turnover_status,

                "turnover_ma5_yi":
                    ma5,

                "turnover_ma10_yi":
                    ma10,

                "limit_up_count":
                    review.limit_up_count,

                "second_board_count":
                    review.second_board_count,

                "high_board_count":
                    review.high_board_count,

                "limit_down_count":
                    review.limit_down_count,
            }
        )

    latest_item = history_items[-1]

    return {
        "status": "ok",

        "requested_days":
            days,

        "actual_count":
            len(history_items),

        "start_date":
            history_items[0][
                "trade_date"
            ],

        "end_date":
            latest_item[
                "trade_date"
            ],

        "latest_summary": {
            "trade_date":
                latest_item[
                    "trade_date"
                ],

            "total_turnover_yi":
                latest_item[
                    "total_turnover_yi"
                ],

            "turnover_change_yi":
                latest_item[
                    "turnover_change_yi"
                ],

            "turnover_change_percent":
                latest_item[
                    "turnover_change_percent"
                ],

            "turnover_status":
                latest_item[
                    "turnover_status"
                ],

            "turnover_ma5_yi":
                latest_item[
                    "turnover_ma5_yi"
                ],

            "turnover_ma10_yi":
                latest_item[
                    "turnover_ma10_yi"
                ],
        },

        "items":
            history_items,
    }

# 查询指定日期或最新日期的市场复盘。
@app.get("/api/market-review/today")
async def get_today_market_review(
    trade_date: date | None = Query(
        default=None,
        description=(
            "不传时返回最新交易日，"
            "传入YYYY-MM-DD时返回指定日期。"
        ),
    ),
    db: Session = Depends(get_db),
):
    """
    返回数据库中指定日期或最新一日的市场复盘。

    包含：
    1. 两市成交额及较上一个交易日变化
    2. 涨跌停和连板统计
    3. 成交额热点行业TOP3
    4. 每个热点行业按涨跌幅、成交额、
       股东数优先级选出的20只低价股票
    """

    if trade_date is None:
        # 查询数据库中最新的复盘日期。
        latest_trade_date = db.scalar(
            select(
                func.max(
                    MarketDailyReview.trade_date
                )
            )
        )
    else:
        latest_trade_date = trade_date

    if latest_trade_date is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "暂无市场复盘数据，"
                "请先运行市场复盘生成服务。"
            ),
        )

    # 查询最新日期的市场汇总。
    market_review = db.scalar(
        select(MarketDailyReview)
        .where(
            MarketDailyReview.trade_date
            == latest_trade_date
        )
    )

    if market_review is None:
        raise HTTPException(
            status_code=404,
            detail="未找到对应日期的市场复盘记录。",
        )

    # 查询成交额排名前九的热点行业。
    top_sectors = list(
        db.scalars(
            select(SectorDailyReview)
            .where(
                SectorDailyReview.trade_date
                == latest_trade_date
            )
            .order_by(
                SectorDailyReview
                .turnover_rank
                .asc()
            )
            .limit(
                MARKET_TOP_SECTOR_LIMIT
            )
        ).all()
    )

    def format_industry_name(
        industry_name: str,
    ) -> str:
        """
        将 C39计算机制造业
        显示为 C39 计算机制造业。
        """

        if (
            len(industry_name) >= 4
            and industry_name[0].isalpha()
            and industry_name[1:3].isdigit()
        ):
            return (
                f"{industry_name[:3]} "
                f"{industry_name[3:]}"
            )

        return industry_name

    # 格式化涨跌停行业分布并补充股票展示字段。
    def format_limit_sector_items(
        items: list[dict],
    ) -> list[dict]:
        """
        补充行业展示名和股票成交额亿元字段。
        """

        formatted_items = []

        for item in items:
            stocks = []

            for stock in item.get(
                "stocks",
                [],
            ):
                amount_yi = (
                    round(
                        float(
                            stock.get("amount")
                            or 0
                        )
                        / 100_000_000,
                        2,
                    )
                )

                stocks.append(
                    {
                        **stock,
                        "industry":
                            item.get(
                                "industry",
                                "未分类",
                            ),
                        "industry_display":
                            format_industry_name(
                                item.get(
                                    "industry",
                                    "未分类",
                                )
                            ),
                        "amount_yi":
                            amount_yi,
                    }
                )

            formatted_items.append(
                {
                    **item,
                    "industry_display":
                        format_industry_name(
                            item.get(
                                "industry",
                                "未分类",
                            )
                        ),
                    "stocks":
                        stocks,
                }
            )

        return formatted_items

    limit_up_sector_items = (
        format_limit_sector_items(
            build_limit_sector_details(
                database_session=db,
                trade_date=latest_trade_date,
                direction="up",
                sector_limit=(
                    LIMIT_DISTRIBUTION_SECTOR_LIMIT
                ),
                stock_limit=(
                    LIMIT_DISTRIBUTION_STOCK_LIMIT_PER_SECTOR
                ),
            )
        )
    )

    limit_down_sector_items = (
        format_limit_sector_items(
            build_limit_sector_details(
                database_session=db,
                trade_date=latest_trade_date,
                direction="down",
                sector_limit=(
                    LIMIT_DISTRIBUTION_SECTOR_LIMIT
                ),
                stock_limit=(
                    LIMIT_DISTRIBUTION_STOCK_LIMIT_PER_SECTOR
                ),
            )
        )
    )

    # 组装成交额热点行业TOP9。
    # 按三级优先级返回20只价格不高于50元的股票。
    ranked_stocks_by_sector = (
        select_ranked_hot_stocks_by_sector(
            database_session=db,
            trade_date=latest_trade_date,
            sector_limit=(
                MARKET_TOP_SECTOR_LIMIT
            ),
            stock_limit=(
                MARKET_TOP_STOCK_LIMIT_PER_SECTOR
            ),
        )
    )
    sector_items = []

    for sector_rank, sector in enumerate(
        top_sectors,
        start=1,
    ):
        ranked_sector_stocks = (
            ranked_stocks_by_sector.get(
                sector.industry,
                [],
            )
        )

        top_stock_items = []

        for stock_rank, ranked_stock in enumerate(
            ranked_sector_stocks,
            start=1,
        ):
            stock = ranked_stock["stock"]

            top_stock_items.append(
                {
                    "rank":
                        stock_rank,

                    "change_rank":
                        ranked_stock[
                            "change_rank"
                        ],

                    "amount_rank":
                        ranked_stock[
                            "amount_rank"
                        ],

                    "shareholder_rank":
                        ranked_stock[
                            "shareholder_rank"
                        ],

                    "code":
                        stock.code,

                    "name":
                        stock.name,

                    "industry":
                        stock.industry,

                    "industry_display":
                        format_industry_name(
                            stock.industry
                        ),

                    "latest_price":
                        stock.latest_price,

                    "change_percent":
                        stock.change_percent,

                    "total_market_value":
                        stock.total_market_value,

                    "amount":
                        stock.amount,

                    "turnover_rate":
                        stock.turnover_rate,

                    "volume_ratio":
                        stock.volume_ratio,

                    "shareholder_count":
                        stock.shareholder_count,

                    "estimated_control_rate":
                        stock.estimated_control_rate,

                    "main_net_inflow":
                        stock.main_net_inflow,

                    "limit_up_count_10d":
                        stock.limit_up_count_10d,

                    "limit_streak":
                        stock.limit_streak,

                    "is_limit_up":
                        bool(
                            stock.is_limit_up
                        ),

                    "is_limit_down":
                        bool(
                            stock.is_limit_down
                        ),

                    "limit_reason":
                        stock.limit_reason,

                    "updated_at": (
                        stock.updated_at.isoformat(
                            sep=" ",
                            timespec="seconds",
                        )
                        if stock.updated_at
                        else None
                    ),
                }
            )

        sector_items.append(
            {
                "rank":
                    sector_rank,

                "industry":
                    sector.industry,

                "industry_display":
                    format_industry_name(
                        sector.industry
                    ),

                "turnover":
                    sector.turnover,

                "turnover_yi": (
                    round(
                        float(
                            sector.turnover
                            or 0
                        )
                        / 100_000_000,
                        2,
                    )
                ),

                "turnover_share":
                    sector.turnover_share,

                "limit_up_count":
                    sector.limit_up_count,

                "limit_down_count":
                    sector.limit_down_count,

                "stock_count":
                    len(top_stock_items),

                "top_stocks":
                    top_stock_items,
            }
        )

    return {
        "status": "ok",

        "trade_date":
            latest_trade_date.isoformat(),

        "market_summary": {
            "total_turnover":
                market_review.total_turnover,

            "total_turnover_yi":
                round(
                    market_review.total_turnover
                    / 100_000_000,
                    2,
                ),

            "previous_turnover":
                market_review.previous_turnover,

            "previous_turnover_yi": (
                round(
                    market_review.previous_turnover
                    / 100_000_000,
                    2,
                )
                if market_review.previous_turnover
                is not None
                else None
            ),

            "turnover_change":
                market_review.turnover_change,

            "turnover_change_yi": (
                round(
                    market_review.turnover_change
                    / 100_000_000,
                    2,
                )
                if market_review.turnover_change
                is not None
                else None
            ),

            "turnover_change_percent":
                market_review
                .turnover_change_percent,

            "limit_up_count":
                market_review.limit_up_count,

            "second_board_count":
                market_review
                .second_board_count,

            "high_board_count":
                market_review.high_board_count,

            "limit_down_count":
                market_review.limit_down_count,

            "updated_at": (
                market_review
                .updated_at
                .isoformat(
                    sep=" ",
                    timespec="seconds",
                )
                if market_review.updated_at
                else None
            ),

            "ai_turnover_reason":
                market_review.ai_turnover_reason,

            "ai_analysis_model":
                market_review.ai_analysis_model,

            "ai_analysis_status":
                market_review.ai_analysis_status,

            "ai_analysis_generated_at": (
                market_review
                .ai_analysis_generated_at
                .isoformat(
                    sep=" ",
                    timespec="seconds",
                )
                if (
                    market_review
                    .ai_analysis_generated_at
                )
                else None
            ),
        },

        "limit_distribution": {
            "limit_up_sectors":
                limit_up_sector_items,

            "limit_down_sectors":
                limit_down_sector_items,
        },

        "hot_stock_selection": {
            "version":
                HOT_STOCK_SELECTION_VERSION,
            "ranking_metrics": [
                "change_percent",
                "amount",
                "shareholder_count",
            ],
            "ranking_method":
                "涨跌幅降序 > 成交额降序 > 股东数降序",
            "price_filter":
                f"latest_price <= "
                f"{HOT_STOCK_MAX_PRICE:.2f}",
            "stock_limit_per_sector":
                MARKET_TOP_STOCK_LIMIT_PER_SECTOR,
        },

        "top_sectors":
            sector_items,
    }

## DeepSeek市场复盘分析接口
# 触发最新交易日的 DeepSeek 市场复盘分析。
@app.post("/api/market-review/ai-analysis")
def run_market_review_ai_analysis(
    scope: str = Query(
        default="all",
        description=(
            "turnover、hot_limit或all"
        ),
    ),
    force_refresh: bool = Query(
        default=True,
        description=(
            "是否忽略已有AI分析并重新联网分析"
        ),
    ),
    hot_limit_force_refresh: bool = Query(
        default=False,
        description=(
            "是否忽略已有涨停逻辑并重新分析"
        ),
    ),
    db: Session = Depends(get_db),
):
    """
    触发最新交易日的 DeepSeek 复盘分析。
    """

    if scope not in {
        "turnover",
        "hot_limit",
        "all",
    }:
        raise HTTPException(
            status_code=400,
            detail=(
                "scope只支持turnover、"
                "hot_limit或all。"
            ),
        )

    latest_trade_date = db.scalar(
        select(
            func.max(
                MarketDailyReview.trade_date
            )
        )
    )

    if latest_trade_date is None:
        raise HTTPException(
            status_code=404,
            detail="暂无市场复盘数据。",
        )

    result = {
        "status": "ok",
        "trade_date":
            latest_trade_date.isoformat(),
    }

    try:
        if scope in {
            "turnover",
            "all",
        }:
            result["turnover"] = (
                analyze_market_turnover(
                    database_session=db,
                    trade_date=latest_trade_date,
                    force_refresh=force_refresh,
                )
            )

        if scope in {
            "hot_limit",
            "all",
        }:
            result["hot_limit"] = (
                analyze_hot_sector_limit_reasons(
                    database_session=db,
                    trade_date=latest_trade_date,
                    force_refresh=(
                        hot_limit_force_refresh
                    ),
                )
            )

    except RuntimeError as error:
        raise HTTPException(
            status_code=502,
            detail=str(error),
        ) from error

    return result

## 添加推荐等级分布接口
@app.get("/api/stocks/recommendation-distribution")
async def get_stock_recommendation_distribution(
    db: Session = Depends(get_db),
):
    """
    统计数据库中各推荐等级的股票数量。

    推荐等级来自 StockLab 第一版规则模型，
    仅用于数据分析和功能展示。
    """

    distribution_statement = (
        select(
            Stock.recommendation,
            func.count(Stock.code).label(
                "stock_count"
            ),
        )
        .group_by(
            Stock.recommendation
        )
    )

    distribution_rows = db.execute(
        distribution_statement
    ).all()

    count_by_level = {
        (
            recommendation
            or "待分析"
        ): stock_count
        for recommendation, stock_count
        in distribution_rows
    }

    total_stock_count = (
        db.scalar(
            select(func.count())
            .select_from(Stock)
        )
        or 0
    )

    level_definitions = [
        {
            "name": "强烈推荐",
            "description":
                "综合评分80分及以上",
        },
        {
            "name": "推荐",
            "description":
                "综合评分65至79.99分",
        },
        {
            "name": "观察",
            "description":
                "综合评分45至64.99分",
        },
        {
            "name": "暂缓",
            "description":
                "综合评分低于45分",
        },
    ]

    items = []

    for level_definition in level_definitions:
        level_name = level_definition[
            "name"
        ]

        stock_count = count_by_level.get(
            level_name,
            0,
        )

        percentage = (
            round(
                stock_count
                / total_stock_count
                * 100,
                2,
            )
            if total_stock_count
            else 0
        )

        items.append(
            {
                "name": level_name,
                "value": stock_count,
                "percentage": percentage,
                "description":
                    level_definition[
                        "description"
                    ],
            }
        )

    analyzed_total = sum(
        item["value"]
        for item in items
    )

    pending_count = max(
        total_stock_count
        - analyzed_total,
        0,
    )

    return {
        "status": "ok",
        "total_stock_count":
            total_stock_count,
        "analyzed_total":
            analyzed_total,
        "pending_count":
            pending_count,
        "items": items,
    }

## 新增真实成本排名接口
@app.get("/api/stocks/cost-ranking")
async def get_stock_cost_ranking(
    limit: int = Query(
        default=15,
        ge=5,
        le=30,
    ),
    db: Session = Depends(get_db),
):
    """
    查询购买100股成本最高的股票。

    默认返回前15名，
    最少5名，最多30名。
    """

    ranking_statement = (
        select(Stock)
        .where(
            Stock.cost_100.is_not(None),
            Stock.cost_100 > 0,
        )
        .order_by(
            Stock.cost_100.desc(),
            Stock.code.asc(),
        )
        .limit(limit)
    )

    ranking_stocks = (
        db.scalars(
            ranking_statement
        )
        .all()
    )

    eligible_total = (
        db.scalar(
            select(func.count())
            .select_from(Stock)
            .where(
                Stock.cost_100.is_not(None),
                Stock.cost_100 > 0,
            )
        )
        or 0
    )

    items = [
        {
            "rank": rank,
            "code": stock.code,
            "name": stock.name,
            "industry": stock.industry,
            "exchange": stock.exchange,
            "price": stock.latest_price,
            "change_percent":
                stock.change_percent,
            "cost": stock.cost_100,
            "benefit_value":
                stock.benefit_value,
        }
        for rank, stock in enumerate(
            ranking_stocks,
            start=1,
        )
    ]

    return {
        "status": "ok",
        "eligible_total": eligible_total,
        "count": len(items),
        "limit": limit,
        "items": items,
    }

## 新增真实成本区间接口
@app.get("/api/stocks/cost-distribution")
async def get_stock_cost_distribution(
    db: Session = Depends(get_db),
):
    """
    根据购买100股所需成本，
    统计沪深股票的成本区间分布。
    """

    cost_range_expression = case(
        (
            Stock.cost_100 < 500,
            "500元以下",
        ),
        (
            Stock.cost_100 < 1000,
            "500-1000元",
        ),
        (
            Stock.cost_100 < 2000,
            "1000-2000元",
        ),
        (
            Stock.cost_100 < 3000,
            "2000-3000元",
        ),
        else_="3000元以上",
    ).label("cost_range")

    distribution_statement = (
        select(
            cost_range_expression,
            func.count(Stock.code).label(
                "stock_count"
            ),
        )
        .where(
            Stock.cost_100.is_not(None),
            Stock.cost_100 > 0,
        )
        .group_by(
            cost_range_expression
        )
    )

    distribution_rows = db.execute(
        distribution_statement
    ).all()

    count_by_range = {
        cost_range: stock_count
        for cost_range, stock_count
        in distribution_rows
    }

    total_stock_count = (
        db.scalar(
            select(func.count())
            .select_from(Stock)
            .where(
                Stock.cost_100.is_not(None),
                Stock.cost_100 > 0,
            )
        )
        or 0
    )

    range_definitions = [
        {
            "key": "under_500",
            "label": "500元以下",
            "minimum": 0,
            "maximum": 500,
        },
        {
            "key": "500_to_1000",
            "label": "500-1000元",
            "minimum": 500,
            "maximum": 1000,
        },
        {
            "key": "1000_to_2000",
            "label": "1000-2000元",
            "minimum": 1000,
            "maximum": 2000,
        },
        {
            "key": "2000_to_3000",
            "label": "2000-3000元",
            "minimum": 2000,
            "maximum": 3000,
        },
        {
            "key": "over_3000",
            "label": "3000元以上",
            "minimum": 3000,
            "maximum": None,
        },
    ]

    items = []

    for range_definition in range_definitions:
        label = range_definition["label"]

        stock_count = count_by_range.get(
            label,
            0,
        )

        percentage = (
            round(
                stock_count
                / total_stock_count
                * 100,
                2,
            )
            if total_stock_count
            else 0
        )

        items.append(
            {
                **range_definition,
                "value": stock_count,
                "percentage": percentage,
            }
        )

    return {
        "status": "ok",
        "total_stock_count": total_stock_count,
        "items": items,
    }

## 新增行业分布接口
@app.get("/api/stocks/industry-distribution")
async def get_stock_industry_distribution(
    limit: int = Query(
        default=10,
        ge=5,
        le=30,
    ),
    db: Session = Depends(get_db),
):
    """
    统计数据库中股票数量最多的行业。

    limit：
    控制返回前多少个行业，
    默认返回前10个。
    """

    stock_count_column = (
        func.count(Stock.code)
        .label("stock_count")
    )

    industry_statement = (
        select(
            Stock.industry,
            stock_count_column,
        )
        .where(
            Stock.industry.is_not(None),
            Stock.industry != "",
            Stock.industry != "未分类",
        )
        .group_by(
            Stock.industry
        )
        .order_by(
            stock_count_column.desc(),
            Stock.industry.asc(),
        )
        .limit(limit)
    )

    industry_rows = db.execute(
        industry_statement
    ).all()

    total_stock_count = (
        db.scalar(
            select(func.count())
            .select_from(Stock)
        )
        or 0
    )

    items = []

    for industry_name, stock_count in industry_rows:
        percentage = (
            round(
                stock_count
                / total_stock_count
                * 100,
                2,
            )
            if total_stock_count
            else 0
        )

        display_name = industry_name

        # 将 A01农业 显示为 A01 农业。
        if (
            len(industry_name) >= 4
            and industry_name[0].isalpha()
            and industry_name[1:3].isdigit()
        ):
            display_name = (
                f"{industry_name[:3]} "
                f"{industry_name[3:]}"
            )

        items.append(
            {
                "name": industry_name,
                "display_name": display_name,
                "value": stock_count,
                "percentage": percentage,
            }
        )

    return {
        "status": "ok",
        "total_stock_count": total_stock_count,
        "industry_count": len(items),
        "items": items,
    }


@app.get("/api/stocks/industries")
async def get_stock_industries(
    db: Session = Depends(get_db),
):
    """
    从数据库读取全部行业及每个行业的股票数量。
    """

    industry_statement = (
        select(
            Stock.industry,
            func.count(Stock.code).label(
                "stock_count"
            ),
        )
        .where(
            Stock.industry.is_not(None),
            Stock.industry != "",
            Stock.industry != "未分类",
        )
        .group_by(
            Stock.industry
        )
        .order_by(
            Stock.industry.asc()
        )
    )

    industry_rows = db.execute(
        industry_statement
    ).all()

    items = [
        {
            "name": industry_name,
            "count": stock_count,
        }
        for industry_name, stock_count
        in industry_rows
    ]

    return {
        "status": "ok",
        "total": len(items),
        "items": items,
    }


@app.get("/api/stocks")
async def get_stocks(
    keyword: str = Query(default=""),
    industry: str = Query(default="全部"),
    recommendation: str = Query(default="全部"),
    sort_by: str = Query(default="cost_100"),
    sort_order: str = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=5, le=50),
    db: Session = Depends(get_db),
):
    """
    从 SQLite 数据库读取沪深股票。

    支持：
    1. 股票名称和代码搜索
    2. 行业筛选
    3. 推荐等级筛选
    4. 字段排序
    5. 分页查询
    """

    # 保存所有查询条件。
    filters = []

    # 清理搜索词两侧的空格。
    clean_keyword = keyword.strip()

    # 按股票代码或名称模糊搜索。
    if clean_keyword:
        filters.append(
            or_(
                Stock.code.contains(
                    clean_keyword
                ),
                Stock.name.contains(
                    clean_keyword
                ),
            )
        )

    # 按行业筛选。
    if industry != "全部":
        filters.append(
            Stock.industry == industry
        )

    # 按推荐等级筛选。
    if recommendation != "全部":
        filters.append(
            Stock.recommendation
            == recommendation
        )

    # 统计筛选后的股票总数量。
    count_statement = (
        select(func.count())
        .select_from(Stock)
    )

    if filters:
        count_statement = (
            count_statement.where(
                *filters
            )
        )

    total = (
        db.scalar(count_statement)
        or 0
    )

    # 允许前端排序的字段。
    sort_column_map = {
        "code": Stock.code,
        "name": Stock.name,
        "price": Stock.latest_price,
        "change_percent":
            Stock.change_percent,
        "cost_100": Stock.cost_100,
        "benefit_value":
            Stock.benefit_value,
    }

    # 如果传入了非法字段，
    # 默认按100股成本排序。
    sort_column = sort_column_map.get(
        sort_by,
        Stock.cost_100,
    )

    if sort_by not in sort_column_map:
        sort_by = "cost_100"

    # 排序方式只允许 asc 和 desc。
    if sort_order not in {
        "asc",
        "desc",
    }:
        sort_order = "desc"

    if sort_order == "asc":
        order_expression = (
            sort_column.asc()
        )
    else:
        order_expression = (
            sort_column.desc()
        )

    # 计算总页数。
    total_pages = max(
        1,
        (
            total
            + page_size
            - 1
        )
        // page_size,
    )

    # 页码超过最后一页时，
    # 自动回到最后一页。
    if page > total_pages:
        page = total_pages

    offset_value = (
        page - 1
    ) * page_size

    # 构建股票查询。
    stock_statement = select(Stock)

    if filters:
        stock_statement = (
            stock_statement.where(
                *filters
            )
        )

    stock_statement = (
        stock_statement
        .order_by(
            order_expression,
            Stock.code.asc(),
        )
        .offset(offset_value)
        .limit(page_size)
    )

    stocks = (
        db.scalars(stock_statement)
        .all()
    )

    # 转换为前端当前使用的数据格式。
    items = [
        {
            "code": stock.code,
            "name": stock.name,
            "industry": stock.industry,
            "price": stock.latest_price,
            "change_percent":
                stock.change_percent,
            "cost_100": stock.cost_100,
            "benefit_value":
                stock.benefit_value,
            "recommendation":
                stock.recommendation,
            "exchange": stock.exchange,
            "volume": stock.volume,
            "amount": stock.amount,
            "turnover_rate":
                stock.turnover_rate,
            "volume_ratio":
                stock.volume_ratio,
            "pe_dynamic":
                stock.pe_dynamic,
            "pb_ratio":
                stock.pb_ratio,
            "total_market_value":
                stock.total_market_value,
            "circulating_market_value":
                stock.circulating_market_value,
            "updated_at": (
                stock.updated_at.isoformat(
                    sep=" ",
                    timespec="seconds",
                )
                if stock.updated_at
                else None
            ),
        }
        for stock in stocks
    ]

    return {
        "status": "ok",
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "sort_by": sort_by,
        "sort_order": sort_order,
        "items": items,
    }

## 今日市场复盘股票明细接口
@app.get(
    "/api/market-review/stocks"
)
def get_market_review_stocks(
    category: str = Query(
        ...,
        description=(
            "limit_up、second_board、"
            "high_board、limit_down"
        ),
    ),
    db: Session = Depends(get_db),
):
    """
    返回最新交易日的涨跌停及连板股票明细。
    """

    category_title = (
        MARKET_REVIEW_STOCK_CATEGORY_TITLES
        .get(category)
    )

    if category_title is None:
        raise HTTPException(
            status_code=400,
            detail=(
                "不支持的股票分类。"
                "可选值：limit_up、"
                "second_board、"
                "high_board、limit_down。"
            ),
        )

    latest_trade_date = db.scalar(
        select(
            func.max(
                MarketDailyReview.trade_date
            )
        )
    )

    if latest_trade_date is None:
        raise HTTPException(
            status_code=404,
            detail="暂无市场复盘数据。",
        )

    # 过滤ST、*ST、S*ST股票。
    normalized_name = func.upper(
        func.trim(
            func.coalesce(
                StockDailyReview.name,
                "",
            )
        )
    )

    non_st_condition = ~or_(
        StockDailyReview.is_st.is_(
            True
        ),
        normalized_name.like(
            "ST%"
        ),
        normalized_name.like(
            "*ST%"
        ),
        normalized_name.like(
            "S*ST%"
        ),
    )

    query_conditions = [
        StockDailyReview.trade_date
        == latest_trade_date,

        non_st_condition,
    ]

    if category == "limit_up":
        query_conditions.append(
            StockDailyReview
            .is_limit_up
            .is_(True)
        )

        order_expressions = (
            StockDailyReview
            .limit_streak
            .desc(),

            StockDailyReview
            .change_percent
            .desc(),

            StockDailyReview
            .amount
            .desc(),
        )

    elif category == "second_board":
        query_conditions.extend(
            [
                StockDailyReview
                .is_limit_up
                .is_(True),

                StockDailyReview
                .limit_streak
                == 2,
            ]
        )

        order_expressions = (
            StockDailyReview
            .amount
            .desc(),

            StockDailyReview
            .change_percent
            .desc(),
        )

    elif category == "high_board":
        query_conditions.extend(
            [
                StockDailyReview
                .is_limit_up
                .is_(True),

                StockDailyReview
                .limit_streak
                >= 3,
            ]
        )

        order_expressions = (
            StockDailyReview
            .limit_streak
            .desc(),

            StockDailyReview
            .amount
            .desc(),
        )

    else:
        query_conditions.append(
            StockDailyReview
            .is_limit_down
            .is_(True)
        )

        order_expressions = (
            StockDailyReview
            .change_percent
            .asc(),

            StockDailyReview
            .amount
            .desc(),
        )

    statement = (
        select(
            StockDailyReview,
            Stock,
        )
        .join(
            Stock,
            Stock.code
            == StockDailyReview.code,
            isouter=True,
        )
        .where(
            *query_conditions
        )
        .order_by(
            *order_expressions
        )
    )

    result_rows = list(
        db.execute(
            statement
        ).all()
    )

    enrich_company_profiles_for_market_rows(
        database_session=db,
        result_rows=result_rows,
    )

    stock_items = []

    for (
        review,
        company_stock,
    ) in result_rows:
        company_profile = (
            build_company_profile_payload(
                company_stock
            )
        )

        amount_yi = (
            round(
                float(
                    review.amount
                    or 0
                )
                / 100_000_000,
                2,
            )
        )

        stock_items.append(
            {
                "code":
                    review.code,

                "name":
                    review.name,

                "industry":
                    review.industry,

                "main_business":
                    company_profile[
                        "main_business"
                    ],

                "main_products":
                    company_profile[
                        "main_products"
                    ],

                "change_percent":
                    review.change_percent,

                "latest_price":
                    review.latest_price,

                "amount":
                    review.amount,

                "amount_yi":
                    amount_yi,

                "limit_streak":
                    review.limit_streak,

                "limit_up_count_10d":
                    review.limit_up_count_10d,

                "is_limit_up":
                    bool(
                        review.is_limit_up
                    ),

                "is_limit_down":
                    bool(
                        review.is_limit_down
                    ),

                "limit_reason":
                    review.limit_reason,

                "updated_at": (
                    review.updated_at
                    .isoformat(
                        sep=" ",
                        timespec="seconds",
                    )
                    if review.updated_at
                    else None
                ),
            }
        )

    return {
        "status": "ok",

        "trade_date":
            latest_trade_date
            .isoformat(),

        "category":
            category,

        "title":
            category_title,

        "count":
            len(stock_items),

        "stocks":
            stock_items,
    }
