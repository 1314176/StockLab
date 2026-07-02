# -*- Coding = utf-8 -*-
# @Time: 2026/7/1 12:15
# @Author: MrWu
# @File: export_chatgpt_context.py
# @Software: PyCharm


from __future__ import annotations

from pathlib import Path


ROOT_DIR = Path.cwd()
OUTPUT_FILE = ROOT_DIR / "_chatgpt_context.md"

INCLUDED_SUFFIXES = {
    ".py",
    ".html",
    ".css",
    ".js",
    ".ts",
    ".tsx",
    ".vue",
    ".json",
    ".md",
    ".txt",
    ".yml",
    ".yaml",
    ".toml",
    ".ini",
    ".cfg",
    ".sql",
    ".sh",
    ".bat",
    ".ps1",
    ".xml",
}

SPECIAL_FILE_NAMES = {
    "Dockerfile",
    "Makefile",
    ".gitignore",
    ".dockerignore",
}

EXCLUDED_DIR_NAMES = {
    ".git",
    ".idea",
    ".vscode",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    "node_modules",
    "dist",
    "build",
    "coverage",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".next",
}

EXCLUDED_FILE_NAMES = {
    "_chatgpt_context.md",
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
}

EXCLUDED_SUFFIXES = {
    ".pem",
    ".key",
    ".pfx",
    ".p12",
    ".crt",
    ".cer",
    ".db",
    ".sqlite",
    ".sqlite3",
    ".log",
    ".zip",
    ".rar",
    ".7z",
    ".exe",
    ".dll",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".pdf",
}

LANGUAGE_MAPPING = {
    ".py": "python",
    ".html": "html",
    ".css": "css",
    ".js": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".vue": "vue",
    ".json": "json",
    ".md": "markdown",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".toml": "toml",
    ".sql": "sql",
    ".sh": "bash",
    ".bat": "bat",
    ".ps1": "powershell",
    ".xml": "xml",
}

MAX_SINGLE_FILE_SIZE = 500_000
MAX_TOTAL_SIZE = 15_000_000


# 判断文件是否位于需要排除的目录中
def is_in_excluded_directory(file_path: Path) -> bool:
    relative_parts = file_path.relative_to(ROOT_DIR).parts
    return any(part in EXCLUDED_DIR_NAMES for part in relative_parts[:-1])


# 判断文件是否应该导出
def should_include_file(file_path: Path) -> bool:
    if not file_path.is_file():
        return False

    if is_in_excluded_directory(file_path):
        return False

    if file_path.name in EXCLUDED_FILE_NAMES:
        return False

    if file_path.suffix.lower() in EXCLUDED_SUFFIXES:
        return False

    if file_path.stat().st_size > MAX_SINGLE_FILE_SIZE:
        return False

    return (
        file_path.suffix.lower() in INCLUDED_SUFFIXES
        or file_path.name in SPECIAL_FILE_NAMES
    )


# 获取 Markdown 代码块使用的语言名称
def get_language_name(file_path: Path) -> str:
    return LANGUAGE_MAPPING.get(file_path.suffix.lower(), "text")


# 获取项目中需要导出的文件
def collect_project_files() -> list[Path]:
    files = [
        file_path
        for file_path in ROOT_DIR.rglob("*")
        if should_include_file(file_path)
    ]

    return sorted(files, key=lambda path: str(path.relative_to(ROOT_DIR)).lower())


# 生成项目上下文文件
def export_project_context() -> None:
    project_files = collect_project_files()
    exported_size = 0
    exported_count = 0
    skipped_files: list[str] = []

    with OUTPUT_FILE.open("w", encoding="utf-8") as output:
        output.write(f"# 项目上下文：{ROOT_DIR.name}\n\n")
        output.write(f"项目根目录：`{ROOT_DIR}`\n\n")

        output.write("## 项目文件列表\n\n")

        for file_path in project_files:
            relative_path = file_path.relative_to(ROOT_DIR)
            output.write(f"- `{relative_path.as_posix()}`\n")

        output.write("\n---\n\n")
        output.write("## 文件内容\n\n")

        for file_path in project_files:
            relative_path = file_path.relative_to(ROOT_DIR)
            file_size = file_path.stat().st_size

            if exported_size + file_size > MAX_TOTAL_SIZE:
                skipped_files.append(relative_path.as_posix())
                continue

            try:
                content = file_path.read_text(
                    encoding="utf-8",
                    errors="replace",
                )
            except OSError as error:
                skipped_files.append(
                    f"{relative_path.as_posix()}：读取失败，{error}"
                )
                continue

            language = get_language_name(file_path)

            output.write(f"### `{relative_path.as_posix()}`\n\n")
            output.write(f"````{language}\n")
            output.write(content)

            if content and not content.endswith("\n"):
                output.write("\n")

            output.write("````\n\n")

            exported_size += file_size
            exported_count += 1

        if skipped_files:
            output.write("---\n\n")
            output.write("## 因大小或读取问题跳过的文件\n\n")

            for skipped_file in skipped_files:
                output.write(f"- `{skipped_file}`\n")

    print("项目上下文导出完成")
    print(f"导出文件数量：{exported_count}")
    print(f"导出文件大小：{exported_size / 1024 / 1024:.2f} MB")
    print(f"输出位置：{OUTPUT_FILE}")


# 执行项目上下文导出
if __name__ == "__main__":
    export_project_context()