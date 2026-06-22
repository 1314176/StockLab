# -*- Coding = utf-8 -*-
# @Time: 2026/6/22 13:45
# @Author: MrWu
# @File: industry_sync_service.py
# @Software: PyCharm

from typing import Any

import baostock as bs
from sqlalchemy import bindparam, select

from app.database import SessionLocal
from app.models import Stock


def normalize_baostock_code(
    value: Any,
) -> str:
    """
    将 BaoStock 股票代码转换为6位代码。

    示例：
    sh.600000 -> 600000
    sz.000001 -> 000001
    """

    if value is None:
        return ""

    raw_code = str(value).strip().lower()

    if raw_code.startswith("sh."):
        return raw_code[3:].zfill(6)

    if raw_code.startswith("sz."):
        return raw_code[3:].zfill(6)

    # 北交所、指数和未知格式暂时跳过。
    return ""


def fetch_stock_industries() -> list[dict[str, str]]:
    """
    从 BaoStock 获取沪深股票行业分类。

    当前只获取并整理数据，
    暂时不写入 SQLite。
    """

    print("正在登录 BaoStock……")

    login_result = bs.login()

    if login_result.error_code != "0":
        raise RuntimeError(
            "BaoStock 登录失败："
            f"{login_result.error_msg}"
        )

    print("BaoStock 登录成功。")

    try:
        query_result = (
            bs.query_stock_industry()
        )

        if query_result.error_code != "0":
            raise RuntimeError(
                "行业分类查询失败："
                f"{query_result.error_msg}"
            )

        industry_records: list[
            dict[str, str]
        ] = []

        while query_result.next():
            row_values = (
                query_result.get_row_data()
            )

            row_data = dict(
                zip(
                    query_result.fields,
                    row_values,
                )
            )

            stock_code = (
                normalize_baostock_code(
                    row_data.get("code")
                )
            )

            # 只保留沪深股票。
            if not stock_code:
                continue

            stock_name = str(
                row_data.get(
                    "code_name",
                    "",
                )
            ).strip()

            industry = str(
                row_data.get(
                    "industry",
                    "",
                )
            ).strip()

            classification_standard = str(
                row_data.get(
                    "industryClassification",
                    "",
                )
            ).strip()

            update_date = str(
                row_data.get(
                    "updateDate",
                    "",
                )
            ).strip()

            industry_records.append(
                {
                    "code": stock_code,
                    "name": stock_name,
                    "industry": (
                        industry
                        or "未分类"
                    ),
                    "classification_standard": (
                        classification_standard
                        or "未知标准"
                    ),
                    "update_date": update_date,
                }
            )

        return industry_records

    finally:
        bs.logout()

        print("BaoStock 已安全退出。")

def sync_industries_to_database(
    industry_records: list[dict[str, str]],
    batch_size: int = 500,
) -> dict[str, int]:
    """
    将 BaoStock 行业分类写入 SQLite。

    只更新数据库中已经存在的股票，
    不新增 BaoStock 中的其他证券记录。

    行业为“未分类”时不覆盖数据库。
    """

    if not industry_records:
        raise ValueError(
            "没有可以同步的行业数据。"
        )

    database_session = SessionLocal()

    try:
        # 读取 StockLab 数据库中现有的股票代码。
        existing_codes = set(
            database_session.scalars(
                select(Stock.code)
            ).all()
        )

        print(
            "StockLab 数据库股票数量：",
            len(existing_codes),
        )


        # 使用字典按照股票代码去重。
        # 同一个代码如果出现多次，
        # 保留最后一条有效行业数据。

        industry_by_code: dict[
            str,
            str
        ] = {}

        for record in industry_records:
            stock_code = record["code"]

            industry_name = record[
                "industry"
            ]

            if industry_name == "未分类":
                continue

            industry_by_code[
                stock_code
            ] = industry_name

        matched_records: list[
            dict[str, str]
        ] = []

        unmatched_count = 0

        for stock_code, industry_name in (
            industry_by_code.items()
        ):
            if stock_code not in existing_codes:
                unmatched_count += 1
                continue

            matched_records.append(
                {
                    "target_code": stock_code,
                    "new_industry": industry_name,
                }
            )

        print(
            "有效行业分类数量：",
            len(industry_by_code),
        )

        print(
            "与数据库匹配的数量：",
            len(matched_records),
        )

        print(
            "数据库中未找到的数量：",
            unmatched_count,
        )

        if not matched_records:
            raise ValueError(
                "没有行业数据与数据库股票代码匹配。"
            )

        update_statement = (
            Stock.__table__
            .update()
            .where(
                Stock.__table__.c.code
                == bindparam("target_code")
            )
            .values(
                industry=bindparam(
                    "new_industry"
                )
            )
        )

        total_count = len(matched_records)

        for start_index in range(
            0,
            total_count,
            batch_size,
        ):
            end_index = (
                start_index + batch_size
            )

            batch_records = matched_records[
                start_index:end_index
            ]

            database_session.execute(
                update_statement,
                batch_records,
            )

            processed_count = min(
                end_index,
                total_count,
            )

            print(
                "行业写入进度："
                f"{processed_count}"
                f"/{total_count}"
            )

        database_session.commit()

        return {
            "source_total":
                len(industry_records),

            "valid_total":
                len(industry_by_code),

            "updated_total":
                len(matched_records),

            "unmatched_total":
                unmatched_count,
        }

    except Exception:
        database_session.rollback()
        raise

    finally:
        database_session.close()

## 增加行业写入数据库函数
if __name__ == "__main__":
    records = fetch_stock_industries()

    classified_count = sum(
        1
        for record in records
        if record["industry"]
        != "未分类"
    )

    unclassified_count = (
        len(records)
        - classified_count
    )

    industry_names = sorted(
        {
            record["industry"]
            for record in records
            if record["industry"]
            != "未分类"
        }
    )

    print()
    print(
        "行业数据总数量：",
        len(records),
    )

    print(
        "已有行业分类数量：",
        classified_count,
    )

    print(
        "未分类数量：",
        unclassified_count,
    )

    print(
        "不同的行业数量：",
        len(industry_names),
    )

    print()
    print("开始写入行业分类……")

    sync_result = (
        sync_industries_to_database(
            records
        )
    )

    print()
    print("行业分类同步完成。")

    print(
        "数据源记录数量：",
        sync_result["source_total"],
    )

    print(
        "有效行业数量：",
        sync_result["valid_total"],
    )

    print(
        "成功更新数量：",
        sync_result["updated_total"],
    )

    print(
        "未匹配数量：",
        sync_result["unmatched_total"],
    )