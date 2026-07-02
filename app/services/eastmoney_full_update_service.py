# -*- coding: utf-8 -*-
# @Time: 2026/06/29 13:09
# @Author: MrWu
# @File: eastmoney_full_update_service.py
# @Software: PyCharm


import argparse
import json
import sqlite3
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from app.database import DATABASE_FILE, SessionLocal
from app.models import Stock, StockDailyBar
from app.services.historical_market_service import (
    sync_historical_market,
)
from app.services.historical_review_builder import (
    build_historical_reviews,
)
from app.services.hot_stock_data_enrichment_service import (
    clean_company_text,
    enrich_hot_stock_data,
    fetch_with_retry,
    load_eastmoney_company_profile,
)
from app.services.industry_review_rebuild_service import (
    rebuild_industry_reviews,
)
from app.services.industry_sync_service import (
    fetch_stock_industries,
    sync_industries_to_database,
)
from app.services.limit_history_service import (
    sync_limit_history_to_database,
)
from app.services.limit_review_service import (
    update_daily_limit_statistics,
)
from app.services.market_review_service import (
    generate_market_review,
)
from app.services.stock_sync_service import (
    sync_stock_records_to_database,
)


PROJECT_ROOT = (
    Path(__file__)
    .resolve()
    .parents[2]
)
CHECKPOINT_FILE = (
    PROJECT_ROOT
    / "data"
    / "eastmoney_full_update_checkpoint.json"
)
DEFAULT_HISTORY_CHUNK_SIZE = 100
DEFAULT_REQUEST_SLEEP_SECONDS = 1.0


# 将命令行日期转换为date对象。
def parse_date(value: str) -> date:
    """将命令行日期转换为date对象。"""

    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "日期格式必须为YYYY-MM-DD"
        ) from error


# 读取东方财富全量更新断点。
def load_checkpoint() -> dict[str, Any]:
    """读取东方财富全量更新断点。"""

    if not CHECKPOINT_FILE.exists():
        return {}

    try:
        payload = json.loads(
            CHECKPOINT_FILE.read_text(
                encoding="utf-8"
            )
        )
    except (
        OSError,
        json.JSONDecodeError,
    ):
        return {}

    return (
        payload
        if isinstance(payload, dict)
        else {}
    )


# 保存东方财富全量更新断点。
def save_checkpoint(
    checkpoint: dict[str, Any],
) -> None:
    """保存东方财富全量更新断点。"""

    CHECKPOINT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True,
    )
    temporary_file = (
        CHECKPOINT_FILE
        .with_suffix(".tmp")
    )
    temporary_file.write_text(
        json.dumps(
            checkpoint,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    temporary_file.replace(
        CHECKPOINT_FILE
    )


# 更新任务阶段、心跳和前端进度字段。
def update_progress(
    checkpoint: dict[str, Any],
    **values: Any,
) -> None:
    """更新任务阶段、心跳和前端进度字段。"""

    checkpoint.update(values)
    checkpoint["heartbeat_at"] = (
        datetime.now().isoformat()
    )
    save_checkpoint(checkpoint)


# 在首次全量更新前创建SQLite一致性备份。
def create_database_backup() -> str:
    """在首次全量更新前创建SQLite一致性备份。"""

    backup_path = (
        DATABASE_FILE.parent
        / (
            "stocklab.before_eastmoney_full_"
            f"{datetime.now():%Y%m%d_%H%M%S}.db"
        )
    )
    source_connection = sqlite3.connect(
        DATABASE_FILE
    )
    backup_connection = sqlite3.connect(
        backup_path
    )

    try:
        source_connection.backup(
            backup_connection
        )
    finally:
        backup_connection.close()
        source_connection.close()

    return str(backup_path)


# 将东方财富全市场记录转换为stocks表写入格式。
def build_stock_records(
    source_records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """将东方财富全市场记录转换为stocks表写入格式。"""

    updated_at = datetime.now()
    stock_records: list[
        dict[str, Any]
    ] = []

    for record in source_records:
        latest_price = record.get(
            "latest_price"
        )
        stock_records.append(
            {
                "code":
                    record["code"],
                "name":
                    record["name"],
                "exchange":
                    record["exchange"],
                "industry":
                    record["industry"],
                "latest_price":
                    latest_price,
                "change_percent":
                    record.get(
                        "change_percent"
                    ),
                "volume":
                    record.get("volume"),
                "amount":
                    record.get("amount"),
                "turnover_rate":
                    record.get(
                        "turnover_rate"
                    ),
                "volume_ratio":
                    record.get(
                        "volume_ratio"
                    ),
                "pe_dynamic":
                    record.get(
                        "pe_dynamic"
                    ),
                "pb_ratio":
                    record.get(
                        "pb_ratio"
                    ),
                "total_market_value":
                    record.get(
                        "total_market_value"
                    ),
                "circulating_market_value":
                    record.get(
                        "circulating_market_value"
                    ),
                "cost_100": (
                    round(
                        float(latest_price)
                        * 100,
                        2,
                    )
                    if latest_price
                    is not None
                    else None
                ),
                "benefit_value":
                    0.0,
                "recommendation":
                    "待分析",
                "updated_at":
                    updated_at,
            }
        )

    return stock_records


# 更新东方财富股票池、实时行情和行业分类。
def update_master_stocks() -> dict[str, int]:
    """更新东方财富股票池、实时行情和行业分类。"""

    source_records = (
        fetch_stock_industries()
    )
    stock_records = build_stock_records(
        source_records
    )
    written_total = (
        sync_stock_records_to_database(
            stock_records
        )
    )
    industry_result = (
        sync_industries_to_database(
            source_records
        )
    )

    return {
        "source_total":
            len(source_records),
        "stock_written_total":
            written_total,
        "industry_updated_total":
            industry_result[
                "updated_total"
            ],
    }


# 查询数据库历史日线需要更新的日期范围。
def resolve_history_range(
    start_date: date | None,
    end_date: date | None,
) -> tuple[date, date]:
    """查询数据库历史日线需要更新的日期范围。"""

    database_session = SessionLocal()

    try:
        database_start_date = (
            database_session.scalar(
                select(
                    func.min(
                        StockDailyBar
                        .trade_date
                    )
                )
            )
        )
    finally:
        database_session.close()

    resolved_start_date = (
        start_date
        or database_start_date
        or date.today()
    )
    resolved_end_date = (
        end_date
        or date.today()
    )

    if (
        resolved_end_date
        < resolved_start_date
    ):
        raise ValueError(
            "历史行情结束日期不能早于开始日期。"
        )

    return (
        resolved_start_date,
        resolved_end_date,
    )


# 按断点分批更新全部东方财富历史日线。
def update_all_histories(
    checkpoint: dict[str, Any],
    start_date: date,
    end_date: date,
    chunk_size: int,
    request_sleep: float,
) -> dict[str, int]:
    """按断点分批更新全部东方财富历史日线。"""

    database_session = SessionLocal()

    try:
        stock_total = (
            database_session.scalar(
                select(func.count())
                .select_from(Stock)
            )
            or 0
        )
    finally:
        database_session.close()

    offset = int(
        checkpoint.get(
            "history_offset",
            0,
        )
    )
    processed_row_total = 0
    progress_base = offset
    history_started_at = datetime.now()
    update_progress(
        checkpoint,
        status="running",
        stage="history",
        stage_label="更新历史日线",
        history_current=offset,
        history_total=stock_total,
        percent=round(
            offset
            / stock_total
            * 100,
            2,
        )
        if stock_total
        else 100.0,
        message=(
            "准备更新东方财富历史日线"
        ),
    )

    while offset < stock_total:
        current_limit = min(
            chunk_size,
            stock_total - offset,
        )
        # 每处理一只股票就写入心跳，供前端实时显示。
        def report_history_progress(
            progress: dict[str, Any],
        ) -> None:
            """写入单只股票历史日线更新进度。"""

            current = (
                offset
                + int(progress["current"])
            )
            elapsed_seconds = max(
                (
                    datetime.now()
                    - history_started_at
                ).total_seconds(),
                0.001,
            )
            processed_since_start = max(
                current - progress_base,
                0,
            )
            stocks_per_second = (
                processed_since_start
                / elapsed_seconds
            )
            remaining_seconds = (
                (
                    stock_total - current
                )
                / stocks_per_second
                if stocks_per_second > 0
                else None
            )
            update_progress(
                checkpoint,
                status="running",
                stage="history",
                stage_label=(
                    "更新历史日线"
                ),
                history_current=current,
                history_total=stock_total,
                current_code=progress[
                    "code"
                ],
                current_name=progress[
                    "name"
                ],
                success_total=(
                    current
                    - int(
                        progress[
                            "failed_total"
                        ]
                    )
                ),
                failed_total=int(
                    progress["failed_total"]
                ),
                processed_row_total=(
                    processed_row_total
                    + int(
                        progress[
                            "processed_row_total"
                        ]
                    )
                ),
                percent=round(
                    current
                    / stock_total
                    * 100,
                    2,
                )
                if stock_total
                else 100.0,
                eta_seconds=(
                    round(remaining_seconds)
                    if remaining_seconds
                    is not None
                    else None
                ),
                message=(
                    "正在更新 "
                    f"{progress['code']} "
                    f"{progress['name']}"
                ),
            )

        result = sync_historical_market(
            start_date=start_date,
            end_date=end_date,
            offset=offset,
            stock_limit=current_limit,
            sleep_seconds=request_sleep,
            progress_callback=(
                report_history_progress
            ),
        )

        if result["failed_stock_count"] > 0:
            raise RuntimeError(
                "历史行情批次存在失败股票，"
                "已保留当前断点，请先重试。"
            )

        processed_row_total += int(
            result["processed_row_count"]
        )
        offset += current_limit
        update_progress(
            checkpoint,
            history_offset=offset,
            history_current=offset,
            updated_at=(
                datetime.now().isoformat()
            ),
        )

        print(
            "全量历史行情总进度："
            f"{offset}/{stock_total}"
        )

    return {
        "stock_total":
            stock_total,
        "processed_row_total":
            processed_row_total,
    }


# 用东方财富刷新数据库中已有的公司资料。
def update_existing_company_profiles(
    checkpoint: dict[str, Any],
    request_sleep: float,
) -> dict[str, int]:
    """用东方财富刷新数据库中已有的公司资料。"""

    database_session = SessionLocal()

    try:
        stocks = list(
            database_session.scalars(
                select(Stock)
                .where(
                    (
                        Stock.main_business
                        .is_not(None)
                    )
                    | (
                        Stock.main_products
                        .is_not(None)
                    )
                )
                .order_by(
                    Stock.code.asc()
                )
            ).all()
        )
        offset = int(
            checkpoint.get(
                "profile_offset",
                0,
            )
        )
        changed_total = 0
        available_total = 0
        profile_total = len(stocks)
        profile_started_at = (
            datetime.now()
        )
        update_progress(
            checkpoint,
            status="running",
            stage="profiles",
            stage_label="更新公司资料",
            profile_current=offset,
            profile_total=profile_total,
            percent=round(
                offset
                / profile_total
                * 100,
                2,
            )
            if profile_total
            else 100.0,
            message="准备更新东方财富公司资料",
        )

        for index in range(
            offset,
            len(stocks),
        ):
            stock = stocks[index]
            profile = fetch_with_retry(
                label=(
                    "东方财富公司资料 "
                    f"{stock.code}"
                ),
                callback=(
                    lambda current_code=stock.code:
                    load_eastmoney_company_profile(
                        current_code
                    )
                ),
                attempts=2,
            )

            if profile:
                available_total += 1
                main_business = (
                    clean_company_text(
                        profile.get(
                            "main_business"
                        )
                    )
                )
                main_products = (
                    clean_company_text(
                        profile.get(
                            "main_products"
                        )
                    )
                )
                has_change = False

                if (
                    main_business is not None
                    and main_business
                    != stock.main_business
                ):
                    stock.main_business = (
                        main_business
                    )
                    has_change = True

                if (
                    main_products is not None
                    and main_products
                    != stock.main_products
                ):
                    stock.main_products = (
                        main_products
                    )
                    has_change = True

                stock.company_profile_checked_at = (
                    datetime.now()
                )

                if has_change:
                    stock.company_profile_updated_at = (
                        datetime.now()
                    )
                    changed_total += 1

            database_session.commit()
            current = index + 1
            elapsed_seconds = max(
                (
                    datetime.now()
                    - profile_started_at
                ).total_seconds(),
                0.001,
            )
            processed_since_start = max(
                current - offset,
                0,
            )
            rate = (
                processed_since_start
                / elapsed_seconds
            )
            eta_seconds = (
                (
                    profile_total - current
                )
                / rate
                if rate > 0
                else None
            )
            update_progress(
                checkpoint,
                status="running",
                stage="profiles",
                stage_label="更新公司资料",
                profile_offset=current,
                profile_current=current,
                profile_total=profile_total,
                current_code=stock.code,
                current_name=stock.name,
                success_total=available_total,
                failed_total=(
                    current
                    - available_total
                ),
                percent=round(
                    current
                    / profile_total
                    * 100,
                    2,
                )
                if profile_total
                else 100.0,
                eta_seconds=(
                    round(eta_seconds)
                    if eta_seconds
                    is not None
                    else None
                ),
                updated_at=(
                    datetime.now()
                    .isoformat()
                ),
                message=(
                    "正在更新公司资料 "
                    f"{stock.code} "
                    f"{stock.name}"
                ),
            )

            if request_sleep > 0:
                time.sleep(request_sleep)

        return {
            "requested_total":
                len(stocks),
            "available_total":
                available_total,
            "changed_total":
                changed_total,
        }

    except Exception:
        database_session.rollback()
        raise

    finally:
        database_session.close()


# 执行东方财富唯一外部源的全量数据库更新。
def run_full_update(
    start_date: date | None = None,
    end_date: date | None = None,
    chunk_size: int = (
        DEFAULT_HISTORY_CHUNK_SIZE
    ),
    request_sleep: float = (
        DEFAULT_REQUEST_SLEEP_SECONDS
    ),
) -> dict[str, Any]:
    """执行东方财富唯一外部源的全量数据库更新。"""

    checkpoint = load_checkpoint()
    checkpoint.setdefault(
        "task_started_at",
        datetime.now().isoformat(),
    )
    update_progress(
        checkpoint,
        status="running",
        stage=checkpoint.get(
            "stage",
            "initializing",
        ),
        stage_label=checkpoint.get(
            "stage_label",
            "初始化更新任务",
        ),
        message="东方财富全量更新任务运行中",
    )

    if not checkpoint.get("backup_path"):
        checkpoint["backup_path"] = (
            create_database_backup()
        )
        save_checkpoint(checkpoint)

    if (
        checkpoint.get("start_date")
        and checkpoint.get("end_date")
    ):
        resolved_start_date = (
            date.fromisoformat(
                checkpoint["start_date"]
            )
        )
        resolved_end_date = (
            date.fromisoformat(
                checkpoint["end_date"]
            )
        )
    else:
        (
            resolved_start_date,
            resolved_end_date,
        ) = resolve_history_range(
            start_date=start_date,
            end_date=end_date,
        )
        checkpoint["start_date"] = (
            resolved_start_date.isoformat()
        )
        checkpoint["end_date"] = (
            resolved_end_date.isoformat()
        )
        save_checkpoint(checkpoint)

    if not checkpoint.get(
        "master_completed"
    ):
        update_progress(
            checkpoint,
            stage="master",
            stage_label="更新股票池和实时行情",
            percent=0.0,
            message=(
                "正在获取东方财富全市场行情"
            ),
        )
        master_result = (
            update_master_stocks()
        )
        checkpoint["master_completed"] = (
            True
        )
        checkpoint["master_result"] = (
            master_result
        )
        save_checkpoint(checkpoint)

    history_result = update_all_histories(
        checkpoint=checkpoint,
        start_date=resolved_start_date,
        end_date=resolved_end_date,
        chunk_size=chunk_size,
        request_sleep=request_sleep,
    )
    checkpoint["history_completed"] = True
    checkpoint["history_result"] = (
        history_result
    )
    save_checkpoint(checkpoint)

    if not checkpoint.get(
        "profiles_completed"
    ):
        profile_result = (
            update_existing_company_profiles(
                checkpoint=checkpoint,
                request_sleep=request_sleep,
            )
        )
        checkpoint["profiles_completed"] = (
            True
        )
        checkpoint["profile_result"] = (
            profile_result
        )
        save_checkpoint(checkpoint)

    update_progress(
        checkpoint,
        status="running",
        stage="reviews",
        stage_label="重建市场复盘",
        percent=0.0,
        message="正在重建市场和行业复盘",
        eta_seconds=None,
    )
    historical_review_result = (
        build_historical_reviews(
            start_date=resolved_start_date,
            end_date=resolved_end_date,
        )
    )
    market_review_result = (
        generate_market_review()
    )
    limit_review_result = (
        update_daily_limit_statistics()
    )
    limit_history_result = (
        sync_limit_history_to_database()
    )
    enrichment_result = (
        enrich_hot_stock_data(
            request_sleep=request_sleep
        )
    )
    industry_review_result = (
        rebuild_industry_reviews()
    )
    update_progress(
        checkpoint,
        status="completed",
        stage="completed",
        stage_label="更新完成",
        percent=100.0,
        completed=True,
        completed_at=(
            datetime.now().isoformat()
        ),
        eta_seconds=0,
        message="东方财富全量更新已完成",
    )

    return {
        "backup_path":
            checkpoint["backup_path"],
        "master_result":
            checkpoint.get(
                "master_result",
                {},
            ),
        "history_result":
            history_result,
        "profile_result":
            checkpoint.get(
                "profile_result",
                {},
            ),
        "historical_review_result":
            historical_review_result,
        "market_review_result":
            market_review_result,
        "limit_review_result":
            limit_review_result,
        "limit_history_result":
            limit_history_result,
        "enrichment_result":
            enrichment_result,
        "industry_review_result":
            industry_review_result,
    }


# 创建东方财富全量更新命令行参数。
def build_argument_parser(
) -> argparse.ArgumentParser:
    """创建东方财富全量更新命令行参数。"""

    parser = argparse.ArgumentParser(
        description=(
            "StockLab东方财富唯一源"
            "全量更新服务"
        )
    )
    parser.add_argument(
        "--start",
        type=parse_date,
        default=None,
    )
    parser.add_argument(
        "--end",
        type=parse_date,
        default=None,
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=(
            DEFAULT_HISTORY_CHUNK_SIZE
        ),
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=(
            DEFAULT_REQUEST_SLEEP_SECONDS
        ),
    )

    return parser


# 执行东方财富全量更新命令。
def main() -> None:
    """执行东方财富全量更新命令。"""

    arguments = (
        build_argument_parser()
        .parse_args()
    )

    if arguments.chunk_size <= 0:
        raise ValueError(
            "批次股票数量必须大于0。"
        )

    if arguments.sleep < 0:
        raise ValueError(
            "请求间隔不能小于0。"
        )

    try:
        result = run_full_update(
            start_date=arguments.start,
            end_date=arguments.end,
            chunk_size=arguments.chunk_size,
            request_sleep=arguments.sleep,
        )
    except Exception as error:
        checkpoint = load_checkpoint()
        update_progress(
            checkpoint,
            status="failed",
            stage_label="更新失败",
            message=str(error),
            error_type=(
                type(error).__name__
            ),
        )
        raise

    print()
    print("东方财富全量更新完成。")
    print(
        json.dumps(
            result,
            ensure_ascii=False,
            default=str,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
