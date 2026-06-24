# -*- Coding = utf-8 -*-

"""
DeepSeek AI 分析服务。
"""

import json
import os
from datetime import date, datetime
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import (
    MarketDailyReview,
    SectorDailyReview,
    Stock,
    StockDailyReview,
)


DEEPSEEK_API_URL = os.getenv(
    "DEEPSEEK_API_URL",
    "https://api.deepseek.com/chat/completions",
)

DEEPSEEK_MODEL = os.getenv(
    "DEEPSEEK_MODEL",
    "deepseek-chat",
)

DEEPSEEK_TIMEOUT_SECONDS = 45

HOT_SECTOR_LIMIT = 9

HOT_STOCK_LIMIT_PER_SECTOR = 20


# 标识 DeepSeek API Key 未配置的业务异常。
class DeepSeekNotConfiguredError(RuntimeError):
    """
    DeepSeek API Key 未配置。
    """


# 获取 DeepSeek API Key 环境变量。
def get_deepseek_api_key() -> str:
    """
    读取 DeepSeek API Key。
    """

    api_key = os.getenv(
        "DEEPSEEK_API_KEY",
        "",
    ).strip()

    if not api_key:
        raise DeepSeekNotConfiguredError(
            "未配置 DEEPSEEK_API_KEY，"
            "请先在环境变量中设置 DeepSeek API Key。"
        )

    return api_key


# 调用 DeepSeek Chat Completions 接口并返回文本内容。
def call_deepseek_chat(
    messages: list[dict[str, str]],
    temperature: float = 0.2,
    max_tokens: int = 700,
) -> str:
    """
    调用 DeepSeek Chat Completions 接口。
    """

    payload = {
        "model": DEEPSEEK_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    request = Request(
        DEEPSEEK_API_URL,
        data=json.dumps(
            payload,
            ensure_ascii=False,
        ).encode("utf-8"),
        headers={
            "Authorization":
                f"Bearer {get_deepseek_api_key()}",
            "Content-Type":
                "application/json",
        },
        method="POST",
    )

    try:
        with urlopen(
            request,
            timeout=DEEPSEEK_TIMEOUT_SECONDS,
        ) as response:
            response_payload = json.loads(
                response.read().decode("utf-8")
            )

    except HTTPError as error:
        detail = error.read().decode(
            "utf-8",
            errors="replace",
        )

        raise RuntimeError(
            "DeepSeek接口请求失败："
            f"HTTP {error.code}，{detail}"
        ) from error

    except URLError as error:
        raise RuntimeError(
            "DeepSeek接口连接失败："
            f"{error.reason}"
        ) from error

    choices = response_payload.get(
        "choices",
    )

    if not choices:
        raise RuntimeError(
            "DeepSeek接口返回中没有choices。"
        )

    content = (
        choices[0]
        .get("message", {})
        .get("content", "")
        .strip()
    )

    if not content:
        raise RuntimeError(
            "DeepSeek接口返回内容为空。"
        )

    return content


# 构建每日复盘非 ST 股票过滤条件。
def build_non_st_review_condition():
    """
    生成每日复盘非 ST 股票过滤条件。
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
        StockDailyReview.is_st.is_(True),
        normalized_name.like("ST%"),
        normalized_name.like("*ST%"),
        normalized_name.like("S*ST%"),
    )


# 将原始金额格式化为亿元展示文本。
def format_yi(
    value: float | None,
) -> str:
    """
    将金额转换为亿元文本。
    """

    if value is None:
        return "--"

    return f"{value / 100_000_000:.2f}亿元"


# 构造成交额变化分析的 DeepSeek 提示词。
def build_turnover_prompt(
    review: MarketDailyReview,
    recent_reviews: list[MarketDailyReview],
    sectors: list[SectorDailyReview],
) -> str:
    """
    构建成交额变化分析提示词。
    """

    recent_lines = []

    for item in recent_reviews:
        recent_lines.append(
            f"{item.trade_date}: "
            f"成交额{format_yi(item.total_turnover)}，"
            f"涨停{item.limit_up_count}只，"
            f"跌停{item.limit_down_count}只"
        )

    sector_lines = []

    for sector in sectors:
        sector_lines.append(
            f"{sector.turnover_rank}. "
            f"{sector.industry} "
            f"{format_yi(sector.turnover)} "
            f"占比{sector.turnover_share:.2f}% "
            f"涨停{sector.limit_up_count}只 "
            f"跌停{sector.limit_down_count}只"
        )

    direction = (
        "增加"
        if (
            review.turnover_change
            is not None
            and review.turnover_change >= 0
        )
        else "减少"
    )

    return (
        "你是A股市场复盘助手。请基于给定结构化数据，"
        "分析今日两市成交额较上一交易日增加或减少的可能原因。"
        "要求：中文输出，3到5点，避免空泛结论，"
        "只依据输入数据做推断，不要编造新闻。\n\n"
        f"复盘日期：{review.trade_date}\n"
        f"今日成交额：{format_yi(review.total_turnover)}\n"
        f"上一交易日成交额：{format_yi(review.previous_turnover)}\n"
        f"变化方向：{direction}\n"
        f"变化金额：{format_yi(review.turnover_change)}\n"
        f"变化比例：{review.turnover_change_percent}%\n"
        f"涨停数量：{review.limit_up_count}只\n"
        f"二连板数量：{review.second_board_count}只\n"
        f"三连板及以上数量：{review.high_board_count}只\n"
        f"跌停数量：{review.limit_down_count}只\n\n"
        "近几日市场数据：\n"
        + "\n".join(recent_lines)
        + "\n\n热点行业：\n"
        + "\n".join(sector_lines)
    )


# 调用 DeepSeek 分析指定交易日成交额变化。
def analyze_market_turnover(
    database_session: Session,
    trade_date: date,
) -> dict[str, Any]:
    """
    使用 DeepSeek 分析两市成交额变化原因。
    """

    review = database_session.scalar(
        select(MarketDailyReview)
        .where(
            MarketDailyReview.trade_date
            == trade_date
        )
    )

    if review is None:
        raise ValueError(
            "未找到指定日期的市场复盘数据。"
        )

    recent_reviews = list(
        database_session.scalars(
            select(MarketDailyReview)
            .where(
                MarketDailyReview.trade_date
                <= trade_date
            )
            .order_by(
                MarketDailyReview
                .trade_date
                .desc()
            )
            .limit(6)
        ).all()
    )

    recent_reviews.reverse()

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
            .limit(HOT_SECTOR_LIMIT)
        ).all()
    )

    try:
        content = call_deepseek_chat(
            messages=[
                {
                    "role": "system",
                    "content": (
                        "你只做基于数据的A股复盘分析，"
                        "不提供买卖建议。"
                    ),
                },
                {
                    "role": "user",
                    "content": build_turnover_prompt(
                        review=review,
                        recent_reviews=recent_reviews,
                        sectors=sectors,
                    ),
                },
            ],
        )

    except DeepSeekNotConfiguredError:
        return {
            "status": "not_configured",
            "message": (
                "未配置DEEPSEEK_API_KEY，"
                "暂未生成成交额AI分析。"
            ),
        }

    except Exception as error:
        review.ai_analysis_status = "failed"
        review.ai_analysis_model = DEEPSEEK_MODEL
        review.updated_at = datetime.now()
        database_session.commit()

        raise RuntimeError(
            f"成交额AI分析失败：{error}"
        ) from error

    review.ai_turnover_reason = content
    review.ai_analysis_model = DEEPSEEK_MODEL
    review.ai_analysis_status = "success"
    review.ai_analysis_generated_at = datetime.now()
    review.updated_at = datetime.now()

    database_session.commit()

    return {
        "status": "ok",
        "analysis": content,
        "model": DEEPSEEK_MODEL,
        "generated_at": (
            review.ai_analysis_generated_at
            .isoformat(
                sep=" ",
                timespec="seconds",
            )
        ),
    }


# 构建单只涨停股票归因的 DeepSeek 提示词。
def build_stock_limit_prompt(
    review: StockDailyReview,
    company_stock: Stock | None,
    sector: SectorDailyReview | None,
) -> str:
    """
    构建单只热点股票涨停原因提示词。
    """

    return (
        "请分析这只A股今日涨停的可能原因。"
        "要求：中文，一段话，80字以内，"
        "只依据输入的量价、行业和主营信息推断，"
        "不要编造新闻或公告。\n\n"
        f"日期：{review.trade_date}\n"
        f"股票：{review.code} {review.name}\n"
        f"行业：{review.industry}\n"
        f"主营业务："
        f"{company_stock.main_business if company_stock else '暂无'}\n"
        f"主要产品："
        f"{company_stock.main_products if company_stock else '暂无'}\n"
        f"涨跌幅：{review.change_percent}%\n"
        f"成交额：{format_yi(review.amount)}\n"
        f"换手率：{review.turnover_rate}%\n"
        f"量比：{review.volume_ratio}\n"
        f"主力净流入：{format_yi(review.main_net_inflow)}\n"
        f"连续涨停：{review.limit_streak}板\n"
        f"近10日涨停：{review.limit_up_count_10d}次\n"
        f"估算控盘度：{review.estimated_control_rate}%\n"
        f"行业成交额占比："
        f"{sector.turnover_share if sector else '--'}%\n"
        f"行业涨停数量："
        f"{sector.limit_up_count if sector else '--'}只"
    )


# 收集成交额热点行业中的涨停股票及公司信息。
def collect_hot_limit_up_stocks(
    database_session: Session,
    trade_date: date,
) -> list[tuple[StockDailyReview, Stock | None, SectorDailyReview | None]]:
    """
    收集成交额热点行业中的涨停股票。
    """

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
            .limit(HOT_SECTOR_LIMIT)
        ).all()
    )

    result: list[
        tuple[
            StockDailyReview,
            Stock | None,
            SectorDailyReview | None,
        ]
    ] = []

    for sector in sectors:
        rows = list(
            database_session.execute(
                select(
                    StockDailyReview,
                    Stock,
                )
                .join(
                    Stock,
                    Stock.code
                    == StockDailyReview.code,
                    isouter=True,
                )
                .where(
                    StockDailyReview.trade_date
                    == trade_date,
                    StockDailyReview.industry
                    == sector.industry,
                    StockDailyReview
                    .is_limit_up
                    .is_(True),
                    build_non_st_review_condition(),
                )
                .order_by(
                    StockDailyReview
                    .limit_streak
                    .desc(),
                    StockDailyReview
                    .amount
                    .desc(),
                    StockDailyReview
                    .code
                    .asc(),
                )
                .limit(
                    HOT_STOCK_LIMIT_PER_SECTOR
                )
            ).all()
        )

        for review, company_stock in rows:
            result.append(
                (
                    review,
                    company_stock,
                    sector,
                )
            )

    return result


# 调用 DeepSeek 为热点行业涨停股票生成原因。
def analyze_hot_sector_limit_reasons(
    database_session: Session,
    trade_date: date,
) -> dict[str, Any]:
    """
    使用 DeepSeek 生成热点行业涨停股票原因。
    """

    try:
        get_deepseek_api_key()
    except DeepSeekNotConfiguredError:
        return {
            "status": "not_configured",
            "message": (
                "未配置DEEPSEEK_API_KEY，"
                "暂未生成涨停原因AI分析。"
            ),
        }

    stocks = collect_hot_limit_up_stocks(
        database_session=database_session,
        trade_date=trade_date,
    )

    updated_count = 0
    failed_items: list[dict[str, str]] = []

    for review, company_stock, sector in stocks:
        try:
            content = call_deepseek_chat(
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "你是A股涨停复盘助手，"
                            "只基于输入数据做简短归因。"
                        ),
                    },
                    {
                        "role": "user",
                        "content": build_stock_limit_prompt(
                            review=review,
                            company_stock=company_stock,
                            sector=sector,
                        ),
                    },
                ],
                max_tokens=220,
            )

            review.limit_reason = content
            review.updated_at = datetime.now()
            updated_count += 1

        except Exception as error:
            failed_items.append(
                {
                    "code": review.code,
                    "name": review.name,
                    "message": str(error),
                }
            )

    database_session.commit()

    return {
        "status": "ok",
        "requested_count": len(stocks),
        "updated_count": updated_count,
        "failed_count": len(failed_items),
        "failed_items": failed_items,
        "model": DEEPSEEK_MODEL,
    }


# 分析数据库中的最新市场复盘数据。
def analyze_latest_market_review() -> dict[str, Any]:
    """
    分析最新交易日的成交额和热点行业涨停原因。
    """

    database_session = SessionLocal()

    try:
        latest_trade_date = database_session.scalar(
            select(
                func.max(
                    MarketDailyReview.trade_date
                )
            )
        )

        if latest_trade_date is None:
            raise RuntimeError(
                "暂无市场复盘数据。"
            )

        turnover_result = analyze_market_turnover(
            database_session=database_session,
            trade_date=latest_trade_date,
        )

        limit_result = analyze_hot_sector_limit_reasons(
            database_session=database_session,
            trade_date=latest_trade_date,
        )

        return {
            "status": "ok",
            "trade_date": latest_trade_date.isoformat(),
            "turnover": turnover_result,
            "hot_limit": limit_result,
        }

    finally:
        database_session.close()


if __name__ == "__main__":
    result = analyze_latest_market_review()

    print(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=2,
        )
    )
