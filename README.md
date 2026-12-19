# 企业财务单据智能审核与制度问答系统

面向企业财务共享中心场景的求职作品集项目：对发票、报销单、合同/付款申请进行解析、LLM 结构化抽取、规则审核、人工复核，并提供带引用的财务制度 RAG 问答与基础数据看板。

> 当前进度：阶段 1（环境与项目骨架）。仅包含健康检查与基础配置，业务功能将在后续阶段逐步实现。

## 功能范围

- 单据类型：发票、报销单、合同/付款申请
- 主流程：上传 → 解析 → 结构化抽取 → 规则审核 → 自动通过/转人工/驳回 → 人工复核 → 归档
- 财务制度问答：基于本地向量库检索，回答带引用，无依据时拒答
- 数据看板：单据状态、审核结果、人工任务、问答与耗时/Token 统计
- 明确不做：OCR/扫描件、真实发票查验、ERP 对接、登录与权限、模型微调、多租户

## 技术栈

- 后端：Python 3.11、FastAPI、Uvicorn、Pydantic v2、SQLAlchemy 2.0、Alembic
- 前端：Streamlit
- 数据库：本地开发使用 SQLite；目标部署为 MySQL 8（Docker Compose）
- 向量库：Chroma（嵌入式持久化）
- LLM：OpenAI 兼容协议，统一封装在 `app/core/llm.py`；当前为 Mock 模式
- 文档解析：pdfplumber、PyMuPDF、python-docx、openpyxl、pandas
- 编排：LangChain 用于 RAG 链路，LangGraph 用于审核状态机
- 测试：pytest、httpx

## 环境要求

- Python 3.11（本机通过 `py -3.11` 调用；不替换系统默认 Python）
- Git
- Docker Desktop（阶段 9 部署验收需要；阶段 1~8 可使用 SQLite 本地开发）

## 快速开始

```powershell
# 1. 创建虚拟环境并安装依赖
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -U pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. 生成本地配置（无真实密钥，默认 Mock LLM + SQLite）
Copy-Item .env.example .env

# 3. 环境自检
.\.venv\Scripts\python.exe scripts/check_env.py

# 4. 启动后端
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000

# 5. 另开终端启动页面
.\.venv\Scripts\python.exe -m streamlit run ui/app.py --server.port 8501
```

验证地址：

- 健康检查：<http://127.0.0.1:8000/health>
- 接口文档：<http://127.0.0.1:8000/docs>
- Streamlit 页面：<http://127.0.0.1:8501>

运行测试：

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

## 目录结构

```text
finance-audit/
├── app/
│   ├── main.py            # FastAPI 应用入口
│   ├── api/               # 路由
│   ├── core/              # 配置、日志、LLM 客户端封装
│   ├── db/                # SQLAlchemy 引擎与会话
│   ├── models/            # ORM 模型（阶段 2 起）
│   ├── schemas/           # Pydantic 模型
│   ├── services/          # 业务服务
│   ├── rules/             # 规则引擎
│   ├── rag/               # 制度问答
│   ├── workflow/          # 审核状态机
│   └── prompts/           # 提示词模板
├── ui/                    # Streamlit 页面
├── data/
│   ├── samples/           # 合成样例单据
│   ├── policies/          # 合成财务制度
│   └── eval/              # 标注与评测数据
├── scripts/               # 环境检查、样例生成、评测脚本
├── tests/                 # pytest 测试
├── docker-compose.yml     # 阶段 9 添加
├── requirements.txt
├── .env.example
└── README.md
```

## 数据与安全约定

- 仓库不提交任何真实密钥；`.env` 已被忽略，仅提交 `.env.example`
- 不使用真实企业财务数据，样例单据与制度文档全部合成或脱敏
- 上传文件、本地数据库、向量库、模型缓存均位于运行时目录并被忽略

## 阶段进度

- [x] 阶段 0 需求与设计定稿
- [x] 阶段 1 环境与项目骨架
- [ ] 阶段 2 文档解析层
- [ ] 阶段 3 LLM 结构化抽取
- [ ] 阶段 4 规则审核引擎
- [ ] 阶段 5 制度 RAG 问答
- [ ] 阶段 6 工作流与人工复核
- [ ] 阶段 7 Streamlit 页面与看板
- [ ] 阶段 8 评测与优化
- [ ] 阶段 9 部署与文档
