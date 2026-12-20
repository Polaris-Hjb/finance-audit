# 企业财务单据智能审核与制度问答系统

面向企业财务共享中心场景的求职作品集项目：对发票、报销单、合同/付款申请进行解析、LLM 结构化抽取、规则审核、人工复核，并提供带引用的财务制度 RAG 问答与基础数据看板。

> 当前进度：阶段 3（LLM 结构化抽取）。支持 PDF、DOCX、XLSX 单据上传解析与 DeepSeek 字段抽取，后续阶段将接入规则审核、制度问答与工作流。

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
- LLM：OpenAI 兼容协议（支持 DeepSeek 等），统一封装在 `app/core/llm.py`；默认 Mock，可在 `.env` 切换真实模型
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

# 4. 初始化/升级数据库（SQLite 开发库）
.\.venv\Scripts\python.exe -m alembic upgrade head

# 5. 生成合成样例单据到 data/samples（可选）
.\.venv\Scripts\python.exe scripts/generate_samples.py

# 6. 启动后端
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000

# 7. 另开终端启动页面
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

## 阶段 2 文档解析接口

- `POST /api/v1/documents/upload`：multipart 上传，字段 `file` 必填（`.pdf` / `.docx` / `.xlsx`，默认上限 10 MB），可选表单字段 `doc_type`（`invoice` / `expense_report` / `contract_payment` / `unknown`；不传时按文件名关键词推断）
- `GET /api/v1/documents/{document_id}`：查询单据及解析结果
- 解析成功状态为 `parsed`；扫描件 PDF 等无有效文本的文件会保留记录并标记为 `parse_failed`

使用 Docker Compose 验证 MySQL 8 方言（先启动 Docker Desktop）：

```powershell
docker compose up -d mysql
# 仅对当前终端临时切换数据库，不修改 .env
$env:DATABASE_URL="mysql+pymysql://finance_app:change_me_local_only@127.0.0.1:3306/finance_audit?charset=utf8mb4"
.\.venv\Scripts\python.exe -m alembic upgrade head
```

验证完成后关闭或重开终端即可恢复 `.env` 中的 SQLite 配置；不需要 MySQL 时执行 `docker compose down`（数据卷保留，加 `-v` 会删除数据）。

## 阶段 3 LLM 结构化抽取接口

- `POST /api/v1/documents/{document_id}/extract`：对已解析单据执行结构化字段抽取，支持 `invoice`、`expense_report`、`contract_payment` 三种类型
- 单据未成功解析返回 409；单据类型不支持返回 400；LLM 调用或输出校验失败返回 502，并在单据记录中保留 `extraction_status=failed` 与错误信息
- 抽取结果写入单据记录：`extraction_status`（`succeeded` / `failed`）、`extracted_fields`、`extraction_confidence`、`extraction_error`、`extraction_meta`（模型、尝试次数、Token、耗时、缺失字段、字段置信度与说明）
- 使用 JSON Object 模式并经过 Pydantic 字段模型校验：金额/数量转 Decimal、日期统一为 ISO 格式、税率统一为百分比字符串；校验失败会带上错误提示重试 1 次；网络异常、限流与 5xx 按 `LLM_MAX_RETRIES` 自动重试

接入真实模型（以 DeepSeek 为例，编辑本地 `.env`，密钥不要提交到仓库）：

```dotenv
LLM_PROVIDER=openai_compatible
LLM_BASE_URL=https://api.deepseek.com
LLM_API_KEY=sk-你的密钥
LLM_MODEL=deepseek-chat
```

`LLM_PROVIDER=mock` 时仍可离线跑通抽取链路，但只返回空字段与 0 置信度；要获得真实抽取结果需配置 `openai_compatible` 模型。

## 目录结构

```text
finance-audit/
├── app/
│   ├── main.py            # FastAPI 应用入口
│   ├── api/               # 路由（健康检查、单据上传查询与抽取）
│   ├── core/              # 配置、日志、LLM 客户端封装（Mock / OpenAI 兼容）
│   ├── db/                # SQLAlchemy 引擎与会话
│   ├── models/            # ORM 模型（Document）
│   ├── schemas/           # Pydantic 模型（单据响应、抽取字段校验）
│   ├── services/          # 业务服务（文件存储、文档解析、单据入库、LLM 抽取）
│   ├── rules/             # 规则引擎（阶段 4）
│   ├── rag/               # 制度问答（阶段 5）
│   ├── workflow/          # 审核状态机（阶段 6）
│   └── prompts/           # 提示词模板（结构化抽取等）
├── migrations/            # Alembic 迁移脚本
├── ui/                    # Streamlit 页面
├── data/
│   ├── samples/           # 合成样例单据
│   ├── policies/          # 合成财务制度
│   └── eval/              # 标注与评测数据
├── scripts/               # 环境检查、样例生成、评测脚本
├── tests/                 # pytest 测试
├── docker-compose.yml     # MySQL 8（阶段 9 扩展为全栈编排）
├── alembic.ini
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
- [x] 阶段 2 文档解析层
- [x] 阶段 3 LLM 结构化抽取
- [ ] 阶段 4 规则审核引擎
- [ ] 阶段 5 制度 RAG 问答
- [ ] 阶段 6 工作流与人工复核
- [ ] 阶段 7 Streamlit 页面与看板
- [ ] 阶段 8 评测与优化
- [ ] 阶段 9 部署与文档
