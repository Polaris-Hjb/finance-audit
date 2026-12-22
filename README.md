# 企业财务单据智能审核与制度问答系统

面向企业财务共享中心场景的财务单据智能审核与制度问答系统：对发票、报销单、合同/付款申请进行解析、LLM 结构化抽取、规则审核、人工复核，并提供带引用的财务制度 RAG 问答与基础数据看板。

> 当前进度：全部阶段与界面视觉收尾已完成。项目核心功能、Streamlit 页面与看板、真实评测、Docker Compose 全栈编排、数据库迁移与文档均已完成。

## 功能范围

- 单据类型：发票、报销单、合同/付款申请
- 主流程：上传 → 解析 → 结构化抽取 → 规则审核 → 自动通过/转人工/驳回 → 人工复核 → 归档
- 财务制度问答：基于本地向量库检索，回答带引用，无依据时拒答
- 数据看板：单据状态、审核结果、人工任务、问答与耗时/Token 统计
- 明确不做：OCR/扫描件、真实发票查验、ERP 对接、登录与权限、模型微调、多租户

## 技术栈

- 后端：Python 3.11、FastAPI、Uvicorn、Pydantic v2、SQLAlchemy 2.0、Alembic
- 前端：Streamlit（自定义主题、卡片样式与中文横向条形图组件）
- 数据库：本地开发使用 SQLite；目标部署为 MySQL 8（Docker Compose）
- 向量库：Chroma（嵌入式持久化），展示层封装在 `app/rag/`
- 嵌入模型：fastembed 本地 ONNX 运行 `BAAI/bge-small-zh-v1.5`，模型缓存到 `data/models`
- LLM：OpenAI 兼容协议（支持 DeepSeek 等），统一封装在 `app/core/llm.py`；默认 Mock，可在 `.env` 切换真实模型
- 文档解析：pdfplumber、PyMuPDF、python-docx、openpyxl、pandas
- 编排：RAG 问答自研封装（Chroma 检索 + 本地嵌入 + LLM 引用回答）；LangGraph 用于单据审核工作流状态机
- 测试：pytest、httpx

## 环境要求

- Python 3.11（本机通过 `py -3.11` 调用；不替换系统默认 Python）
- Git
- Docker Desktop（全栈部署与验收使用；本地开发也可直接用 SQLite）

## 系统架构

```mermaid
flowchart LR
    U[用户浏览器] --> UI[Streamlit 页面 :8501]
    UI -->|HTTP API_BASE_URL| API[FastAPI 后端 :8000]
    API --> DB[(MySQL 8 / 本地 SQLite)]
    API --> FS[本地上传目录 data/uploads]
    API --> PARSE[文档解析<br/>PDF / DOCX / XLSX]
    API --> LLM[LLMClient<br/>Mock / DeepSeek OpenAI 兼容]
    API --> RULES[规则引擎<br/>10 条配置化审核规则]
    API --> WF[LangGraph 工作流<br/>抽取→审核→归档/复核/驳回]
    WF --> REVIEW[人工复核任务与操作日志]
    API --> RAG[制度 RAG 问答]
    RAG --> EMB[fastembed<br/>bge-small-zh-v1.5]
    RAG --> CHROMA[(Chroma 向量库 data/chroma)]
    CHROMA --- POL[data/policies 合成财务制度]
```

## 一键启动（Docker Compose 全栈）

需要本机已启动 Docker Desktop。首次使用先准备本地配置并填写 DeepSeek Key（不提交到仓库；如果不填则使用 Mock LLM 离线运行）：

```powershell
Copy-Item .env.example .env
# 编辑 .env：LLM_PROVIDER=openai_compatible、LLM_BASE_URL=https://api.deepseek.com、LLM_API_KEY=...、LLM_MODEL=deepseek-chat
```

启动全栈：

```powershell
docker compose up -d --build
docker compose ps
```

启动完成后访问：

- Streamlit 页面：<http://127.0.0.1:8501>
- 后端健康检查：<http://127.0.0.1:8000/health>
- 后端接口文档：<http://127.0.0.1:8000/docs>

编排说明：

- `mysql`：MySQL 8 服务，带健康检查与 `mysql_data` 持久化卷
- `api`：与 `ui` 共用同一应用镜像；启动时自动执行 `alembic upgrade head`，再启动 Uvicorn；等待 MySQL 健康后启动
- `ui`：启动 Streamlit，通过容器网络 `http://api:8000` 访问后端；等待 API 健康后启动
- 数据持久化：`./data/uploads`、`./data/models`、`./data/chroma` 通过 bind mount 挂载到容器；首次构建/启动如本地没有嵌入模型，会使用 `HF_ENDPOINT` 镜像下载到 `data/models`；制度向量库为空时首次问答会自动重建索引
- `.env` 中的 LLM 与端口配置会传入 `api` 容器；`.env`、本地数据库、上传文件、模型与向量库均在 `.dockerignore` / `.gitignore` 中排除

常用命令：

```powershell
docker compose logs -f api
docker compose down
docker compose down -v   # 同时清空 MySQL 数据卷和文档数据（谨慎使用）
```

## 本地开发运行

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

# 6. 构建制度向量索引（首次会把 bge-small-zh-v1.5 下载到 data/models，约 90 MB）
# 若本机无法访问 HuggingFace，可先执行：$env:HF_ENDPOINT="https://hf-mirror.com"
.\.venv\Scripts\python.exe scripts/build_policy_index.py

# 7. 启动后端
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000

# 8. 另开终端启动页面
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

## 阶段 4 规则审核接口

- `POST /api/v1/documents/{document_id}/audit`：按数据库中的规则配置审核已抽取单据，未抽取返回 409，不支持的类型返回 400
- `GET /api/v1/documents/{document_id}/audit`：查询单据最近一次审核结果
- `GET /api/v1/rules`：查询规则配置，首次调用会自动把默认 10 条规则写入 `audit_rules` 表
- `PATCH /api/v1/rules/{rule_code}`：调整 `enabled`、`severity`、`params`，后续审核使用新配置并在结果中保存快照

审核结论规则：命中任意 `error` 级别规则为 `rejected`（驳回）；否则命中 `warning` 级别规则为 `needs_manual_review`（转人工）；全部通过为 `auto_approved`（自动通过）。每次审核会把逐条规则结果和规则配置快照写入 `audit_results` 表，支持重复审核并保留历史。

| 规则 | 名称 | 适用单据 | 级别 | 默认判定 |
|---|---|---|---|---|
| R01 | 必填字段完整性 | 全部 | warning | 缺少必填字段转人工 |
| R02 | 抽取置信度检查 | 全部 | warning | 整体置信度低于 0.75 或已抽取值字段置信度低于 0.5 |
| R03 | 发票号重复检查 | 发票 | error | 同发票代码与号码在已抽取发票中重复 |
| R04 | 发票代码号码与税率合法性 | 发票 | warning | 代码 10~12 位数字、号码 8 位数字、税率在 0/1/3/5/6/9/13% 内 |
| R05 | 金额一致性检查 | 发票、报销单 | error | 不含税金额 + 税额 = 价税合计、明细合计 = 总额（容差 0.01） |
| R06 | 大小写金额一致 | 发票 | error | 解析大写金额后与小写价税合计一致（容差 0.01） |
| R07 | 日期逻辑检查 | 全部 | warning | 开票日期不晚于当天、费用日期不晚于提交日期、合同开始不晚于结束 |
| R08 | 费用标准超标检查 | 报销单 | warning | 差旅住宿每项 500 元、业务招待每项 500 元，可在 `params` 调整 |
| R09 | 供应商黑名单检查 | 发票、合同/付款申请 | error | 销售方或合同乙方命中黑名单 |
| R10 | 合同付款控制 | 合同/付款申请 | error | 本次付款、已付款或累计付款超过合同金额 |

## 阶段 5 制度 RAG 问答接口

- `POST /api/v1/rag/ask`：请求体 `{"question": "...", "top_k": 4}`；返回 `answer`、`refused`、`citations`（制度标题、章节、文件、片段序号、相似度得分、摘要）及模型/Token/耗时元数据
- `POST /api/v1/rag/reindex`：重新读取 `data/policies/*.md` 并重建 Chroma 集合；也可执行 `.\.venv\Scripts\python.exe scripts/build_policy_index.py`
- 向量库为空时首次问答会自动建库；制度目录为空返回 409，LLM 调用或输出校验失败返回 502
- 切分规则：按 Markdown 标题层级拆分章节，再按段落/句子切分为约 350 字片段，片段文本附带《制度标题》与章节路径
- 嵌入与检索：`BAAI/bge-small-zh-v1.5` 本地 ONNX 嵌入，Chroma 使用余弦距离，相似度 `score = 1 - cosine_distance`
- 两层拒答：检索最高相似度低于 `RAG_MIN_SCORE`（默认 0.35）时直接拒答且不调用 LLM；检索命中但 LLM 判定 `insufficient_evidence=true` 或没有有效引用编号时同样返回 `refused=true` 与标准拒答文案
- 可用环境变量：`POLICIES_DIR`、`EMBEDDING_CACHE_DIR`、`CHROMA_PERSIST_DIR`、`RAG_TOP_K`、`RAG_MIN_SCORE`

合成制度文档位于 `data/policies/`，共 7 份：差旅费、业务招待费、费用报销、发票管理、采购合同与付款、供应商管理与黑名单、财务审批权限。

## 阶段 6 工作流与人工复核接口

工作流主链路：`uploaded → parsed → extracted → archived / pending_review / rejected`；人工复核后 `pending_review → archived（通过）/ rejected（驳回）`。解析或抽取失败分别停在 `parse_failed`、`extraction_failed`，其中抽取失败可重新发起工作流。状态转换与操作日志集中在 `app/workflow/service.py`，自动流程由 LangGraph 编排。

- `POST /api/v1/documents/{document_id}/workflow/run`：一次执行“抽取 → 规则审核 → 分流”；自动通过直接归档，转人工创建待复核任务，驳回终止。抽取失败返回 200 且 `workflow_status=extraction_failed`；解析失败、未知单据类型、已待复核或已终态的单据返回 400/409
- `GET /api/v1/documents/{document_id}/workflow`：查询当前 `workflow_status`、`archived_at`、最新复核任务与完整操作日志时间线
- `GET /api/v1/reviews/tasks?status=pending&limit=20&offset=0`：查询人工复核任务，默认返回待复核任务，可按 `pending`/`approved`/`rejected`/`cancelled` 筛选
- `GET /api/v1/reviews/tasks/{task_id}`：任务详情，包含单据摘要、审核结论与逐条规则结果
- `POST /api/v1/reviews/tasks/{task_id}/decision`：请求体 `{"action":"approve"|"reject","reviewer":"张三","comment":"..."}`；`approve` 复核通过并归档，`reject` 复核驳回且必须填写意见；非待处理任务返回 409

补充约定：

- 上传、抽取、审核单步接口同样维护 `workflow_status` 与操作日志，与工作流编排保持一致
- 重新审核产生新结论时，旧的待复核任务会标记为 `cancelled` 并记录日志，再按新结论归档/驳回或创建新任务
- 操作日志动作包括 `upload`、`parse_succeeded`、`parse_failed`、`extract_succeeded`、`extract_failed`、`auto_approved`、`manual_review_requested`、`review_task_created`、`manual_approved`、`manual_rejected`、`review_task_cancelled`

## 阶段 7 Streamlit 页面与看板

启动后端与页面后访问 <http://127.0.0.1:8501>，侧边栏包含五个页面：

- **数据看板**：单据总数、已归档、待复核、驳回、问答次数与拒答率 KPI；单据工作流状态、审核结论分布、人工复核任务**卡片式横向条形图**（中文标签水平显示、语义配色、数值标签、零值弱化与统一卡片高度）；待处理/异常提醒、数据更新时间与刷新、LLM 抽取与 RAG 问答耗时/Token/置信度指标、规则启停与停用明细、最近单据及“查看全部单据”入口
- **单据上传**：上传 PDF/DOCX/XLSX、选择单据类型、查看解析文本与抽取结果，一键执行自动审核工作流
- **单据管理**：按工作流状态、单据类型筛选与分页；查看单据抽取字段、审核结论及规则明细、工作流日志、解析原文；对可执行单据发起工作流、对待复核单据跳转复核
- **人工复核**：按状态筛选复核任务；查看命中规则、抽取字段与解析原文；填写复核人与意见，执行“复核通过并归档”或“复核驳回”
- **制度问答**：轻量对话界面，支持示例问题、会话记录展示、引用来源、相似度与耗时/Token 指标；每个问题独立检索，支持重建制度向量索引

页面视觉与中文化说明：

- 通过 `.streamlit/config.toml` 统一主题配色、隐藏 Streamlit 部署入口与开发工具栏（`toolbarMode="minimal"`），并将上传大小限制设为 10 MB 与后端保持一致
- `ui/components.py` 提供全局样式、顶部横幅、页面标题、卡片、嵌套指标扁平化、时间信息网格、状态徽标、上传区中文提示、抽取字段中文字段映射与卡片式横向条形图组件
- 业务状态、表头、按钮、错误提示与侧边栏状态均使用中文，`openai_compatible`、`ok` 等枚举值显示为“OpenAI 兼容”“正常”；`API`、`LLM`、`Token`、`LangGraph`、`RAG`、`PDF/DOCX/XLSX` 等通用技术术语保留英文
- 抽取结果默认展示中文字段表，原始英文 JSON 放入折叠区；接口 422 校验错误转换为中文提示
- 看板审核结论分布按每张单据最新一次审核结果统计，避免重新审核导致重复计数

为页面新增的后端能力：

- `GET /api/v1/documents`：单据摘要分页列表，支持 `workflow_status`、`doc_type` 筛选与 `limit`/`offset` 分页
- `GET /api/v1/dashboard/summary`：看板聚合统计接口
- RAG 问答接口新增问答日志落库（`qa_logs` 表，迁移 `0005`），用于看板统计问答次数、拒答率、Token 与平均耗时
- 页面通过 `API_BASE_URL` 环境变量连接后端，默认 `http://127.0.0.1:8000`

## 阶段 8 评测与优化

评测资产：

- 抽取与规则标注：`data/eval/extraction_cases.json`（7 份合成样例：6 份可解析单据 + 1 份扫描件）
- RAG 问答标注：`data/eval/rag_cases.json`（22 题：16 题可回答 + 6 题无依据）
- 评测指标实现：`app/evaluation/metrics.py`
- 评测脚本：`scripts/evaluate.py`
- 评测报告：[data/eval/report.md](data/eval/report.md)、`data/eval/report.json`

运行评测：

```powershell
.\.venv\Scripts\python.exe scripts/evaluate.py
.\.venv\Scripts\python.exe scripts/evaluate.py --only extraction
.\.venv\Scripts\python.exe scripts/evaluate.py --only rag
```

最近一次真实评测结果（`deepseek-chat`，温度 0，固定规则日期基准 `2026-12-21`）：

| 评测项 | 结果 |
|---|---|
| 样例解析准确率 | 7/7（100%） |
| LLM 字段抽取成功率 | 6/6（100%） |
| 标注字段级准确率 | 78/78（100%） |
| 审核结论准确率 | 6/6（100%） |
| 命中规则集合完全一致 | 6/6（100%） |
| RAG 用例综合正确率 | 22/22（100%） |
| RAG 引用来源命中率 / 关键事实命中率 | 100% / 100% |
| 无依据问题拒答率 / 误拒答率 | 100% / 0% |
| 抽取平均耗时 / 平均尝试 | 1085.17 ms / 1.0 次 |
| RAG 平均耗时 / 相似度分布 | 638.18 ms；可回答最低 0.6036，无依据最高 0.5394 |

评测结论与优化说明：

- 抽取、规则和 RAG 评测在合成样例上全部通过，未发现需要修改提示词或规则阈值的错误案例。
- RAG 当前保持 `RAG_MIN_SCORE=0.35` 的召回优先阈值，并叠加 LLM“证据不足”判断两层拒答；评测集上可回答与无依据问题分数存在间隔，若将阈值提高到 0.55 可减少无依据问题的无效 LLM 调用，但当前样本有限，保留 0.35 并在 `.env` 中保持阈值可配置。
- 评测样例与制度均为合成数据，当前抽取评测为开发/回归集而非独立留出集，指标用于验证链路与回归对比，不能等同于真实业务泛化能力；详细局限见评测报告。

## 目录结构

```text
finance-audit/
├── app/
│   ├── main.py            # FastAPI 应用入口
│   ├── api/               # 路由（健康检查、单据列表上传查询抽取审核、规则配置、RAG 问答、工作流复核、看板）
│   ├── core/              # 配置、日志、LLM 客户端封装（Mock / OpenAI 兼容）、JSON 解析工具
│   ├── db/                # SQLAlchemy 引擎与会话
│   ├── models/            # ORM 模型（Document、AuditRule、AuditResult、ManualReviewTask、WorkflowLog、QaLog）
│   ├── schemas/           # Pydantic 模型（单据、抽取字段、审核结果、规则配置、RAG 问答、工作流与复核）
│   ├── services/          # 业务服务（文件存储、解析、单据入库、LLM 抽取、审核、看板统计）
│   ├── rules/             # 规则引擎（默认配置、10 条规则检查、中文大写金额解析）
│   ├── rag/               # 制度问答（切分、本地嵌入、Chroma 向量库、问答服务）
│   ├── workflow/          # LangGraph 审核工作流、状态转换、操作日志与人工复核服务
│   ├── evaluation/        # 阶段 8 评测指标（字段对比、RAG 评测汇总）
│   └── prompts/           # 提示词模板（结构化抽取、制度问答）
├── migrations/            # Alembic 迁移脚本
├── ui/                    # Streamlit 页面（app.py 入口、api_client、components 样式与组件、views/ 五个页面）
├── .streamlit/config.toml # Streamlit 主题、隐藏部署入口、上传大小限制与统计采集配置
├── data/
│   ├── samples/           # 合成样例单据
│   ├── policies/          # 合成财务制度 Markdown 文档
│   ├── models/            # 嵌入模型缓存（被忽略）
│   ├── chroma/            # Chroma 向量库（被忽略）
│   └── eval/              # 标注数据集与评测报告（extraction_cases/rag_cases/report）
├── scripts/               # 环境检查、样例生成、制度索引构建、评测脚本
├── tests/                 # pytest 测试
├── Dockerfile             # 后端与 Streamlit 共用应用镜像
├── .dockerignore          # 构建上下文排除项（密钥、缓存、运行时数据）
├── docker-compose.yml     # 全栈编排（MySQL + FastAPI + Streamlit）
├── alembic.ini
├── requirements.txt
├── .env.example
└── README.md
```

## 数据与安全约定

- 仓库不提交任何真实密钥；`.env` 已被忽略，仅提交 `.env.example`
- 不使用真实企业财务数据，样例单据与制度文档全部合成或脱敏
- 上传文件、本地数据库、向量库、模型缓存均位于运行时目录并被忽略

## 已知限制

- 当前面向企业财务共享中心场景，仅使用合成单据与合成制度，不代表真实生产业务数据分布
- 不做 OCR，扫描件 PDF 会被识别并标记为 `parse_failed`，不会自动识别图片文字
- 不做真实发票查验、ERP 对接、登录与权限、多租户和计费；如需公网部署，需额外增加访问控制、限流与独立 API Key 预算限制
- 制度问答为单轮检索问答并带引用/拒答，不是多轮对话助手，也不是全文搜索引擎
- 评测基于小规模合成开发集，指标用于回归验证与效果展示，不等同于真实业务泛化能力证明
- Streamlit 部分框架内置控件文案无法通过配置完全中文化；项目已隐藏部署入口/开发工具栏并替换上传组件与关键交互提示，极少数组件内部提示仍可能受 Streamlit 版本影响

## 阶段进度

- [x] 阶段 0 需求与设计定稿
- [x] 阶段 1 环境与项目骨架
- [x] 阶段 2 文档解析层
- [x] 阶段 3 LLM 结构化抽取
- [x] 阶段 4 规则审核引擎
- [x] 阶段 5 制度 RAG 问答
- [x] 阶段 6 工作流与人工复核
- [x] 阶段 7 Streamlit 页面与看板
- [x] 阶段 8 评测与优化
- [x] 阶段 9 部署与文档
