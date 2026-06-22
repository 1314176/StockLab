# -*- Coding = utf-8 -*-
# @Time: 2026/6/22 12:47
# @Author: MrWu
# @File: database.py
# @Software: PyCharm



from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


# 当前 database.py 所在目录：
# E:\PycharmProject\StockLab\app
APP_DIR = Path(__file__).resolve().parent

# 项目根目录：
# E:\PycharmProject\StockLab
PROJECT_ROOT = APP_DIR.parent

# 数据库文件夹：
# E:\PycharmProject\StockLab\data
DATA_DIR = PROJECT_ROOT / "data"

# 如果 data 文件夹不存在，就自动创建。
DATA_DIR.mkdir(
    parents=True,
    exist_ok=True,
)

# SQLite 数据库文件：
# E:\PycharmProject\StockLab\data\stocklab.db
DATABASE_FILE = DATA_DIR / "stocklab.db"

# Windows 路径转换成 SQLite 能识别的格式。
DATABASE_URL = (
    f"sqlite:///{DATABASE_FILE.as_posix()}"
)


# 创建数据库引擎。
engine = create_engine(
    DATABASE_URL,

    # FastAPI 可能在不同线程中操作数据库，
    # SQLite 需要关闭同线程限制。
    connect_args={
        "check_same_thread": False,
    },

    # 开发阶段暂时关闭 SQL 日志输出。
    echo=False,
)


# 创建数据库会话工厂。
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False,
)


# 所有数据库模型都将继承这个基础类。
class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    """
    为每一次 FastAPI 请求创建数据库会话。

    请求结束后，无论成功还是报错，
    都会自动关闭数据库连接。
    """

    database_session = SessionLocal()

    try:
        yield database_session
    finally:
        database_session.close()