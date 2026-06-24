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
import baostock as bs
from sqlalchemy import (
    func,
    or_,
    select,
)
from sqlalchemy.orm import Session

# 项目内部模块
from app.database import SessionLocal
from app.models import (
    MarketDailyReview,
    SectorDailyReview,
    StockDailyReview,
)

## 添加数量配置
# K线缓存覆盖的热点行业数量。
HOT_KLINE_SECTOR_LIMIT = 9

# 每个热点行业缓存的股票数量。
HOT_KLINE_STOCK_LIMIT_PER_SECTOR = 20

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

def convert_to_baostock_code(
    stock_code: str,
) -> str:
    """
    将普通股票代码转换为BaoStock格式。

    600000 -> sh.600000
    688496 -> sh.688496
    000001 -> sz.000001
    300001 -> sz.300001
    """

    clean_code = str(
        stock_code
    ).strip().zfill(6)

    if clean_code.startswith(
        (
            "600",
            "601",
            "603",
            "605",
            "688",
            "689",
        )
    ):
        return f"sh.{clean_code}"

    return f"sz.{clean_code}"


def safe_float(
    value: Any,
) -> float | None:
    """
    将BaoStock返回的字符串安全转换为浮点数。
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


def collect_hot_stocks(
    database_session: Session,
    trade_date: date,
    sector_limit: int = HOT_KLINE_SECTOR_LIMIT,
    stock_limit: int = HOT_KLINE_STOCK_LIMIT_PER_SECTOR,
) -> list[dict[str, str]]:
    """
    查询热点行业及其表现最好的非ST股票。

    默认：
    前9个成交额热点行业，
    每个行业前20只股票。
    """

    top_sectors = list(
        database_session.scalars(
            select(SectorDailyReview)
            .where(
                SectorDailyReview.trade_date
                == trade_date
            )
            .order_by(
                SectorDailyReview
                .turnover_rank
                .asc()
            )
            .limit(sector_limit)
        ).all()
    )

    hot_stocks: list[
        dict[str, str]
    ] = []

    seen_codes: set[str] = set()

    # 统一过滤 ST、*ST、S*ST 风险警示股票。
    normalized_review_name = func.upper(
        func.trim(
            func.coalesce(
                StockDailyReview.name,
                "",
            )
        )
    )

    non_st_review_condition = ~or_(
        StockDailyReview.is_st.is_(
            True
        ),
        normalized_review_name.like(
            "ST%"
        ),
        normalized_review_name.like(
            "*ST%"
        ),
        normalized_review_name.like(
            "S*ST%"
        ),
    )

    for sector in top_sectors:
        sector_stocks = list(
            database_session.scalars(
                select(StockDailyReview)
                .where(
                    StockDailyReview.trade_date
                    == trade_date,

                    StockDailyReview.industry
                    == sector.industry,

                    non_st_review_condition,
                )
                .order_by(
                    StockDailyReview
                    .change_percent
                    .desc(),

                    StockDailyReview
                    .amount
                    .desc(),

                    StockDailyReview
                    .code
                    .asc(),
                )
                .limit(stock_limit)
            ).all()
        )

        for stock in sector_stocks:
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


# 查询单只股票的K线和成交额数据。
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

    baostock_code = (
        convert_to_baostock_code(
            stock_code
        )
    )

    fields = (
        "date,"
        "code,"
        "open,"
        "high,"
        "low,"
        "close,"
        "volume,"
        "amount,"
        "tradestatus"
    )

    query_result = (
        bs.query_history_k_data_plus(
            baostock_code,
            fields,
            start_date=(
                start_date.isoformat()
            ),
            end_date=(
                end_date.isoformat()
            ),
            frequency="d",
            adjustflag="3",
        )
    )

    if query_result.error_code != "0":
        raise RuntimeError(
            f"{stock_code} "
            f"{stock_name} "
            "K线查询失败："
            f"{query_result.error_msg}"
        )

    bars: list[
        dict[str, Any]
    ] = []

    while query_result.next():
        row = dict(
            zip(
                query_result.fields,
                query_result.get_row_data(),
            )
        )

        # 只保留正常交易日。
        if row.get(
            "tradestatus"
        ) != "1":
            continue

        open_price = safe_float(
            row.get("open")
        )

        close_price = safe_float(
            row.get("close")
        )

        low_price = safe_float(
            row.get("low")
        )

        high_price = safe_float(
            row.get("high")
        )

        volume = safe_float(
            row.get("volume")
        )

        amount = safe_float(
            row.get("amount")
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
                    row.get(
                        "date",
                        "",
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

    整个批次只登录一次BaoStock。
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
                "top9_amount_v1",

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


    print(
        "正在登录BaoStock……"
    )

    login_result = bs.login()

    if login_result.error_code != "0":
        raise RuntimeError(
            "BaoStock登录失败："
            f"{login_result.error_msg}"
        )

    print(
        "BaoStock登录成功。"
    )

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

    try:
        for index, stock in enumerate(
            hot_stocks,
            start=1,
        ):
            try:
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

    finally:
        bs.logout()

        print(
            "BaoStock已安全退出。"
        )

    payload = {
        "status": "ok",

        "trade_date":
            trade_date.isoformat(),

        "days":
            days,

        "coverage_version":
            "top9_amount_v1",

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
