# -*- coding: utf-8 -*-
# @Time: 2026/06/29 12:40
# @Author: MrWu
# @File: industry_review_rebuild_service.py
# @Software: PyCharm

from collections import defaultdict
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    case,
    delete,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import (
    SectorDailyReview,
    Stock,
    StockDailyBar,
    StockDailyReview,
)


SECTOR_INSERT_BATCH_SIZE = 500


# 构建主股票表行业字段的关联子查询。
def build_stock_industry_subquery(
    target_model: Any,
) -> Any:
    """构建主股票表行业字段的关联子查询。"""

    return (
        select(Stock.industry)
        .where(
            Stock.code
            == target_model.code
        )
        .correlate(target_model)
        .scalar_subquery()
    )


# 将历史行情和个股复盘行业同步为主股票表行业。
def sync_snapshot_industries(
    database_session: Session,
) -> dict[str, int]:
    """将历史行情和个股复盘行业同步为主股票表行业。"""

    result: dict[str, int] = {}

    for (
        key,
        target_model,
    ) in (
        (
            "bar_updated_total",
            StockDailyBar,
        ),
        (
            "review_updated_total",
            StockDailyReview,
        ),
    ):
        stock_industry = (
            build_stock_industry_subquery(
                target_model
            )
        )
        stock_exists = (
            select(1)
            .select_from(Stock)
            .where(
                Stock.code
                == target_model.code
            )
            .correlate(target_model)
            .exists()
        )
        update_result = (
            database_session.execute(
                update(target_model)
                .where(
                    stock_exists,
                    target_model.industry
                    != stock_industry,
                )
                .values(
                    industry=stock_industry
                )
            )
        )
        result[key] = int(
            update_result.rowcount or 0
        )

    return result


# 查询指定个股数据表的每日行业聚合数据。
def query_sector_aggregates(
    database_session: Session,
    source_model: Any,
    conditions: tuple[Any, ...] = (),
) -> list[Any]:
    """查询指定个股数据表的每日行业聚合数据。"""

    industry_expression = case(
        (
            func.trim(
                func.coalesce(
                    source_model.industry,
                    "",
                )
            )
            == "",
            "未分类",
        ),
        else_=source_model.industry,
    ).label("industry")
    turnover_expression = func.sum(
        case(
            (
                source_model.amount > 0,
                source_model.amount,
            ),
            else_=0.0,
        )
    ).label("turnover")
    limit_up_expression = func.sum(
        case(
            (
                source_model
                .is_limit_up
                .is_(True),
                1,
            ),
            else_=0,
        )
    ).label("limit_up_count")
    limit_down_expression = func.sum(
        case(
            (
                source_model
                .is_limit_down
                .is_(True),
                1,
            ),
            else_=0,
        )
    ).label("limit_down_count")

    return list(
        database_session.execute(
            select(
                source_model.trade_date,
                industry_expression,
                turnover_expression,
                limit_up_expression,
                limit_down_expression,
            )
            .where(*conditions)
            .group_by(
                source_model.trade_date,
                industry_expression,
            )
            .order_by(
                source_model
                .trade_date
                .asc(),
                turnover_expression.desc(),
                industry_expression.asc(),
            )
        ).all()
    )


# 从历史行情和个股复盘生成每日行业汇总记录。
def build_sector_review_records(
    database_session: Session,
) -> list[dict[str, Any]]:
    """从历史行情和个股复盘生成每日行业汇总记录。"""

    review_dates = (
        select(
            StockDailyReview.trade_date
        )
        .distinct()
    )
    rows = [
        *query_sector_aggregates(
            database_session,
            StockDailyBar,
            (
                StockDailyBar.trade_status
                == 1,
                StockDailyBar.trade_date
                .not_in(review_dates),
            ),
        ),
        *query_sector_aggregates(
            database_session,
            StockDailyReview,
        ),
    ]
    rows_by_date: dict[
        date,
        list[Any],
    ] = defaultdict(list)

    for row in rows:
        rows_by_date[
            row.trade_date
        ].append(row)

    records: list[
        dict[str, Any]
    ] = []
    updated_at = datetime.now()

    for trade_date in sorted(
        rows_by_date
    ):
        daily_rows = sorted(
            rows_by_date[trade_date],
            key=lambda row: (
                -float(
                    row.turnover or 0.0
                ),
                str(row.industry),
            ),
        )
        daily_turnover = sum(
            float(row.turnover or 0.0)
            for row in daily_rows
        )

        for rank, row in enumerate(
            daily_rows,
            start=1,
        ):
            turnover = float(
                row.turnover or 0.0
            )
            records.append(
                {
                    "trade_date":
                        trade_date,
                    "industry":
                        str(
                            row.industry
                            or "未分类"
                        ),
                    "turnover":
                        round(
                            turnover,
                            2,
                        ),
                    "turnover_share": (
                        round(
                            turnover
                            / daily_turnover
                            * 100,
                            2,
                        )
                        if daily_turnover > 0
                        else 0.0
                    ),
                    "turnover_rank":
                        rank,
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
                    "updated_at":
                        updated_at,
                }
            )

    return records


# 校验重建记录覆盖现有行业汇总的全部日期。
def validate_sector_review_dates(
    database_session: Session,
    records: list[dict[str, Any]],
) -> tuple[set[date], set[date]]:
    """校验重建记录覆盖现有行业汇总的全部日期。"""

    existing_dates = set(
        database_session.scalars(
            select(
                SectorDailyReview.trade_date
            )
            .distinct()
        ).all()
    )
    rebuilt_dates = {
        record["trade_date"]
        for record in records
    }
    missing_dates = (
        existing_dates
        - rebuilt_dates
    )

    if missing_dates:
        raise ValueError(
            "重建数据缺少现有交易日："
            + "、".join(
                item.isoformat()
                for item in sorted(
                    missing_dates
                )
            )
        )

    if not rebuilt_dates:
        raise ValueError(
            "没有可用于重建的行业汇总数据。"
        )

    return (
        existing_dates,
        rebuilt_dates,
    )


# 删除旧行业汇总并批量写入重建记录。
def replace_sector_reviews(
    database_session: Session,
    records: list[dict[str, Any]],
) -> tuple[int, int]:
    """删除旧行业汇总并批量写入重建记录。"""

    delete_result = database_session.execute(
        delete(SectorDailyReview)
    )
    total_count = len(records)

    for start_index in range(
        0,
        total_count,
        SECTOR_INSERT_BATCH_SIZE,
    ):
        end_index = (
            start_index
            + SECTOR_INSERT_BATCH_SIZE
        )
        database_session.execute(
            insert(SectorDailyReview),
            records[
                start_index:end_index
            ],
        )

        print(
            "行业汇总写入进度："
            f"{min(end_index, total_count)}"
            f"/{total_count}"
        )

    return (
        int(delete_result.rowcount or 0),
        total_count,
    )


# 同步历史分类并事务化重建全部行业汇总。
def rebuild_industry_reviews() -> dict[str, Any]:
    """同步历史分类并事务化重建全部行业汇总。"""

    database_session = SessionLocal()

    try:
        sync_result = (
            sync_snapshot_industries(
                database_session
            )
        )
        records = (
            build_sector_review_records(
                database_session
            )
        )
        (
            existing_dates,
            rebuilt_dates,
        ) = validate_sector_review_dates(
            database_session,
            records,
        )
        old_sector_total = (
            database_session.scalar(
                select(func.count())
                .select_from(
                    SectorDailyReview
                )
            )
            or 0
        )
        (
            deleted_total,
            inserted_total,
        ) = replace_sector_reviews(
            database_session,
            records,
        )
        database_session.commit()

        return {
            **sync_result,
            "old_sector_total":
                old_sector_total,
            "deleted_total":
                deleted_total,
            "inserted_total":
                inserted_total,
            "existing_date_total":
                len(existing_dates),
            "rebuilt_date_total":
                len(rebuilt_dates),
            "start_date":
                min(rebuilt_dates)
                .isoformat(),
            "end_date":
                max(rebuilt_dates)
                .isoformat(),
        }

    except Exception:
        database_session.rollback()
        raise

    finally:
        database_session.close()


# 执行行业汇总重建并输出结果。
def main() -> None:
    """执行行业汇总重建并输出结果。"""

    result = rebuild_industry_reviews()
    print()
    print("行业汇总重建完成。")

    for key, value in result.items():
        print(f"{key}={value}")


if __name__ == "__main__":
    main()
