# -*- Coding = utf-8 -*-
# @Time: 2026/6/22 16:19
# @Author: MrWu
# @File: market_review_service.py
# @Software: PyCharm

## Python标准库
from collections import defaultdict
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

## SQLAlchemy第三方库
from sqlalchemy import (
    func,
    or_,
    select,
)
from sqlalchemy.dialects.sqlite import (
    insert as sqlite_insert,
)
from sqlalchemy.orm import Session

## StockLab项目内部模块
from app.database import SessionLocal
from app.models import (
    MarketDailyReview,
    SectorDailyReview,
    Stock,
    StockDailyReview,
)


# 成交额热点行业数量。
TOP_SECTOR_LIMIT = 9

# 每个热点行业展示的股票数量。
TOP_STOCK_LIMIT_PER_SECTOR = 20

# 涨跌停行业分布最多返回的行业数量。
LIMIT_DISTRIBUTION_SECTOR_LIMIT = 9

# 每个涨跌停行业最多返回的股票数量。
LIMIT_STOCK_LIMIT_PER_SECTOR = 20



# 复盘日期统一按照中国上海时间计算。
SHANGHAI_TIMEZONE = ZoneInfo(
    "Asia/Shanghai"
)

# 热点行业数量。
TOP_SECTOR_LIMIT = 9

# 每个热点行业展示的股票数量。
TOP_STOCK_LIMIT = 20

# 增加统一的非 ST 过滤条件
def build_non_st_review_condition():
    """
    生成风险警示股票过滤条件。

    同时检查：
    1. 数据库is_st字段
    2. 股票名称中的ST、*ST、S*ST前缀
    """

    normalized_name = func.upper(
        func.trim(
            func.coalesce(
                StockDailyReview.name,
                "",
            )
        )
    )

    return ~or_(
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

# 增加涨跌停具体股票查询函数
def build_limit_sector_details(
    database_session: Session,
    trade_date: date,
    direction: str,
    sector_limit: int = (
        LIMIT_DISTRIBUTION_SECTOR_LIMIT
    ),
    stock_limit: int = (
        LIMIT_STOCK_LIMIT_PER_SECTOR
    ),
) -> list[dict[str, Any]]:
    """
    查询涨停或跌停行业分布以及具体股票。

    direction:
    up   涨停
    down 跌停
    """

    if direction == "up":
        flag_column = (
            StockDailyReview.is_limit_up
        )

        stock_order = (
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

    elif direction == "down":
        flag_column = (
            StockDailyReview.is_limit_down
        )

        stock_order = (
            StockDailyReview
            .change_percent
            .asc(),

            StockDailyReview
            .amount
            .desc(),
        )

    else:
        raise ValueError(
            "direction只能是up或down"
        )

    stock_count_expression = (
        func.count(
            StockDailyReview.id
        )
        .label(
            "stock_count"
        )
    )

    sector_rows = (
        database_session.execute(
            select(
                StockDailyReview.industry,
                stock_count_expression,
            )
            .where(
                StockDailyReview.trade_date
                == trade_date,

                flag_column.is_(
                    True
                ),

                build_non_st_review_condition(),
            )
            .group_by(
                StockDailyReview.industry
            )
            .order_by(
                stock_count_expression.desc(),
                StockDailyReview.industry.asc(),
            )
            .limit(
                sector_limit
            )
        )
        .all()
    )

    result: list[
        dict[str, Any]
    ] = []

    for rank, sector_row in enumerate(
        sector_rows,
        start=1,
    ):
        industry = (
            sector_row.industry
            or "未分类"
        )

        stock_rows = list(
            database_session.scalars(
                select(
                    StockDailyReview
                )
                .where(
                    StockDailyReview.trade_date
                    == trade_date,

                    StockDailyReview.industry
                    == sector_row.industry,

                    flag_column.is_(
                        True
                    ),

                    build_non_st_review_condition(),
                )
                .order_by(
                    *stock_order
                )
                .limit(
                    stock_limit
                )
            ).all()
        )

        stocks = []

        for stock in stock_rows:
            stocks.append(
                {
                    "code":
                        stock.code,

                    "name":
                        stock.name,

                    "change_percent":
                        stock.change_percent,

                    "latest_price":
                        stock.latest_price,

                    "amount":
                        stock.amount,

                    "turnover_rate":
                        stock.turnover_rate,

                    "volume_ratio":
                        stock.volume_ratio,

                    "total_market_value":
                        stock.total_market_value,

                    "main_net_inflow":
                        stock.main_net_inflow,

                    "shareholder_count":
                        stock.shareholder_count,

                    "estimated_control_rate":
                        stock.estimated_control_rate,

                    "limit_streak":
                        stock.limit_streak,

                    "limit_up_count_10d":
                        stock.limit_up_count_10d,

                    "limit_reason":
                        stock.limit_reason,
                }
            )

        result.append(
            {
                "rank":
                    rank,

                "industry":
                    industry,

                "industry_display":
                    industry,

                "count":
                    int(
                        sector_row.stock_count
                        or 0
                    ),

                "stocks":
                    stocks,
            }
        )

    return result

def get_current_trade_date() -> date:
    """
    返回当前上海日期。

    第一版暂时将执行同步时的上海日期
    作为复盘日期。
    """

    return datetime.now(
        SHANGHAI_TIMEZONE
    ).date()


def get_current_datetime() -> datetime:
    """
    返回不带时区信息的上海时间。

    当前数据库 DateTime 字段使用普通时间，
    所以写入前移除 tzinfo。
    """

    return datetime.now(
        SHANGHAI_TIMEZONE
    ).replace(
        tzinfo=None
    )


def normalize_industry(
    industry: str | None,
) -> str:
    """
    统一处理股票行业名称。
    """

    if industry is None:
        return "未分类"

    clean_industry = industry.strip()

    return (
        clean_industry
        if clean_industry
        else "未分类"
    )


def safe_positive_float(
    value: float | None,
) -> float:
    """
    将有效正数转换为 float。

    空值、0和负数统一返回0。
    """

    if value is None:
        return 0.0

    number = float(value)

    if number <= 0:
        return 0.0

    return number


def get_previous_market_review(
    database_session: Session,
    trade_date: date,
) -> MarketDailyReview | None:
    """
    查询当前复盘日期之前最近的一条市场复盘。
    """

    statement = (
        select(MarketDailyReview)
        .where(
            MarketDailyReview.trade_date
            < trade_date
        )
        .order_by(
            MarketDailyReview
            .trade_date
            .desc()
        )
        .limit(1)
    )

    return database_session.scalar(
        statement
    )


def build_sector_review_records(
    stocks: list[Stock],
    trade_date: date,
    total_turnover: float,
    updated_at: datetime,
) -> list[dict[str, Any]]:
    """
    按行业汇总股票成交额，
    并计算行业排名和市场占比。
    """

    turnover_by_industry: dict[
        str,
        float
    ] = defaultdict(float)

    for stock in stocks:
        industry = normalize_industry(
            stock.industry
        )

        amount = safe_positive_float(
            stock.amount
        )

        turnover_by_industry[
            industry
        ] += amount

    ordered_industries = sorted(
        turnover_by_industry.items(),
        key=lambda item: (
            item[1],
            item[0],
        ),
        reverse=True,
    )

    sector_records: list[
        dict[str, Any]
    ] = []

    for rank, (
        industry,
        turnover,
    ) in enumerate(
        ordered_industries,
        start=1,
    ):
        turnover_share = (
            round(
                turnover
                / total_turnover
                * 100,
                2,
            )
            if total_turnover > 0
            else 0.0
        )

        sector_records.append(
            {
                "trade_date":
                    trade_date,

                "industry":
                    industry,

                "turnover":
                    round(
                        turnover,
                        2,
                    ),

                "turnover_share":
                    turnover_share,

                "turnover_rank":
                    rank,

                # 涨跌停行业统计，
                # 后续接入日K数据后计算。
                "limit_up_count":
                    0,

                "limit_down_count":
                    0,

                "updated_at":
                    updated_at,
            }
        )

    return sector_records


def build_stock_review_records(
    stocks: list[Stock],
    trade_date: date,
    updated_at: datetime,
) -> list[dict[str, Any]]:
    """
    将当前 stocks 表行情保存为每日个股快照。
    """

    stock_records: list[
        dict[str, Any]
    ] = []

    for stock in stocks:
        stock_records.append(
            {
                "trade_date":
                    trade_date,

                "code":
                    stock.code,

                "name":
                    stock.name,

                "industry":
                    normalize_industry(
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

                # 以下指标后续单独补充。
                "shareholder_count":
                    None,

                "estimated_control_rate":
                    None,

                "main_net_inflow":
                    None,

                "limit_up_count_10d":
                    0,

                "limit_streak":
                    0,

                "is_limit_up":
                    False,

                "is_limit_down":
                    False,

                "limit_reason":
                    "",

                "updated_at":
                    updated_at,
            }
        )

    return stock_records


def upsert_market_review(
    database_session: Session,
    trade_date: date,
    total_turnover: float,
    previous_turnover: float | None,
    turnover_change: float | None,
    turnover_change_percent: float | None,
    updated_at: datetime,
) -> None:
    """
    新增或更新当天市场复盘汇总。
    """

    insert_statement = (
        sqlite_insert(
            MarketDailyReview
        )
        .values(
            trade_date=trade_date,
            total_turnover=total_turnover,
            previous_turnover=(
                previous_turnover
            ),
            turnover_change=(
                turnover_change
            ),
            turnover_change_percent=(
                turnover_change_percent
            ),
            limit_up_count=0,
            second_board_count=0,
            high_board_count=0,
            limit_down_count=0,
            updated_at=updated_at,
        )
    )

    upsert_statement = (
        insert_statement
        .on_conflict_do_update(
            index_elements=[
                MarketDailyReview
                .trade_date
            ],
            set_={
                "total_turnover":
                    insert_statement
                    .excluded
                    .total_turnover,

                "previous_turnover":
                    insert_statement
                    .excluded
                    .previous_turnover,

                "turnover_change":
                    insert_statement
                    .excluded
                    .turnover_change,

                "turnover_change_percent":
                    insert_statement
                    .excluded
                    .turnover_change_percent,

                "updated_at":
                    insert_statement
                    .excluded
                    .updated_at,
            },
        )
    )

    database_session.execute(
        upsert_statement
    )


def upsert_sector_reviews(
    database_session: Session,
    sector_records: list[
        dict[str, Any]
    ],
) -> None:
    """
    新增或更新当天行业复盘数据。
    """

    if not sector_records:
        return

    insert_statement = sqlite_insert(
        SectorDailyReview
    )

    upsert_statement = (
        insert_statement
        .on_conflict_do_update(
            index_elements=[
                SectorDailyReview
                .trade_date,

                SectorDailyReview
                .industry,
            ],
            set_={
                "turnover":
                    insert_statement
                    .excluded
                    .turnover,

                "turnover_share":
                    insert_statement
                    .excluded
                    .turnover_share,

                "turnover_rank":
                    insert_statement
                    .excluded
                    .turnover_rank,

                "updated_at":
                    insert_statement
                    .excluded
                    .updated_at,
            },
        )
    )

    database_session.execute(
        upsert_statement,
        sector_records,
    )


def upsert_stock_reviews(
    database_session: Session,
    stock_records: list[
        dict[str, Any]
    ],
    batch_size: int = 500,
) -> None:
    """
    分批新增或更新当天个股快照。

    更新时只覆盖实时行情字段，
    不覆盖后续人工填写的涨停逻辑，
    也不覆盖以后补充的资金流等指标。
    """

    insert_statement = sqlite_insert(
        StockDailyReview
    )

    upsert_statement = (
        insert_statement
        .on_conflict_do_update(
            index_elements=[
                StockDailyReview
                .trade_date,

                StockDailyReview
                .code,
            ],
            set_={
                "name":
                    insert_statement
                    .excluded
                    .name,

                "industry":
                    insert_statement
                    .excluded
                    .industry,

                "latest_price":
                    insert_statement
                    .excluded
                    .latest_price,

                "change_percent":
                    insert_statement
                    .excluded
                    .change_percent,

                "total_market_value":
                    insert_statement
                    .excluded
                    .total_market_value,

                "amount":
                    insert_statement
                    .excluded
                    .amount,

                "turnover_rate":
                    insert_statement
                    .excluded
                    .turnover_rate,

                "volume_ratio":
                    insert_statement
                    .excluded
                    .volume_ratio,

                "updated_at":
                    insert_statement
                    .excluded
                    .updated_at,
            },
        )
    )

    total_count = len(
        stock_records
    )

    for start_index in range(
        0,
        total_count,
        batch_size,
    ):
        end_index = (
            start_index
            + batch_size
        )

        batch_records = stock_records[
            start_index:end_index
        ]

        database_session.execute(
            upsert_statement,
            batch_records,
        )

        processed_count = min(
            end_index,
            total_count,
        )

        print(
            "个股复盘写入进度："
            f"{processed_count}"
            f"/{total_count}"
        )


def build_top_stocks_by_sector(
    stocks: list[Stock],
    top_sector_records: list[
        dict[str, Any]
    ],
) -> dict[str, list[dict[str, Any]]]:
    """
    为热点行业选择表现最好的10只股票。

    第一版规则：
    1. 优先按照当日涨跌幅从高到低；
    2. 涨跌幅相同时，成交额高的优先。
    """

    result: dict[
        str,
        list[dict[str, Any]]
    ] = {}

    for sector_record in (
        top_sector_records
    ):
        industry = sector_record[
            "industry"
        ]

        sector_stocks = [
            stock
            for stock in stocks
            if normalize_industry(
                stock.industry
            ) == industry
        ]

        ordered_stocks = sorted(
            sector_stocks,
            key=lambda stock: (
                (
                    stock.change_percent
                    if stock.change_percent
                    is not None
                    else -999999.0
                ),
                safe_positive_float(
                    stock.amount
                ),
            ),
            reverse=True,
        )

        result[industry] = [
            {
                "code":
                    stock.code,

                "name":
                    stock.name,

                "change_percent":
                    stock.change_percent,

                "latest_price":
                    stock.latest_price,

                "amount":
                    stock.amount,

                "total_market_value":
                    stock.total_market_value,

                "turnover_rate":
                    stock.turnover_rate,

                "volume_ratio":
                    stock.volume_ratio,
            }
            for stock in ordered_stocks[
                :TOP_STOCK_LIMIT
            ]
        ]

    return result


def generate_market_review() -> dict[str, Any]:
    """
    生成并保存当天市场复盘基础数据。
    """

    database_session = SessionLocal()

    try:
        trade_date = (
            get_current_trade_date()
        )

        updated_at = (
            get_current_datetime()
        )

        stocks = list(
            database_session.scalars(
                select(Stock)
                .order_by(
                    Stock.code.asc()
                )
            ).all()
        )

        if not stocks:
            raise ValueError(
                "stocks 表中没有股票数据，"
                "请先同步沪深行情。"
            )

        total_turnover = round(
            sum(
                safe_positive_float(
                    stock.amount
                )
                for stock in stocks
            ),
            2,
        )

        previous_review = (
            get_previous_market_review(
                database_session=(
                    database_session
                ),
                trade_date=trade_date,
            )
        )

        previous_turnover = (
            previous_review.total_turnover
            if previous_review
            else None
        )

        turnover_change = (
            round(
                total_turnover
                - previous_turnover,
                2,
            )
            if previous_turnover
            is not None
            else None
        )

        turnover_change_percent = (
            round(
                turnover_change
                / previous_turnover
                * 100,
                2,
            )
            if (
                turnover_change
                is not None
                and previous_turnover
                is not None
                and previous_turnover > 0
            )
            else None
        )

        sector_records = (
            build_sector_review_records(
                stocks=stocks,
                trade_date=trade_date,
                total_turnover=(
                    total_turnover
                ),
                updated_at=updated_at,
            )
        )

        stock_records = (
            build_stock_review_records(
                stocks=stocks,
                trade_date=trade_date,
                updated_at=updated_at,
            )
        )

        upsert_market_review(
            database_session=(
                database_session
            ),
            trade_date=trade_date,
            total_turnover=(
                total_turnover
            ),
            previous_turnover=(
                previous_turnover
            ),
            turnover_change=(
                turnover_change
            ),
            turnover_change_percent=(
                turnover_change_percent
            ),
            updated_at=updated_at,
        )

        upsert_sector_reviews(
            database_session=(
                database_session
            ),
            sector_records=(
                sector_records
            ),
        )

        upsert_stock_reviews(
            database_session=(
                database_session
            ),
            stock_records=(
                stock_records
            ),
        )

        database_session.commit()

        top_sector_records = (
            sector_records[
                :TOP_SECTOR_LIMIT
            ]
        )

        top_stocks_by_sector = (
            build_top_stocks_by_sector(
                stocks=stocks,
                top_sector_records=(
                    top_sector_records
                ),
            )
        )

        return {
            "trade_date":
                trade_date.isoformat(),

            "stock_count":
                len(stocks),

            "total_turnover":
                total_turnover,

            "previous_turnover":
                previous_turnover,

            "turnover_change":
                turnover_change,

            "turnover_change_percent":
                turnover_change_percent,

            "top_sectors":
                top_sector_records,

            "top_stocks_by_sector":
                top_stocks_by_sector,
        }

    except Exception:
        database_session.rollback()
        raise

    finally:
        database_session.close()


def format_turnover(
    value: float | None,
) -> str:
    """
    将成交额格式化为亿元。
    """

    if value is None:
        return "--"

    return (
        f"{value / 100_000_000:,.2f}亿元"
    )


if __name__ == "__main__":
    review_result = (
        generate_market_review()
    )

    print()
    print("每日市场复盘生成完成。")

    print(
        "复盘日期：",
        review_result["trade_date"],
    )

    print(
        "股票数量：",
        review_result["stock_count"],
    )

    print(
        "两市成交额：",
        format_turnover(
            review_result[
                "total_turnover"
            ]
        ),
    )

    if (
        review_result[
            "previous_turnover"
        ]
        is None
    ):
        print(
            "较昨日变化："
            "暂无上一交易日快照"
        )
    else:
        print(
            "昨日成交额：",
            format_turnover(
                review_result[
                    "previous_turnover"
                ]
            ),
        )

        print(
            "成交额变化：",
            format_turnover(
                review_result[
                    "turnover_change"
                ]
            ),
        )

        print(
            "变化比例：",
            f"{review_result['turnover_change_percent']:+.2f}%",
        )

    print()
    print("成交额热点行业 TOP3：")

    for sector in (
        review_result["top_sectors"]
    ):
        print(
            f"{sector['turnover_rank']}."
            f"{sector['industry']} "
            f"{format_turnover(sector['turnover'])} "
            f"占比{sector['turnover_share']:.2f}%"
        )

    print()
    print("热点行业股票 TOP10：")

    for industry, stocks in (
        review_result[
            "top_stocks_by_sector"
        ].items()
    ):
        print()
        print(
            f"【{industry}】"
        )

        for rank, stock in enumerate(
            stocks,
            start=1,
        ):
            change_percent = (
                stock["change_percent"]
                if stock[
                    "change_percent"
                ] is not None
                else 0.0
            )

            print(
                f"{rank:02d}. "
                f"{stock['code']} "
                f"{stock['name']} "
                f"{change_percent:+.2f}%"
            )
