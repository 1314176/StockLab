# -*- coding: utf-8 -*-
# @Time: 2026/07/02 10:26
# @Author: MrWu
# @File: test_hot_stock_selection_service.py
# @Software: PyCharm

import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

from app.services.hot_stock_selection_service import (
    build_metric_rank_map,
    select_ranked_hot_stocks_by_sector,
)


class HotStockSelectionServiceTest(
    unittest.TestCase
):
    """验证热点股票多级优先级排序规则。"""

    # 验证三级优先级排序和50元价格边界。
    def test_priority_order_and_price_limit(
        self,
    ) -> None:
        """验证优先级顺序、50元入选及超价排除。"""

        stocks = [
            SimpleNamespace(
                code="000001",
                latest_price=49.0,
                change_percent=10.0,
                amount=100.0,
                shareholder_count=100,
            ),
            SimpleNamespace(
                code="000002",
                latest_price=49.0,
                change_percent=9.0,
                amount=1_000.0,
                shareholder_count=1_000,
            ),
            SimpleNamespace(
                code="000003",
                latest_price=49.0,
                change_percent=10.0,
                amount=90.0,
                shareholder_count=10_000,
            ),
            SimpleNamespace(
                code="000004",
                latest_price=49.0,
                change_percent=10.0,
                amount=100.0,
                shareholder_count=99,
            ),
            SimpleNamespace(
                code="000005",
                latest_price=50.0,
                change_percent=8.0,
                amount=800.0,
                shareholder_count=800,
            ),
            SimpleNamespace(
                code="000006",
                latest_price=50.01,
                change_percent=20.0,
                amount=2_000.0,
                shareholder_count=2_000,
            ),
        ]

        with patch(
            (
                "app.services."
                "hot_stock_selection_service."
                "collect_hot_stock_candidates_by_sector"
            ),
            return_value={"测试行业": stocks},
        ):
            result = (
                select_ranked_hot_stocks_by_sector(
                    database_session=None,
                    trade_date=date(
                        2026,
                        7,
                        2,
                    ),
                )
            )

        selected = result["测试行业"]

        self.assertEqual(
            len(selected),
            5,
        )
        self.assertEqual(
            [
                item["stock"].code
                for item in selected
            ],
            [
                "000001",
                "000004",
                "000003",
                "000002",
                "000005",
            ],
        )

    # 验证相同指标值使用并列名次。
    def test_metric_rank_allows_ties(
        self,
    ) -> None:
        """验证单项指标相同时生成相同名次。"""

        stocks = [
            SimpleNamespace(
                code="000001",
                amount=100.0,
            ),
            SimpleNamespace(
                code="000002",
                amount=100.0,
            ),
            SimpleNamespace(
                code="000003",
                amount=80.0,
            ),
        ]

        rank_map = build_metric_rank_map(
            stocks=stocks,
            metric_name="amount",
        )

        self.assertEqual(
            rank_map,
            {
                "000001": 1,
                "000002": 1,
                "000003": 3,
            },
        )


if __name__ == "__main__":
    unittest.main()
