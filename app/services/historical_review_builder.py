# -*- Coding = utf-8 -*-
# @Time: 2026/6/23 11:24
# @Author: MrWu
# @File: historical_review_builder.py
# @Software: PyCharm


"""
历史复盘服务
"""


import argparse
from collections import defaultdict
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    case,
    delete,
    func,
    select,
)
from sqlalchemy.dialects.sqlite import (
    insert as sqlite_insert,
)
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import (
    MarketDailyReview,
    SectorDailyReview,
    StockDailyBar,
)


SECTOR_BATCH_SIZE = 1000


def parse_date(
    value: str,
) -> date:
    """
    将 YYYY-MM-DD 字符串转换为日期。
    """

    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "日期格式必须为 YYYY-MM-DD"
        ) from error


def normalize_industry(
    value: str | None,
) -> str:
    """
    统一处理行业名称。
    """

    if value is None:
        return "未分类"

    clean_value = str(value).strip()

    return clean_value or "未分类"


def query_market_aggregates(
    database_session: Session,
    start_date: date,
    end_date: date,
) -> list[dict[str, Any]]:
    """
    按交易日期聚合市场数据。

    计算：
    1. 两市成交额
    2. 涨停数量
    3. 二连板数量
    4. 三连板及以上数量
    5. 跌停数量
    """

    total_turnover_expression = func.sum(
        case(
            (
                StockDailyBar.trade_status == 1,
                func.coalesce(
                    StockDailyBar.amount,
                    0.0,
                ),
            ),
            else_=0.0,
        )
    )

    limit_up_expression = func.sum(
        case(
            (
                StockDailyBar.is_limit_up.is_(True),
                1,
            ),
            else_=0,
        )
    )

    second_board_expression = func.sum(
        case(
            (
                StockDailyBar.limit_streak == 2,
                1,
            ),
            else_=0,
        )
    )

    high_board_expression = func.sum(
        case(
            (
                StockDailyBar.limit_streak >= 3,
                1,
            ),
            else_=0,
        )
    )

    limit_down_expression = func.sum(
        case(
            (
                StockDailyBar.is_limit_down.is_(True),
                1,
            ),
            else_=0,
        )
    )

    statement = (
        select(
            StockDailyBar.trade_date.label(
                "trade_date"
            ),
            total_turnover_expression.label(
                "total_turnover"
            ),
            limit_up_expression.label(
                "limit_up_count"
            ),
            second_board_expression.label(
                "second_board_count"
            ),
            high_board_expression.label(
                "high_board_count"
            ),
            limit_down_expression.label(
                "limit_down_count"
            ),
        )
        .where(
            StockDailyBar.trade_date
            .between(
                start_date,
                end_date,
            )
        )
        .group_by(
            StockDailyBar.trade_date
        )
        .order_by(
            StockDailyBar.trade_date.asc()
        )
    )

    query_rows = (
        database_session.execute(
            statement
        ).all()
    )

    market_rows: list[
        dict[str, Any]
    ] = []

    for row in query_rows:
        market_rows.append(
            {
                "trade_date":
                    row.trade_date,

                "total_turnover":
                    float(
                        row.total_turnover
                        or 0.0
                    ),

                "limit_up_count":
                    int(
                        row.limit_up_count
                        or 0
                    ),

                "second_board_count":
                    int(
                        row.second_board_count
                        or 0
                    ),

                "high_board_count":
                    int(
                        row.high_board_count
                        or 0
                    ),

                "limit_down_count":
                    int(
                        row.limit_down_count
                        or 0
                    ),
            }
        )

    return market_rows


def build_market_review_records(
    market_rows: list[
        dict[str, Any]
    ],
) -> list[dict[str, Any]]:
    """
    生成市场每日复盘记录。

    根据前一个有效交易日计算：
    1. 昨日成交额
    2. 成交额变化
    3. 成交额变化百分比
    """

    review_records: list[
        dict[str, Any]
    ] = []

    previous_turnover: float | None = None
    updated_at = datetime.now()

    for row in market_rows:
        total_turnover = round(
            float(
                row["total_turnover"]
            ),
            2,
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

        review_records.append(
            {
                "trade_date":
                    row["trade_date"],

                "total_turnover":
                    total_turnover,

                "previous_turnover":
                    previous_turnover,

                "turnover_change":
                    turnover_change,

                "turnover_change_percent":
                    turnover_change_percent,

                "limit_up_count":
                    row["limit_up_count"],

                "second_board_count":
                    row[
                        "second_board_count"
                    ],

                "high_board_count":
                    row[
                        "high_board_count"
                    ],

                "limit_down_count":
                    row["limit_down_count"],

                "updated_at":
                    updated_at,
            }
        )

        previous_turnover = (
            total_turnover
        )

    return review_records


def query_sector_aggregates(
    database_session: Session,
    start_date: date,
    end_date: date,
) -> list[dict[str, Any]]:
    """
    按交易日期和行业聚合数据。

    计算：
    1. 行业成交额
    2. 行业涨停数量
    3. 行业跌停数量
    """

    sector_turnover_expression = func.sum(
        case(
            (
                StockDailyBar.trade_status == 1,
                func.coalesce(
                    StockDailyBar.amount,
                    0.0,
                ),
            ),
            else_=0.0,
        )
    )

    limit_up_expression = func.sum(
        case(
            (
                StockDailyBar.is_limit_up.is_(True),
                1,
            ),
            else_=0,
        )
    )

    limit_down_expression = func.sum(
        case(
            (
                StockDailyBar.is_limit_down.is_(True),
                1,
            ),
            else_=0,
        )
    )

    statement = (
        select(
            StockDailyBar.trade_date.label(
                "trade_date"
            ),
            StockDailyBar.industry.label(
                "industry"
            ),
            sector_turnover_expression.label(
                "turnover"
            ),
            limit_up_expression.label(
                "limit_up_count"
            ),
            limit_down_expression.label(
                "limit_down_count"
            ),
        )
        .where(
            StockDailyBar.trade_date
            .between(
                start_date,
                end_date,
            )
        )
        .group_by(
            StockDailyBar.trade_date,
            StockDailyBar.industry,
        )
        .order_by(
            StockDailyBar.trade_date.asc()
        )
    )

    rows = database_session.execute(
        statement
    ).all()

    result: list[
        dict[str, Any]
    ] = []

    for row in rows:
        result.append(
            {
                "trade_date":
                    row.trade_date,

                "industry":
                    normalize_industry(
                        row.industry
                    ),

                "turnover":
                    float(
                        row.turnover
                        or 0.0
                    ),

                "limit_up_count":
                    int(
                        row.limit_up_count
                        or 0
                    ),

                "limit_down_count":
                    int(
                        row.limit_down_count
                        or 0
                    ),
            }
        )

    return result


def build_sector_review_records(
    sector_rows: list[
        dict[str, Any]
    ],
    market_rows: list[
        dict[str, Any]
    ],
) -> list[dict[str, Any]]:
    """
    为每个交易日生成行业排名和成交额占比。
    """

    total_turnover_by_date = {
        row["trade_date"]:
            float(
                row["total_turnover"]
            )
        for row in market_rows
    }

    sectors_by_date: dict[
        date,
        list[dict[str, Any]],
    ] = defaultdict(list)

    for row in sector_rows:
        sectors_by_date[
            row["trade_date"]
        ].append(row)

    records: list[
        dict[str, Any]
    ] = []

    updated_at = datetime.now()

    for trade_date in sorted(
        sectors_by_date.keys()
    ):
        total_turnover = (
            total_turnover_by_date.get(
                trade_date,
                0.0,
            )
        )

        ordered_sectors = sorted(
            sectors_by_date[
                trade_date
            ],
            key=lambda item: (
                item["turnover"],
                item["industry"],
            ),
            reverse=True,
        )

        for rank, sector in enumerate(
            ordered_sectors,
            start=1,
        ):
            turnover = round(
                float(
                    sector["turnover"]
                ),
                2,
            )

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

            records.append(
                {
                    "trade_date":
                        trade_date,

                    "industry":
                        sector["industry"],

                    "turnover":
                        turnover,

                    "turnover_share":
                        turnover_share,

                    "turnover_rank":
                        rank,

                    "limit_up_count":
                        sector[
                            "limit_up_count"
                        ],

                    "limit_down_count":
                        sector[
                            "limit_down_count"
                        ],

                    "updated_at":
                        updated_at,
                }
            )

    return records


def upsert_market_reviews(
    database_session: Session,
    records: list[
        dict[str, Any]
    ],
) -> None:
    """
    新增或更新市场每日复盘。
    """

    if not records:
        return

    insert_statement = sqlite_insert(
        MarketDailyReview
    )

    upsert_statement = (
        insert_statement
        .on_conflict_do_update(
            index_elements=[
                MarketDailyReview.trade_date,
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

                "limit_up_count":
                    insert_statement
                    .excluded
                    .limit_up_count,

                "second_board_count":
                    insert_statement
                    .excluded
                    .second_board_count,

                "high_board_count":
                    insert_statement
                    .excluded
                    .high_board_count,

                "limit_down_count":
                    insert_statement
                    .excluded
                    .limit_down_count,

                "updated_at":
                    insert_statement
                    .excluded
                    .updated_at,
            },
        )
    )

    database_session.execute(
        upsert_statement,
        records,
    )


def replace_sector_reviews(
    database_session: Session,
    start_date: date,
    end_date: date,
    records: list[
        dict[str, Any]
    ],
) -> None:
    """
    删除指定日期范围旧行业复盘，
    再写入重新计算后的结果。

    这样可以避免旧行业记录残留。
    """

    database_session.execute(
        delete(SectorDailyReview)
        .where(
            SectorDailyReview.trade_date
            .between(
                start_date,
                end_date,
            )
        )
    )

    if not records:
        return

    insert_statement = sqlite_insert(
        SectorDailyReview
    )

    total_count = len(records)

    for start_index in range(
        0,
        total_count,
        SECTOR_BATCH_SIZE,
    ):
        batch_records = records[
            start_index:
            start_index
            + SECTOR_BATCH_SIZE
        ]

        database_session.execute(
            insert_statement,
            batch_records,
        )

        processed_count = min(
            start_index
            + SECTOR_BATCH_SIZE,
            total_count,
        )

        print(
            "行业复盘写入进度："
            f"{processed_count}"
            f"/{total_count}"
        )


def build_historical_reviews(
    start_date: date,
    end_date: date,
) -> dict[str, Any]:
    """
    根据历史日行情重建市场与行业复盘。
    """

    if end_date < start_date:
        raise ValueError(
            "结束日期不能早于开始日期。"
        )

    database_session = SessionLocal()

    try:
        print(
            "正在聚合每日市场数据……"
        )

        market_rows = (
            query_market_aggregates(
                database_session=(
                    database_session
                ),
                start_date=start_date,
                end_date=end_date,
            )
        )

        if not market_rows:
            raise RuntimeError(
                "指定日期范围没有历史行情数据。"
            )

        print(
            "市场交易日数量：",
            len(market_rows),
        )

        market_records = (
            build_market_review_records(
                market_rows
            )
        )

        print(
            "正在聚合每日行业数据……"
        )

        sector_rows = (
            query_sector_aggregates(
                database_session=(
                    database_session
                ),
                start_date=start_date,
                end_date=end_date,
            )
        )

        print(
            "行业聚合记录数量：",
            len(sector_rows),
        )

        sector_records = (
            build_sector_review_records(
                sector_rows=sector_rows,
                market_rows=market_rows,
            )
        )

        print(
            "正在写入市场复盘……"
        )

        upsert_market_reviews(
            database_session=(
                database_session
            ),
            records=market_records,
        )

        print(
            "正在写入行业复盘……"
        )

        replace_sector_reviews(
            database_session=(
                database_session
            ),
            start_date=start_date,
            end_date=end_date,
            records=sector_records,
        )

        database_session.commit()

        latest_record = (
            market_records[-1]
        )

        return {
            "start_date":
                start_date.isoformat(),

            "end_date":
                end_date.isoformat(),

            "market_review_count":
                len(market_records),

            "sector_review_count":
                len(sector_records),

            "latest_trade_date":
                latest_record[
                    "trade_date"
                ].isoformat(),

            "latest_total_turnover":
                latest_record[
                    "total_turnover"
                ],

            "latest_previous_turnover":
                latest_record[
                    "previous_turnover"
                ],

            "latest_turnover_change":
                latest_record[
                    "turnover_change"
                ],

            "latest_turnover_change_percent":
                latest_record[
                    "turnover_change_percent"
                ],

            "latest_limit_up_count":
                latest_record[
                    "limit_up_count"
                ],

            "latest_second_board_count":
                latest_record[
                    "second_board_count"
                ],

            "latest_high_board_count":
                latest_record[
                    "high_board_count"
                ],

            "latest_limit_down_count":
                latest_record[
                    "limit_down_count"
                ],
        }

    except Exception:
        database_session.rollback()
        raise

    finally:
        database_session.close()


def build_argument_parser(
) -> argparse.ArgumentParser:
    """
    创建命令行参数解析器。
    """

    parser = argparse.ArgumentParser(
        description=(
            "StockLab历史市场复盘生成服务"
        )
    )

    parser.add_argument(
        "--start",
        required=True,
        type=parse_date,
        help="开始日期，例如2026-01-01",
    )

    parser.add_argument(
        "--end",
        required=True,
        type=parse_date,
        help="结束日期，例如2026-06-22",
    )

    return parser


if __name__ == "__main__":
    argument_parser = (
        build_argument_parser()
    )

    arguments = (
        argument_parser.parse_args()
    )

    result = build_historical_reviews(
        start_date=arguments.start,
        end_date=arguments.end,
    )

    print()
    print("历史市场复盘生成完成。")

    print(
        "日期范围：",
        result["start_date"],
        "至",
        result["end_date"],
    )

    print(
        "市场复盘数量：",
        result[
            "market_review_count"
        ],
    )

    print(
        "行业复盘数量：",
        result[
            "sector_review_count"
        ],
    )

    print()
    print("最新交易日结果：")

    print(
        "日期：",
        result["latest_trade_date"],
    )

    print(
        "两市成交额：",
        round(
            result[
                "latest_total_turnover"
            ] / 100_000_000,
            2,
        ),
        "亿元",
    )

    previous_turnover = result[
        "latest_previous_turnover"
    ]

    if previous_turnover is None:
        print(
            "上一交易日成交额：暂无"
        )
    else:
        print(
            "上一交易日成交额：",
            round(
                previous_turnover
                / 100_000_000,
                2,
            ),
            "亿元",
        )

        print(
            "成交额变化：",
            round(
                result[
                    "latest_turnover_change"
                ] / 100_000_000,
                2,
            ),
            "亿元",
        )

        print(
            "变化比例：",
            f"{result['latest_turnover_change_percent']:+.2f}%",
        )

    print(
        "涨停：",
        result[
            "latest_limit_up_count"
        ],
    )

    print(
        "二连板：",
        result[
            "latest_second_board_count"
        ],
    )

    print(
        "三连板及以上：",
        result[
            "latest_high_board_count"
        ],
    )

    print(
        "跌停：",
        result[
            "latest_limit_down_count"
        ],
    )