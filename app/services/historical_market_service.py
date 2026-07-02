# -*- Coding = utf-8 -*-
# @Time: 2026/6/23 10:48
# @Author: MrWu
# @File: historical_market_service.py
# @Software: PyCharm


"""

historical_market_service
历史行情服务

"""
import argparse
import json
import time
from collections import deque
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Callable

import akshare as ak
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Stock, StockDailyBar


PROJECT_ROOT = (
    Path(__file__)
    .resolve()
    .parents[2]
)

FAILED_RECORD_FILE = (
    PROJECT_ROOT
    / "data"
    / "historical_market_failures.json"
)

# 为了准确计算回填开始日期附近的：
# 1. 连板数
# 2. 近10个交易日涨停次数
# 查询时额外向前读取60个自然日。
HISTORY_BUFFER_DAYS = 60


def parse_date(
    value: str,
) -> date:
    """
    将 YYYY-MM-DD 字符串转换为日期。
    """

    try:
        return date.fromisoformat(
            value
        )
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "日期格式必须为 YYYY-MM-DD"
        ) from error


# 将东方财富数值字段安全转换为浮点数。
def safe_float(
    value: Any,
) -> float | None:
    """
    将东方财富字段安全转换为浮点数。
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


def safe_int(
    value: Any,
    default: int = 0,
) -> int:
    """
    将字符串安全转换为整数。
    """

    if value is None:
        return default

    clean_value = str(
        value
    ).strip()

    if not clean_value:
        return default

    try:
        return int(
            float(clean_value)
        )
    except (
        TypeError,
        ValueError,
    ):
        return default


def safe_decimal(
    value: Any,
) -> Decimal | None:
    """
    将价格安全转换为Decimal。

    涨跌停价计算使用Decimal，
    避免浮点数精度误差。
    """

    if value is None:
        return None

    clean_value = str(
        value
    ).strip()

    if not clean_value:
        return None

    try:
        return Decimal(
            clean_value
        )
    except (
        InvalidOperation,
        ValueError,
    ):
        return None


def normalize_industry(
    value: str | None,
) -> str:
    """
    统一行业名称。
    """

    if value is None:
        return "未分类"

    clean_value = str(
        value
    ).strip()

    return clean_value or "未分类"


# 统一股票交易所代码。
def normalize_exchange(
    stock: Stock,
) -> str:
    """
    统一交易所代码。
    """

    exchange = str(
        stock.exchange or ""
    ).strip().upper()

    if exchange in {
        "SH",
        "SZ",
    }:
        return exchange

    return (
        "SH"
        if str(stock.code).startswith("6")
        else "SZ"
    )


def get_limit_ratio(
    stock_code: str,
    is_st: bool,
) -> Decimal:
    """
    返回近期A股涨跌幅限制比例。

    创业板、科创板：20%
    深市主板ST：5%
    其他沪深主板：10%
    """

    clean_code = str(
        stock_code
    ).strip().zfill(6)

    # 创业板。
    if clean_code.startswith(
        (
            "300",
            "301",
        )
    ):
        return Decimal("0.20")

    # 科创板。
    if clean_code.startswith(
        (
            "688",
            "689",
        )
    ):
        return Decimal("0.20")

    # 深市主板风险警示股票。
    if (
        is_st
        and clean_code.startswith(
            (
                "000",
                "001",
                "002",
                "003",
            )
        )
    ):
        return Decimal("0.05")

    return Decimal("0.10")


def calculate_limit_status(
    stock_code: str,
    close_value: Any,
    preclose_value: Any,
    trade_status: int,
    is_st: bool,
) -> tuple[bool, bool]:
    """
    根据未复权收盘价和前收盘价，
    精确判断当日涨停、跌停。
    """

    if trade_status != 1:
        return False, False

    close_price = safe_decimal(
        close_value
    )

    preclose_price = safe_decimal(
        preclose_value
    )

    if (
        close_price is None
        or preclose_price is None
        or preclose_price <= 0
    ):
        return False, False

    limit_ratio = get_limit_ratio(
        stock_code=stock_code,
        is_st=is_st,
    )

    limit_up_price = (
        preclose_price
        * (
            Decimal("1")
            + limit_ratio
        )
    ).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )

    limit_down_price = (
        preclose_price
        * (
            Decimal("1")
            - limit_ratio
        )
    ).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )

    return (
        close_price == limit_up_price,
        close_price == limit_down_price,
    )


# 从东方财富查询单只股票的未复权历史日线。
def query_stock_history(
    stock: Stock,
    start_date: date,
    end_date: date,
) -> list[dict[str, str]]:
    """
    从东方财富查询单只股票历史日线。

    查询日期会额外向前扩展，
    用于计算回填开始日期附近的连板数据。
    """

    query_start_date = (
        start_date
        - timedelta(
            days=HISTORY_BUFFER_DAYS
        )
    )

    frame = ak.stock_zh_a_hist(
        symbol=stock.code,
        period="daily",
        start_date=(
            query_start_date.strftime(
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
    rows: list[dict[str, str]] = []
    stock_name = str(
        stock.name or ""
    ).strip().upper()
    is_st = stock_name.startswith(
        (
            "ST",
            "*ST",
            "S*ST",
        )
    )

    if frame is None or frame.empty:
        return rows

    for _, source_row in frame.iterrows():
        close_price = safe_float(
            source_row.get("收盘")
        )
        change_amount = safe_float(
            source_row.get("涨跌额")
        )
        preclose_price = (
            close_price - change_amount
            if (
                close_price is not None
                and change_amount is not None
            )
            else None
        )
        trade_date_value = source_row.get(
            "日期"
        )
        trade_date_text = (
            trade_date_value.strftime(
                "%Y-%m-%d"
            )
            if hasattr(
                trade_date_value,
                "strftime",
            )
            else str(trade_date_value)
        )
        rows.append(
            {
                "date":
                    trade_date_text,
                "code":
                    stock.code,
                "open":
                    str(
                        source_row.get(
                            "开盘",
                            "",
                        )
                    ),
                "high":
                    str(
                        source_row.get(
                            "最高",
                            "",
                        )
                    ),
                "low":
                    str(
                        source_row.get(
                            "最低",
                            "",
                        )
                    ),
                "close":
                    str(
                        source_row.get(
                            "收盘",
                            "",
                        )
                    ),
                "preclose":
                    (
                        str(preclose_price)
                        if preclose_price
                        is not None
                        else ""
                    ),
                "volume":
                    str(
                        source_row.get(
                            "成交量",
                            "",
                        )
                    ),
                "amount":
                    str(
                        source_row.get(
                            "成交额",
                            "",
                        )
                    ),
                "turn":
                    str(
                        source_row.get(
                            "换手率",
                            "",
                        )
                    ),
                "tradestatus":
                    "1",
                "pctChg":
                    str(
                        source_row.get(
                            "涨跌幅",
                            "",
                        )
                    ),
                "isST":
                    "1" if is_st else "0",
            }
        )

    rows.sort(
        key=lambda item:
            item.get(
                "date",
                "",
            )
    )

    return rows


# 将东方财富历史行情转换为数据库记录并计算涨跌停指标。
def build_stock_daily_records(
    stock: Stock,
    rows: list[dict[str, str]],
    save_start_date: date,
    save_end_date: date,
) -> list[dict[str, Any]]:
    """
    把东方财富历史行情转换为数据库记录。

    同时计算：
    1. 涨停、跌停
    2. 当前连续涨停天数
    3. 最近10个交易日涨停次数
    """

    records: list[
        dict[str, Any]
    ] = []

    recent_limit_flags: deque[
        bool
    ] = deque(
        maxlen=10
    )

    current_limit_streak = 0

    exchange = normalize_exchange(
        stock
    )

    industry = normalize_industry(
        stock.industry
    )

    for row in rows:
        date_text = row.get(
            "date",
            "",
        )

        if not date_text:
            continue

        try:
            trade_date = (
                date.fromisoformat(
                    date_text
                )
            )
        except ValueError:
            continue

        trade_status = safe_int(
            row.get(
                "tradestatus"
            ),
            default=0,
        )

        is_st = (
            row.get(
                "isST"
            ) == "1"
        )

        (
            is_limit_up,
            is_limit_down,
        ) = calculate_limit_status(
            stock_code=stock.code,
            close_value=row.get(
                "close"
            ),
            preclose_value=row.get(
                "preclose"
            ),
            trade_status=trade_status,
            is_st=is_st,
        )

        # 只把正常交易日加入近10日统计。
        if trade_status == 1:
            recent_limit_flags.append(
                is_limit_up
            )

            if is_limit_up:
                current_limit_streak += 1
            else:
                current_limit_streak = 0

        limit_up_count_10d = sum(
            1
            for flag in recent_limit_flags
            if flag
        )

        # 缓冲日期只参与指标计算，
        # 不写入数据库。
        if (
            trade_date
            < save_start_date
            or trade_date
            > save_end_date
        ):
            continue

        records.append(
            {
                "trade_date":
                    trade_date,

                "code":
                    stock.code,

                "name":
                    stock.name,

                "exchange":
                    exchange,

                "industry":
                    industry,

                "open_price":
                    safe_float(
                        row.get("open")
                    ),

                "high_price":
                    safe_float(
                        row.get("high")
                    ),

                "low_price":
                    safe_float(
                        row.get("low")
                    ),

                "close_price":
                    safe_float(
                        row.get("close")
                    ),

                "preclose_price":
                    safe_float(
                        row.get("preclose")
                    ),

                "volume":
                    safe_float(
                        row.get("volume")
                    ),

                "amount":
                    safe_float(
                        row.get("amount")
                    ),

                "turnover_rate":
                    safe_float(
                        row.get("turn")
                    ),

                "change_percent":
                    safe_float(
                        row.get("pctChg")
                    ),

                "trade_status":
                    trade_status,

                "is_st":
                    is_st,

                "is_limit_up":
                    is_limit_up,

                "is_limit_down":
                    is_limit_down,

                "limit_streak": (
                    current_limit_streak
                    if is_limit_up
                    else 0
                ),

                "limit_up_count_10d":
                    limit_up_count_10d,

                "updated_at":
                    datetime.now(),
            }
        )

    return records


def upsert_stock_daily_bars(
    database_session: Session,
    records: list[
        dict[str, Any]
    ],
) -> None:
    """
    批量新增或更新历史日行情。

    唯一键：
    trade_date + code
    """

    if not records:
        return

    insert_statement = sqlite_insert(
        StockDailyBar
    )

    upsert_statement = (
        insert_statement
        .on_conflict_do_update(
            index_elements=[
                StockDailyBar.trade_date,
                StockDailyBar.code,
            ],
            set_={
                "name":
                    insert_statement
                    .excluded
                    .name,

                "exchange":
                    insert_statement
                    .excluded
                    .exchange,

                "industry":
                    insert_statement
                    .excluded
                    .industry,

                "open_price":
                    insert_statement
                    .excluded
                    .open_price,

                "high_price":
                    insert_statement
                    .excluded
                    .high_price,

                "low_price":
                    insert_statement
                    .excluded
                    .low_price,

                "close_price":
                    insert_statement
                    .excluded
                    .close_price,

                "preclose_price":
                    insert_statement
                    .excluded
                    .preclose_price,

                "volume":
                    insert_statement
                    .excluded
                    .volume,

                "amount":
                    insert_statement
                    .excluded
                    .amount,

                "turnover_rate":
                    insert_statement
                    .excluded
                    .turnover_rate,

                "change_percent":
                    insert_statement
                    .excluded
                    .change_percent,

                "trade_status":
                    insert_statement
                    .excluded
                    .trade_status,

                "is_st":
                    insert_statement
                    .excluded
                    .is_st,

                "is_limit_up":
                    insert_statement
                    .excluded
                    .is_limit_up,

                "is_limit_down":
                    insert_statement
                    .excluded
                    .is_limit_down,

                "limit_streak":
                    insert_statement
                    .excluded
                    .limit_streak,

                "limit_up_count_10d":
                    insert_statement
                    .excluded
                    .limit_up_count_10d,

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


def save_failed_records(
    failed_items: list[
        dict[str, str]
    ],
) -> None:
    """
    保存同步失败的股票，
    方便后续单独重试。
    """

    FAILED_RECORD_FILE.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    FAILED_RECORD_FILE.write_text(
        json.dumps(
            failed_items,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


# 批量回填东方财富股票历史日行情。
def sync_historical_market(
    start_date: date,
    end_date: date,
    offset: int = 0,
    stock_limit: int | None = None,
    batch_size: int = 1000,
    sleep_seconds: float = 1.0,
    progress_callback: (
        Callable[
            [dict[str, Any]],
            None,
        ]
        | None
    ) = None,
) -> dict[str, Any]:
    """
    批量回填股票历史日行情。

    offset：
    从第几只股票开始。

    stock_limit：
    本次最多处理多少只股票。
    None表示处理剩余全部股票。
    """

    if end_date < start_date:
        raise ValueError(
            "结束日期不能早于开始日期。"
        )

    database_session = SessionLocal()

    try:
        stocks = list(
            database_session.scalars(
                select(Stock)
                .order_by(
                    Stock.code.asc()
                )
            ).all()
        )

        if not stocks:
            raise RuntimeError(
                "stocks 表中没有股票，"
                "请先同步股票池。"
            )

        selected_stocks = stocks[
            offset:
        ]

        if stock_limit is not None:
            selected_stocks = (
                selected_stocks[
                    :stock_limit
                ]
            )

        if not selected_stocks:
            raise RuntimeError(
                "当前 offset 和 limit "
                "没有选中任何股票。"
            )

        print()
        print(
            "回填日期范围：",
            start_date,
            "至",
            end_date,
        )

        print(
            "股票总池数量：",
            len(stocks),
        )

        print(
            "本次起始偏移：",
            offset,
        )

        print(
            "本次处理数量：",
            len(selected_stocks),
        )

        record_buffer: list[
            dict[str, Any]
        ] = []

        failed_items: list[
            dict[str, str]
        ] = []

        processed_row_count = 0
        success_stock_count = 0

        total_stock_count = len(
            selected_stocks
        )

        for index, stock in enumerate(
            selected_stocks,
            start=1,
        ):
            try:
                rows = query_stock_history(
                    stock=stock,
                    start_date=start_date,
                    end_date=end_date,
                )

                records = (
                    build_stock_daily_records(
                        stock=stock,
                        rows=rows,
                        save_start_date=(
                            start_date
                        ),
                        save_end_date=(
                            end_date
                        ),
                    )
                )

                record_buffer.extend(
                    records
                )

                success_stock_count += 1

                while (
                    len(record_buffer)
                    >= batch_size
                ):
                    current_batch = (
                        record_buffer[
                            :batch_size
                        ]
                    )

                    upsert_stock_daily_bars(
                        database_session=(
                            database_session
                        ),
                        records=current_batch,
                    )

                    database_session.commit()

                    processed_row_count += len(
                        current_batch
                    )

                    del record_buffer[
                        :batch_size
                    ]

            except Exception as error:
                database_session.rollback()

                failed_items.append(
                    {
                        "code":
                            stock.code,

                        "name":
                            stock.name,

                        "message":
                            str(error),
                    }
                )

                print(
                    "同步失败：",
                    stock.code,
                    stock.name,
                    str(error),
                )

            if (
                index % 10 == 0
                or index == total_stock_count
            ):
                print(
                    "历史行情回填进度："
                    f"{index}"
                    f"/{total_stock_count}，"
                    "已写入/更新："
                    f"{processed_row_count}条，"
                    "失败股票："
                    f"{len(failed_items)}只"
                )

            if progress_callback is not None:
                progress_callback(
                    {
                        "current":
                            index,
                        "total":
                            total_stock_count,
                        "code":
                            stock.code,
                        "name":
                            stock.name,
                        "success_total":
                            success_stock_count,
                        "failed_total":
                            len(failed_items),
                        "processed_row_total":
                            processed_row_count
                            + len(
                                record_buffer
                            ),
                    }
                )

            if sleep_seconds > 0:
                time.sleep(
                    sleep_seconds
                )

        # 写入不足一个批次的剩余记录。
        if record_buffer:
            upsert_stock_daily_bars(
                database_session=(
                    database_session
                ),
                records=record_buffer,
            )

            database_session.commit()

            processed_row_count += len(
                record_buffer
            )

        save_failed_records(
            failed_items
        )

        return {
            "start_date":
                start_date.isoformat(),

            "end_date":
                end_date.isoformat(),

            "offset":
                offset,

            "requested_stock_count":
                total_stock_count,

            "success_stock_count":
                success_stock_count,

            "failed_stock_count":
                len(failed_items),

            "processed_row_count":
                processed_row_count,

            "failed_items":
                failed_items,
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
            "StockLab历史日行情回填服务"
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

    parser.add_argument(
        "--offset",
        type=int,
        default=0,
        help="从第几只股票开始，默认0",
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="本次最多处理多少只股票",
    )

    parser.add_argument(
        "--batch-size",
        type=int,
        default=1000,
        help="数据库每批写入行数",
    )

    parser.add_argument(
        "--sleep",
        type=float,
        default=0.03,
        help="每只股票查询后的等待秒数",
    )

    parser.add_argument(
        "--strict",
        action="store_true",
        help="存在任意失败股票时返回失败退出码",
    )

    return parser


if __name__ == "__main__":
    argument_parser = (
        build_argument_parser()
    )

    arguments = (
        argument_parser.parse_args()
    )

    result = sync_historical_market(
        start_date=arguments.start,
        end_date=arguments.end,
        offset=max(
            arguments.offset,
            0,
        ),
        stock_limit=(
            arguments.limit
            if (
                arguments.limit
                is None
                or arguments.limit > 0
            )
            else None
        ),
        batch_size=max(
            arguments.batch_size,
            100,
        ),
        sleep_seconds=max(
            arguments.sleep,
            0.0,
        ),
    )

    print()
    print(
        "历史行情回填完成。"
    )

    print(
        "日期范围：",
        result["start_date"],
        "至",
        result["end_date"],
    )

    print(
        "请求股票数量：",
        result[
            "requested_stock_count"
        ],
    )

    print(
        "成功股票数量：",
        result[
            "success_stock_count"
        ],
    )

    print(
        "失败股票数量：",
        result[
            "failed_stock_count"
        ],
    )

    print(
        "写入或更新记录数量：",
        result[
            "processed_row_count"
        ],
    )

    if result["failed_items"]:
        print()
        print(
            "失败记录已保存到：",
            FAILED_RECORD_FILE,
        )

    if (
        arguments.strict
        and result["failed_stock_count"] > 0
    ):
        raise SystemExit(
            "严格模式校验失败："
            f"{result['failed_stock_count']}"
            "只股票同步失败。"
        )
