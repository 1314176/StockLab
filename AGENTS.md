# AGENTS.md

## 沟通语言

- 始终使用中文回答。
- 面向正在学习编程的开发者解释，不要省略关键操作步骤。
- 遇到不确定的信息时，明确说明，不要猜测。
- 不要只告诉我最终结果，要解释问题原因和验证方法。

## 工作方式

- 开始修改前，先阅读相关代码并说明问题原因。
- 修改前先重点突出并列出：
  1. 要修改的文件路径。
  2. 要搜索的代码内容。
  3. 准备修改的位置。
  4. 修改目的。
- 每次只处理一个清晰的小步骤。
- 完成当前步骤并验证后，再进行下一步。
- 除非我明确要求，否则不要直接重写或覆盖整个文件。
- 优先采用最小范围修改，保留已有项目结构和代码风格。
- 涉及多个文件的大范围修改前，先向我说明并等待确认。

## 文件修改规则

- 不要删除文件，除非我明确要求。
- 不要随意重命名文件、目录、函数、类或数据库字段。
- 不要修改与当前任务无关的代码。
- 不要自动修改 `.env`、密钥、账号、密码或令牌。
- 不要把真实密钥写入代码或提交到版本库。
- 修改已有代码时，先检查是否已经存在相同功能，避免重复实现。
- 如果同一功能存在多个实现，优先保留项目当前正在使用的实现。

## 编码规范

- 导入顺序必须为：
  1. Python 标准库。
  2. 第三方库。
  3. 项目内部模块。
  4. 常量。
  5. 全局变量。
- 不同导入分组之间保留一个空行。

### 强制函数注释规则

* 每次新增或修改 Python 函数、异步函数或类方法时，必须添加一行中文功能注释。
* 即使只修改函数内部代码，也必须检查该函数是否已有符合要求的注释；没有则必须补充。
* 注释必须说明函数的实际用途，不能只写“处理数据”“获取数据”等过于笼统的内容。
* 普通函数的注释必须紧邻 `def` 或 `async def` 的上一行。
* 函数存在装饰器时，注释必须写在第一个装饰器的上一行。
* 不要为了补充注释而修改本次任务无关的旧函数。
* 缺少函数注释时，任务视为没有完成，不能直接宣布修改完成。
* 完成代码修改后，必须检查本次新增或修改的所有 `def` 和 `async def`。
* 最终回复中必须明确写出：`函数注释检查：通过`；如果没有通过，必须指出具体文件和函数。

正确示例：

```python
# Python 标准库
from datetime import datetime
from pathlib import Path
from threading import Lock

# 第三方库
from fastapi import (
    Depends,
    FastAPI,
    HTTPException,
    Query,
    Request,
)
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import (
    case,
    func,
    or_,
    select,
)
from sqlalchemy.orm import Session

# 项目内部模块
from app.database import get_db
from app.models import (
    MarketDailyReview,
    SectorDailyReview,
    Stock,
    StockDailyReview,
)
from app.services.deepseek_analysis_service import (
    analyze_hot_sector_limit_reasons,
    analyze_market_turnover,
)
from app.services.hot_stock_kline_service import (
    HOT_KLINE_SECTOR_LIMIT,
    build_hot_stock_kline_payload,
    load_hot_stock_kline_cache,
)
from app.services.market_review_service import (
    build_limit_sector_details,
)
```

```python
# 根据股票代码查询股票基础信息
def get_stock_info(stock_code: str) -> dict:
    ...
```

存在装饰器时的正确示例：

```python
# 查询当天的市场复盘数据
@router.get("/market-review")
async def get_market_review() -> dict:
    ...
```

错误示例：

```python
def get_stock_info(stock_code: str) -> dict:
    ...
```

下面这种注释也不合格：

```python
# 获取数据
def get_stock_info(stock_code: str) -> dict:
    ...
```

- 新增函数应尽量职责单一，避免过长函数。
- 新增 Python 函数时尽量添加类型标注。
- 保持变量名、函数名和类名清晰，不使用无意义缩写。
- 优先沿用项目当前代码风格，不为追求形式而大规模重构。
- 未经确认，不要新增第三方依赖。
- 确实需要新增依赖时，先说明依赖名称、用途和影响。

## 命令执行安全

- 执行命令前，先说明命令的用途。
- 未经明确允许，不要执行可能破坏数据或环境的命令。
- 禁止自动执行以下操作：
  - 删除项目目录或大量文件。
  - 清空数据库。
  - 删除数据库表。
  - 强制重置 Git。
  - 强制推送 Git。
  - 修改远程仓库地址。
  - 自动提交或推送代码。
  - 安装或卸载系统级软件。
- 不要执行以下命令或同等危险操作：
  - `rm -rf`
  - `git reset --hard`
  - `git clean -fd`
  - `git push --force`
  - `DROP DATABASE`
  - `DROP TABLE`

## Git 规则

- 未经明确要求，不要执行 `git commit`。
- 未经明确要求，不要执行 `git push`。
- 修改前先提醒我查看 `git status`。
- 修改完成后，列出所有被修改的文件。
- 不要覆盖我尚未提交的本地修改。
- 发现工作区已有改动时，先说明，不要擅自还原。

## 验证规则

- 修改完成后必须提供验证步骤。
- 能运行测试时，优先运行与本次修改相关的最小测试。
- 不要在没有实际验证的情况下声称问题已经解决。
- 如果测试或命令执行失败，要提供完整错误原因和下一步处理方法。
- 最终结果需要说明：
  1. 修改了哪些文件。
  2. 每个文件修改了什么。
  3. 执行了哪些验证。
  4. 验证结果如何。
  5. 是否还有遗留问题。

## 当前项目原则

- 优先修复当前问题，不进行无关重构。
- 后端、前端、数据库修改应保持兼容。
- 修改接口字段前，检查前端、后端和数据库是否都在使用该字段。
- 数据库结构变更必须通过升级脚本完成，不要直接破坏现有数据。
- 对定时更新的数据，先判断数据是否发生变化；无变化时跳过写入。
- 新功能应尽量复用已有服务、模型和接口。