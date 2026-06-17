# -*- Coding = utf-8 -*-
# @Time: 2026/6/17 20:38
# @Author: MrWu
# @File: app.py
# @Software: PyCharm


import akshare as ak

stock_data = ak.stock_zh_a_daily(
    symbol="sh600519",
    start_date="20260101",
    end_date="20260617",
    adjust="qfq"
)

stock_data["MA5"] = stock_data["close"].rolling(window=5).mean()
stock_data["MA20"] = stock_data["close"].rolling(window=20).mean()

stock_data.to_csv(
    "data/600519_daily.csv",
    index=False,
    encoding="utf-8-sig"
)

print(stock_data[["date", "close", "MA5", "MA20"]].head(25))
print(stock_data.columns.tolist())