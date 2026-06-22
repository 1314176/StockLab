# -*- Coding = utf-8 -*-
# @Time: 2026/6/22 15:53
# @Author: MrWu
# @File: recommendation_service.py
# @Software: PyCharm


from typing import Any

from sqlalchemy import select

from app.database import SessionLocal
from app.models import Stock


## 添加数值限制函数
def clamp(
    value: float,
    minimum: float = 0.0,
    maximum: float = 100.0,
) -> float:
    """
    将数值限制在指定区间内。
    """

    return max(
        minimum,
        min(value, maximum),
    )

## 添加百分位排名函数
def calculate_percentile_map(
    values_by_code: dict[str, float],
) -> dict[str, float]:
    """
    根据股票数值计算百分位排名。

    最低值接近0分，
    最高值接近100分。
    """

    if not values_by_code:
        return {}

    sorted_items = sorted(
        values_by_code.items(),
        key=lambda item: item[1],
    )

    item_count = len(sorted_items)

    if item_count == 1:
        stock_code = sorted_items[0][0]

        return {
            stock_code: 100.0,
        }

    percentile_map: dict[
        str,
        float
    ] = {}

    for index, (
        stock_code,
        _,
    ) in enumerate(sorted_items):
        percentile = (
            index
            / (item_count - 1)
            * 100
        )

        percentile_map[
            stock_code
        ] = percentile

    return percentile_map

## 添加稳定性评分函数
def calculate_stability_score(
    change_percent: float | None,
) -> float:
    """
    根据当日涨跌幅计算短期稳定性。

    涨跌越剧烈，稳定性分数越低。
    """

    if change_percent is None:
        return 40.0

    absolute_change = abs(
        change_percent
    )

    if absolute_change <= 2:
        return 100.0

    if absolute_change <= 4:
        return 80.0

    if absolute_change <= 6:
        return 60.0

    if absolute_change <= 9:
        return 35.0

    return 15.0

## 添加推荐等级转换函数
def get_recommendation_level(
    score: float,
) -> str:
    """
    将综合评分转换为推荐等级。
    """

    if score >= 80:
        return "强烈推荐"

    if score >= 65:
        return "推荐"

    if score >= 45:
        return "观察"

    return "暂缓"

## 添加股票评分函数
def build_stock_scores(
    stocks: list[Stock],
) -> list[dict[str, Any]]:
    """
    根据现有真实行情计算基础关注等级。

    综合评分构成：
    50% 成交额排名
    25% 低成本友好度
    25% 短期稳定性
    """

    amount_values = {
        stock.code: stock.amount
        for stock in stocks
        if (
            stock.amount is not None
            and stock.amount > 0
        )
    }

    cost_values = {
        stock.code: stock.cost_100
        for stock in stocks
        if (
            stock.cost_100 is not None
            and stock.cost_100 > 0
        )
    }

    amount_percentiles = (
        calculate_percentile_map(
            amount_values
        )
    )

    cost_percentiles = (
        calculate_percentile_map(
            cost_values
        )
    )

    results: list[
        dict[str, Any]
    ] = []

    for stock in stocks:
        liquidity_score = (
            amount_percentiles.get(
                stock.code,
                0.0,
            )
        )


         # 成本百分位越高，说明成本越高。
         # 所以用100减去成本百分位，
         # 得到成本友好度。

        cost_percentile = (
            cost_percentiles.get(
                stock.code,
                100.0,
            )
        )

        affordability_score = (
            100.0 - cost_percentile
        )

        stability_score = (
            calculate_stability_score(
                stock.change_percent
            )
        )

        total_score = (
            liquidity_score * 0.50
            + affordability_score * 0.25
            + stability_score * 0.25
        )

        total_score = round(
            clamp(total_score),
            2,
        )

        recommendation = (
            get_recommendation_level(
                total_score
            )
        )

        results.append(
            {
                "code": stock.code,
                "name": stock.name,
                "score": total_score,
                "recommendation":
                    recommendation,
                "liquidity_score":
                    round(
                        liquidity_score,
                        2,
                    ),
                "affordability_score":
                    round(
                        affordability_score,
                        2,
                    ),
                "stability_score":
                    round(
                        stability_score,
                        2,
                    ),
            }
        )

    return results

# 添加数据库更新函数
def update_stock_recommendations(
    batch_size: int = 500,
) -> dict[str, Any]:
    """
    计算全部股票的推荐等级，
    并写入 SQLite 数据库。
    """

    database_session = SessionLocal()

    try:
        stocks = list(
            database_session.scalars(
                select(Stock)
            ).all()
        )

        if not stocks:
            raise ValueError(
                "数据库中没有股票数据。"
            )

        print(
            "开始计算股票推荐等级……"
        )

        print(
            "股票总数量：",
            len(stocks),
        )

        score_results = (
            build_stock_scores(
                stocks
            )
        )

        stock_by_code = {
            stock.code: stock
            for stock in stocks
        }

        total_count = len(
            score_results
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

            batch_results = (
                score_results[
                    start_index:end_index
                ]
            )

            for result in batch_results:
                stock = stock_by_code[
                    result["code"]
                ]

                stock.recommendation = (
                    result[
                        "recommendation"
                    ]
                )

            database_session.flush()

            processed_count = min(
                end_index,
                total_count,
            )

            print(
                "推荐等级计算进度："
                f"{processed_count}"
                f"/{total_count}"
            )

        database_session.commit()

        distribution: dict[
            str,
            int
        ] = {
            "强烈推荐": 0,
            "推荐": 0,
            "观察": 0,
            "暂缓": 0,
        }

        for result in score_results:
            recommendation = result[
                "recommendation"
            ]

            distribution[
                recommendation
            ] += 1

        top_stocks = sorted(
            score_results,
            key=lambda item:
                item["score"],
            reverse=True,
        )[:10]

        return {
            "total": total_count,
            "distribution":
                distribution,
            "top_stocks": top_stocks,
        }

    except Exception:
        database_session.rollback()
        raise

    finally:
        database_session.close()



# 添加运行入口
if __name__ == "__main__":
    result = (
        update_stock_recommendations()
    )

    print()
    print("推荐等级计算完成。")

    print(
        "处理股票数量：",
        result["total"],
    )

    print()
    print("等级分布：")

    for level, count in (
        result["distribution"].items()
    ):
        print(
            f"- {level}：{count}只"
        )

    print()
    print("综合评分前10名：")

    for stock in result["top_stocks"]:
        print(stock)