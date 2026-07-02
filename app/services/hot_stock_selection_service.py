# -*- coding: utf-8 -*-
# @Time: 2026/07/01 19:03
# @Author: MrWu
# @File: hot_stock_selection_service.py
# @Software: PyCharm

from datetime import date
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import (
    SectorDailyReview,
    StockDailyReview,
)


# 热点行业数量。
HOT_STOCK_SECTOR_LIMIT = 9

# 每个热点行业最多展示的股票数量。
HOT_STOCK_DISPLAY_LIMIT_PER_SECTOR = 20

# 热点股票最新价格必须小于或等于该值。
HOT_STOCK_MAX_PRICE = 50.00

# 热点股票多级优先级排序规则版本。
HOT_STOCK_SELECTION_VERSION = (
    "top9_change_amount_shareholder_price_lte_50_v1"
)


# 构建排除ST类风险警示股票的查询条件。
def build_non_st_review_condition() -> Any:
    """构建排除ST类风险警示股票的查询条件。"""

    normalized_name = func.upper(
        func.trim(
            func.coalesce(
                StockDailyReview.name,
                "",
            )
        )
    )

    return ~or_(
        StockDailyReview.is_st.is_(True),
        normalized_name.like("ST%"),
        normalized_name.like("*ST%"),
        normalized_name.like("S*ST%"),
    )


# 查询热点行业内价格和三个排序指标均有效的股票。
def collect_hot_stock_candidates_by_sector(
    database_session: Session,
    trade_date: date,
    sector_limit: int = HOT_STOCK_SECTOR_LIMIT,
    require_shareholder_count: bool = False,
) -> dict[str, list[StockDailyReview]]:
    """查询价格不高于50元且三个排序指标有效的股票。"""

    sectors = list(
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
    shareholder_conditions = (
        (
            StockDailyReview.shareholder_count
            .is_not(None),
            StockDailyReview.shareholder_count
            > 0,
        )
        if require_shareholder_count
        else ()
    )
    candidates_by_sector: dict[
        str,
        list[StockDailyReview],
    ] = {}

    for sector in sectors:
        candidates_by_sector[
            sector.industry
        ] = list(
            database_session.scalars(
                select(StockDailyReview)
                .where(
                    StockDailyReview.trade_date
                    == trade_date,
                    StockDailyReview.industry
                    == sector.industry,
                    build_non_st_review_condition(),
                    StockDailyReview.latest_price
                    .is_not(None),
                    StockDailyReview.latest_price
                    > 0,
                    StockDailyReview.latest_price
                    <= HOT_STOCK_MAX_PRICE,
                    StockDailyReview.change_percent
                    .is_not(None),
                    StockDailyReview.amount
                    .is_not(None),
                    StockDailyReview.amount
                    > 0,
                    *shareholder_conditions,
                )
                .order_by(
                    StockDailyReview.code.asc()
                )
            ).all()
        )

    return candidates_by_sector


# 为单项降序指标生成允许并列的行业内名次。
def build_metric_rank_map(
    stocks: list[StockDailyReview],
    metric_name: str,
) -> dict[str, int]:
    """为单项降序指标生成允许并列的行业内名次。"""

    ordered_stocks = sorted(
        stocks,
        key=lambda stock: (
            -float(
                getattr(
                    stock,
                    metric_name,
                )
            ),
            stock.code,
        ),
    )
    rank_map: dict[str, int] = {}
    previous_value: Any = None
    current_rank = 0

    for position, stock in enumerate(
        ordered_stocks,
        start=1,
    ):
        current_value = getattr(
            stock,
            metric_name,
        )

        if (
            previous_value is None
            or current_value != previous_value
        ):
            current_rank = position
            previous_value = current_value

        rank_map[stock.code] = current_rank

    return rank_map


# 按涨跌幅、成交额和股东数的优先级排列候选股票。
def rank_hot_stock_candidates(
    stocks: list[StockDailyReview],
) -> list[dict[str, Any]]:
    """按涨跌幅、成交额、股东数依次降序排列股票。"""

    change_rank_map = build_metric_rank_map(
        stocks=stocks,
        metric_name="change_percent",
    )
    amount_rank_map = build_metric_rank_map(
        stocks=stocks,
        metric_name="amount",
    )
    shareholder_rank_map = (
        build_metric_rank_map(
            stocks=stocks,
            metric_name="shareholder_count",
        )
    )
    ranked_stocks: list[
        dict[str, Any]
    ] = []

    for stock in stocks:
        change_rank = change_rank_map[
            stock.code
        ]
        amount_rank = amount_rank_map[
            stock.code
        ]
        shareholder_rank = (
            shareholder_rank_map[
                stock.code
            ]
        )

        ranked_stocks.append(
            {
                "stock": stock,
                "change_rank": change_rank,
                "amount_rank": amount_rank,
                "shareholder_rank":
                    shareholder_rank,
            }
        )

    ranked_stocks.sort(
        key=lambda item: (
            -float(
                item["stock"]
                .change_percent
            ),
            -float(
                item["stock"].amount
            ),
            -int(
                item["stock"]
                .shareholder_count
            ),
            item["stock"].code,
        )
    )

    return ranked_stocks


# 按多级优先级返回每个热点行业前20只股票。
def select_ranked_hot_stocks_by_sector(
    database_session: Session,
    trade_date: date,
    sector_limit: int = HOT_STOCK_SECTOR_LIMIT,
    stock_limit: int = (
        HOT_STOCK_DISPLAY_LIMIT_PER_SECTOR
    ),
) -> dict[str, list[dict[str, Any]]]:
    """返回价格不高于50元且按三级优先级排序的前20只。"""

    candidates_by_sector = (
        collect_hot_stock_candidates_by_sector(
            database_session=database_session,
            trade_date=trade_date,
            sector_limit=sector_limit,
            require_shareholder_count=True,
        )
    )

    selected_stocks_by_sector: dict[
        str,
        list[dict[str, Any]],
    ] = {}

    for industry, stocks in (
        candidates_by_sector.items()
    ):
        selected_stocks_by_sector[
            industry
        ] = [
            ranked_stock
            for ranked_stock in (
                rank_hot_stock_candidates(
                    stocks
                )
            )
            if (
                ranked_stock["stock"]
                .latest_price
                <= HOT_STOCK_MAX_PRICE
            )
        ][:stock_limit]

    return selected_stocks_by_sector
