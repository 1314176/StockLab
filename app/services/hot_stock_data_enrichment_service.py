# -*- Coding = utf-8 -*-
# @Time: 2026/6/23 14:08
# @Author: MrWu
# @File: hot_stock_data_enrichment_service.py
# @Software: PyCharm


"""
热点股票数据补全服务

"""
import argparse
import math
import os
import time
from collections import defaultdict
from contextlib import contextmanager, nullcontext
from datetime import (
    date,
    datetime,
    timedelta,
)
from typing import Any, Callable

import akshare as ak
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import (
    MarketDailyReview,
    Stock,
    StockDailyBar,
    StockDailyReview,
)
from app.services.hot_stock_selection_service import (
    HOT_STOCK_SECTOR_LIMIT,
    collect_hot_stock_candidates_by_sector,
    select_ranked_hot_stocks_by_sector,
)


# 公司主营业务和主要产品
# 每180天重新检查一次。
COMPANY_PROFILE_REFRESH_DAYS = 180


PROXY_ENVIRONMENT_NAMES = (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
)


@contextmanager
def temporarily_disable_proxy():
    """
    临时清除当前进程的代理环境变量。

    某些东方财富接口第一次请求失败时，
    第二次尝试在无代理环境下执行。
    """

    original_values = {
        name: os.environ.get(name)
        for name in PROXY_ENVIRONMENT_NAMES
    }

    try:
        for name in PROXY_ENVIRONMENT_NAMES:
            os.environ.pop(
                name,
                None,
            )

        yield

    finally:
        for name, value in (
            original_values.items()
        ):
            if value is None:
                os.environ.pop(
                    name,
                    None,
                )
            else:
                os.environ[name] = value


def safe_float(
    value: Any,
) -> float | None:
    """
    安全转换普通数值和百分比字符串。
    """

    if value is None:
        return None

    text = (
        str(value)
        .strip()
        .replace(",", "")
        .replace("%", "")
    )

    if text.lower() in {
        "",
        "-",
        "--",
        "nan",
        "none",
        "null",
    }:
        return None

    try:
        number = float(text)
    except (
        TypeError,
        ValueError,
    ):
        return None

    if not math.isfinite(number):
        return None

    return number


## 增加公司资料文本清洗函数
def clean_company_text(
    value: Any,
) -> str | None:
    """
    清理公司资料文本。

    将空值、nan和多余换行转换为统一格式。
    """

    if value is None:
        return None

    text = str(value).strip()

    if text.lower() in {
        "",
        "-",
        "--",
        "nan",
        "none",
        "null",
    }:
        return None

    # 合并连续空格和换行。
    text = " ".join(
        text.split()
    )

    return text or None

# 将外部股票代码统一为六位数字字符串。
def normalize_stock_code(
    value: Any,
) -> str:
    """
    统一股票代码为六位字符串。

    兼容股票代码被数据表转换为整数的情况。
    """

    text = str(value).strip()

    if text.endswith(".0"):
        text = text[:-2]

    digits = "".join(
        character
        for character in text
        if character.isdigit()
    )

    if not digits:
        return ""

    return digits[-6:].zfill(6)


def get_market_name(
    code: str,
) -> str:
    """
    东方财富资金流接口需要sh或sz。
    """

    return (
        "sh"
        if code.startswith("6")
        else "sz"
    )

## 增加时间刷新判断函数
def should_refresh_company_profile(
    stock_record: Stock,
    current_time: datetime,
) -> bool:
    """
    判断公司主营业务和主要产品
    是否需要重新检查。

    以下情况需要检查：
    1. 主营业务为空；
    2. 主要产品为空；
    3. 从未检查过；
    4. 距离上次检查已满180天。
    """

    main_business = clean_company_text(
        stock_record.main_business
    )

    main_products = clean_company_text(
        stock_record.main_products
    )

    if (
        not main_business
        or not main_products
    ):
        return True

    checked_at = (
        stock_record
        .company_profile_checked_at
    )

    if checked_at is None:
        return True

    refresh_before = (
        current_time
        - timedelta(
            days=(
                COMPANY_PROFILE_REFRESH_DAYS
            )
        )
    )

    return checked_at <= refresh_before

# 从东方财富主营构成中获取公司业务和产品资料。
def load_eastmoney_company_profile(
    code: str,
) -> dict[str, str | None] | None:
    """
    从东方财富主营构成中获取公司资料。

    返回：
    1. 主营业务
    2. 主要产品及服务
    """

    market_prefix = (
        "SH"
        if get_market_name(code) == "sh"
        else "SZ"
    )
    frame = ak.stock_zygc_em(
        symbol=f"{market_prefix}{code}"
    )

    if (
        frame is None
        or frame.empty
    ):
        return None

    date_column = "报告日期"

    if date_column in frame.columns:
        latest_report_date = (
            frame[date_column].max()
        )
        frame = frame[
            frame[date_column]
            == latest_report_date
        ].copy()

    if "主营收入" in frame.columns:
        frame = frame.sort_values(
            by="主营收入",
            ascending=False,
            na_position="last",
        )

    business_items: list[str] = []
    product_items: list[str] = []

    for _, row in frame.iterrows():
        item_name = clean_company_text(
            row.get("主营构成")
        )

        if not item_name:
            continue

        classification_type = str(
            row.get("分类类型") or ""
        ).strip()

        if (
            "行业" in classification_type
            and item_name
            not in business_items
        ):
            business_items.append(
                item_name
            )

        if (
            "产品" in classification_type
            and item_name
            not in product_items
        ):
            product_items.append(
                item_name
            )

    main_business = (
        "主营行业构成："
        + "、".join(
            business_items[:10]
        )
        if business_items
        else None
    )
    main_products = (
        "主要产品及服务："
        + "、".join(
            product_items[:20]
        )
        if product_items
        else None
    )

    if (
        main_business is None
        and main_products is None
    ):
        return None

    return {
        "main_business":
            main_business,

        "main_products":
            main_products,
    }

def fetch_with_retry(
    label: str,
    callback: Callable[[], Any],
    attempts: int = 2,
    sleep_seconds: float = 1.2,
) -> Any | None:
    """
    外部接口重试。

    第一次保持当前网络环境；
    第二次临时清除代理变量。
    """

    last_error: Exception | None = None

    for attempt in range(
        1,
        attempts + 1,
    ):
        context = (
            temporarily_disable_proxy()
            if attempt >= 2
            else nullcontext()
        )

        try:
            with context:
                return callback()

        except Exception as error:
            last_error = error

            print(
                f"{label}失败，"
                f"第{attempt}/{attempts}次："
                f"{type(error).__name__}"
            )

            if attempt < attempts:
                time.sleep(
                    sleep_seconds
                    * attempt
                )

    if last_error is not None:
        print(
            f"{label}最终失败："
            f"{last_error}"
        )

    return None


# 收集热点行业内符合价格条件的排序候选股票。
def collect_hot_stock_reviews(
    database_session: Session,
    trade_date: date,
    sector_limit: int = HOT_STOCK_SECTOR_LIMIT,
    stock_limit: int | None = None,
) -> list[StockDailyReview]:
    """
    获取热点行业内符合价格条件的排序候选股票。
    """

    candidates_by_sector = (
        collect_hot_stock_candidates_by_sector(
            database_session=database_session,
            trade_date=trade_date,
            sector_limit=sector_limit,
            require_shareholder_count=False,
        )
    )
    reviews: list[
        StockDailyReview
    ] = []
    seen_codes: set[str] = set()

    for sector_reviews in (
        candidates_by_sector.values()
    ):
        for review in sector_reviews:
            if review.code in seen_codes:
                continue

            seen_codes.add(
                review.code
            )

            reviews.append(
                review
            )

    return (
        reviews[:stock_limit]
        if stock_limit is not None
        else reviews
    )


def load_eastmoney_spot_map(
) -> dict[str, dict[str, float | None]]:
    """
    东方财富全市场实时行情。

    第一优先级：
    最新价、涨跌幅、成交额、
    换手率、量比、总市值。
    """

    frame = ak.stock_zh_a_spot_em()

    result: dict[
        str,
        dict[str, float | None],
    ] = {}

    for _, row in frame.iterrows():
        code = normalize_stock_code(
            row.get("代码")
        )

        if not code:
            continue

        result[code] = {
            "latest_price":
                safe_float(
                    row.get("最新价")
                ),

            "change_percent":
                safe_float(
                    row.get("涨跌幅")
                ),

            "amount":
                safe_float(
                    row.get("成交额")
                ),

            "turnover_rate":
                safe_float(
                    row.get("换手率")
                ),

            "volume_ratio":
                safe_float(
                    row.get("量比")
                ),

            "total_market_value":
                safe_float(
                    row.get("总市值")
                ),
        }

    return result


def load_eastmoney_fund_flow(
    code: str,
) -> dict[str, float | None] | None:
    """
    东方财富单股资金流。

    第一优先级的主力净流入数据。
    """

    frame = (
        ak.stock_individual_fund_flow(
            stock=code,
            market=get_market_name(
                code
            ),
        )
    )

    if frame.empty:
        return None

    row = frame.iloc[-1]

    return {
        "main_net_inflow":
            safe_float(
                row.get(
                    "主力净流入-净额"
                )
            ),
    }


def load_eastmoney_shareholder(
    code: str,
) -> dict[str, float | int | None] | None:
    """
    东方财富股东户数详情。

    用于补全：
    股东户数、总市值。
    """

    frame = (
        ak.stock_zh_a_gdhs_detail_em(
            symbol=code
        )
    )

    if frame.empty:
        return None

    date_column = (
        "股东户数统计截止日"
    )

    if date_column in frame.columns:
        frame = frame.sort_values(
            by=date_column,
            ascending=False,
        )

    row = frame.iloc[0]

    shareholder_value = safe_float(
        row.get("股东户数-本次")
    )

    return {
        "shareholder_count": (
            int(round(shareholder_value))
            if shareholder_value
            is not None
            else None
        ),

        "total_market_value":
            safe_float(
                row.get("总市值")
            ),
    }


def load_local_bar_metrics(
    database_session: Session,
    code: str,
    trade_date: date,
) -> dict[str, float | None]:
    """
    使用本地历史日线兜底。

    量比采用：
    当日成交量 / 前5个交易日平均成交量。

    这是收盘后的日级估算量比，
    并非盘中实时量比。
    """

    rows = list(
        database_session.scalars(
            select(StockDailyBar)
            .where(
                StockDailyBar.code
                == code,

                StockDailyBar.trade_date
                <= trade_date,

                StockDailyBar.trade_status
                == 1,
            )
            .order_by(
                StockDailyBar
                .trade_date
                .desc()
            )
            .limit(6)
        ).all()
    )

    if not rows:
        return {
            "turnover_rate": None,
            "volume_ratio": None,
        }

    current_row = rows[0]

    previous_volumes = [
        float(row.volume)
        for row in rows[1:6]
        if (
            row.volume is not None
            and float(row.volume) > 0
        )
    ]

    estimated_volume_ratio = None

    if (
        current_row.volume is not None
        and float(current_row.volume) > 0
        and previous_volumes
    ):
        average_volume = (
            sum(previous_volumes)
            / len(previous_volumes)
        )

        if average_volume > 0:
            estimated_volume_ratio = round(
                float(current_row.volume)
                / average_volume,
                2,
            )

    return {
        "turnover_rate":
            current_row.turnover_rate,

        "volume_ratio":
            estimated_volume_ratio,
    }

## 新增金额格式化函数
def format_amount_for_reason(
    amount: float | None,
) -> str:
    """
    将资金金额转换成适合涨停逻辑展示的格式。
    """

    if amount is None:
        return ""

    absolute_amount = abs(
        float(amount)
    )

    if absolute_amount >= 100_000_000:
        return (
            f"{absolute_amount / 100_000_000:.2f}亿元"
        )

    if absolute_amount >= 10_000:
        return (
            f"{absolute_amount / 10_000:.2f}万元"
        )

    return f"{absolute_amount:.0f}元"

## 增加“估算控盘度”计算函数
def calculate_estimated_control_rate(
    review: StockDailyReview,
) -> float | None:
    """
    计算估算控盘度评分，范围0至100。

    这不是机构真实持股比例，而是根据以下数据生成的
    辅助分析评分：

    1. 股东户数
    2. 主力净流入占成交额比例
    3. 量比
    4. 换手率

    股东户数越少、资金流入越明显、量能越活跃，
    评分通常越高。
    """

    weighted_scores: list[
        tuple[float, float]
    ] = []

    shareholder_count = (
        safe_float(
            review.shareholder_count
        )
    )

    if (
        shareholder_count is not None
        and shareholder_count > 0
    ):
        if shareholder_count <= 5_000:
            shareholder_score = 95.0
        elif shareholder_count <= 10_000:
            shareholder_score = 86.0
        elif shareholder_count <= 30_000:
            shareholder_score = 72.0
        elif shareholder_count <= 60_000:
            shareholder_score = 58.0
        elif shareholder_count <= 100_000:
            shareholder_score = 45.0
        elif shareholder_count <= 200_000:
            shareholder_score = 30.0
        else:
            shareholder_score = 18.0

        weighted_scores.append(
            (
                shareholder_score,
                0.35,
            )
        )

    amount = safe_float(
        review.amount
    )

    main_net_inflow = safe_float(
        review.main_net_inflow
    )

    if (
        amount is not None
        and amount > 0
        and main_net_inflow is not None
    ):
        inflow_ratio = (
            main_net_inflow
            / amount
        )

        if inflow_ratio >= 0.15:
            fund_score = 95.0
        elif inflow_ratio >= 0.08:
            fund_score = 85.0
        elif inflow_ratio >= 0.03:
            fund_score = 72.0
        elif inflow_ratio >= 0:
            fund_score = 58.0
        elif inflow_ratio >= -0.03:
            fund_score = 42.0
        elif inflow_ratio >= -0.08:
            fund_score = 25.0
        else:
            fund_score = 10.0

        weighted_scores.append(
            (
                fund_score,
                0.30,
            )
        )

    volume_ratio = safe_float(
        review.volume_ratio
    )

    if volume_ratio is not None:
        if volume_ratio >= 2.5:
            volume_score = 90.0
        elif volume_ratio >= 1.8:
            volume_score = 80.0
        elif volume_ratio >= 1.2:
            volume_score = 68.0
        elif volume_ratio >= 0.8:
            volume_score = 52.0
        elif volume_ratio >= 0.5:
            volume_score = 35.0
        else:
            volume_score = 20.0

        weighted_scores.append(
            (
                volume_score,
                0.20,
            )
        )

    turnover_rate = safe_float(
        review.turnover_rate
    )

    if turnover_rate is not None:
        if 2 <= turnover_rate <= 8:
            turnover_score = 70.0
        elif 8 < turnover_rate <= 15:
            turnover_score = 62.0
        elif 0.8 <= turnover_rate < 2:
            turnover_score = 54.0
        elif turnover_rate > 15:
            turnover_score = 46.0
        else:
            turnover_score = 35.0

        weighted_scores.append(
            (
                turnover_score,
                0.15,
            )
        )

    if len(weighted_scores) < 2:
        return None

    total_weight = sum(
        weight
        for _, weight in weighted_scores
    )

    if total_weight <= 0:
        return None

    score = sum(
        item_score * weight
        for item_score, weight
        in weighted_scores
    ) / total_weight

    return round(
        max(
            0.0,
            min(
                score,
                100.0,
            ),
        ),
        2,
    )

## 增加规则推断涨停逻辑
def build_rule_based_limit_reason(
    review: StockDailyReview,
) -> str:
    """
    根据现有量价和资金数据生成涨停特征说明。

    注意：
    这是规则推断，并不是公告、新闻或题材的真实因果结论。
    """

    if not review.is_limit_up:
        return "非涨停，暂无涨停逻辑。"

    reason_parts: list[str] = []

    limit_streak = int(
        review.limit_streak or 0
    )

    if limit_streak >= 3:
        reason_parts.append(
            f"当前{limit_streak}连板"
        )
    elif limit_streak == 2:
        reason_parts.append(
            "当前二连板"
        )
    else:
        reason_parts.append(
            "当日首板"
        )

    industry = str(
        review.industry or ""
    ).strip()

    if (
        industry
        and industry != "未分类"
    ):
        reason_parts.append(
            f"{industry}热点"
        )

    volume_ratio = safe_float(
        review.volume_ratio
    )

    if volume_ratio is not None:
        if volume_ratio >= 2:
            reason_parts.append(
                f"量比{volume_ratio:.2f}，明显放量"
            )
        elif volume_ratio >= 1.2:
            reason_parts.append(
                f"量比{volume_ratio:.2f}，量能活跃"
            )

    main_net_inflow = safe_float(
        review.main_net_inflow
    )

    if (
        main_net_inflow is not None
        and main_net_inflow > 0
    ):
        amount_text = (
            format_amount_for_reason(
                main_net_inflow
            )
        )

        reason_parts.append(
            f"主力净流入{amount_text}"
        )

    limit_up_count_10d = int(
        review.limit_up_count_10d
        or 0
    )

    if limit_up_count_10d > 1:
        reason_parts.append(
            f"近10日涨停{limit_up_count_10d}次"
        )

    if not reason_parts:
        return "规则推断：当日股价封住涨停。"

    return (
        "规则推断："
        + "；".join(
            reason_parts[:4]
        )
        + "。"
    )

def assign_when_available(
    target: StockDailyReview,
    field_name: str,
    value: Any,
) -> bool:
    """
    仅当新值有效时更新字段。
    """

    if value is None:
        return False

    setattr(
        target,
        field_name,
        value,
    )

    return True


# 将历史记录中最新的真实股东数补入当日空值。
def reuse_latest_shareholder_counts(
    database_session: Session,
    reviews: list[StockDailyReview],
    trade_date: date,
) -> int:
    """复用候选股票历史记录中最新的非空股东数。"""

    review_map = {
        normalize_stock_code(
            review.code
        ): review
        for review in reviews
    }

    if not review_map:
        return 0

    historical_reviews = list(
        database_session.scalars(
            select(StockDailyReview)
            .where(
                StockDailyReview.code.in_(
                    tuple(review_map)
                ),
                StockDailyReview.trade_date
                < trade_date,
                StockDailyReview.shareholder_count
                .is_not(None),
                StockDailyReview.shareholder_count
                > 0,
            )
            .order_by(
                StockDailyReview.code.asc(),
                StockDailyReview.trade_date
                .desc(),
            )
        ).all()
    )
    latest_count_map: dict[str, int] = {}

    for historical_review in (
        historical_reviews
    ):
        code = normalize_stock_code(
            historical_review.code
        )
        latest_count_map.setdefault(
            code,
            historical_review
            .shareholder_count,
        )

    reused_count = 0

    for code, review in review_map.items():
        if (
            review.shareholder_count
            is not None
            and review.shareholder_count > 0
        ):
            continue

        shareholder_count = (
            latest_count_map.get(code)
        )

        if shareholder_count is None:
            continue

        review.shareholder_count = (
            shareholder_count
        )
        reused_count += 1

    if reused_count > 0:
        database_session.commit()

    return reused_count


# 为全部行业排名候选刷新东方财富股东数。
def refresh_candidate_shareholder_counts(
    database_session: Session,
    reviews: list[StockDailyReview],
    request_sleep: float,
) -> tuple[dict[str, int], set[str]]:
    """刷新全部排名候选的股东数并返回统计和成功代码。"""

    requested_count = 0
    success_count = 0
    changed_count = 0
    consecutive_failures = 0
    refreshed_codes: set[str] = set()

    for index, review in enumerate(
        reviews,
        start=1,
    ):
        code = normalize_stock_code(
            review.code
        )
        requested_count += 1
        shareholder_data = fetch_with_retry(
            label=(
                f"东方财富股东户数 {code}"
            ),
            callback=lambda current_code=code: (
                load_eastmoney_shareholder(
                    current_code
                )
            ),
            attempts=2,
        )

        if shareholder_data:
            consecutive_failures = 0
            success_count += 1
            refreshed_codes.add(code)

            if assign_when_available(
                review,
                "shareholder_count",
                shareholder_data.get(
                    "shareholder_count"
                ),
            ):
                changed_count += 1

            assign_when_available(
                review,
                "total_market_value",
                shareholder_data.get(
                    "total_market_value"
                ),
            )
            review.updated_at = datetime.now()
            database_session.commit()
        else:
            consecutive_failures += 1

            if consecutive_failures >= 3:
                print(
                    "东方财富股东户数连续失败3次，"
                    "停止候选池请求并保留历史真实值。"
                )
                break

        print(
            "候选股票股东数进度："
            f"{index}/{len(reviews)} "
            f"{code} {review.name}"
        )

        if request_sleep > 0:
            time.sleep(request_sleep)

    return (
        {
            "candidate_count":
                len(reviews),
            "requested_count":
                requested_count,
            "success_count":
                success_count,
            "changed_count":
                changed_count,
            "skipped_count":
                len(reviews)
                - requested_count,
        },
        refreshed_codes,
    )


# 仅使用东方财富及其本地派生数据补全热点股票。
def enrich_hot_stock_data(
    stock_limit: int | None = None,
    request_sleep: float = 0.35,
) -> dict[str, Any]:
    """
    补全最新交易日热点股票数据。

    数据源：
    1. 东方财富
    2. 东方财富历史日线生成的本地指标
    """

    database_session = SessionLocal()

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

        candidate_reviews = (
            collect_hot_stock_reviews(
                database_session=(
                    database_session
                ),
                trade_date=(
                    latest_trade_date
                ),
            )
        )

        if stock_limit is not None:
            candidate_reviews = (
                candidate_reviews[
                :stock_limit
                ]
            )

        if not candidate_reviews:
            raise RuntimeError(
                "没有找到热点股票复盘记录。"
            )

        reused_shareholder_count = (
            reuse_latest_shareholder_counts(
                database_session=(
                    database_session
                ),
                reviews=candidate_reviews,
                trade_date=latest_trade_date,
            )
        )
        (
            candidate_shareholder_result,
            shareholder_refreshed_codes,
        ) = refresh_candidate_shareholder_counts(
            database_session=(
                database_session
            ),
            reviews=candidate_reviews,
            request_sleep=request_sleep,
        )
        ranked_stocks_by_sector = (
            select_ranked_hot_stocks_by_sector(
                database_session=(
                    database_session
                ),
                trade_date=latest_trade_date,
            )
        )
        reviews: list[
            StockDailyReview
        ] = []
        seen_codes: set[str] = set()

        for ranked_stocks in (
            ranked_stocks_by_sector.values()
        ):
            for ranked_stock in ranked_stocks:
                review = ranked_stock["stock"]

                if review.code in seen_codes:
                    continue

                seen_codes.add(review.code)
                reviews.append(review)

        if stock_limit is not None:
            reviews = reviews[:stock_limit]

        if not reviews:
            raise RuntimeError(
                "没有找到三项指标完整且"
                "最新价不高于50元的热点股票。"
            )

        # 一次性查询本轮热点股票对应的
        # stocks基础资料记录，避免循环中反复查询数据库。
        review_codes = {
            normalize_stock_code(
                review.code
            )
            for review in reviews
            if normalize_stock_code(
                review.code
            )
        }

        stock_rows = list(
            database_session.scalars(
                select(Stock)
                .where(
                    Stock.code.in_(
                        review_codes
                    )
                )
            ).all()
        )

        stock_record_map = {
            normalize_stock_code(
                stock.code
            ): stock
            for stock in stock_rows
        }

        print(
            "数据补全日期：",
            latest_trade_date,
        )

        print(
            "排名候选股票数量：",
            len(candidate_reviews),
        )

        print(
            "最终展示股票数量：",
            len(reviews),
        )

        print(
            "复用历史真实股东数：",
            reused_shareholder_count,
        )

        print()
        print(
            "正在尝试东方财富全市场行情……"
        )

        eastmoney_spot_map = (
            fetch_with_retry(
                label=(
                    "东方财富全市场行情"
                ),
                callback=(
                    load_eastmoney_spot_map
                ),
                attempts=2,
            )
        )

        if not isinstance(
            eastmoney_spot_map,
            dict,
        ):
            eastmoney_spot_map = {}

        if eastmoney_spot_map:
            print(
                "东方财富全市场行情成功：",
                len(eastmoney_spot_map),
            )
        else:
            print(
                "东方财富行情不可用，"
                "本轮仅保留已有数据和本地派生指标。"
            )

        source_counts = defaultdict(int)
        field_counts = defaultdict(int)
        source_counts[
            "eastmoney_shareholder"
        ] += candidate_shareholder_result[
            "success_count"
        ]
        field_counts[
            "shareholder_count"
        ] += candidate_shareholder_result[
            "changed_count"
        ]
        failed_items: list[
            dict[str, str]
        ] = []

        company_profile_counts = (
            defaultdict(int)
        )
        # 连续失败达到3次后，
        # 本轮不再逐只请求东方财富资金流。
        eastmoney_fund_enabled = True
        eastmoney_fund_failures = 0

        # 股东户数接口同样设置熔断。
        shareholder_enabled = True
        shareholder_failures = 0

        total_count = len(reviews)

        for index, review in enumerate(
            reviews,
            start=1,
        ):
            code = normalize_stock_code(
                review.code
            )

            try:
                # 补全公司主营业务和主要产品。
                stock_record = (
                    stock_record_map.get(
                        code
                    )
                )

                if stock_record is None:
                    company_profile_counts[
                        "missing_stock_record"
                    ] += 1

                    print(
                        "stocks表未找到公司记录：",
                        code,
                        review.name,
                    )

                else:
                    existing_main_business = (
                        clean_company_text(
                            stock_record
                            .main_business
                        )
                    )

                    existing_main_products = (
                        clean_company_text(
                            stock_record
                            .main_products
                        )
                    )

                    # 公司资料缺失或距离上次检查
                    # 已满180天时，重新请求外部接口。
                    profile_check_time = (
                        datetime.now()
                    )

                    needs_refresh = (
                        should_refresh_company_profile(
                            stock_record=(
                                stock_record
                            ),
                            current_time=(
                                profile_check_time
                            ),
                        )
                    )

                    if not needs_refresh:
                        company_profile_counts[
                            "skipped_not_due"
                        ] += 1

                    else:
                        company_profile_counts[
                            "requested"
                        ] += 1

                        company_profile_data = (
                            fetch_with_retry(
                                label=(
                                    "东方财富公司资料 "
                                    f"{code}"
                                ),
                                callback=(
                                    lambda current_code=code:
                                    load_eastmoney_company_profile(
                                        current_code
                                    )
                                ),
                                attempts=2,
                            )
                        )

                        if company_profile_data:
                            new_main_business = (
                                clean_company_text(
                                    company_profile_data.get(
                                        "main_business"
                                    )
                                )
                            )

                            new_main_products = (
                                clean_company_text(
                                    company_profile_data.get(
                                        "main_products"
                                    )
                                )
                            )

                            # 外部接口字段为空时，
                            # 不覆盖数据库已有资料。
                            business_changed = (
                                    new_main_business
                                    is not None
                                    and new_main_business
                                    != existing_main_business
                            )

                            products_changed = (
                                    new_main_products
                                    is not None
                                    and new_main_products
                                    != existing_main_products
                            )

                            # 本次接口查询成功，
                            # 无论资料是否变化，
                            # 都记录最近检查时间。
                            stock_record.company_profile_checked_at = (
                                profile_check_time
                            )

                            if business_changed:
                                stock_record.main_business = (
                                    new_main_business
                                )

                                field_counts[
                                    "main_business"
                                ] += 1

                            if products_changed:
                                stock_record.main_products = (
                                    new_main_products
                                )

                                field_counts[
                                    "main_products"
                                ] += 1

                            if (
                                    business_changed
                                    or products_changed
                            ):
                                stock_record.company_profile_updated_at = (
                                    profile_check_time
                                )

                                stock_record.updated_at = (
                                    profile_check_time
                                )

                                company_profile_counts[
                                    "changed"
                                ] += 1

                                source_counts[
                                    "eastmoney_company_profile"
                                ] += 1

                                print(
                                    "公司资料发生变化，"
                                    "已更新：",
                                    code,
                                    review.name,
                                )

                            else:
                                company_profile_counts[
                                    "unchanged"
                                ] += 1

                                print(
                                    "公司资料未发生变化：",
                                    code,
                                    review.name,
                                )

                            # 即使内容未变化，也要保存
                            # company_profile_checked_at，
                            # 防止第二天重复请求。
                            database_session.commit()

                        else:
                            company_profile_counts[
                                "failed"
                            ] += 1

                            print(
                                "公司资料暂未获取：",
                                code,
                                review.name,
                            )

                local_metrics = (
                    load_local_bar_metrics(
                        database_session=(
                            database_session
                        ),
                        code=code,
                        trade_date=(
                            latest_trade_date
                        ),
                    )
                )

                spot_data = (
                    eastmoney_spot_map.get(
                        code
                    )
                )

                if spot_data:
                    source_counts[
                        "eastmoney_spot"
                    ] += 1

                if spot_data:
                    for field_name in (
                        "latest_price",
                        "change_percent",
                        "amount",
                        "turnover_rate",
                        "volume_ratio",
                        "total_market_value",
                    ):
                        if assign_when_available(
                            review,
                            field_name,
                            spot_data.get(
                                field_name
                            ),
                        ):
                            field_counts[
                                field_name
                            ] += 1

                # 换手率与量比本地兜底。
                if review.turnover_rate is None:
                    if assign_when_available(
                        review,
                        "turnover_rate",
                        local_metrics.get(
                            "turnover_rate"
                        ),
                    ):
                        source_counts[
                            "local_turnover"
                        ] += 1

                        field_counts[
                            "turnover_rate"
                        ] += 1

                if review.volume_ratio is None:
                    if assign_when_available(
                        review,
                        "volume_ratio",
                        local_metrics.get(
                            "volume_ratio"
                        ),
                    ):
                        source_counts[
                            "local_volume_ratio"
                        ] += 1

                        field_counts[
                            "volume_ratio"
                        ] += 1

                # 主力净流入：
                # 主力净流入仅使用东方财富。
                fund_data = None

                if eastmoney_fund_enabled:
                    fund_data = fetch_with_retry(
                        label=(
                            f"东方财富资金流 "
                            f"{code}"
                        ),
                        callback=lambda current_code=code: (
                            load_eastmoney_fund_flow(
                                current_code
                            )
                        ),
                        attempts=2,
                    )

                    if fund_data:
                        eastmoney_fund_failures = 0

                        source_counts[
                            "eastmoney_fund"
                        ] += 1

                    else:
                        eastmoney_fund_failures += 1

                        if (
                            eastmoney_fund_failures
                            >= 3
                        ):
                            eastmoney_fund_enabled = False

                            print(
                                "东方财富资金流连续失败3次，"
                                "本轮停止资金流请求并保留已有值。"
                            )

                if fund_data:
                    if assign_when_available(
                        review,
                        "main_net_inflow",
                        fund_data.get(
                            "main_net_inflow"
                        ),
                    ):
                        field_counts[
                            "main_net_inflow"
                        ] += 1

                # 股东户数与总市值补充。
                shareholder_data = None

                if (
                    shareholder_enabled
                    and code not in (
                        shareholder_refreshed_codes
                    )
                ):
                    shareholder_data = (
                        fetch_with_retry(
                            label=(
                                f"东方财富股东户数 "
                                f"{code}"
                            ),
                            callback=lambda current_code=code: (
                                load_eastmoney_shareholder(
                                    current_code
                                )
                            ),
                            attempts=2,
                        )
                    )

                    if shareholder_data:
                        shareholder_failures = 0

                        source_counts[
                            "eastmoney_shareholder"
                        ] += 1

                    else:
                        shareholder_failures += 1

                        if (
                            shareholder_failures
                            >= 3
                        ):
                            shareholder_enabled = False

                            print(
                                "东方财富股东户数连续失败3次，"
                                "本轮剩余股票暂不查询。"
                            )

                if shareholder_data:
                    if assign_when_available(
                        review,
                        "shareholder_count",
                        shareholder_data.get(
                            "shareholder_count"
                        ),
                    ):
                        field_counts[
                            "shareholder_count"
                        ] += 1

                    if (
                        review.total_market_value
                        is None
                    ):
                        if assign_when_available(
                            review,
                            "total_market_value",
                            shareholder_data.get(
                                "total_market_value"
                            ),
                        ):
                            field_counts[
                                "total_market_value"
                            ] += 1

                # estimated_control_rate 暂不生成。
                #
                # “主力控盘率”没有统一公开公式，
                # 在没有明确模型前不制造虚假数值。

                # review.updated_at = (
                #     datetime.now()
                # )
                estimated_control_rate = (
                    calculate_estimated_control_rate(
                        review
                    )
                )

                if assign_when_available(
                    review,
                    "estimated_control_rate",
                    estimated_control_rate,
                ):
                    field_counts[
                        "estimated_control_rate"
                    ] += 1

                limit_reason = (
                    build_rule_based_limit_reason(
                        review
                    )
                )

                if assign_when_available(
                    review,
                    "limit_reason",
                    limit_reason,
                ):
                    field_counts[
                        "limit_reason"
                    ] += 1

                review.updated_at = (
                    datetime.now()
                )

                database_session.commit()

            except Exception as error:
                database_session.rollback()

                failed_items.append(
                    {
                        "code": code,
                        "name": review.name,
                        "message": str(error),
                    }
                )

                print(
                    "股票补全失败：",
                    code,
                    review.name,
                    str(error),
                )

            print(
                "热点数据补全进度："
                f"{index}/{total_count} "
                f"{code} {review.name}"
            )

            if request_sleep > 0:
                time.sleep(
                    request_sleep
                )

        return {
            "trade_date":
                latest_trade_date
                .isoformat(),

            "requested_count":
                total_count,

            "success_count":
                total_count
                - len(failed_items),

            "failed_count":
                len(failed_items),

            "field_counts":
                dict(field_counts),

            "source_counts":
                dict(source_counts),

            "company_profile_counts":
                dict(
                    company_profile_counts
                ),

            "candidate_shareholder_result":
                candidate_shareholder_result,

            "reused_shareholder_count":
                reused_shareholder_count,

            "failed_items":
                failed_items,
        }

    finally:
        database_session.close()


def build_argument_parser():
    parser = argparse.ArgumentParser(
        description=(
            "StockLab热点股票数据补全服务"
        )
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="测试时限制股票数量",
    )

    parser.add_argument(
        "--sleep",
        type=float,
        default=0.35,
        help="单股请求之间等待秒数",
    )

    return parser


if __name__ == "__main__":
    parser = build_argument_parser()

    arguments = parser.parse_args()

    result = enrich_hot_stock_data(
        stock_limit=(
            arguments.limit
            if (
                arguments.limit
                is None
                or arguments.limit > 0
            )
            else None
        ),
        request_sleep=max(
            arguments.sleep,
            0.0,
        ),
    )

    print()
    print("热点股票数据补全完成。")

    print(
        "交易日期：",
        result["trade_date"],
    )

    print(
        "请求股票数量：",
        result["requested_count"],
    )

    print(
        "成功数量：",
        result["success_count"],
    )

    print(
        "失败数量：",
        result["failed_count"],
    )

    print()
    print(
        "字段更新统计：",
        result["field_counts"],
    )

    print(
        "数据源统计：",
        result["source_counts"],
    )

    print(
        "公司资料统计：",
        result[
            "company_profile_counts"
        ],
    )

    if result["failed_items"]:
        print()
        print("失败股票：")

        for item in result[
            "failed_items"
        ]:
            print(item)
