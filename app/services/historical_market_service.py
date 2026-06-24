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
from typing import Any

import baostock as bs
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


def safe_float(
    value: Any,
) -> float | None:
    """
    将BaoStock字符串安全转换为浮点数。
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


def convert_to_baostock_code(
    stock_code: str,
) -> str:
    """
    将六位股票代码转换为BaoStock格式。

    600000 -> sh.600000
    688001 -> sh.688001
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

    baostock_code = (
        convert_to_baostock_code(
            stock.code
        )
    )

    return (
        "SH"
        if baostock_code.startswith(
            "sh."
        )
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


def query_stock_history(
    stock: Stock,
    start_date: date,
    end_date: date,
) -> list[dict[str, str]]:
    """
    从BaoStock查询单只股票历史日线。

    查询日期会额外向前扩展，
    用于计算回填开始日期附近的连板数据。
    """

    query_start_date = (
        start_date
        - timedelta(
            days=HISTORY_BUFFER_DAYS
        )
    )

    fields = (
        "date,"
        "code,"
        "open,"
        "high,"
        "low,"
        "close,"
        "preclose,"
        "volume,"
        "amount,"
        "turn,"
        "tradestatus,"
        "pctChg,"
        "isST"
    )

    query_result = (
        bs.query_history_k_data_plus(
            convert_to_baostock_code(
                stock.code
            ),
            fields,
            start_date=(
                query_start_date
                .isoformat()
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
            f"{stock.code} "
            f"{stock.name} "
            "历史行情查询失败："
            f"{query_result.error_msg}"
        )

    rows: list[
        dict[str, str]
    ] = []

    while query_result.next():
        row = dict(
            zip(
                query_result.fields,
                query_result
                .get_row_data(),
            )
        )

        rows.append(
            row
        )

    rows.sort(
        key=lambda item:
            item.get(
                "date",
                "",
            )
    )

    return rows


def build_stock_daily_records(
    stock: Stock,
    rows: list[dict[str, str]],
    save_start_date: date,
    save_end_date: date,
) -> list[dict[str, Any]]:
    """
    把BaoStock历史行情转换为数据库记录。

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


def sync_historical_market(
    start_date: date,
    end_date: date,
    offset: int = 0,
    stock_limit: int | None = None,
    batch_size: int = 1000,
    sleep_seconds: float = 0.03,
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

    login_result = None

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
        if (
            login_result is not None
            and login_result.error_code
            == "0"
        ):
            bs.logout()

            print(
                "BaoStock已安全退出。"
            )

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
