# -*- Coding = utf-8 -*-
# @Time: 2026/6/22 17:20
# @Author: MrWu
# @File: limit_review_service.py
# @Software: PyCharm

from collections import Counter
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import (
    MarketDailyReview,
    SectorDailyReview,
    StockDailyReview,
)


SHANGHAI_TIMEZONE = ZoneInfo(
    "Asia/Shanghai"
)

# 因股票价格需要按照最小价格单位四舍五入，
# 实际涨跌幅不一定正好等于5%、10%或20%。
LIMIT_TOLERANCE = 0.70


def get_current_datetime() -> datetime:
    """
    获取当前上海时间。

    数据库 DateTime 字段未保存时区，
    因此写入前移除 tzinfo。
    """

    return datetime.now(
        SHANGHAI_TIMEZONE
    ).replace(
        tzinfo=None
    )


def normalize_stock_name(
    value: str | None,
) -> str:
    """
    清理股票名称。
    """

    if value is None:
        return ""

    return str(value).strip()


def normalize_industry(
    value: str | None,
) -> str:
    """
    清理行业名称。
    """

    if value is None:
        return "未分类"

    industry = str(value).strip()

    return industry or "未分类"


def is_unlimited_new_stock(
    stock_name: str,
) -> bool:
    """
    判断是否可能处于上市初期无涨跌幅限制阶段。

    N：上市首日
    C：创业板、科创板上市次日至第五日
    """

    normalized_name = (
        normalize_stock_name(
            stock_name
        ).upper()
    )

    return normalized_name.startswith(
        (
            "N",
            "C",
        )
    )


def is_st_stock(
    stock_name: str,
) -> bool:
    """
    根据股票简称判断是否为风险警示股票。
    """

    normalized_name = (
        normalize_stock_name(
            stock_name
        ).upper()
    )

    return "ST" in normalized_name


def get_price_limit_percent(
    stock_code: str,
    stock_name: str,
) -> float:
    """
    根据股票代码和名称返回涨跌幅限制比例。

    返回值单位为百分比：
    5.0、10.0或20.0。
    """

    code = str(stock_code).strip()
    st_stock = is_st_stock(
        stock_name
    )

    # 创业板股票。
    if code.startswith(
        (
            "300",
            "301",
        )
    ):
        return 20.0

    # 科创板股票。
    if code.startswith(
        (
            "688",
            "689",
        )
    ):
        return 20.0

    # 深市主板风险警示股票。
    if (
        st_stock
        and code.startswith(
            (
                "000",
                "001",
                "002",
                "003",
            )
        )
    ):
        return 5.0

    # 沪市主板风险警示股票
    # 和其他沪深主板普通股票按10%处理。
    return 10.0


def detect_limit_status(
    stock_code: str,
    stock_name: str,
    change_percent: float | None,
) -> tuple[bool, bool, float | None]:
    """
    根据当日涨跌幅判断是否涨停或跌停。

    返回：
    is_limit_up
    is_limit_down
    price_limit_percent
    """

    if change_percent is None:
        return False, False, None

    if is_unlimited_new_stock(
        stock_name
    ):
        return False, False, None

    limit_percent = (
        get_price_limit_percent(
            stock_code=stock_code,
            stock_name=stock_name,
        )
    )

    current_change = float(
        change_percent
    )

    is_limit_up = (
        abs(
            current_change
            - limit_percent
        )
        <= LIMIT_TOLERANCE
    )

    is_limit_down = (
        abs(
            current_change
            + limit_percent
        )
        <= LIMIT_TOLERANCE
    )

    return (
        is_limit_up,
        is_limit_down,
        limit_percent,
    )


def update_daily_limit_statistics() -> dict[str, Any]:
    """
    计算最新复盘日期的涨停和跌停数据，
    并写回三张每日复盘表。
    """

    database_session = SessionLocal()

    try:
        latest_trade_date = (
            database_session.scalar(
                select(
                    func.max(
                        MarketDailyReview
                        .trade_date
                    )
                )
            )
        )

        if latest_trade_date is None:
            raise ValueError(
                "没有市场复盘记录，"
                "请先运行 market_review_service。"
            )

        market_review = (
            database_session.scalar(
                select(
                    MarketDailyReview
                )
                .where(
                    MarketDailyReview
                    .trade_date
                    == latest_trade_date
                )
            )
        )

        if market_review is None:
            raise ValueError(
                "未找到最新市场复盘汇总。"
            )

        stock_reviews = list(
            database_session.scalars(
                select(
                    StockDailyReview
                )
                .where(
                    StockDailyReview
                    .trade_date
                    == latest_trade_date
                )
                .order_by(
                    StockDailyReview
                    .code
                    .asc()
                )
            ).all()
        )

        if not stock_reviews:
            raise ValueError(
                "最新复盘日期没有个股数据。"
            )

        sector_reviews = list(
            database_session.scalars(
                select(
                    SectorDailyReview
                )
                .where(
                    SectorDailyReview
                    .trade_date
                    == latest_trade_date
                )
            ).all()
        )

        updated_at = (
            get_current_datetime()
        )

        limit_up_by_industry = Counter()
        limit_down_by_industry = Counter()

        limit_up_stocks: list[
            dict[str, Any]
        ] = []

        limit_down_stocks: list[
            dict[str, Any]
        ] = []

        skipped_new_stock_count = 0

        for stock in stock_reviews:
            stock_name = (
                normalize_stock_name(
                    stock.name
                )
            )

            if is_unlimited_new_stock(
                stock_name
            ):
                skipped_new_stock_count += 1

            (
                is_limit_up,
                is_limit_down,
                limit_percent,
            ) = detect_limit_status(
                stock_code=stock.code,
                stock_name=stock_name,
                change_percent=(
                    stock.change_percent
                ),
            )

            stock.is_limit_up = (
                is_limit_up
            )

            stock.is_limit_down = (
                is_limit_down
            )

            stock.updated_at = (
                updated_at
            )

            industry = normalize_industry(
                stock.industry
            )

            if is_limit_up:
                limit_up_by_industry[
                    industry
                ] += 1

                limit_up_stocks.append(
                    {
                        "code": stock.code,
                        "name": stock.name,
                        "industry": industry,
                        "change_percent":
                            stock.change_percent,
                        "limit_percent":
                            limit_percent,
                    }
                )

            if is_limit_down:
                limit_down_by_industry[
                    industry
                ] += 1

                limit_down_stocks.append(
                    {
                        "code": stock.code,
                        "name": stock.name,
                        "industry": industry,
                        "change_percent":
                            stock.change_percent,
                        "limit_percent":
                            limit_percent,
                    }
                )

        # 先把所有行业的涨跌停数量清零，
        # 再写入本次计算结果。
        for sector in sector_reviews:
            sector.limit_up_count = (
                limit_up_by_industry.get(
                    sector.industry,
                    0,
                )
            )

            sector.limit_down_count = (
                limit_down_by_industry.get(
                    sector.industry,
                    0,
                )
            )

            sector.updated_at = (
                updated_at
            )

        market_review.limit_up_count = (
            len(limit_up_stocks)
        )

        market_review.limit_down_count = (
            len(limit_down_stocks)
        )

        # 连板数据下一步通过历史K线计算。
        market_review.second_board_count = 0
        market_review.high_board_count = 0

        market_review.updated_at = (
            updated_at
        )

        database_session.commit()

        limit_up_stocks.sort(
            key=lambda item: (
                item["change_percent"]
                if item["change_percent"]
                is not None
                else -999.0
            ),
            reverse=True,
        )

        limit_down_stocks.sort(
            key=lambda item: (
                item["change_percent"]
                if item["change_percent"]
                is not None
                else 999.0
            ),
        )

        return {
            "trade_date":
                latest_trade_date
                .isoformat(),

            "stock_count":
                len(stock_reviews),

            "limit_up_count":
                len(limit_up_stocks),

            "limit_down_count":
                len(limit_down_stocks),

            "skipped_new_stock_count":
                skipped_new_stock_count,

            "limit_up_industries":
                limit_up_by_industry
                .most_common(),

            "limit_down_industries":
                limit_down_by_industry
                .most_common(),

            "limit_up_stocks":
                limit_up_stocks,

            "limit_down_stocks":
                limit_down_stocks,
        }

    except Exception:
        database_session.rollback()
        raise

    finally:
        database_session.close()


def print_industry_distribution(
    title: str,
    items: list[tuple[str, int]],
    limit: int = 10,
) -> None:
    """
    打印行业涨跌停分布。
    """

    print()
    print(title)

    if not items:
        print("- 暂无")
        return

    for rank, (
        industry,
        stock_count,
    ) in enumerate(
        items[:limit],
        start=1,
    ):
        print(
            f"{rank}. "
            f"{industry} "
            f"（{stock_count}只）"
        )


if __name__ == "__main__":
    result = (
        update_daily_limit_statistics()
    )

    print()
    print("涨跌停统计完成。")

    print(
        "复盘日期：",
        result["trade_date"],
    )

    print(
        "参与统计股票数量：",
        result["stock_count"],
    )

    print(
        "涨停股票数量：",
        result["limit_up_count"],
    )

    print(
        "跌停股票数量：",
        result["limit_down_count"],
    )

    print(
        "跳过无涨跌幅限制新股数量：",
        result[
            "skipped_new_stock_count"
        ],
    )

    print_industry_distribution(
        title="涨停行业分布：",
        items=result[
            "limit_up_industries"
        ],
    )

    print_industry_distribution(
        title="跌停行业分布：",
        items=result[
            "limit_down_industries"
        ],
    )

    print()
    print("涨停股票前20只：")

    for stock in (
        result["limit_up_stocks"][:20]
    ):
        print(
            f"{stock['code']} "
            f"{stock['name']} "
            f"{stock['change_percent']:+.3f}% "
            f"{stock['industry']}"
        )

    print()
    print("跌停股票前20只：")

    for stock in (
        result["limit_down_stocks"][:20]
    ):
        print(
            f"{stock['code']} "
            f"{stock['name']} "
            f"{stock['change_percent']:+.3f}% "
            f"{stock['industry']}"
        )