# StockLab

股票实验室，用于本地查看沪深 A 股行情、推荐评分、市场复盘和热点股票数据。

## 本地环境

1. 创建虚拟环境：

```powershell
py -m venv .venv
```

2. 安装依赖：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

3. 复制 `.env.example` 为 `.env.local`，并按需填写本地环境变量。

不要把 `.env.local`、真实密钥、数据库文件或日志提交到版本库。

## 启动项目

推荐使用项目根目录的启动脚本：

```powershell
.\run.bat
```

启动后访问：

- Web 页面：`http://127.0.0.1:8000`
- 接口文档：`http://127.0.0.1:8000/docs`

## 常用验证

只做语法检查时，可以运行：

```powershell
python -m compileall app
```

查看当前 Git 工作区状态：

```powershell
git status --short
```

## 本地数据

项目运行数据默认写入 `data/`，日志默认写入 `logs/`。这些文件属于本地运行产物，已经在 `.gitignore` 中忽略。
