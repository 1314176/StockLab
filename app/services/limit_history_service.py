# -*- Coding = utf-8 -*-
# @Time: 2026/6/22 17:24
# @Author: MrWu
# @File: limit_history_service.py
# @Software: PyCharm


# Python 标准库
import time
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

# 第三方库
import baostock as bs
from sqlalchemy import (
    func,
    select,
)

# 项目内部模块
from app.database import SessionLocal
from app.models import (
    MarketDailyReview,
    SectorDailyReview,
    StockDailyReview,
)

# 从今天的涨停候选中选一只科创板股票测试。
TEST_STOCK_CODE = "688496"

# 当前市场复盘日期。
TEST_TRADE_DATE = "2026-06-22"

# 向前查询45个自然日，
# 通常足够覆盖最近10至20个交易日。
HISTORY_CALENDAR_DAYS = 45

# 单只股票历史K线最大查询次数。
BAOSTOCK_QUERY_ATTEMPTS = 3

# 查询失败后等待多久再重试。
BAOSTOCK_RETRY_WAIT_SECONDS = 2.0

# 每只股票查询后的短暂间隔，避免请求过快。
BAOSTOCK_REQUEST_INTERVAL_SECONDS = 0.15

# 连续查询多少只股票后主动重新登录一次。
BAOSTOCK_RECONNECT_EVERY = 30


def convert_to_baostock_code(
    stock_code: str,
) -> str:
    """
    将6位股票代码转换为BaoStock格式。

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


def to_decimal(
    value: Any,
) -> Decimal | None:
    """
    将接口字符串安全转换为Decimal。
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
    except Exception:
        return None


def get_limit_ratio(
    stock_code: str,
    is_st: bool,
) -> Decimal:
    """
    返回股票对应的涨跌幅限制比例。

    返回值：
    0.05
    0.10
    0.20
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

    # 沪市主板及普通深市主板。
    return Decimal("0.10")


def calculate_limit_up_price(
    preclose: Decimal,
    limit_ratio: Decimal,
) -> Decimal:
    """
    根据前收盘价计算涨停价。

    股票最小价格变动单位按0.01元处理。
    """

    return (
        preclose
        * (
            Decimal("1")
            + limit_ratio
        )
    ).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )


def analyze_history_row(
    row: dict[str, str],
    stock_code: str,
) -> dict[str, Any] | None:
    """
    分析一条历史日K数据。
    """

    if row.get("tradestatus") != "1":
        return None

    close_price = to_decimal(
        row.get("close")
    )

    preclose_price = to_decimal(
        row.get("preclose")
    )

    if (
        close_price is None
        or preclose_price is None
        or preclose_price <= 0
    ):
        return None

    is_st = (
        row.get("isST") == "1"
    )

    limit_ratio = get_limit_ratio(
        stock_code=stock_code,
        is_st=is_st,
    )

    limit_up_price = (
        calculate_limit_up_price(
            preclose=preclose_price,
            limit_ratio=limit_ratio,
        )
    )

    return {
        "date": row.get("date", ""),
        "close": close_price,
        "preclose": preclose_price,
        "pct_chg": row.get(
            "pctChg",
            "",
        ),
        "is_st": is_st,
        "limit_ratio": limit_ratio,
        "limit_up_price":
            limit_up_price,
        "is_limit_up": (
            close_price
            == limit_up_price
        ),
    }


def _query_stock_history_once(
    stock_code: str,
    trade_date: str,
) -> list[dict[str, Any]]:
    """
    在已经登录BaoStock的情况下，
    查询并分析指定股票的历史日K。
    """

    end_date = date.fromisoformat(
        trade_date
    )

    start_date = (
        end_date
        - timedelta(
            days=HISTORY_CALENDAR_DAYS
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
        "close,"
        "preclose,"
        "tradestatus,"
        "pctChg,"
        "isST"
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
            f"{stock_code}历史K线查询失败："
            f"{query_result.error_msg}"
        )

    analyzed_rows: list[
        dict[str, Any]
    ] = []

    while query_result.next():
        raw_row = dict(
            zip(
                query_result.fields,
                query_result.get_row_data(),
            )
        )

        analyzed_row = analyze_history_row(
            row=raw_row,
            stock_code=stock_code,
        )

        if analyzed_row is None:
            continue

        analyzed_rows.append(
            analyzed_row
        )

    analyzed_rows.sort(
        key=lambda item: item["date"]
    )
    return analyzed_rows

# 增加 BaoStock 重连函数
def reconnect_baostock(
        reason: str,
) -> None:
    """
    重新建立BaoStock连接。
    """

    print(
        "正在重新连接BaoStock：",
        reason,
    )

    try:
        bs.logout()
    except Exception:
        pass

    time.sleep(
        BAOSTOCK_RETRY_WAIT_SECONDS
    )

    login_result = bs.login()

    if login_result.error_code != "0":
        raise RuntimeError(
            "BaoStock重新登录失败："
            f"{login_result.error_msg}"
        )

    print("BaoStock重新连接成功。")




## 增加带重试的查询函数
def query_stock_history(
    stock_code: str,
    trade_date: str,
) -> list[dict[str, Any]]:
    """
    带自动重试和重连的历史K线查询。
    """

    last_error: Exception | None = None

    for attempt in range(
        1,
        BAOSTOCK_QUERY_ATTEMPTS + 1,
    ):
        try:
            return _query_stock_history_once(
                stock_code=stock_code,
                trade_date=trade_date,
            )

        except Exception as error:
            last_error = error

            print(
                f"{stock_code}历史K线查询失败，"
                f"第{attempt}/"
                f"{BAOSTOCK_QUERY_ATTEMPTS}次："
                f"{error}"
            )

            if attempt >= BAOSTOCK_QUERY_ATTEMPTS:
                break

            reconnect_baostock(
                reason=(
                    f"{stock_code}查询异常，"
                    f"准备第{attempt + 1}次请求"
                )
            )

    raise RuntimeError(
        f"{stock_code}历史K线连续"
        f"{BAOSTOCK_QUERY_ATTEMPTS}次查询失败："
        f"{last_error}"
    )


def calculate_limit_statistics(
    history_rows: list[
        dict[str, Any]
    ],
    trade_date: str,
    current_is_limit_up: bool,
) -> dict[str, int]:
    """
    结合历史K线与今日复盘结果计算：

    1. 近10个交易日涨停次数；
    2. 当前连续涨停天数。

    BaoStock只负责提供目标日期之前的历史数据；
    今日是否涨停使用StockDailyReview中的复盘结果。
    """

    # 只保留目标交易日之前的数据。
    # 如果BaoStock已经包含当日日K，也不会重复计算。
    previous_rows = [
        row
        for row in history_rows
        if row["date"] < trade_date
    ]

    # 今日占据最近10个交易日中的1天，
    # 所以历史部分只取前9个交易日。
    previous_nine_rows = (
        previous_rows[-9:]
    )

    limit_up_count_10d = sum(
        1
        for row in previous_nine_rows
        if row["is_limit_up"]
    )

    # 今日涨停再加1次。
    if current_is_limit_up:
        limit_up_count_10d += 1

    current_streak = 0

    if current_is_limit_up:
        # 今日涨停先记作1板。
        current_streak = 1

        # 再从上一交易日开始向前检查。
        for row in reversed(
            previous_rows
        ):
            if not row["is_limit_up"]:
                break

            current_streak += 1

    return {
        "limit_up_count_10d":
            limit_up_count_10d,

        "current_streak":
            current_streak,
    }

def sync_limit_history_to_database() -> dict[str, Any]:
    """
    批量处理当天的涨停候选股票。

    功能：
    1. 使用历史K线精确确认当日涨停；
    2. 计算近10个交易日涨停次数；
    3. 计算当前连续涨停天数；
    4. 更新二连板和三连板及以上数量；
    5. 更新行业涨停数量。
    """

    database_session = SessionLocal()

    print("正在登录BaoStock……")

    login_result = bs.login()

    if login_result.error_code != "0":
        database_session.close()

        raise RuntimeError(
            "BaoStock登录失败："
            f"{login_result.error_msg}"
        )

    print("BaoStock登录成功。")

    try:
        latest_trade_date = (
            database_session.scalar(
                select(
                    func.max(
                        MarketDailyReview.trade_date
                    )
                )
            )
        )

        if latest_trade_date is None:
            raise ValueError(
                "没有市场复盘数据，"
                "请先运行market_review_service。"
            )

        market_review = (
            database_session.scalar(
                select(MarketDailyReview)
                .where(
                    MarketDailyReview.trade_date
                    == latest_trade_date
                )
            )
        )

        if market_review is None:
            raise ValueError(
                "没有找到最新市场复盘汇总。"
            )

        candidate_stocks = list(
            database_session.scalars(
                select(StockDailyReview)
                .where(
                    StockDailyReview.trade_date
                    == latest_trade_date,

                    StockDailyReview.is_limit_up
                    .is_(True),
                )
                .order_by(
                    StockDailyReview.code.asc()
                )
            ).all()
        )

        # 连板统计不处理 ST、*ST、S*ST 风险警示股票。
        candidate_stocks = [
            stock
            for stock in candidate_stocks
            if (
                not bool(stock.is_st)
                and not (
                    stock.name
                    or ""
                )
                .strip()
                .upper()
                .startswith(
                    (
                        "ST",
                        "*ST",
                        "S*ST",
                    )
                )
            )
        ]

        sector_reviews = list(
            database_session.scalars(
                select(SectorDailyReview)
                .where(
                    SectorDailyReview.trade_date
                    == latest_trade_date
                )
            ).all()
        )

        print()
        print(
            "复盘日期：",
            latest_trade_date,
        )

        print(
            "待验证涨停候选数量：",
            len(candidate_stocks),
        )

        trade_date_text = (
            latest_trade_date.isoformat()
        )

        total_count = len(
            candidate_stocks
        )

        # 真正无法处理的股票数量。
        skipped_count = 0

        # BaoStock只更新到上一交易日，
        # 但仍可以正常参与计算的股票数量。
        history_lag_count = 0

        # 已完成历史统计的股票代码。
        validated_codes: set[str] = set()

        for index, stock in enumerate(
            candidate_stocks,
            start=1,
        ):

            # 长时间连续查询可能被服务器主动断开。
            # 每处理30只股票主动重新建立一次连接。
            if (
                index > 1
                and (
                    index - 1
                )
                % BAOSTOCK_RECONNECT_EVERY
                == 0
            ):
                reconnect_baostock(
                    reason=(
                        "已连续处理"
                        f"{index - 1}只股票"
                    )
                )

            try:
                history_rows = (
                    query_stock_history(
                        stock_code=stock.code,
                        trade_date=trade_date_text,
                    )
                )

            except Exception as error:
                skipped_count += 1

                print(
                    "跳过历史K线查询失败股票："
                    f"{stock.code} {stock.name}，"
                    f"原因={error}"
                )

                continue

            time.sleep(
                BAOSTOCK_REQUEST_INTERVAL_SECONDS
            )

            if not history_rows:
                skipped_count += 1

                print(
                    "跳过无历史K线股票："
                    f"{stock.code} {stock.name}"
                )

                continue

            latest_history = (
                history_rows[-1]
            )
            # 修改日期校验
            if (
                    latest_history["date"]
                    != trade_date_text
            ):
                history_lag_count += 1

                print(
                    "BaoStock当日日K尚未更新，"
                    "改用今日复盘结果计算："
                    f"{stock.code} {stock.name}，"
                    f"目标日期={trade_date_text}，"
                    "历史最新日期="
                    f"{latest_history['date']}"
                )

            # BaoStock只负责提供此前交易日历史。
            # 今日是否涨停使用数据库中的当日复盘结果。
            exact_is_limit_up = bool(
                stock.is_limit_up
            )

            statistics = (
                calculate_limit_statistics(
                    history_rows=history_rows,
                    trade_date=trade_date_text,
                    current_is_limit_up=(
                        exact_is_limit_up
                    ),
                )
            )

            stock.is_limit_up = (
                exact_is_limit_up
            )

            stock.limit_up_count_10d = (
                statistics[
                    "limit_up_count_10d"
                ]
            )

            stock.limit_streak = (
                statistics[
                    "current_streak"
                ]
                if exact_is_limit_up
                else 0
            )

            stock.updated_at = (
                datetime.now()
            )

            validated_codes.add(
                stock.code
            )

            if (
                index % 10 == 0
                or index == total_count
            ):
                print(
                    "历史涨停验证进度："
                    f"{index}/{total_count}"
                )

        validated_count = len(
            validated_codes
        )

        skip_ratio = (
            skipped_count
            / total_count
            if total_count > 0
            else 0.0
        )

        # 只有真正无法处理的股票过多时，
        # 才阻止本次数据写入。
        if (
                total_count > 0
                and (
                validated_count == 0
                or skip_ratio >= 0.20
        )
        ):
            raise RuntimeError(
                "历史涨停数据有效率过低："
                f"候选股票={total_count}只，"
                f"成功处理={validated_count}只，"
                f"真正跳过={skipped_count}只，"
                f"跳过比例={skip_ratio:.2%}。"
                "本次不写入连板统计。"
            )

        # 把当前循环中的修改先写入会话，
        # 后续统计使用更新后的结果。
        database_session.flush()

        exact_limit_up_stocks = [
            stock
            for stock in candidate_stocks
            if (
                    stock.code
                    in validated_codes
                    and stock.is_limit_up
            )
        ]

        second_board_stocks = [
            stock
            for stock in exact_limit_up_stocks
            if stock.limit_streak == 2
        ]

        high_board_stocks = [
            stock
            for stock in exact_limit_up_stocks
            if stock.limit_streak >= 3
        ]

        limit_up_by_industry = Counter(
            stock.industry
            for stock in exact_limit_up_stocks
        )

        # 重新写入各行业精确涨停数量。
        for sector in sector_reviews:
            sector.limit_up_count = (
                limit_up_by_industry.get(
                    sector.industry,
                    0,
                )
            )

            sector.updated_at = (
                datetime.now()
            )

        market_review.limit_up_count = (
            len(exact_limit_up_stocks)
        )

        market_review.second_board_count = (
            len(second_board_stocks)
        )

        market_review.high_board_count = (
            len(high_board_stocks)
        )

        market_review.updated_at = (
            datetime.now()
        )

        database_session.commit()

        streak_distribution = Counter(
            stock.limit_streak
            for stock in exact_limit_up_stocks
        )

        ordered_limit_up_stocks = sorted(
            exact_limit_up_stocks,
            key=lambda stock: (
                stock.limit_streak,
                stock.limit_up_count_10d,
                stock.change_percent
                if stock.change_percent
                is not None
                else 0.0,
            ),
            reverse=True,
        )

        return {
            "trade_date":
                trade_date_text,

            "candidate_count":
                total_count,

            "validated_count":
                validated_count,

            "history_lag_count":
                history_lag_count,

            "skipped_count":
                skipped_count,

            "exact_limit_up_count":
                len(
                    exact_limit_up_stocks
                ),

            "second_board_count":
                len(
                    second_board_stocks
                ),

            "high_board_count":
                len(
                    high_board_stocks
                ),

            "streak_distribution":
                dict(
                    streak_distribution
                ),

            "limit_up_industries":
                limit_up_by_industry
                .most_common(),

            "limit_up_stocks":
                ordered_limit_up_stocks,
        }

    except Exception:
        database_session.rollback()
        raise

    finally:
        bs.logout()

        print("BaoStock已安全退出。")

        database_session.close()

if __name__ == "__main__":
    result = (
        sync_limit_history_to_database()
    )

    print()
    print("批量历史涨停统计完成。")

    print(
        "复盘日期：",
        result["trade_date"],
    )

    print(
        "原涨停候选数量：",
        result["candidate_count"],
    )

    print(
        "成功处理数量：",
        result["validated_count"],
    )

    print(
        "BaoStock当日日K滞后数量：",
        result["history_lag_count"],
    )

    print(
        "真正跳过数量：",
        result["skipped_count"],
    )

    print(
        "精确涨停数量：",
        result["exact_limit_up_count"],
    )

    print(
        "二连板数量：",
        result["second_board_count"],
    )

    print(
        "三连板及以上数量：",
        result["high_board_count"],
    )

    print(
        "跳过股票数量：",
        result["skipped_count"],
    )

    print()
    print("连板高度分布：")

    for streak, count in sorted(
        result[
            "streak_distribution"
        ].items()
    ):
        print(
            f"- {streak}板：{count}只"
        )

    print()
    print("涨停行业分布前10名：")

    for rank, (
        industry,
        count,
    ) in enumerate(
        result[
            "limit_up_industries"
        ][:10],
        start=1,
    ):
        print(
            f"{rank}. "
            f"{industry} "
            f"（{count}只）"
        )

    print()
    print("高连板及近期活跃股票前30只：")

    for stock in (
        result["limit_up_stocks"][:30]
    ):
        change_percent = (
            stock.change_percent
            if stock.change_percent
            is not None
            else 0.0
        )

        print(
            f"{stock.code} "
            f"{stock.name} "
            f"{change_percent:+.3f}% "
            f"当前{stock.limit_streak}板 "
            f"近10日涨停"
            f"{stock.limit_up_count_10d}次 "
            f"{stock.industry}"
        )