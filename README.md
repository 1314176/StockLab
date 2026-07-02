# StockLab

股票实验室，用于本地查看沪深 A 股行情、推荐评分、市场复盘和热点股票数据。

## 主要功能

- 从东方财富采集全市场行情、日线、涨跌停、行业和股东数等数据。
- 展示行情总览、热点行业、热点股票、K 线、涨跌停分布和历史复盘。
- 热点行业默认取前 9 个行业，每个行业最多展示 20 只股票。
- 热点股票先排除 ST 和价格高于 50 元的股票，再按涨跌幅、成交额、股东数依次降序排序。
- 股票名称下方展示所属板块，支持沪市主板、深市主板、科创板、创业板和北交所。
- 支持 DeepSeek 市场分析，以及每天北京时间 16:30 自动更新和真实性校验。

## 本地环境

当前依赖已在 Python 3.13 环境验证。建议使用 Python 3.13 创建独立虚拟环境：

```powershell
py -m venv .venv
```

安装固定版本依赖：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

复制 `.env.example` 为 `.env.local`，并按需填写：

```dotenv
DEEPSEEK_API_KEY=
DEEPSEEK_API_URL=https://api.deepseek.com/chat/completions
DEEPSEEK_MODEL=deepseek-v4-flash
```

不要把 `.env.local`、真实密钥、数据库文件或日志提交到版本库。

## 启动项目

推荐使用项目根目录的启动脚本：

```powershell
.\run.bat
```

启动后访问：

- Web 页面：`http://127.0.0.1:8000`
- 接口文档：`http://127.0.0.1:8000/docs`
- 健康检查：`http://127.0.0.1:8000/api/health`

Linux 或不使用批处理脚本时，可直接运行：

```bash
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## 常用验证

运行语法检查和单元测试：

```powershell
.\.venv\Scripts\python.exe -m compileall app
.\.venv\Scripts\python.exe -m unittest discover -s test -v
.\.venv\Scripts\python.exe -m pip check
```

查看当前 Git 工作区状态：

```powershell
git status --short
```

## 每日16:30自动更新

启动跨平台常驻调度器：

```powershell
.\.venv\Scripts\python.exe run_daily_scheduler.py
```

调度器固定使用北京时间，每天16:30检查交易日并从东方财富更新
全市场行情、当日日线、市场复盘、涨跌停、热点指标和K线缓存。
更新完成后会执行严格真实性校验，校验失败不会标记为完成。

查看下一次运行时间，不执行更新：

```powershell
.\.venv\Scripts\python.exe run_daily_scheduler.py --dry-run
```

立即手动执行一次：

```powershell
.\.venv\Scripts\python.exe run_daily_scheduler.py --run-now
```

部署到Linux服务器时使用相同的Python命令，并交给Docker、
systemd或Supervisor保持进程常驻；不需要Windows定时任务。

运行状态和真实性校验结果分别保存在：

- `data/daily_update_scheduler_state.json`
- `data/daily_update_validation.json`
- `logs/daily_update_scheduler.log`

## 本地数据

项目运行数据默认写入 `data/`，日志默认写入 `logs/`。这些文件属于本地运行产物，已经在 `.gitignore` 中忽略。

页面中的“最新数据”以数据库内通过校验的最近交易日为准。自动更新会核对交易日期、股票覆盖数量、关键字段和 K 线缓存；外部数据源异常或校验失败时会保留失败状态，不能把失败结果视为更新成功。

## 项目结构

```text
app/
├─ main.py                         FastAPI 入口和接口
├─ models.py                       数据模型
├─ services/                       采集、筛选、复盘和调度服务
├─ static/                         页面样式和脚本
└─ templates/                      页面模板
data/                              本地数据库和运行状态
logs/                              更新与调度日志
test/                              单元测试
run.bat                            Windows 本地启动脚本
run_daily_scheduler.py             跨平台每日更新入口
requirements.txt                   固定版本依赖清单
```
