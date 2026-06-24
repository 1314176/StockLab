# -*- Coding = utf-8 -*-
# @Time: 2026/6/23 15:05
# @Author: MrWu
# @File: schema_upgrade_p0.py
# @Software: PyCharm


"""
创建数据库升级脚本

"""

from sqlalchemy import inspect, text

from app.database import engine


def get_column_names(
    table_name: str,
) -> set[str]:
    inspector = inspect(engine)

    return {
        column["name"]
        for column in inspector.get_columns(
            table_name
        )
    }


def add_column_if_missing(
    table_name: str,
    column_name: str,
    column_sql: str,
) -> bool:
    column_names = get_column_names(
        table_name
    )

    if column_name in column_names:
        print(
            f"字段已存在，跳过："
            f"{table_name}.{column_name}"
        )

        return False

    statement = (
        f"ALTER TABLE {table_name} "
        f"ADD COLUMN {column_sql}"
    )

    with engine.begin() as connection:
        connection.execute(
            text(statement)
        )

    print(
        f"字段创建成功："
        f"{table_name}.{column_name}"
    )

    return True


def upgrade_schema() -> None:
    add_column_if_missing(
        table_name="market_daily_reviews",
        column_name="ai_turnover_reason",
        column_sql=(
            "ai_turnover_reason TEXT"
        ),
    )

    add_column_if_missing(
        table_name="market_daily_reviews",
        column_name="ai_analysis_model",
        column_sql=(
            "ai_analysis_model VARCHAR(50)"
        ),
    )

    add_column_if_missing(
        table_name="market_daily_reviews",
        column_name="ai_analysis_status",
        column_sql=(
            "ai_analysis_status VARCHAR(20) "
            "NOT NULL DEFAULT 'pending'"
        ),
    )

    add_column_if_missing(
        table_name="market_daily_reviews",
        column_name="ai_analysis_generated_at",
        column_sql=(
            "ai_analysis_generated_at DATETIME"
        ),
    )

    add_column_if_missing(
        table_name="stock_daily_reviews",
        column_name="is_st",
        column_sql=(
            "is_st BOOLEAN "
            "NOT NULL DEFAULT 0"
        ),
    )

    add_column_if_missing(
        table_name="stocks",
        column_name="main_business",
        column_sql=(
            "main_business TEXT"
        ),
    )

    add_column_if_missing(
        table_name="stocks",
        column_name="main_products",
        column_sql=(
            "main_products TEXT"
        ),
    )

    add_column_if_missing(
        table_name="stocks",
        column_name=(
            "company_profile_checked_at"
        ),
        column_sql=(
            "company_profile_checked_at "
            "DATETIME"
        ),
    )

    add_column_if_missing(
        table_name="stocks",
        column_name=(
            "company_profile_updated_at"
        ),
        column_sql=(
            "company_profile_updated_at "
            "DATETIME"
        ),
    )

    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS "
                "ix_stock_daily_reviews_is_st "
                "ON stock_daily_reviews (is_st)"
            )
        )

    print(
        "StockLab数据库结构升级完成。"
    )


if __name__ == "__main__":
    upgrade_schema()