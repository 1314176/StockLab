# -*- Coding = utf-8 -*-
# @Time: 2026/6/23 16:12
# @Author: MrWu
# @File: deepseek_analysis_service.py
# @Software: PyCharm


"""
DeepSeek AI 分析服务。
"""

import json
import os
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime
from html import unescape
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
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

EVENT_SEARCH_TIMEOUT_SECONDS = 8

EVENT_SEARCH_RESULT_LIMIT = 3

PROMPT_EVENT_TITLE_LIMIT = 90

PROMPT_EVENT_SUMMARY_LIMIT = 140

PROMPT_COMPANY_TEXT_LIMIT = 120

CACHE_HIT_RATE_TARGET = 0.98

BING_NEWS_RSS_URL = (
    "https://www.bing.com/news/search"
)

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

    current_messages = messages
    current_max_tokens = max_tokens
    last_finish_reason = ""

    for attempt_index in range(2):
        payload = {
            "model": DEEPSEEK_MODEL,
            "messages": current_messages,
            "temperature": temperature,
            "max_tokens": current_max_tokens,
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

        first_choice = choices[0]
        last_finish_reason = str(
            first_choice.get(
                "finish_reason",
                "",
            )
        )

        content = (
            first_choice
            .get("message", {})
            .get("content", "")
            .strip()
        )

        if content:
            return content

        if attempt_index == 0:
            current_max_tokens = max(
                current_max_tokens * 2,
                1200,
            )
            current_messages = messages + [
                {
                    "role": "user",
                    "content": (
                        "上一次接口返回没有最终内容。"
                        "请直接输出最终中文复盘结论，"
                        "不要只进行推理或思考。"
                    ),
                }
            ]
            continue

    raise RuntimeError(
        "DeepSeek接口返回内容为空。"
        "已自动重试一次仍未获得最终内容，"
        f"finish_reason={last_finish_reason or '未知'}。"
        "请检查模型名称是否支持chat/completions，"
        "或适当增大输出token。"
    )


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
    event_search_context: str,
    previous_turnover_reason: str | None = None,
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

    previous_analysis = trim_prompt_text(
        previous_turnover_reason,
        220,
    )

    return (
        "你是A股市场复盘助手。请先参考本次联网检索摘要，"
        "再基于给定结构化数据，"
        "分析今日两市成交额较上一交易日增加或减少的可能原因。"
        "上一版分析只作为对照组，不能直接复用，"
        "必须用本次联网检索内容佐证、修正或否定。"
        "要求：中文输出，3到5点，避免空泛结论，"
        "没有明确新闻证据时要说明未检索到明确事件，"
        "不要编造新闻，不要给出买卖建议。\n\n"
        "本次联网检索摘要：\n"
        f"{event_search_context}\n\n"
        "上一版分析对照组：\n"
        f"{previous_analysis}\n\n"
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
    force_refresh: bool = True,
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

    if (
        not force_refresh
        and has_cached_analysis(
            review.ai_turnover_reason
        )
    ):
        return {
            "status": "cached",
            "cache_hit_rate": 1.0,
            "cache_hit_rate_target":
                CACHE_HIT_RATE_TARGET,
            "cache_target_met": True,
            "analysis": review.ai_turnover_reason,
            "model": (
                review.ai_analysis_model
                or DEEPSEEK_MODEL
            ),
            "generated_at": (
                review
                .ai_analysis_generated_at
                .isoformat(
                    sep=" ",
                    timespec="seconds",
                )
                if review.ai_analysis_generated_at
                else None
            ),
        }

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

    previous_turnover_reason = (
        review.ai_turnover_reason
    )

    event_search_context = (
        format_event_search_results(
            fetch_market_event_search_results(
                review
            )
        )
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
                        event_search_context=(
                            event_search_context
                        ),
                        previous_turnover_reason=(
                            previous_turnover_reason
                        ),
                    ),
                },
            ],
            max_tokens=1000,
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
        "cache_hit_rate": 0.0,
        "cache_hit_rate_target":
            CACHE_HIT_RATE_TARGET,
        "cache_target_met": False,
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


# 清理新闻标题和摘要中的HTML片段。
def clean_search_text(
    value: str | None,
) -> str:
    """
    清理新闻检索结果文本。
    """

    if not value:
        return ""

    text = re.sub(
        r"<[^>]+>",
        "",
        value,
    )

    text = unescape(text)

    return re.sub(
        r"\s+",
        " ",
        text,
    ).strip()


# 限制提示词字段长度以减少DeepSeek输入token。
def trim_prompt_text(
    value: str | None,
    max_length: int,
) -> str:
    """
    截断提示词中的长文本字段。
    """

    text = clean_search_text(
        value
    )

    if not text:
        return "暂无"

    if len(text) <= max_length:
        return text

    return (
        text[:max_length]
        .rstrip()
        + "..."
    )


# 判断数据库中是否已有可复用的AI分析文本。
def has_cached_analysis(
    value: str | None,
) -> bool:
    """
    判断AI分析文本是否可以直接复用。
    """

    return bool(
        value
        and value.strip()
    )


# 计算AI分析缓存命中率。
def calculate_cache_hit_rate(
    cached_count: int,
    requested_count: int,
) -> float:
    """
    计算本次AI分析请求的缓存命中率。
    """

    if requested_count <= 0:
        return 1.0

    return round(
        cached_count / requested_count,
        4,
    )


# 构建单只股票的今日事件检索关键词。
def build_stock_event_search_query(
    review: StockDailyReview,
) -> str:
    """
    构建股票涨跌事件新闻检索词。
    """

    return (
        f"{review.trade_date} "
        f"{review.name} {review.code} "
        f"{review.industry} "
        "涨停 原因 今日 事件 新闻"
    )


# 构建市场成交额变化的今日事件检索关键词。
def build_market_event_search_query(
    review: MarketDailyReview,
) -> str:
    """
    构建市场成交额变化新闻检索词。
    """

    return (
        f"{review.trade_date} "
        "A股 两市成交额 "
        "市场复盘 放量 缩量 热点行业 原因 新闻"
    )


# 按关键词从公开新闻RSS检索市场事件。
def fetch_event_search_results_by_query(
    query: str,
) -> list[dict[str, str]]:
    """
    根据检索词获取相关新闻RSS结果。
    """

    request_url = (
        f"{BING_NEWS_RSS_URL}"
        f"?q={quote(query)}"
        "&format=rss"
        "&setlang=zh-CN"
        "&mkt=zh-CN"
    )

    request = Request(
        request_url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 "
                "StockLab/0.4.0"
            ),
        },
    )

    try:
        with urlopen(
            request,
            timeout=EVENT_SEARCH_TIMEOUT_SECONDS,
        ) as response:
            xml_text = response.read().decode(
                "utf-8",
                errors="replace",
            )
    except (HTTPError, URLError, TimeoutError):
        return []

    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    results: list[dict[str, str]] = []
    seen_titles: set[str] = set()

    for item in root.findall(".//item"):
        title = clean_search_text(
            item.findtext("title")
        )

        if (
            not title
            or title in seen_titles
        ):
            continue

        seen_titles.add(title)

        results.append(
            {
                "title": title,
                "summary": clean_search_text(
                    item.findtext(
                        "description"
                    )
                ),
                "source_url": clean_search_text(
                    item.findtext("link")
                ),
                "published_at": clean_search_text(
                    item.findtext(
                        "pubDate"
                    )
                ),
            }
        )

        if (
            len(results)
            >= EVENT_SEARCH_RESULT_LIMIT
        ):
            break

    return results


# 从公开新闻RSS检索影响市场成交额变化的事件。
def fetch_market_event_search_results(
    review: MarketDailyReview,
) -> list[dict[str, str]]:
    """
    检索市场成交额变化相关的今日市场事件。
    """

    return fetch_event_search_results_by_query(
        build_market_event_search_query(
            review
        )
    )


# 从公开新闻RSS检索影响股票涨跌的事件。
def fetch_stock_event_search_results(
    review: StockDailyReview,
) -> list[dict[str, str]]:
    """
    检索单只股票相关的今日市场事件。
    """

    return fetch_event_search_results_by_query(
        build_stock_event_search_query(
            review
        )
    )


# 将新闻检索结果整理为AI提示词上下文。
def format_event_search_results(
    search_results: list[dict[str, str]],
) -> str:
    """
    将新闻检索结果格式化为提示词文本。
    """

    if not search_results:
        return (
            "未检索到明确的今日相关新闻。"
            "如需归因，只能基于行业、量价和主营信息推断。"
        )

    lines = []

    for index, result in enumerate(
        search_results,
        start=1,
    ):
        title = trim_prompt_text(
            result.get("title"),
            PROMPT_EVENT_TITLE_LIMIT,
        )

        summary = trim_prompt_text(
            result.get("summary"),
            PROMPT_EVENT_SUMMARY_LIMIT,
        )

        lines.append(
            f"{index}. {title}\n"
            f"   摘要：{summary}\n"
            f"   时间：{result.get('published_at') or '未知'}"
        )

    return "\n".join(lines)


# 构建单只涨停股票归因的 DeepSeek 提示词。
def build_stock_limit_prompt(
    review: StockDailyReview,
    company_stock: Stock | None,
    sector: SectorDailyReview | None,
    event_search_context: str,
    previous_limit_reason: str | None = None,
) -> str:
    """
    构建单只热点股票涨停原因提示词。
    """

    main_business = trim_prompt_text(
        company_stock.main_business
        if company_stock
        else None,
        PROMPT_COMPANY_TEXT_LIMIT,
    )

    main_products = trim_prompt_text(
        company_stock.main_products
        if company_stock
        else None,
        PROMPT_COMPANY_TEXT_LIMIT,
    )

    previous_analysis = trim_prompt_text(
        previous_limit_reason,
        180,
    )

    return (
        "分析这只A股今日涨停的可能原因。"
        "先看检索摘要，再结合行情和公司信息。"
        "准确性目标优先于内容丰富度，"
        "没有证据时必须明确写不确定。"
        "上一版分析只作为对照组，"
        "不能直接复用，必须用本次联网检索内容佐证或修正。"
        "只输出3行，格式固定：\n"
        "1. 今日事件/消息面：说明检索到的相关事件；"
        "没有明确新闻时只能写未检索到明确事件。\n"
        "2. 行业资金/题材：结合行业成交额、涨停数量和题材热度。\n"
        "3. 个股量价/基本面：结合主营、成交额、换手率、量比、"
        "主力净流入、连板和近10日涨停。\n"
        "每行不超过55字，"
        "不要把推断写成确定事实，"
        "不要编造检索摘要中没有的公告或新闻，"
        "不要给出买卖建议。\n\n"
        "检索摘要：\n"
        f"{event_search_context}\n\n"
        "上一版分析对照组：\n"
        f"{previous_analysis}\n\n"
        f"日期：{review.trade_date}\n"
        f"股票：{review.code} {review.name}；行业：{review.industry}\n"
        f"主营：{main_business}\n"
        f"产品：{main_products}\n"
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
    force_refresh: bool = False,
) -> dict[str, Any]:
    """
    使用 DeepSeek 生成热点行业涨停股票原因。
    """

    stocks = collect_hot_limit_up_stocks(
        database_session=database_session,
        trade_date=trade_date,
    )

    stocks_to_analyze = [
        item
        for item in stocks
        if (
            force_refresh
            or not has_cached_analysis(
                item[0].limit_reason
            )
        )
    ]

    previous_analysis_count = sum(
        1
        for review, _, _ in stocks
        if has_cached_analysis(
            review.limit_reason
        )
    )

    cached_count = (
        len(stocks)
        - len(stocks_to_analyze)
    )

    cache_hit_rate = calculate_cache_hit_rate(
        cached_count=cached_count,
        requested_count=len(stocks),
    )

    if not stocks_to_analyze:
        return {
            "status": "cached",
            "requested_count": len(stocks),
            "analyzed_count": 0,
            "cached_count": cached_count,
            "previous_analysis_count":
                previous_analysis_count,
            "cache_hit_rate": cache_hit_rate,
            "cache_hit_rate_target":
                CACHE_HIT_RATE_TARGET,
            "cache_target_met": (
                cache_hit_rate
                >= CACHE_HIT_RATE_TARGET
            ),
            "updated_count": 0,
            "failed_count": 0,
            "failed_items": [],
            "model": DEEPSEEK_MODEL,
        }

    try:
        get_deepseek_api_key()
    except DeepSeekNotConfiguredError:
        return {
            "status": "not_configured",
            "message": (
                "未配置DEEPSEEK_API_KEY，"
                "暂未生成涨停原因AI分析。"
            ),
            "requested_count": len(stocks),
            "analyzed_count": 0,
            "cached_count": cached_count,
            "previous_analysis_count":
                previous_analysis_count,
            "cache_hit_rate": cache_hit_rate,
            "cache_hit_rate_target":
                CACHE_HIT_RATE_TARGET,
            "cache_target_met": (
                cache_hit_rate
                >= CACHE_HIT_RATE_TARGET
            ),
        }

    updated_count = 0
    failed_items: list[dict[str, str]] = []

    for review, company_stock, sector in stocks_to_analyze:
        try:
            previous_limit_reason = (
                review.limit_reason
            )

            search_results = (
                fetch_stock_event_search_results(
                    review
                )
            )

            event_search_context = (
                format_event_search_results(
                    search_results
                )
            )

            content = call_deepseek_chat(
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "你是A股涨停复盘助手，"
                            "需要区分新闻事实和行情推断，"
                            "不能编造检索摘要之外的事件。"
                        ),
                    },
                    {
                        "role": "user",
                        "content": build_stock_limit_prompt(
                            review=review,
                            company_stock=company_stock,
                            sector=sector,
                            event_search_context=(
                                event_search_context
                            ),
                            previous_limit_reason=(
                                previous_limit_reason
                            ),
                        ),
                    },
                ],
                max_tokens=420,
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
        "analyzed_count": len(stocks_to_analyze),
        "cached_count": cached_count,
        "previous_analysis_count":
            previous_analysis_count,
        "cache_hit_rate": cache_hit_rate,
        "cache_hit_rate_target":
            CACHE_HIT_RATE_TARGET,
        "cache_target_met": (
            cache_hit_rate
            >= CACHE_HIT_RATE_TARGET
        ),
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
