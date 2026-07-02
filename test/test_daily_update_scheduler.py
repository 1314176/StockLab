# -*- coding: utf-8 -*-
# @Time: 2026/07/02 11:48
# @Author: MrWu
# @File: test_daily_update_scheduler.py
# @Software: PyCharm

import unittest
from datetime import date, datetime

from app.services.daily_update_scheduler import (
    BEIJING_TIMEZONE,
    calculate_next_run_time,
)


class DailyUpdateSchedulerTest(
    unittest.TestCase
):
    """验证北京时间16:30调度计算。"""

    # 验证16:30前等待当天计划时间。
    def test_waits_for_today_before_schedule(
        self,
    ) -> None:
        """验证16:30前返回当天计划时间。"""

        now = datetime(
            2026,
            7,
            2,
            10,
            0,
            tzinfo=BEIJING_TIMEZONE,
        )

        next_run = calculate_next_run_time(
            now=now
        )

        self.assertEqual(
            next_run,
            datetime(
                2026,
                7,
                2,
                16,
                30,
                tzinfo=BEIJING_TIMEZONE,
            ),
        )

    # 验证16:30后未完成时立即补跑。
    def test_runs_immediately_after_schedule(
        self,
    ) -> None:
        """验证错过16:30且未完成时立即补跑。"""

        now = datetime(
            2026,
            7,
            2,
            18,
            0,
            tzinfo=BEIJING_TIMEZONE,
        )

        self.assertEqual(
            calculate_next_run_time(now=now),
            now,
        )

    # 验证当天完成后等待次日16:30。
    def test_waits_for_tomorrow_after_completed(
        self,
    ) -> None:
        """验证当天完成后不重复执行。"""

        now = datetime(
            2026,
            7,
            2,
            18,
            0,
            tzinfo=BEIJING_TIMEZONE,
        )

        next_run = calculate_next_run_time(
            now=now,
            completed_date=date(
                2026,
                7,
                2,
            ),
        )

        self.assertEqual(
            next_run,
            datetime(
                2026,
                7,
                3,
                16,
                30,
                tzinfo=BEIJING_TIMEZONE,
            ),
        )


if __name__ == "__main__":
    unittest.main()
