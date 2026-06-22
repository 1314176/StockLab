# -*- Coding = utf-8 -*-
# @Time: 2026/6/22 13:06
# @Author: MrWu
# @File: stock_sync_service.py
# @Software: PyCharm

import os
from datetime import datetime
from typing import Any

import akshare as ak
import pandas as pd
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.database import SessionLocal
from app.models import Stock


# AKShare 实时行情接口必须包含的字段。
# 东方财富行情接口需要包含的字段。
EASTMONEY_REQUIRED_COLUMNS = {
    "代码",
    "名称",
    "最新价",
    "涨跌幅",
    "成交量",
    "成交额",
    "换手率",
    "量比",
    "市盈率-动态",
    "市净率",
    "总市值",
    "流通市值",
}


# 新浪行情接口提供的基础字段。
SINA_REQUIRED_COLUMNS = {
    "代码",
    "名称",
    "最新价",
    "涨跌幅",
    "成交量",
    "成交额",
}

def configure_direct_network() -> None:
    """
    股票行情同步使用直连网络。

    只影响当前 Python 进程，
    不修改 Windows 的永久代理设置。
    """

    proxy_environment_names = (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    )

    for environment_name in proxy_environment_names:
        os.environ.pop(
            environment_name,
            None,
        )

    # 告诉 Requests 所有地址都绕过代理。
    os.environ["NO_PROXY"] = "*"
    os.environ["no_proxy"] = "*"

def safe_float(value: Any) -> float | None:
    """
    将 AKShare 返回的值安全转换为浮点数。

    空值、横杠和无法转换的内容，
    都返回 None。
    """

    if value is None:
        return None

    if pd.isna(value):
        return None

    if isinstance(value, str):
        clean_value = value.strip().replace(",", "")

        if clean_value in {
            "",
            "-",
            "--",
            "None",
            "nan",
        }:
            return None

        value = clean_value

    try:
        return float(value)
    except (
        TypeError,
        ValueError,
    ):
        return None


def normalize_stock_code(value: Any) -> str:
    """
    将股票代码统一整理为6位数字字符串。

    支持：
    600519
    600519.0
    sh600519
    sz000001
    bj920000
    """

    if value is None:
        return ""

    if pd.isna(value):
        return ""

    code = str(value).strip().lower()

    # 去除新浪接口中的交易所前缀。
    for prefix in (
        "sh",
        "sz",
        "bj",
    ):
        if code.startswith(prefix):
            code = code[2:]
            break

    # 防止股票代码被读取为 600519.0。
    if code.endswith(".0"):
        code = code[:-2]

    # 只保留数字，排除其他异常字符。
    code = "".join(
        character
        for character in code
        if character.isdigit()
    )

    if not code:
        return ""

    return code.zfill(6)


def validate_market_columns(
    market_data: pd.DataFrame,
    market_name: str,
    required_columns: set[str],
) -> None:
    """
    检查行情数据返回的列是否完整。
    """

    current_columns = set(
        market_data.columns
    )

    missing_columns = (
        required_columns
        - current_columns
    )

    if missing_columns:
        missing_text = "、".join(
            sorted(missing_columns)
        )

        raise ValueError(
            f"{market_name}行情缺少字段："
            f"{missing_text}"
        )


def build_stock_record(
    row: pd.Series,
    exchange: str,
) -> dict[str, Any]:
    """
    将 AKShare 的一行数据，
    转换为 StockLab 数据库字段格式。
    """

    latest_price = safe_float(
        row.get("最新价")
    )

    cost_100 = (
        round(latest_price * 100, 2)
        if latest_price is not None
        else None
    )

    return {
        "code": normalize_stock_code(
            row.get("代码")
        ),
        "name": str(
            row.get("名称", "")
        ).strip(),
        "exchange": exchange,
        "industry": "未分类",
        "latest_price": latest_price,
        "change_percent": safe_float(
            row.get("涨跌幅")
        ),
        "volume": safe_float(
            row.get("成交量")
        ),
        "amount": safe_float(
            row.get("成交额")
        ),
        "turnover_rate": safe_float(
            row.get("换手率")
        ),
        "volume_ratio": safe_float(
            row.get("量比")
        ),
        "pe_dynamic": safe_float(
            row.get("市盈率-动态")
        ),
        "pb_ratio": safe_float(
            row.get("市净率")
        ),
        "total_market_value": safe_float(
            row.get("总市值")
        ),
        "circulating_market_value": safe_float(
            row.get("流通市值")
        ),
        "cost_100": cost_100,
        "benefit_value": 0.0,
        "recommendation": "待分析",
        "updated_at": datetime.now(),
    }

def normalize_market_data(
    market_data: pd.DataFrame,
    exchange: str,
    market_name: str,
    required_columns: set[str],
) -> list[dict[str, Any]]:
    """
    将单个市场的 DataFrame
    转换成股票字典列表。
    """

    validate_market_columns(
        market_data=market_data,
        market_name=market_name,
        required_columns=required_columns,
    )

    stock_records: list[
        dict[str, Any]
    ] = []

    for _, row in market_data.iterrows():
        stock_record = build_stock_record(
            row=row,
            exchange=exchange,
        )

        # 股票代码或名称为空时跳过。
        if (
            not stock_record["code"]
            or not stock_record["name"]
        ):
            continue

        stock_records.append(
            stock_record
        )

    return stock_records

def normalize_sina_market_data(
    market_data: pd.DataFrame,
) -> list[dict[str, Any]]:
    """
    整理新浪沪深京实时行情。

    只保留 sh 开头的上海股票
    和 sz 开头的深圳股票。
    """

    validate_market_columns(
        market_data=market_data,
        market_name="新浪沪深京",
        required_columns=SINA_REQUIRED_COLUMNS,
    )

    # 复制数据，避免修改 AKShare 返回的原始对象。
    clean_data = market_data.copy()

    # 将代码统一转换成小写字符串，
    # 同时清理两侧空格。
    clean_data["_clean_code"] = (
        clean_data["代码"]
        .astype(str)
        .str.strip()
        .str.lower()
    )

    # 只保留上海和深圳股票。
    market_mask = clean_data[
        "_clean_code"
    ].str.startswith(
        (
            "sh",
            "sz",
        )
    )

    clean_data = clean_data.loc[
        market_mask
    ].copy()

    print(
        "新浪数据中的沪深股票数量：",
        len(clean_data),
    )

    stock_records: list[
        dict[str, Any]
    ] = []

    for _, row in clean_data.iterrows():
        raw_code = row["_clean_code"]

        if raw_code.startswith("sh"):
            exchange = "SH"
        else:
            exchange = "SZ"

        stock_record = build_stock_record(
            row=row,
            exchange=exchange,
        )

        if (
            not stock_record["code"]
            or not stock_record["name"]
        ):
            continue

        stock_records.append(
            stock_record
        )

    return stock_records

## 增加数据库批量写入函数
def sync_stock_records_to_database(
    stock_records: list[dict[str, Any]],
    batch_size: int = 50,
) -> int:
    """
    将沪深股票批量写入 SQLite。

    股票代码不存在时新增；
    股票代码已经存在时更新实时行情。

    不覆盖 StockLab 后续计算的：
    industry
    benefit_value
    recommendation
    """

    if not stock_records:
        raise ValueError(
            "没有可写入数据库的股票数据。"
        )

    database_session = SessionLocal()

    total_count = len(stock_records)

    try:
        for start_index in range(
            0,
            total_count,
            batch_size,
        ):
            end_index = (
                start_index + batch_size
            )

            batch_records = stock_records[
                start_index:end_index
            ]

            insert_statement = (
                sqlite_insert(Stock)
                .values(batch_records)
            )

            upsert_statement = (
                insert_statement
                .on_conflict_do_update(
                    index_elements=[
                        Stock.code
                    ],
                    set_={
                        "name":
                            insert_statement
                            .excluded
                            .name,

                        "exchange":
                            insert_statement
                            .excluded
                            .exchange,

                        "latest_price":
                            insert_statement
                            .excluded
                            .latest_price,

                        "change_percent":
                            insert_statement
                            .excluded
                            .change_percent,

                        "volume":
                            insert_statement
                            .excluded
                            .volume,

                        "amount":
                            insert_statement
                            .excluded
                            .amount,

                        "turnover_rate":
                            insert_statement
                            .excluded
                            .turnover_rate,

                        "volume_ratio":
                            insert_statement
                            .excluded
                            .volume_ratio,

                        "pe_dynamic":
                            insert_statement
                            .excluded
                            .pe_dynamic,

                        "pb_ratio":
                            insert_statement
                            .excluded
                            .pb_ratio,

                        "total_market_value":
                            insert_statement
                            .excluded
                            .total_market_value,

                        "circulating_market_value":
                            insert_statement
                            .excluded
                            .circulating_market_value,

                        "cost_100":
                            insert_statement
                            .excluded
                            .cost_100,

                        "updated_at":
                            insert_statement
                            .excluded
                            .updated_at,
                    },
                )
            )

            database_session.execute(
                upsert_statement
            )

            processed_count = min(
                end_index,
                total_count,
            )

            print(
                "数据库写入进度："
                f"{processed_count}"
                f"/{total_count}"
            )

        database_session.commit()

        return total_count

    except Exception:
        database_session.rollback()
        raise

    finally:
        database_session.close()

def fetch_all_market_stocks() -> list[dict[str, Any]]:
    """
    获取沪市、深市全部 A 股实时行情。

    优先使用东方财富接口。
    东方财富连接失败时，
    自动切换到新浪行情接口。
    """

    configure_direct_network()

    try:
        print(
            "优先尝试东方财富行情接口……"
        )

        print("正在获取沪市 A 股行情……")

        shanghai_data = (
            ak.stock_sh_a_spot_em()
        )

        print(
            "沪市原始数据数量：",
            len(shanghai_data),
        )

        print("正在获取深市 A 股行情……")

        shenzhen_data = (
            ak.stock_sz_a_spot_em()
        )

        print(
            "深市原始数据数量：",
            len(shenzhen_data),
        )

        shanghai_records = (
            normalize_market_data(
                market_data=shanghai_data,
                exchange="SH",
                market_name="沪市",
                required_columns=(
                    EASTMONEY_REQUIRED_COLUMNS
                ),
            )
        )

        shenzhen_records = (
            normalize_market_data(
                market_data=shenzhen_data,
                exchange="SZ",
                market_name="深市",
                required_columns=(
                    EASTMONEY_REQUIRED_COLUMNS
                ),
            )
        )

        all_records = (
            shanghai_records
            + shenzhen_records
        )

        data_source = "东方财富"

    except Exception as error:
        print()
        print(
            "东方财富接口调用失败：",
            type(error).__name__,
        )

        print(
            "自动切换到新浪行情接口……"
        )

        sina_data = (
            ak.stock_zh_a_spot()
        )

        print(
            "新浪沪深京原始数据数量：",
            len(sina_data),
        )

        all_records = (
            normalize_sina_market_data(
                market_data=sina_data,
            )
        )

        data_source = "新浪财经"

    print()
    print(
        "本次使用的数据源：",
        data_source,
    )

    print(
        "整理后的沪深股票总数：",
        len(all_records),
    )

    return all_records


if __name__ == "__main__":
    stocks = fetch_all_market_stocks()

    shanghai_count = sum(
        1
        for stock in stocks
        if stock["exchange"] == "SH"
    )

    shenzhen_count = sum(
        1
        for stock in stocks
        if stock["exchange"] == "SZ"
    )

    print()
    print(
        "上海股票数量：",
        shanghai_count,
    )

    print(
        "深圳股票数量：",
        shenzhen_count,
    )

    print()
    print("前3只股票示例：")

    for stock in stocks[:3]:
        print(stock)

    print()
    print("开始写入 StockLab 数据库……")

    written_count = (
        sync_stock_records_to_database(
            stocks
        )
    )

    print()
    print(
        "数据库同步完成，"
        f"本次处理股票数量："
        f"{written_count}"
    )