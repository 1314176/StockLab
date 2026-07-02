# -*- Coding = utf-8 -*-
# @Time: 2026/6/22 18:14
# @Author: MrWu
# @File: hot_stock_kline_service.py
# @Software: PyCharm


## K线服务模块

# Python 标准库
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

# 第三方库
import akshare as ak
from sqlalchemy import select
from sqlalchemy.orm import Session

# 项目内部模块
from app.database import SessionLocal
from app.models import (
    MarketDailyReview,
    StockDailyBar,
)
from app.services.hot_stock_selection_service import (
    HOT_STOCK_DISPLAY_LIMIT_PER_SECTOR,
    HOT_STOCK_SECTOR_LIMIT,
    HOT_STOCK_SELECTION_VERSION,
    select_ranked_hot_stocks_by_sector,
)

## 添加数量配置
# K线缓存覆盖的热点行业数量。
HOT_KLINE_SECTOR_LIMIT = (
    HOT_STOCK_SECTOR_LIMIT
)

# 每个热点行业缓存的股票数量。
HOT_KLINE_STOCK_LIMIT_PER_SECTOR = (
    HOT_STOCK_DISPLAY_LIMIT_PER_SECTOR
)

# 优先级排序与本地日线回退版K线缓存标识。
HOT_KLINE_COVERAGE_VERSION = (
    f"{HOT_STOCK_SELECTION_VERSION}"
    "_kline_local_v1"
)

# StockLab 项目根目录。
PROJECT_ROOT = (
    Path(__file__)
    .resolve()
    .parents[2]
)

# 热点股票K线本地缓存文件。
HOT_STOCK_KLINE_CACHE_FILE = (
    PROJECT_ROOT
    / "data"
    / "hot_stock_klines.json"
)

# 添加保存和读取缓存函数
def save_hot_stock_kline_cache(
    payload: dict[str, Any],
) -> None:
    """
    将热点股票K线保存到本地JSON文件。
    """

    HOT_STOCK_KLINE_CACHE_FILE.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_file = (
        HOT_STOCK_KLINE_CACHE_FILE
        .with_suffix(".tmp")
    )

    temporary_file.write_text(
        json.dumps(
            payload,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    temporary_file.replace(
        HOT_STOCK_KLINE_CACHE_FILE
    )


def load_hot_stock_kline_cache(
) -> dict[str, Any] | None:
    """
    读取本地热点股票K线缓存。
    """

    if not (
        HOT_STOCK_KLINE_CACHE_FILE
        .exists()
    ):
        return None

    try:
        content = (
            HOT_STOCK_KLINE_CACHE_FILE
            .read_text(
                encoding="utf-8"
            )
        )

        payload = json.loads(
            content
        )

        if not isinstance(
            payload,
            dict,
        ):
            return None

        return payload

    except (
        OSError,
        json.JSONDecodeError,
    ):
        return None

# 将东方财富返回值安全转换为浮点数。
def safe_float(
    value: Any,
) -> float | None:
    """
    将东方财富返回的字符串安全转换为浮点数。
    """

    if value is None:
        return None

    clean_value = str(
        value
    ).strip()

    if not clean_value:
        return None

    try:
        return float(
            clean_value
        )
    except (
        TypeError,
        ValueError,
    ):
        return None


# 查询与热点行业页面一致的优先级排序股票。
def collect_hot_stocks(
    database_session: Session,
    trade_date: date,
    sector_limit: int = HOT_KLINE_SECTOR_LIMIT,
    stock_limit: int = HOT_KLINE_STOCK_LIMIT_PER_SECTOR,
) -> list[dict[str, str]]:
    """
    查询热点行业中不高于50元的优先级排序股票。

    默认：
    前9个成交额热点行业，
    每个行业优先级排序前20只股票。
    """

    ranked_stocks_by_sector = (
        select_ranked_hot_stocks_by_sector(
            database_session=database_session,
            trade_date=trade_date,
            sector_limit=sector_limit,
            stock_limit=stock_limit,
        )
    )
    hot_stocks: list[
        dict[str, str]
    ] = []
    seen_codes: set[str] = set()

    for ranked_stocks in (
        ranked_stocks_by_sector.values()
    ):
        for ranked_stock in ranked_stocks:
            stock = ranked_stock["stock"]

            if stock.code in seen_codes:
                continue

            seen_codes.add(
                stock.code
            )

            hot_stocks.append(
                {
                    "code": stock.code,
                    "name": stock.name,
                    "industry":
                        stock.industry,
                }
            )

    return hot_stocks


# 从本地东方财富历史日线构建单只股票的K线数据。
def query_local_stock_kline(
    database_session: Session,
    stock_code: str,
    stock_name: str,
    industry: str,
    end_date: date,
    days: int,
) -> dict[str, Any]:
    """从本地东方财富历史日线构建单只股票的K线数据。"""

    bars = list(
        database_session.scalars(
            select(StockDailyBar)
            .where(
                StockDailyBar.code
                == stock_code,
                StockDailyBar.trade_date
                <= end_date,
                StockDailyBar.open_price
                .is_not(None),
                StockDailyBar.close_price
                .is_not(None),
                StockDailyBar.low_price
                .is_not(None),
                StockDailyBar.high_price
                .is_not(None),
            )
            .order_by(
                StockDailyBar.trade_date
                .desc()
            )
            .limit(days)
        ).all()
    )

    if not bars:
        raise RuntimeError(
            f"{stock_code} {stock_name} "
            "本地暂无K线数据。"
        )

    bars.reverse()

    return {
        "code":
            stock_code,

        "name":
            stock_name,

        "industry":
            industry,

        "count":
            len(bars),

        "dates": [
            bar.trade_date.isoformat()
            for bar in bars
        ],

        "values": [
            [
                bar.open_price,
                bar.close_price,
                bar.low_price,
                bar.high_price,
            ]
            for bar in bars
        ],

        "volumes": [
            bar.volume or 0.0
            for bar in bars
        ],

        "amounts": [
            bar.amount or 0.0
            for bar in bars
        ],

        "amounts_yi": [
            round(
                float(
                    bar.amount
                    or 0
                )
                / 100_000_000,
                2,
            )
            for bar in bars
        ],
    }


# 从东方财富接口查询单只股票的K线和成交额数据。
def query_single_stock_kline(
    stock_code: str,
    stock_name: str,
    industry: str,
    end_date: date,
    days: int,
) -> dict[str, Any]:
    """
    查询单只股票的历史日K线。

    返回格式满足ECharts蜡烛图要求：
    [开盘价, 收盘价, 最低价, 最高价]
    """

    start_date = (
        end_date
        - timedelta(
            days=max(
                days * 4,
                90,
            )
        )
    )

    frame = ak.stock_zh_a_hist(
        symbol=stock_code,
        period="daily",
        start_date=(
            start_date.strftime(
                "%Y%m%d"
            )
        ),
        end_date=(
            end_date.strftime(
                "%Y%m%d"
            )
        ),
        adjust="",
        timeout=20,
    )

    if frame is None or frame.empty:
        raise RuntimeError(
            f"{stock_code} {stock_name} "
            "东方财富未返回K线数据。"
        )

    bars: list[
        dict[str, Any]
    ] = []

    for _, row in frame.iterrows():
        open_price = safe_float(
            row.get("开盘")
        )

        close_price = safe_float(
            row.get("收盘")
        )

        low_price = safe_float(
            row.get("最低")
        )

        high_price = safe_float(
            row.get("最高")
        )

        volume = safe_float(
            row.get("成交量")
        )

        amount = safe_float(
            row.get("成交额")
        )

        if (
            open_price is None
            or close_price is None
            or low_price is None
            or high_price is None
        ):
            continue

        bars.append(
            {
                "date":
                    (
                        row.get("日期")
                        .strftime(
                            "%Y-%m-%d"
                        )
                        if hasattr(
                            row.get("日期"),
                            "strftime",
                        )
                        else str(
                            row.get(
                                "日期",
                                "",
                            )
                        )[:10]
                    ),

                "value": [
                    open_price,
                    close_price,
                    low_price,
                    high_price,
                ],

                "volume":
                    volume or 0.0,

                "amount":
                    amount or 0.0,
            }
        )

    bars.sort(
        key=lambda item:
            item["date"]
    )

    recent_bars = bars[
        -days:
    ]

    return {
        "code":
            stock_code,

        "name":
            stock_name,

        "industry":
            industry,

        "count":
            len(recent_bars),

        "dates": [
            item["date"]
            for item in recent_bars
        ],

        "values": [
            item["value"]
            for item in recent_bars
        ],

        "volumes": [
            item["volume"]
            for item in recent_bars
        ],

        "amounts": [
            item["amount"]
            for item in recent_bars
        ],

        "amounts_yi": [
            round(
                float(
                    item["amount"]
                    or 0
                )
                / 100_000_000,
                2,
            )
            for item in recent_bars
        ],
    }


# 构建热点股票K线和成交额缓存载荷。
def build_hot_stock_kline_payload(
    database_session: Session,
    trade_date: date,
    days: int = 20,
) -> dict[str, Any]:
    """
    批量获取热点行业股票K线。

    优先复用本地已同步的东方财富日线，
    本地无数据时再请求东方财富接口。
    """

    hot_stocks = collect_hot_stocks(
        database_session=(
            database_session
        ),
        trade_date=trade_date,
    )

    if not hot_stocks:
        empty_payload = {
            "status": "ok",

            "trade_date":
                trade_date.isoformat(),

            "days":
                days,

            "coverage_version":
                HOT_KLINE_COVERAGE_VERSION,

            "sector_limit":
                HOT_KLINE_SECTOR_LIMIT,

            "stock_limit_per_sector":
                HOT_KLINE_STOCK_LIMIT_PER_SECTOR,

            "requested_count":
                0,

            "success_count":
                0,

            "failed_count":
                0,

            "items":
                {},

            "failed_items":
                [],
        }

        save_hot_stock_kline_cache(
            empty_payload
        )

        return empty_payload


    items: dict[
        str,
        dict[str, Any]
    ] = {}

    failed_items: list[
        dict[str, str]
    ] = []

    total_count = len(
        hot_stocks
    )

    for index, stock in enumerate(
        hot_stocks,
        start=1,
    ):
        try:
            try:
                kline_data = (
                    query_local_stock_kline(
                        database_session=(
                            database_session
                        ),
                        stock_code=(
                            stock["code"]
                        ),
                        stock_name=(
                            stock["name"]
                        ),
                        industry=(
                            stock["industry"]
                        ),
                        end_date=trade_date,
                        days=days,
                    )
                )
            except RuntimeError:
                kline_data = (
                    query_single_stock_kline(
                        stock_code=(
                            stock["code"]
                        ),
                        stock_name=(
                            stock["name"]
                        ),
                        industry=(
                            stock["industry"]
                        ),
                        end_date=trade_date,
                        days=days,
                    )
                )

            items[
                stock["code"]
            ] = kline_data

        except Exception as error:
            failed_items.append(
                {
                    "code":
                        stock["code"],

                    "name":
                        stock["name"],

                    "message":
                        str(error),
                }
            )

        if (
            index % 5 == 0
            or index == total_count
        ):
            print(
                "热点股票K线进度："
                f"{index}"
                f"/{total_count}"
            )

    payload = {
        "status": "ok",

        "trade_date":
            trade_date.isoformat(),

        "days":
            days,

        "coverage_version":
            HOT_KLINE_COVERAGE_VERSION,

        "sector_limit":
            HOT_KLINE_SECTOR_LIMIT,

        "stock_limit_per_sector":
            HOT_KLINE_STOCK_LIMIT_PER_SECTOR,

        "requested_count":
            total_count,

        "success_count":
            len(items),

        "failed_count":
            len(failed_items),

        "items":
            items,

        "failed_items":
            failed_items,
    }

    save_hot_stock_kline_cache(
        payload
    )

    print(
        "K线缓存已保存：",
        HOT_STOCK_KLINE_CACHE_FILE,
    )

    return payload

# 让查询结果写入缓存


if __name__ == "__main__":
    database_session = (
        SessionLocal()
    )

    try:
        latest_trade_date = (
            database_session.scalar(
                select(
                    MarketDailyReview
                    .trade_date
                )
                .order_by(
                    MarketDailyReview
                    .trade_date
                    .desc()
                )
                .limit(1)
            )
        )

        if latest_trade_date is None:
            raise RuntimeError(
                "数据库中没有市场复盘数据。"
            )

        result = (
            build_hot_stock_kline_payload(
                database_session=(
                    database_session
                ),
                trade_date=(
                    latest_trade_date
                ),
                days=20,
            )
        )

        print()
        print(
            "热点股票K线处理完成。"
        )

        print(
            "复盘日期：",
            result["trade_date"],
        )

        print(
            "请求股票数量：",
            result[
                "requested_count"
            ],
        )

        print(
            "成功数量：",
            result[
                "success_count"
            ],
        )

        print(
            "失败数量：",
            result[
                "failed_count"
            ],
        )

        print()
        print("前3只股票结果：")

        for code, item in list(
            result["items"].items()
        )[:3]:
            print(
                code,
                item["name"],
                "K线数量：",
                item["count"],
            )

        if result["failed_items"]:
            print()
            print("失败股票：")

            for failed_item in (
                result["failed_items"]
            ):
                print(
                    failed_item
                )

    finally:
        database_session.close()
