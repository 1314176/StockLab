# -*- Coding = utf-8 -*-
# @Time: 2026/6/22 12:51
# @Author: MrWu
# @File: models.py
# @Software: PyCharm

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base




class Stock(Base):
    """
    沪深 A 股基础信息和实时行情表。
    """

    __tablename__ = "stocks"

    # 股票代码，例如：600519、000001
    code: Mapped[str] = mapped_column(
        String(10),
        primary_key=True,
    )

    # 股票名称，例如：贵州茅台
    name: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
    )

    # 交易所：SH 或 SZ
    exchange: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        index=True,
    )

    # 所属行业
    industry: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="未分类",
        index=True,
    )

    # 公司主营业务。
    main_business: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # 公司主要产品及服务。
    main_products: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    # 最近一次检查公司资料的时间。
    company_profile_checked_at: Mapped[
        datetime | None
    ] = mapped_column(
        DateTime,
        nullable=True,
    )

    # 公司资料内容最近一次发生变化的时间。
    company_profile_updated_at: Mapped[
        datetime | None
    ] = mapped_column(
        DateTime,
        nullable=True,
    )

    # 最新价格
    latest_price: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 涨跌幅，单位：%
    change_percent: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 成交量
    volume: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 成交额
    amount: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 换手率，单位：%
    turnover_rate: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 量比
    volume_ratio: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 动态市盈率
    pe_dynamic: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 市净率
    pb_ratio: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 总市值
    total_market_value: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 流通市值
    circulating_market_value: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 购买100股需要的成本
    cost_100: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # StockLab 自定义权益价值
    benefit_value: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=0.0,
    )

    # StockLab 自定义推荐等级
    recommendation: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="待分析",
        index=True,
    )

    # 数据最后更新时间
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        onupdate=datetime.now,
    )

    def __repr__(self) -> str:
        return (
            f"Stock("
            f"code={self.code!r}, "
            f"name={self.name!r}, "
            f"exchange={self.exchange!r}"
            f")"
        )

## 追加市场复盘表
class MarketDailyReview(Base):
    """
    每日沪深市场复盘汇总表。
    """

    __tablename__ = "market_daily_reviews"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
    )

    # 交易日期。
    trade_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        unique=True,
        index=True,
    )

    # 当日沪深股票成交额合计，单位：元。
    total_turnover: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=0.0,
    )

    # 前一个交易日成交额，单位：元。
    previous_turnover: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 相比昨日增加或减少的金额。
    turnover_change: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 相比昨日变化百分比。
    turnover_change_percent: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 涨停数量。
    limit_up_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    # 二连板数量。
    second_board_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    # 三连板及以上数量。
    high_board_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    # 跌停数量。
    limit_down_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    # 市场复盘增加 AI 字段
    # DeepSeek生成的市场成交额原因分析。
    ai_turnover_reason: Mapped[
        str | None
    ] = mapped_column(
        Text,
        nullable=True,
    )

    # 本次分析使用的模型。
    ai_analysis_model: Mapped[
        str | None
    ] = mapped_column(
        String(50),
        nullable=True,
    )

    # pending / success / failed。
    ai_analysis_status: Mapped[
        str
    ] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
    )

    # AI分析完成时间。
    ai_analysis_generated_at: Mapped[
        datetime | None
    ] = mapped_column(
        DateTime,
        nullable=True,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        onupdate=datetime.now,
    )

## 追加每日行业统计表
class SectorDailyReview(Base):
    """
    每日行业成交额和涨跌停统计表。
    """

    __tablename__ = "sector_daily_reviews"

    __table_args__ = (
        UniqueConstraint(
            "trade_date",
            "industry",
            name=(
                "uq_sector_daily_review_"
                "date_industry"
            ),
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
    )

    trade_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
    )

    industry: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
    )

    # 当日行业成交额，单位：元。
    turnover: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=0.0,
    )

    # 行业成交额占两市成交额的比例。
    turnover_share: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=0.0,
    )

    # 行业成交额排名。
    turnover_rank: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    limit_up_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    limit_down_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        onupdate=datetime.now,
    )

## 追加每日个股复盘表
class StockDailyReview(Base):
    """
    每日热点股票详细指标表。
    """

    __tablename__ = "stock_daily_reviews"

    __table_args__ = (
        UniqueConstraint(
            "trade_date",
            "code",
            name=(
                "uq_stock_daily_review_"
                "date_code"
            ),
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
    )

    trade_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
    )

    code: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        index=True,
    )

    name: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    industry: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        default="未分类",
        index=True,
    )

    latest_price: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    change_percent: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    total_market_value: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    amount: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    turnover_rate: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    volume_ratio: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    shareholder_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    # StockLab计算的估算控盘度，范围0至100。
    estimated_control_rate: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    main_net_inflow: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 最近10个交易日涨停次数。
    limit_up_count_10d: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    # 当前连续涨停天数。
    limit_streak: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    # 是否为ST、*ST等风险警示股票。
    is_st: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        index=True,
    )

    is_limit_up: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )

    is_limit_down: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )

    # 涨停原因，第一版允许人工编辑。
    limit_reason: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        onupdate=datetime.now,
    )


class StockDailyBar(Base):
    """
    股票历史日行情表。

    每一行代表：
    某只股票在某一个交易日的日线行情。
    """

    __tablename__ = "stock_daily_bars"

    __table_args__ = (
        UniqueConstraint(
            "trade_date",
            "code",
            name="uq_stock_daily_bar_date_code",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
    )

    # 交易日期。
    trade_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
    )

    # 六位股票代码。
    code: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        index=True,
    )

    # 股票名称。
    name: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="",
    )

    # SH 或 SZ。
    exchange: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default="",
        index=True,
    )

    # 当前使用证监会行业分类。
    industry: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        default="未分类",
        index=True,
    )

    open_price: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    high_price: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    low_price: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    close_price: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 前一个交易日收盘价。
    preclose_price: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 成交量，BaoStock原始单位。
    volume: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 成交额，单位：元。
    amount: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 换手率，单位：百分比。
    turnover_rate: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 涨跌幅，单位：百分比。
    change_percent: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    # 1表示正常交易，0表示停牌。
    trade_status: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
    )

    # 是否风险警示股票。
    is_st: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )

    # 当日是否涨停。
    is_limit_up: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        index=True,
    )

    # 当日是否跌停。
    is_limit_down: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        index=True,
    )

    # 截至当日的连续涨停天数。
    limit_streak: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    # 截至当日最近10个交易日的涨停次数。
    limit_up_count_10d: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        onupdate=datetime.now,
    )