# -*- coding: utf-8 -*-
# @Time: 2026/07/02 11:48
# @Author: MrWu
# @File: daily_update_scheduler.py
# @Software: PyCharm

import argparse
import json
import logging
import os
import signal
import subprocess
import sys
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import BinaryIO
from zoneinfo import ZoneInfo


PROJECT_ROOT = (
    Path(__file__)
    .resolve()
    .parents[2]
)
DATA_DIR = PROJECT_ROOT / "data"
LOG_DIR = PROJECT_ROOT / "logs"
SCHEDULER_LOCK_FILE = (
    DATA_DIR
    / ".daily_update_scheduler.lock"
)
SCHEDULER_STATE_FILE = (
    DATA_DIR
    / "daily_update_scheduler_state.json"
)
SCHEDULER_LOG_FILE = (
    LOG_DIR
    / "daily_update_scheduler.log"
)
BEIJING_TIMEZONE = ZoneInfo(
    "Asia/Shanghai"
)
SCHEDULE_HOUR = 16
SCHEDULE_MINUTE = 30
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_RETRY_MINUTES = 10


class BeijingTimeFormatter(
    logging.Formatter
):
    """强制使用北京时间显示调度日志。"""

    # 将调度日志时间统一格式化为北京时间。
    def formatTime(
        self,
        record: logging.LogRecord,
        datefmt: str | None = None,
    ) -> str:
        """将调度日志时间统一格式化为北京时间。"""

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


# 创建同时输出到终端和文件的调度日志。
def configure_logging() -> logging.Logger:
    """创建同时输出到终端和文件的调度日志。"""

    LOG_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )
    logger = logging.getLogger(
        "stocklab_daily_scheduler"
    )
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    formatter = BeijingTimeFormatter(
        "%(asctime)s | %(levelname)s | "
        "%(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler = logging.FileHandler(
        SCHEDULER_LOG_FILE,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    console_handler = (
        logging.StreamHandler(sys.stdout)
    )
    console_handler.setFormatter(
        formatter
    )
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    return logger


# 使用系统原生文件锁阻止多个调度进程并行运行。
def acquire_scheduler_lock(
) -> BinaryIO | None:
    """使用跨平台文件锁阻止重复启动调度进程。"""

    SCHEDULER_LOCK_FILE.parent.mkdir(
        parents=True,
        exist_ok=True,
    )
    lock_handle = open(
        SCHEDULER_LOCK_FILE,
        "a+b",
    )

    if (
        SCHEDULER_LOCK_FILE.stat()
        .st_size
        == 0
    ):
        lock_handle.write(b"0")
        lock_handle.flush()

    lock_handle.seek(0)

    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(
                lock_handle.fileno(),
                msvcrt.LK_NBLCK,
                1,
            )
        else:
            import fcntl

            fcntl.flock(
                lock_handle.fileno(),
                fcntl.LOCK_EX
                | fcntl.LOCK_NB,
            )
    except (OSError, BlockingIOError):
        lock_handle.close()
        return None

    return lock_handle


# 释放调度进程持有的跨平台文件锁。
def release_scheduler_lock(
    lock_handle: BinaryIO | None,
) -> None:
    """释放调度进程持有的跨平台文件锁。"""

    if lock_handle is None:
        return

    try:
        lock_handle.seek(0)

        if os.name == "nt":
            import msvcrt

            msvcrt.locking(
                lock_handle.fileno(),
                msvcrt.LK_UNLCK,
                1,
            )
        else:
            import fcntl

            fcntl.flock(
                lock_handle.fileno(),
                fcntl.LOCK_UN,
            )
    finally:
        lock_handle.close()


# 读取调度器最近一次运行状态。
def load_scheduler_state(
) -> dict[str, object]:
    """读取调度器最近一次运行状态。"""

    if not SCHEDULER_STATE_FILE.exists():
        return {}

    try:
        payload = json.loads(
            SCHEDULER_STATE_FILE
            .read_text(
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


# 原子保存调度器运行状态。
def save_scheduler_state(
    state: dict[str, object],
) -> None:
    """原子保存调度器运行状态。"""

    SCHEDULER_STATE_FILE.parent.mkdir(
        parents=True,
        exist_ok=True,
    )
    temporary_file = (
        SCHEDULER_STATE_FILE
        .with_suffix(".tmp")
    )
    temporary_file.write_text(
        json.dumps(
            state,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    temporary_file.replace(
        SCHEDULER_STATE_FILE
    )


# 计算指定日期对应的北京时间16:30。
def build_scheduled_time(
    target_date: date,
) -> datetime:
    """计算指定日期对应的北京时间16:30。"""

    return datetime(
        target_date.year,
        target_date.month,
        target_date.day,
        SCHEDULE_HOUR,
        SCHEDULE_MINUTE,
        tzinfo=BEIJING_TIMEZONE,
    )


# 计算调度进程下一次应触发的时间。
def calculate_next_run_time(
    now: datetime,
    completed_date: date | None = None,
) -> datetime:
    """根据当前时间和完成日期计算下一次触发时间。"""

    scheduled_today = (
        build_scheduled_time(now.date())
    )

    if completed_date == now.date():
        return build_scheduled_time(
            now.date()
            + timedelta(days=1)
        )

    if now >= scheduled_today:
        return now

    return scheduled_today


# 调用一次严格的东方财富每日更新任务。
def run_daily_update_process(
    force: bool = False,
) -> int:
    """调用一次严格的东方财富每日更新任务。"""

    command = [
        sys.executable,
        "-u",
        "-m",
        "app.services.daily_update_runner",
    ]

    if force:
        command.append("--force")

    completed_process = subprocess.run(
        command,
        cwd=PROJECT_ROOT,
        check=False,
    )

    return completed_process.returncode


# 按配置重试每日更新并持久化结果。
def run_update_with_retries(
    logger: logging.Logger,
    stop_event: threading.Event,
    target_date: date,
    max_attempts: int,
    retry_minutes: int,
    force: bool = False,
) -> bool:
    """按配置重试每日更新并持久化每次结果。"""

    for attempt in range(
        1,
        max_attempts + 1,
    ):
        started_at = datetime.now(
            BEIJING_TIMEZONE
        )
        save_scheduler_state(
            {
                "status": "running",
                "target_date":
                    target_date.isoformat(),
                "attempt": attempt,
                "max_attempts":
                    max_attempts,
                "started_at":
                    started_at.isoformat(),
            }
        )
        logger.info(
            "开始执行%s每日更新，第%s/%s次。",
            target_date,
            attempt,
            max_attempts,
        )
        return_code = (
            run_daily_update_process(
                force=force
            )
        )
        finished_at = datetime.now(
            BEIJING_TIMEZONE
        )

        if return_code == 0:
            save_scheduler_state(
                {
                    "status": "completed",
                    "target_date":
                        target_date.isoformat(),
                    "attempt": attempt,
                    "return_code":
                        return_code,
                    "started_at":
                        started_at.isoformat(),
                    "completed_at":
                        finished_at.isoformat(),
                }
            )
            logger.info(
                "%s每日更新执行成功。",
                target_date,
            )
            return True

        save_scheduler_state(
            {
                "status": "failed",
                "target_date":
                    target_date.isoformat(),
                "attempt": attempt,
                "max_attempts":
                    max_attempts,
                "return_code":
                    return_code,
                "started_at":
                    started_at.isoformat(),
                "failed_at":
                    finished_at.isoformat(),
            }
        )
        logger.error(
            "%s每日更新第%s次执行失败，"
            "退出码%s。",
            target_date,
            attempt,
            return_code,
        )

        if attempt >= max_attempts:
            break

        logger.info(
            "%s分钟后重试。",
            retry_minutes,
        )

        if stop_event.wait(
            retry_minutes * 60
        ):
            return False

    logger.error(
        "%s每日更新达到最大重试次数，"
        "本日不再自动标记为成功。",
        target_date,
    )
    return False


# 解析调度器命令行参数。
def build_argument_parser(
) -> argparse.ArgumentParser:
    """解析调度器命令行参数。"""

    parser = argparse.ArgumentParser(
        description=(
            "StockLab跨平台16:30"
            "东方财富每日更新调度器"
        )
    )
    parser.add_argument(
        "--run-now",
        action="store_true",
        help="立即执行一次后退出",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="跳过交易日检查，仅用于手动测试",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只显示下一次运行时间",
    )
    parser.add_argument(
        "--max-attempts",
        type=int,
        default=DEFAULT_MAX_ATTEMPTS,
        help="单日最大尝试次数",
    )
    parser.add_argument(
        "--retry-minutes",
        type=int,
        default=DEFAULT_RETRY_MINUTES,
        help="失败后的重试间隔分钟数",
    )

    return parser


# 输出当前北京时间和调度器下一次运行时间。
def log_next_run_time(
    logger: logging.Logger,
) -> None:
    """输出当前北京时间和调度器下一次运行时间。"""

    now = datetime.now(
        BEIJING_TIMEZONE
    )
    state = load_scheduler_state()
    completed_date = None

    if (
        state.get("status") == "completed"
        and state.get("target_date")
    ):
        try:
            completed_date = date.fromisoformat(
                str(state["target_date"])
            )
        except ValueError:
            completed_date = None

    next_run_time = (
        calculate_next_run_time(
            now=now,
            completed_date=completed_date,
        )
    )
    logger.info(
        "当前北京时间：%s；"
        "下一次运行时间：%s。",
        now.isoformat(),
        next_run_time.isoformat(),
    )


# 启动跨平台常驻调度循环。
def main() -> int:
    """启动跨平台常驻调度循环。"""

    arguments = (
        build_argument_parser()
        .parse_args()
    )
    logger = configure_logging()

    if arguments.dry_run:
        log_next_run_time(logger)
        return 0

    lock_handle = (
        acquire_scheduler_lock()
    )

    if lock_handle is None:
        logger.warning(
            "每日更新调度器已在运行，"
            "本进程退出。"
        )
        return 0

    stop_event = threading.Event()

    # 收到终止信号时结束等待并安全退出。
    def handle_stop_signal(
        signum: int,
        frame: object,
    ) -> None:
        """收到终止信号时结束等待并安全退出。"""

        logger.info(
            "收到停止信号%s，"
            "调度器准备退出。",
            signum,
        )
        stop_event.set()

    signal.signal(
        signal.SIGINT,
        handle_stop_signal,
    )
    signal.signal(
        signal.SIGTERM,
        handle_stop_signal,
    )

    try:
        now = datetime.now(
            BEIJING_TIMEZONE
        )

        max_attempts = max(
            arguments.max_attempts,
            1,
        )
        retry_minutes = max(
            arguments.retry_minutes,
            1,
        )

        if arguments.run_now:
            return (
                0
                if run_update_with_retries(
                    logger=logger,
                    stop_event=stop_event,
                    target_date=now.date(),
                    max_attempts=max_attempts,
                    retry_minutes=(
                        retry_minutes
                    ),
                    force=arguments.force,
                )
                else 1
            )

        logger.info(
            "调度器已启动，固定按北京时间"
            "每天16:30运行。"
        )
        processed_date: date | None = None
        state = load_scheduler_state()

        if (
            state.get("status")
            == "completed"
            and state.get("target_date")
        ):
            completed_date = date.fromisoformat(
                str(state["target_date"])
            )

            if completed_date == now.date():
                processed_date = (
                    completed_date
                )

        while not stop_event.is_set():
            now = datetime.now(
                BEIJING_TIMEZONE
            )
            scheduled_today = (
                build_scheduled_time(
                    now.date()
                )
            )

            if (
                now >= scheduled_today
                and processed_date
                != now.date()
            ):
                run_update_with_retries(
                    logger=logger,
                    stop_event=stop_event,
                    target_date=now.date(),
                    max_attempts=max_attempts,
                    retry_minutes=(
                        retry_minutes
                    ),
                    force=False,
                )
                processed_date = now.date()
                continue

            next_run_time = (
                calculate_next_run_time(
                    now=now,
                    completed_date=(
                        processed_date
                    ),
                )
            )
            wait_seconds = max(
                (
                    next_run_time - now
                ).total_seconds(),
                1.0,
            )
            logger.info(
                "下一次运行时间：%s，"
                "等待约%.1f小时。",
                next_run_time.isoformat(),
                wait_seconds / 3600,
            )
            stop_event.wait(
                wait_seconds
            )

        return 0
    finally:
        release_scheduler_lock(
            lock_handle
        )


if __name__ == "__main__":
    raise SystemExit(main())
