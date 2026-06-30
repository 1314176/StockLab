# -*- Coding = utf-8 -*-
# @Time: 2026/6/22 13:45
# @Author: MrWu
# @File: industry_sync_service.py
# @Software: PyCharm

import math
import time
from typing import Any

import requests
from sqlalchemy import bindparam, select

from app.database import SessionLocal
from app.models import Stock
from app.services.industry_review_rebuild_service import (
    rebuild_industry_reviews,
)


EASTMONEY_MARKETS = (
    {
        "exchange": "SH",
        "name": "沪市",
        "filter": "m:1 t:2,m:1 t:23",
    },
    {
        "exchange": "SZ",
        "name": "深市",
        "filter": "m:0 t:6,m:0 t:80",
    },
)
EASTMONEY_PAGE_SIZE = 100
EASTMONEY_REQUEST_INTERVAL_SECONDS = 1.5
EASTMONEY_REQUEST_TIMEOUT_SECONDS = 20
EASTMONEY_URL = (
    "https://82.push2.eastmoney.com/"
    "api/qt/clist/get"
)


# 将东方财富股票代码整理为6位数字字符串。
def normalize_eastmoney_code(value: Any) -> str:
    """将东方财富股票代码整理为6位数字字符串。"""

    if value is None:
        return ""

    stock_code = str(value).strip()

    if not stock_code.isdigit():
        return ""

    return stock_code.zfill(6)


# 将东方财富数值字段安全转换为浮点数。
def normalize_eastmoney_number(
    value: Any,
) -> float | None:
    """将东方财富数值字段安全转换为浮点数。"""

    if value in {
        None,
        "",
        "-",
        "--",
    }:
        return None

    try:
        return float(value)
    except (
        TypeError,
        ValueError,
    ):
        return None


# 请求一页东方财富股票行业数据并校验响应。
def request_eastmoney_page(
    session: requests.Session,
    params: dict[str, str],
    request_name: str,
) -> dict[str, Any]:
    """请求一页东方财富股票行业数据并校验响应。"""

    for attempt in range(1, 3):
        try:
            response = session.get(
                EASTMONEY_URL,
                params=params,
                timeout=(
                    EASTMONEY_REQUEST_TIMEOUT_SECONDS
                ),
            )

            if response.status_code in {
                403,
                429,
            }:
                raise RuntimeError(
                    "东方财富接口触发访问限制，"
                    f"HTTP {response.status_code}，"
                    "本次同步已停止。"
                )

            response.raise_for_status()
            payload = response.json()
            response_data = payload.get("data")

            if not isinstance(
                response_data,
                dict,
            ):
                raise ValueError(
                    f"{request_name}未返回有效数据。"
                )

            return response_data

        except RuntimeError:
            raise

        except (
            requests.RequestException,
            ValueError,
        ) as error:
            if attempt >= 2:
                raise RuntimeError(
                    f"{request_name}失败：{error}"
                ) from error

            time.sleep(
                EASTMONEY_REQUEST_INTERVAL_SECONDS
                * attempt
            )

    raise RuntimeError(
        f"{request_name}失败。"
    )


# 获取东方财富指定市场的全部股票行业数据。
def fetch_eastmoney_market_industries(
    session: requests.Session,
    exchange: str,
    market_name: str,
    market_filter: str,
) -> list[dict[str, Any]]:
    """获取东方财富指定市场的全部股票行业数据。"""

    page_number = 1
    page_total = 1
    market_records: list[dict[str, Any]] = []

    while page_number <= page_total:
        params = {
            "pn": str(page_number),
            "pz": str(EASTMONEY_PAGE_SIZE),
            "po": "1",
            "np": "1",
            "ut": (
                "bd1d9ddb04089700"
                "cf9c27f6f7426281"
            ),
            "fltt": "2",
            "invt": "2",
            "fid": "f12",
            "fs": market_filter,
            "fields": (
                "f2,f3,f5,f6,f8,f9,f10,"
                "f12,f14,f20,f21,f23,f100"
            ),
        }
        response_data = request_eastmoney_page(
            session=session,
            params=params,
            request_name=(
                f"东方财富{market_name}"
                f"第{page_number}页请求"
            ),
        )
        raw_records = response_data.get("diff")

        if isinstance(raw_records, dict):
            raw_records = list(
                raw_records.values()
            )

        if not isinstance(raw_records, list):
            raise ValueError(
                f"东方财富{market_name}"
                "股票列表格式异常。"
            )

        source_total = response_data.get("total")

        try:
            source_total = int(source_total)
        except (
            TypeError,
            ValueError,
        ) as error:
            raise ValueError(
                f"东方财富{market_name}"
                "股票总数无效。"
            ) from error

        if page_number == 1:
            actual_page_size = len(raw_records)

            if (
                source_total > 0
                and actual_page_size == 0
            ):
                raise ValueError(
                    f"东方财富{market_name}"
                    "返回了空股票列表。"
                )

            if actual_page_size > 0:
                page_total = math.ceil(
                    source_total
                    / actual_page_size
                )

        for raw_record in raw_records:
            if not isinstance(
                raw_record,
                dict,
            ):
                continue

            stock_code = (
                normalize_eastmoney_code(
                    raw_record.get("f12")
                )
            )
            stock_name = str(
                raw_record.get("f14") or ""
            ).strip()
            industry_name = str(
                raw_record.get("f100") or ""
            ).strip()

            if (
                not stock_code
                or not stock_name
            ):
                continue

            market_records.append(
                {
                    "code": stock_code,
                    "name": stock_name,
                    "exchange": exchange,
                    "industry": (
                        industry_name
                        if industry_name
                        not in {"-", "--"}
                        else "未分类"
                    ),
                    "latest_price":
                        normalize_eastmoney_number(
                            raw_record.get("f2")
                        ),
                    "change_percent":
                        normalize_eastmoney_number(
                            raw_record.get("f3")
                        ),
                    "volume":
                        normalize_eastmoney_number(
                            raw_record.get("f5")
                        ),
                    "amount":
                        normalize_eastmoney_number(
                            raw_record.get("f6")
                        ),
                    "turnover_rate":
                        normalize_eastmoney_number(
                            raw_record.get("f8")
                        ),
                    "pe_dynamic":
                        normalize_eastmoney_number(
                            raw_record.get("f9")
                        ),
                    "volume_ratio":
                        normalize_eastmoney_number(
                            raw_record.get("f10")
                        ),
                    "total_market_value":
                        normalize_eastmoney_number(
                            raw_record.get("f20")
                        ),
                    "circulating_market_value":
                        normalize_eastmoney_number(
                            raw_record.get("f21")
                        ),
                    "pb_ratio":
                        normalize_eastmoney_number(
                            raw_record.get("f23")
                        ),
                }
            )

        page_number += 1

        if page_number <= page_total:
            time.sleep(
                EASTMONEY_REQUEST_INTERVAL_SECONDS
            )

    unique_records = {
        record["code"]: record
        for record in market_records
    }

    if len(unique_records) != source_total:
        raise ValueError(
            f"东方财富{market_name}数量校验失败："
            f"接口报告{source_total}只，"
            f"实际整理{len(unique_records)}只。"
        )

    return list(unique_records.values())


# 从东方财富获取沪深股票及其行业分类。
def fetch_stock_industries() -> list[dict[str, Any]]:
    """从东方财富获取沪深股票及其行业分类。"""

    print(
        "正在串行获取东方财富沪深股票"
        "行业分类……"
    )

    industry_records: list[
        dict[str, Any]
    ] = []

    with requests.Session() as session:
        session.headers.update(
            {
                "Accept": (
                    "application/json,"
                    "text/plain,*/*"
                ),
                "Referer": (
                    "https://quote.eastmoney.com/"
                    "center/gridlist.html"
                    "#hs_a_board"
                ),
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; "
                    "Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) "
                    "Chrome/126.0.0.0 Safari/537.36"
                ),
            }
        )

        for market_index, market in enumerate(
            EASTMONEY_MARKETS
        ):
            if market_index > 0:
                time.sleep(
                    EASTMONEY_REQUEST_INTERVAL_SECONDS
                )

            market_records = (
                fetch_eastmoney_market_industries(
                    session=session,
                    exchange=market["exchange"],
                    market_name=market["name"],
                    market_filter=market["filter"],
                )
            )
            industry_records.extend(
                market_records
            )

            print(
                f"东方财富{market['name']}股票数量：",
                len(market_records),
            )

    return industry_records


# 对照东方财富与StockLab数据库中的股票数量。
def compare_stock_counts(
    industry_records: list[dict[str, Any]],
) -> dict[str, int]:
    """对照东方财富与StockLab数据库中的股票数量。"""

    if not industry_records:
        raise ValueError(
            "没有可以对照的东方财富股票数据。"
        )

    source_by_code = {
        record["code"]: record
        for record in industry_records
    }
    database_session = SessionLocal()

    try:
        database_stocks = list(
            database_session.execute(
                select(
                    Stock.code,
                    Stock.exchange,
                )
            ).all()
        )
    finally:
        database_session.close()

    database_by_code = {
        stock.code: stock.exchange
        for stock in database_stocks
    }
    source_codes = set(source_by_code)
    database_codes = set(database_by_code)
    matched_codes = (
        source_codes
        & database_codes
    )

    comparison = {
        "eastmoney_total":
            len(source_codes),
        "eastmoney_sh_total":
            sum(
                1
                for record in source_by_code.values()
                if record["exchange"] == "SH"
            ),
        "eastmoney_sz_total":
            sum(
                1
                for record in source_by_code.values()
                if record["exchange"] == "SZ"
            ),
        "database_total":
            len(database_codes),
        "database_sh_total":
            sum(
                1
                for exchange in database_by_code.values()
                if exchange == "SH"
            ),
        "database_sz_total":
            sum(
                1
                for exchange in database_by_code.values()
                if exchange == "SZ"
            ),
        "matched_total":
            len(matched_codes),
        "eastmoney_only_total":
            len(
                source_codes
                - database_codes
            ),
        "database_only_total":
            len(
                database_codes
                - source_codes
            ),
    }

    return comparison


# 将东方财富行业分类写入StockLab数据库。
def sync_industries_to_database(
    industry_records: list[dict[str, Any]],
    batch_size: int = 500,
) -> dict[str, int]:
    """将东方财富行业分类写入StockLab数据库。"""

    if not industry_records:
        raise ValueError(
            "没有可以同步的行业数据。"
        )

    if batch_size <= 0:
        raise ValueError(
            "批量写入数量必须大于0。"
        )

    database_session = SessionLocal()

    try:
        database_industries = dict(
            database_session.execute(
                select(
                    Stock.code,
                    Stock.industry,
                )
            ).all()
        )
        valid_industry_by_code = {
            record["code"]: record["industry"]
            for record in industry_records
            if record["industry"] != "未分类"
        }
        delisted_unclassified_by_code = {
            record["code"]: "未分类"
            for record in industry_records
            if (
                record["industry"] == "未分类"
                and record["name"].startswith(
                    "退市"
                )
            )
        }
        industry_by_code = {
            **valid_industry_by_code,
            **delisted_unclassified_by_code,
        }
        matched_codes = (
            set(industry_by_code)
            & set(database_industries)
        )
        changed_records = [
            {
                "target_code": stock_code,
                "new_industry": (
                    industry_by_code[
                        stock_code
                    ]
                ),
            }
            for stock_code in sorted(
                matched_codes
            )
            if (
                database_industries[
                    stock_code
                ]
                != industry_by_code[
                    stock_code
                ]
            )
        ]

        if changed_records:
            update_statement = (
                Stock.__table__
                .update()
                .where(
                    Stock.__table__.c.code
                    == bindparam(
                        "target_code"
                    )
                )
                .values(
                    industry=bindparam(
                        "new_industry"
                    )
                )
            )
            total_count = len(
                changed_records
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
                batch_records = (
                    changed_records[
                        start_index:end_index
                    ]
                )
                database_session.execute(
                    update_statement,
                    batch_records,
                )

                print(
                    "行业写入进度："
                    f"{min(end_index, total_count)}"
                    f"/{total_count}"
                )

            database_session.commit()
        else:
            print(
                "行业分类没有变化，跳过数据库写入。"
            )

        source_codes = {
            record["code"]
            for record in industry_records
        }

        return {
            "source_total":
                len(source_codes),
            "valid_total":
                len(valid_industry_by_code),
            "matched_total":
                len(matched_codes),
            "updated_total":
                len(changed_records),
            "cleared_total":
                sum(
                    1
                    for record in changed_records
                    if (
                        record["new_industry"]
                        == "未分类"
                    )
                ),
            "unchanged_total":
                (
                    len(matched_codes)
                    - len(changed_records)
                ),
            "source_unmatched_total":
                len(
                    source_codes
                    - set(database_industries)
                ),
            "database_unmatched_total":
                len(
                    set(database_industries)
                    - source_codes
                ),
        }

    except Exception:
        database_session.rollback()
        raise

    finally:
        database_session.close()


# 抓取、对照并同步东方财富行业分类。
def main() -> None:
    """抓取、对照并同步东方财富行业分类。"""

    records = fetch_stock_industries()
    classified_count = sum(
        1
        for record in records
        if record["industry"] != "未分类"
    )
    industry_names = {
        record["industry"]
        for record in records
        if record["industry"] != "未分类"
    }
    comparison = compare_stock_counts(
        records
    )

    print()
    print("股票数量对照：")
    print(
        "东方财富沪市：",
        comparison["eastmoney_sh_total"],
    )
    print(
        "StockLab沪市：",
        comparison["database_sh_total"],
    )
    print(
        "东方财富深市：",
        comparison["eastmoney_sz_total"],
    )
    print(
        "StockLab深市：",
        comparison["database_sz_total"],
    )
    print(
        "东方财富沪深合计：",
        comparison["eastmoney_total"],
    )
    print(
        "StockLab沪深合计：",
        comparison["database_total"],
    )
    print(
        "双方代码匹配：",
        comparison["matched_total"],
    )
    print(
        "仅东方财富存在：",
        comparison["eastmoney_only_total"],
    )
    print(
        "仅StockLab存在：",
        comparison["database_only_total"],
    )
    print()
    print(
        "东方财富已分类股票数量：",
        classified_count,
    )
    print(
        "东方财富未分类股票数量：",
        len(records) - classified_count,
    )
    print(
        "东方财富行业数量：",
        len(industry_names),
    )
    print()
    print("开始写入东方财富行业分类……")

    sync_result = (
        sync_industries_to_database(
            records
        )
    )
    review_rebuild_result = None

    if sync_result["updated_total"] > 0:
        print()
        print(
            "检测到行业变化，"
            "开始同步前端复盘分类……"
        )
        review_rebuild_result = (
            rebuild_industry_reviews()
        )

    print()
    print("东方财富行业分类同步完成。")
    print(
        "有效分类数量：",
        sync_result["valid_total"],
    )
    print(
        "有效分类匹配数量：",
        sync_result["matched_total"],
    )
    print(
        "实际更新数量：",
        sync_result["updated_total"],
    )
    print(
        "退市股置为未分类数量：",
        sync_result["cleared_total"],
    )
    print(
        "分类未变化数量：",
        sync_result["unchanged_total"],
    )
    print(
        "东方财富独有数量：",
        sync_result[
            "source_unmatched_total"
        ],
    )
    print(
        "StockLab独有数量：",
        sync_result[
            "database_unmatched_total"
        ],
    )

    if review_rebuild_result:
        print(
            "行业汇总重建数量：",
            review_rebuild_result[
                "inserted_total"
            ],
        )


if __name__ == "__main__":
    main()
