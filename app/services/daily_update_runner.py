# -*- Coding = utf-8 -*-
# @Time: 2026/6/23 16:12
# @Author: MrWu
# @File: daily_update_runner.py
# @Software: PyCharm


## 每日自动更新调度脚本

# Python 标准库
import argparse
import logging
import os
import subprocess
import sys
import time
from collections import deque
from datetime import date, datetime
from pathlib import Path
from typing import Sequence
from zoneinfo import ZoneInfo

# 第三方库
import baostock as bs
from sqlalchemy import func, select

# 项目内部模块
from app.database import SessionLocal
from app.models import MarketDailyReview


PROJECT_ROOT = (
    Path(__file__)
    .resolve()
    .parents[2]
)

DATA_DIR = (
    PROJECT_ROOT
    / "data"
)

LOG_DIR = (
    PROJECT_ROOT
    / "logs"
)

CACHE_FILE = (
    DATA_DIR
    / "hot_stock_klines.json"
)

CACHE_BACKUP_FILE = (
    DATA_DIR
    / "hot_stock_klines.json.bak"
)

LOCK_FILE = (
    DATA_DIR
    / ".daily_update.lock"
)

BEIJING_TIMEZONE = ZoneInfo(
    "Asia/Shanghai"
)

class BeijingTimeFormatter(
    logging.Formatter
):
    """
    强制使用北京时间显示日志时间。
    """

def formatTime(
    self,
    record: logging.LogRecord,
    datefmt: str | None = None,
) -> str:
    log_datetime = (
        datetime.fromtimestamp(
            record.created,
            BEIJING_TIMEZONE,
        )
    )

    if datefmt:
        return log_datetime.strftime(
            datefmt
        )

    return log_datetime.strftime(
        "%Y-%m-%d %H:%M:%S"
    )

def configure_logging(
    run_time: datetime,
) -> logging.Logger:
    """
    同时向终端和日志文件输出运行信息。
    """

    LOG_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    log_filename = (
        "daily_update_"
        f"{run_time.strftime('%Y-%m-%d_%H-%M-%S')}"
        ".log"
    )

    log_file = (
            LOG_DIR
            / log_filename
    )

    logger = logging.getLogger(
        "stocklab_daily_update"
    )

    logger.setLevel(
        logging.INFO
    )

    logger.handlers.clear()

    formatter = BeijingTimeFormatter(
        "%(asctime)s | %(levelname)s | "
        "%(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.FileHandler(
        log_file,
        encoding="utf-8",
    )

    file_handler.setFormatter(
        formatter
    )

    console_handler = (
        logging.StreamHandler(
            sys.stdout
        )
    )

    console_handler.setFormatter(
        formatter
    )

    logger.addHandler(
        file_handler
    )

    logger.addHandler(
        console_handler
    )

    return logger


def acquire_lock(
    logger: logging.Logger,
) -> int | None:
    """
    防止同一个更新任务被重复启动。
    """

    LOCK_FILE.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    if LOCK_FILE.exists():
        lock_age_seconds = (
            time.time()
            - LOCK_FILE.stat().st_mtime
        )

        # 超过12小时的锁视为异常残留。
        if lock_age_seconds > 12 * 3600:
            logger.warning(
                "发现过期任务锁，正在删除。"
            )

            LOCK_FILE.unlink(
                missing_ok=True
            )

    try:
        descriptor = os.open(
            str(LOCK_FILE),
            os.O_CREAT
            | os.O_EXCL
            | os.O_WRONLY,
        )

    except FileExistsError:
        logger.warning(
            "每日更新任务已经在运行，"
            "本次不再重复执行。"
        )

        return None

    lock_content = (
        f"pid={os.getpid()}\n"
        f"started_at="
        f"{datetime.now(BEIJING_TIMEZONE).isoformat()}\n"
    )

    os.write(
        descriptor,
        lock_content.encode(
            "utf-8"
        ),
    )

    return descriptor


def release_lock(
    descriptor: int | None,
) -> None:
    """
    安全释放每日更新任务锁。
    """

    if descriptor is not None:
        try:
            os.close(
                descriptor
            )
        except OSError:
            pass

    try:
        LOCK_FILE.unlink(
            missing_ok=True
        )
    except OSError:
        pass


def is_trading_day(
    target_date: date,
) -> bool:
    """
    使用BaoStock交易日历判断当天是否交易。
    """

    login_result = bs.login()

    if login_result.error_code != "0":
        raise RuntimeError(
            "BaoStock登录失败："
            f"{login_result.error_msg}"
        )

    try:
        query_result = (
            bs.query_trade_dates(
                start_date=(
                    target_date.isoformat()
                ),
                end_date=(
                    target_date.isoformat()
                ),
            )
        )

        if (
            query_result.error_code
            != "0"
        ):
            raise RuntimeError(
                "交易日历查询失败："
                f"{query_result.error_msg}"
            )

        while (
            query_result.error_code
            == "0"
            and query_result.next()
        ):
            row = (
                query_result
                .get_row_data()
            )

            # 返回字段通常为：
            # calendar_date、
            # is_trading_day。
            if len(row) >= 2:
                return row[1] == "1"

        return False

    finally:
        bs.logout()


def run_module(
    logger: logging.Logger,
    module_name: str,
    arguments: Sequence[str] = (),
) -> None:
    """
    使用当前Python环境运行项目模块。

    子任务输出会实时写入：
    1. 当前终端；
    2. 每日更新日志文件。

    子任务失败时，会在异常信息中附带
    最近50行输出，便于服务器排错。
    """

    command = [
        sys.executable,
        "-u",
        "-m",
        module_name,
        *arguments,
    ]

    logger.info(
        "开始执行：%s",
        " ".join(command),
    )

    environment = os.environ.copy()

    environment[
        "PYTHONUTF8"
    ] = "1"

    environment[
        "PYTHONIOENCODING"
    ] = "utf-8"

    environment[
        "PYTHONUNBUFFERED"
    ] = "1"

    recent_output: deque[str] = deque(
        maxlen=50
    )

    process = subprocess.Popen(
        command,
        cwd=PROJECT_ROOT,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )

    if process.stdout is None:
        process.kill()

        raise RuntimeError(
            f"{module_name}无法读取子进程输出。"
        )

    try:
        for output_line in process.stdout:
            clean_line = (
                output_line.rstrip()
            )

            if not clean_line:
                continue

            recent_output.append(
                clean_line
            )

            logger.info(
                "[%s] %s",
                module_name,
                clean_line,
            )

    except KeyboardInterrupt:
        logger.warning(
            "收到终止操作，"
            "正在停止子任务：%s",
            module_name,
        )

        process.terminate()

        try:
            process.wait(
                timeout=10
            )

        except subprocess.TimeoutExpired:
            process.kill()

            process.wait()

        raise

    finally:
        process.stdout.close()

    return_code = process.wait()

    if return_code != 0:
        recent_text = "\n".join(
            recent_output
        )

        raise RuntimeError(
            f"{module_name}执行失败，"
            f"退出码：{return_code}。\n"
            "最近输出：\n"
            f"{recent_text}"
        )

    logger.info(
        "执行完成：%s",
        module_name,
    )


def get_latest_review_date(
) -> date | None:
    """
    查询数据库中的最新市场复盘日期。
    """

    database_session = (
        SessionLocal()
    )

    try:
        return database_session.scalar(
            select(
                func.max(
                    MarketDailyReview
                    .trade_date
                )
            )
        )

    finally:
        database_session.close()


def update_market_review_with_retry(
    logger: logging.Logger,
    target_date: date,
    attempts: int = 3,
    wait_seconds: int = 300,
) -> None:
    """
    更新行情和市场复盘。

    16:00时数据源可能仍在更新，因此最多尝试3次：
    16:00、16:05、16:10。
    """

    for attempt in range(
        1,
        attempts + 1,
    ):
        logger.info(
            "开始第 %s/%s 次行情更新。",
            attempt,
            attempts,
        )

        run_module(
            logger,
            "app.services.stock_sync_service",
        )

        run_module(
            logger,
            "app.services.market_review_service",
        )

        latest_review_date = (
            get_latest_review_date()
        )

        logger.info(
            "数据库最新复盘日期：%s",
            latest_review_date,
        )

        if latest_review_date == target_date:
            logger.info(
                "已成功生成 %s 市场复盘。",
                target_date,
            )

            return

        if attempt < attempts:
            logger.warning(
                "最新复盘日期仍不是今天，"
                "%s秒后重新尝试。",
                wait_seconds,
            )

            time.sleep(
                wait_seconds
            )

    raise RuntimeError(
        "经过多次尝试后，仍未生成"
        f"{target_date}市场复盘。"
    )


def run_daily_update(
    logger: logging.Logger,
    target_date: date,
) -> None:
    """
    执行StockLab完整日终更新流程。
    """

    # 1. 更新全市场行情并生成市场复盘。
    update_market_review_with_retry(
        logger=logger,
        target_date=target_date,
    )

    # 2. 计算涨停、跌停及行业分布。
    run_module(
        logger,
        "app.services.limit_review_service",
    )

    # 3. 计算连板及近10日涨停数据。
    run_module(
        logger,
        "app.services.limit_history_service",
    )

    # 4. 补充全热点股票详细指标。
    run_module(
        logger,
        (
            "app.services."
            "hot_stock_data_enrichment_service"
        ),
        arguments=(
            "--sleep",
            "0.35",
        ),
    )

    # DeepSeek分析服务完成后，
    # 在此处增加：
    #
    # run_module(
    #     logger,
    #     (
    #         "app.services."
    #         "market_ai_analysis_service"
    #     ),
    # )

    # 5. 备份原有K线缓存。
    CACHE_BACKUP_FILE.unlink(
        missing_ok=True
    )

    if CACHE_FILE.exists():
        CACHE_FILE.replace(
            CACHE_BACKUP_FILE
        )

        logger.info(
            "旧K线缓存已备份。"
        )

    # 6. 生成最新热点股票K线缓存。
    try:
        run_module(
            logger,
            (
                "app.services."
                "hot_stock_kline_service"
            ),
        )

    except Exception:
        # 新缓存生成失败时恢复旧缓存，
        # 避免前端完全没有K线数据。
        CACHE_FILE.unlink(
            missing_ok=True
        )

        if CACHE_BACKUP_FILE.exists():
            CACHE_BACKUP_FILE.replace(
                CACHE_FILE
            )

            logger.warning(
                "新K线缓存生成失败，"
                "已恢复上一份可用缓存。"
            )

        raise

    else:
        CACHE_BACKUP_FILE.unlink(
            missing_ok=True
        )

        logger.info(
            "最新K线缓存生成成功。"
        )


def build_argument_parser(
) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "StockLab每日收盘更新任务"
        )
    )

    parser.add_argument(
        "--force",
        action="store_true",
        help=(
            "跳过交易日检查，"
            "用于手动测试"
        ),
    )

    return parser


def main() -> int:
    arguments = (
        build_argument_parser()
        .parse_args()
    )

    DATA_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    LOG_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    now = datetime.now(
        BEIJING_TIMEZONE
    )

    target_date = now.date()

    logger = configure_logging(
        now
    )

    logger.info(
        "StockLab每日更新任务启动。"
    )

    logger.info(
        "北京时间：%s",
        now.strftime(
            "%Y-%m-%d %H:%M:%S"
        ),
    )

    descriptor = acquire_lock(
        logger
    )

    if descriptor is None:
        return 0

    try:
        if not arguments.force:
            try:
                trading_day = (
                    is_trading_day(
                        target_date
                    )
                )

            except Exception as error:
                logger.exception(
                    "交易日判断失败：%s",
                    error,
                )

                return 1

            if not trading_day:
                logger.info(
                    "%s不是交易日，"
                    "本次任务结束。",
                    target_date,
                )

                return 0

        run_daily_update(
            logger=logger,
            target_date=target_date,
        )

        logger.info(
            "StockLab每日更新全部完成。"
        )

        return 0

    except Exception as error:
        logger.exception(
            "每日更新任务执行失败：%s",
            error,
        )

        return 1

    finally:
        release_lock(
            descriptor
        )


if __name__ == "__main__":
    raise SystemExit(
        main()
    )