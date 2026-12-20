"""环境自检脚本：检查 Python 版本、关键依赖与 .env 是否存在。"""

import importlib
import sys
from importlib import metadata
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]

# (导入名, 发行包名)，发行包名用于准确读取版本号
REQUIRED_PACKAGES = [
    ("fastapi", "fastapi"),
    ("uvicorn", "uvicorn"),
    ("pydantic", "pydantic"),
    ("pydantic_settings", "pydantic-settings"),
    ("sqlalchemy", "SQLAlchemy"),
    ("alembic", "alembic"),
    ("pymysql", "PyMySQL"),
    ("cryptography", "cryptography"),
    ("httpx", "httpx"),
    ("pytest", "pytest"),
    ("streamlit", "streamlit"),
    # 阶段 2 文档解析依赖
    ("pdfplumber", "pdfplumber"),
    ("fitz", "PyMuPDF"),
    ("docx", "python-docx"),
    ("openpyxl", "openpyxl"),
    ("pandas", "pandas"),
    ("multipart", "python-multipart"),
    # 阶段 5 制度 RAG 依赖
    ("fastembed", "fastembed"),
    ("chromadb", "chromadb"),
    # 阶段 6 工作流依赖
    ("langgraph", "langgraph"),
]


def main() -> int:
    ok = True

    if sys.version_info < (3, 11):
        print(f"[FAIL] 需要 Python 3.11+，当前为 {sys.version.split()[0]}")
        ok = False
    else:
        print(f"[OK] Python {sys.version.split()[0]}")

    for import_name, distribution_name in REQUIRED_PACKAGES:
        try:
            importlib.import_module(import_name)
            version = metadata.version(distribution_name)
            print(f"[OK] {distribution_name} {version}")
        except Exception as exc:  # 依赖缺失时继续检查其余项
            print(f"[FAIL] {distribution_name}: {exc}")
            ok = False

    env_file = BASE_DIR / ".env"
    if env_file.exists():
        print("[OK] 找到 .env")
    else:
        print("[WARN] 未找到 .env，可复制 .env.example 生成（默认配置仍可运行）")

    if ok:
        print("环境检查通过")
        return 0
    print("环境检查未通过")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
