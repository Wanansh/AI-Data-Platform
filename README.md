# AIDataHub - AI 数据中台

一个面向 **AI 模型训练与评测** 的企业数据中台，覆盖从数据采集、清洗、知识库构建到提示词管理、评测集管理与训练数据导出的完整数据闭环。

## 🎯 核心特性

- ⚡ **一键启动** - Docker Compose 容器化部署
- 📥 **数据采集** - 文件上传 + 文件夹监控 + 定时扫描，支持多种文档格式自动解析
- 🧹 **数据清洗** - 自动去噪、敏感信息脱敏、页眉页脚去除
- 📚 **知识库管理** - 文档切片、向量化存储、版本管理与发布，基于 Qdrant 向量检索
- ✍️ **提示词管理** - 提示词版本管理、场景分类、一键激活
- 🧪 **评测集** - 项目/数据集/任务/结果/报告全流程评测框架，支持 Badcase 追踪
- 📦 **多格式导出** - 支持 ShareGPT / Alpaca / OpenAI / JSONL 训练格式
- ✏️ **自定义数据** - 手动录入高质量训练数据（Q&A 对）
- 🔐 **用户认证** - JWT 登录认证，角色权限控制

## ✨ 功能模块

### 📥 数据采集（Ingest）

- **文件上传** - 支持 PDF、DOCX、TXT、Markdown、CSV、PPTX 等多种格式
- **文件夹监控** - 自动监听目录变化，新增文件自动触发采集管道
- **定时扫描** - 可配置的定时全量扫描
- **采集管道** - 解析 → 清洗 → 切片 → 向量化 → 入库全自动
- **文件管理** - 采集列表、状态追踪、删除与重建

### 🧹 数据清洗（Data Clean）

- 自动识别并去除页眉页脚、页码
- 敏感信息脱敏（手机号、身份证、邮箱）
- 表格块保护（清洗时保留表格结构）
- 空行压缩、格式规范化

### 📚 知识库管理（Knowledge Base）

- **版本管理** - 创建、发布、回滚、归档知识库版本
- **向量存储** - 基于 Qdrant 的高性能向量检索
- **切片管理** - 自动文档切片（可配置大小与重叠）
- **BGE-M3 向量化** - 本地 Embedding（1024 维），支持中文
- **远程同步** - 支持将知识库推送到公网 Qdrant 实例

### ✍️ 提示词管理（Prompt）

- **版本控制** - 多版本提示词并存，完整变更日志
- **场景分类** - 按业务场景组织提示词
- **一键激活** - 快速切换生效版本
- **模板编辑** - 可视化编辑器，支持变量占位符

### 🧪 评测集（Eval）

- **项目管理** - 创建与管理评测项目
- **数据集版本** - 多版本数据集，支持从知识库生成
- **任务编排** - 创建评测任务，绑定提示词版本与数据集
- **结果汇聚** - 自动评分与详细评语
- **报告展示** - 得分分布、场景分析、趋势图表
- **Badcase 追踪** - 标记、分类、分析失败案例

### ✏️ 自定义数据（Custom Data）

- 手动录入训练数据（Q&A 对）
- 补充真实数据以外的高质量训练样本
- 支持场景分类标签

### 📤 训练数据导出（Export）

- **多格式支持** - ShareGPT / Alpaca / OpenAI / JSONL
- **质量筛选** - 高/中/低质量分级
- **场景过滤** - 按业务场景分类导出
- **智能去重** - 移除相似对话
- **数据预览** - 导出前查看统计与样例

## 🏗️ 技术架构

```
┌──────────────────────────────────────────────────────────────────────────┐
│                        React Frontend (SPA)                              │
│  PrimarySidebar │ KnowledgeBaseView │ IngestView │ DataCleanView        │
│  PromptView │ EvalView │ CustomDataView │ ExportView │ LoginPage        │
└──────────────────────────────┬───────────────────────────────────────────┘
                               │ REST API (JWT Auth)
┌──────────────────────────────▼───────────────────────────────────────────┐
│                           FastAPI Backend                                │
│                                                                          │
│  ┌─ Routers ─────────────────────────────────────────────────────────┐  │
│  │ ingest │ knowledge │ prompt │ eval │ export │ custom │ sync       │  │
│  │ chats │ search │ labeling │ admin │ filter │ auth               │  │
│  └───────────────────────────────────────────────────────────────────┘  │
│  ┌─ Services ────────────────────────────────────────────────────────┐  │
│  │ ingestion_pipeline │ document_parser │ document_cleaner           │  │
│  │ knowledge │ kb_version │ qdrant_sync │ embedding                  │  │
│  │ eval_dataset │ eval_task │ eval_result │ eval_report │ badcase    │  │
│  │ prompt │ training_data │ quality_scorer │ filter                  │  │
│  │ file_watcher │ scheduler │ schema_sync │ tos_service             │  │
│  └───────────────────────────────────────────────────────────────────┘  │
└───┬──────────────┬──────────────┬──────────────┬─────────────────────────┘
    │              │              │              │
┌───▼────────┐ ┌───▼──────┐ ┌────▼──────┐ ┌────▼──────────┐
│PostgreSQL  │ │ Qdrant   │ │ BGE-M3    │ │ DeepSeek/     │
│17+pgvector │ │向量数据库  │ │本地Embed  │ │ OpenAI LLM    │
└────────────┘ └──────────┘ └───────────┘ └───────────────┘
```

### 核心技术栈

| 层级 | 技术 | 说明 |
|------|------|------|
| **前端** | React 18 + TypeScript | 现代化 SPA，暗色主题 |
| | TailwindCSS 3.4 | 实用优先 CSS 框架 |
| | Vite 5 | 闪电级构建与 HMR |
| | React Router 6 | 前端路由 |
| | Axios + Lucide React | HTTP 客户端 + 图标库 |
| **后端** | FastAPI | 高性能异步 API（自动 Swagger 文档） |
| | SQLAlchemy + Pydantic | ORM + 数据验证 |
| | python-jose (JWT) | 用户认证与权限控制 |
| | uv | Python 依赖管理与运行 |
| **数据库** | PostgreSQL 17 + pgvector | 关系数据 + 向量扩展 |
| **向量库** | Qdrant | 高性能向量检索，知识库存储 |
| **Embedding** | BGE-M3 (本地) | 1024 维中文 Embedding |
| | DashScope API (云端) | 可选云端 Embedding（text-embedding-v3） |
| **LLM** | DeepSeek / OpenAI | 质量评分、数据生成、评测 |
| **存储** | 火山引擎 TOS | 素材文件云存储（可选） |
| **部署** | Docker Compose | 容器化一键部署 |
| | Nginx | 前端静态资源托管 + 反向代理 |

## 🚀 快速开始

### 方式一：Docker Compose（推荐）

```bash
# 启动所有服务（PostgreSQL + 后端 + 前端）
docker compose up -d

# 查看日志
docker compose logs -f backend

# 停止服务
docker compose down
```

访问：
- 前端: http://localhost:80（Docker）或 http://localhost:3000（开发模式）
- API 文档: http://localhost:8000/docs

### 方式二：本地开发

#### 1. 启动数据库（Docker）

```bash
# 启动 PostgreSQL + pgvector（首次自动建表）
docker compose -f docker-compose.db.yml up -d

# 如需重置数据
docker compose -f docker-compose.db.yml down -v && docker compose -f docker-compose.db.yml up -d
```

#### 2. 后端

```bash
cd backend

# 安装 uv（如未安装）
curl -LsSf https://astral.sh/uv/install.sh | sh

# 安装依赖
uv sync

# 配置环境变量
cp env.example .env
# 编辑 .env 配置 API Key

# 启动后端
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

#### 3. 前端

```bash
cd frontend
npm install
npm run dev
# 访问 http://localhost:3000
```

## 📖 使用流程

### 1️⃣ 数据采集

- 通过上传页面上传文档（PDF、DOCX、TXT 等）
- 或将文件放入监控目录（`data/ingest/`），系统自动采集
- 采集管道自动完成：解析 → 清洗 → 切片 → 向量化 → 入库

### 2️⃣ 数据清洗

- 在数据清洗页面查看已采集的文档
- 系统自动执行：页眉页脚去除、敏感信息脱敏、格式规范化
- 支持查看清洗前后对比

### 3️⃣ 知识库构建

- 在知识库管理页面创建知识库版本
- 选择数据源（采集的文档切片）
- 构建向量索引，发布到 Qdrant
- 支持版本回滚与归档

### 4️⃣ 提示词管理

- 创建提示词版本，按场景分类
- 编辑提示词内容，填写变更日志
- 一键激活生效版本

### 5️⃣ 评测集管理

- 创建评测项目与数据集版本
- 绑定提示词版本，创建评测任务
- 查看评测结果与报告
- 分析 Badcase 并持续优化

### 6️⃣ 导出训练数据

- 选择导出格式和筛选条件
- 预览数据统计和样例
- 下载 JSON 文件用于模型训练

## 📁 项目结构

```
AIDataHub/
├── backend/                    # FastAPI 后端
│   ├── app/
│   │   ├── main.py            # 应用入口（lifespan 管理）
│   │   ├── config.py          # 配置管理（Pydantic Settings）
│   │   ├── deps/              # 依赖注入
│   │   │   └── __init__.py    # 认证依赖（get_current_user / require_admin）
│   │   ├── models/            # 数据模型
│   │   │   ├── database.py    # 数据库连接（SQLAlchemy Engine）
│   │   │   ├── chat.py        # 聊天/会话/知识切片/采集文档模型
│   │   │   ├── eval.py        # 评测集/知识库版本/任务/结果/报告模型
│   │   │   ├── prompt.py      # 提示词版本模型
│   │   │   └── user.py        # 用户模型（角色权限）
│   │   ├── routers/           # API 路由
│   │   │   ├── ingest.py      # 数据采集（文件上传/采集列表/重建）
│   │   │   ├── search.py      # 全文搜索
│   │   │   ├── chats.py       # 聊天记录查询
│   │   │   ├── labeling.py    # 数据标注
│   │   │   ├── admin.py       # 后台管理（会话处理）
│   │   │   ├── export.py      # 训练数据导出
│   │   │   ├── custom.py      # 自定义数据
│   │   │   ├── prompt.py      # 提示词管理
│   │   │   ├── eval.py        # 评测集管理
│   │   │   ├── sync.py        # 知识库远程同步（Qdrant）
│   │   │   ├── filter.py      # 内容过滤
│   │   │   └── auth.py        # 用户认证（JWT）
│   │   └── services/          # 业务逻辑
│   │       ├── ingestion_pipeline.py  # 数据采集管道
│   │       ├── document_parser.py     # 文档解析（PDF/DOCX/TXT 等）
│   │       ├── document_cleaner.py    # 文档清洗（去噪/脱敏）
│   │       ├── embedding.py           # 向量化服务（BGE-M3 本地）
│   │       ├── knowledge.py           # 知识库构建与管理
│   │       ├── kb_version.py          # 知识库版本管理
│   │       ├── qdrant_sync.py         # Qdrant 向量同步
│   │       ├── prompt.py              # 提示词版本管理
│   │       ├── eval_dataset.py        # 评测数据集管理
│   │       ├── eval_task.py           # 评测任务编排
│   │       ├── eval_result.py         # 评测结果汇聚
│   │       ├── eval_report.py         # 评测报告生成
│   │       ├── badcase.py             # Badcase 追踪分析
│   │       ├── training_data.py       # 训练数据生成
│   │       ├── data_generator.py      # 数据生成器
│   │       ├── quality_scorer.py      # LLM 质量评分
│   │       ├── filter.py              # 内容过滤与脱敏
│   │       ├── file_watcher.py        # 文件夹监控
│   │       ├── scheduler.py           # 定时任务调度
│   │       ├── schema_sync.py         # 数据库 Schema 自动补丁
│   │       ├── staging_text.py        # 暂存区文本处理
│   │       ├── tos_service.py         # 火山引擎 TOS 对象存储
│   │       └── etl.py                 # ETL 数据导入
│   └── scripts/
│       ├── run_etl.py                 # ETL 执行脚本
│       ├── build_knowledge.py         # 知识库批量构建
│       ├── clean_training_data.py     # 训练数据清洗
│       ├── seed_eval_data.py          # 评测数据初始化
│       ├── migrate_db.py              # 数据库迁移
│       ├── explore_db.py              # 数据库探索
│       └── add_system_prompt_column.py # Schema 补丁
│
├── frontend/                   # React 前端
│   ├── src/
│   │   ├── App.tsx            # 应用入口（路由 + 布局）
│   │   ├── appRoutes.ts       # 路由定义
│   │   ├── appLayout.ts       # 布局样式
│   │   ├── api.ts             # Axios API 封装
│   │   ├── types.ts           # TypeScript 类型定义
│   │   ├── utils.ts           # 通用工具函数
│   │   ├── components/        # UI 组件
│   │   │   ├── PrimarySidebar.tsx    # 主侧边栏导航
│   │   │   ├── KnowledgeBaseView.tsx # 知识库管理
│   │   │   ├── IngestView.tsx        # 数据采集
│   │   │   ├── DataCleanView.tsx     # 数据清洗
│   │   │   ├── PromptView.tsx        # 提示词管理
│   │   │   ├── EvalView.tsx          # 评测集主视图
│   │   │   ├── EvalDatasetView.tsx   # 评测数据集详情
│   │   │   ├── CustomDataView.tsx    # 自定义数据
│   │   │   ├── ExportView.tsx        # 导出界面
│   │   │   ├── LabelingView.tsx      # 数据标注
│   │   │   ├── LoginPage.tsx         # 登录页
│   │   │   ├── ConfirmDialog.tsx     # 确认弹窗
│   │   │   └── Toast.tsx             # Toast 通知组件
│   │   ├── contexts/          # React Context
│   │   │   ├── AuthContext.tsx       # 认证状态管理
│   │   │   └── ToastContext.tsx      # Toast 通知上下文
│   │   └── utils/             # 工具模块
│   │       └── errorMessage.ts      # 错误信息格式化
│   └── package.json
│
├── scripts/                    # 数据处理脚本
│   ├── generate_fake_data.py  # 生成假数据（开发用）
│   ├── build_dual_rag.py      # 双通道 RAG 构建
│   ├── clean_rag_csv.py       # RAG 数据清洗
│   └── clean_script_library.py # 话术库数据清洗
│
├── docs/                       # 项目文档
│   ├── 数据库表与数据流转关系.md
│   ├── 数据清洗链路说明.md
│   ├── 聊天页面-服务端数据流转.md
│   ├── 多模态知识库技术方案-文字图片视频.md
│   ├── 多模态知识库-上篇-人工维护与即时命中.md
│   ├── 多模态知识库-下篇-离线处理与增强.md
│   ├── EXPORT_FINETUNE_ARCHITECTURE.md
│   ├── RAG出题方案-10万条数据.md
│   ├── material-architecture.md
│   ├── pgvector入门指南.md
│   ├── wechat-data-architecture.md
│   └── 面试题-7个项目实战问答.md
│
├── docker/                     # Docker 相关配置
│   └── initdb/                # 数据库初始化脚本（容器首次启动自动执行）
│       ├── 00-extensions.sql  # 启用 pgvector 扩展
│       └── 01-data.sql        # 建表 + 开发数据
│
├── docker-compose.yml          # Docker 编排（PostgreSQL + Backend + Frontend）
├── docker-compose.db.yml       # 仅数据库（本地开发用）
├── docker-compose.prod.yml     # 生产环境覆盖配置
├── AGENTS.md                   # AI Agent 开发指引
├── DEPLOY.md                   # 部署文档
└── README.md
```

## 🔧 配置说明

`.env` 文件配置项：

```bash
# ─── 数据库 ───
DATABASE_URL=postgresql://postgres:password@localhost:5432/aidatahub

# ─── Embedding 配置 ───
EMBEDDING_MODE=local                     # local / cloud
EMBEDDING_MODEL=BAAI/bge-m3              # 本地模型名（BGE-M3，1024 维）
EMBEDDING_DIM=1024                       # 模型输出维度
# 云端 Embedding（embedding_mode=cloud 时使用）
ARK_API_KEY=sk-xxx
ARK_EMBEDDING_MODEL=text-embedding-v3
ARK_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1

# ─── LLM API（质量评分、数据生成、评测） ───
DEEPSEEK_API_KEY=sk-xxx
DEEPSEEK_BASE_URL=https://api.deepseek.com/v1
OPENAI_API_KEY=sk-xxx
OPENAI_BASE_URL=https://api.openai.com/v1

# ─── Qdrant 向量数据库 ───
QDRANT_URL=http://your-server:6333
QDRANT_API_KEY=                          # Qdrant Cloud / 自部署的 API Key（可选）
QDRANT_COLLECTION=sales_knowledge        # 集合名称

# ─── 知识库构建配置 ───
CHUNK_TIME_WINDOW_SECONDS=300            # 切片时间窗口（秒）
CHUNK_MIN_MESSAGES=3                     # 最少消息数
CHUNK_MAX_MESSAGES=30                    # 最多消息数
CHUNK_MIN_CONTENT_LENGTH=80              # 切片最低字数
CHUNK_MIN_QUALITY_SCORE=0.4              # 切片最低质量分（0~1）

# ─── 数据采集配置 ───
INGEST_WATCH_DIR=../data/ingest          # 文件夹监控目录
INGEST_UPLOAD_DIR=../data/uploads        # API 上传文件存储目录
INGEST_SCAN_INTERVAL_MINUTES=60          # 定时扫描间隔（分钟）
INGEST_CHUNK_SIZE=512                    # 文档切片大小（字符数）
INGEST_CHUNK_OVERLAP=64                  # 切片重叠字符数
INGEST_ENABLE_WATCHER=true              # 是否启用文件夹监控
INGEST_ENABLE_SCHEDULER=true            # 是否启用定时任务

# ─── JWT 认证 ───
JWT_SECRET_KEY=your-secret-key
ACCESS_TOKEN_EXPIRE_MINUTES=30
REFRESH_TOKEN_EXPIRE_DAYS=7

# ─── TOS 对象存储（可选） ───
TOS_ACCESS_KEY=xxx
TOS_SECRET_KEY=xxx
TOS_BUCKET=xxx
TOS_ENDPOINT=https://tos-cn-beijing.volces.com
TOS_REGION=cn-beijing
TOS_PATH_PREFIX=                         # 路径前缀（区分 dev/prod 环境）

# ─── 微信数据路径（可选） ───
WECHAT_DB_PATH=../Msg/Msg
VOICE_FILE_PATH=../FileStorage/Voice

# ─── 服务配置 ───
APP_ENV=dev                              # dev / prod
```

## 📊 数据导出格式

### ShareGPT 格式（推荐）

用于 LLaMA-Factory、FastChat 微调：

```json
{
  "id": "abc123",
  "conversations": [
    {"from": "system", "value": "你是一位专业的业务顾问。"},
    {"from": "human", "value": "这个课程多少钱？"},
    {"from": "gpt", "value": "现在活动价4666元，包含..."}
  ],
  "category": "sales",
  "quality": "high"
}
```

### Alpaca 格式

用于 Stanford Alpaca 指令微调：

```json
{
  "instruction": "这个课程多少钱？",
  "input": "",
  "output": "现在活动价4666元，包含...",
  "category": "sales"
}
```

### OpenAI Chat 格式

用于 OpenAI Fine-tuning API：

```json
{
  "messages": [
    {"role": "system", "content": "你是一位专业的业务顾问。"},
    {"role": "user", "content": "这个课程多少钱？"},
    {"role": "assistant", "content": "现在活动价4666元..."}
  ]
}
```

## 📡 服务端口

| 服务 | 端口 | 说明 |
|------|------|------|
| 前端（开发） | 3000 | Vite dev server |
| 前端（Docker） | 80 | Nginx |
| 后端 API | 8000 | FastAPI |
| PostgreSQL | 5433 | 数据库（宿主机映射） |
| Qdrant | 6333 | 向量数据库（默认端口） |
| API 文档 | 8000/docs | Swagger UI |

## ❓ 常见问题

### Q: 如何配置 Embedding 模型？

默认使用本地 BGE-M3 模型（1024 维），首次启动会自动下载。如需使用云端 Embedding，在 `.env` 中设置 `EMBEDDING_MODE=cloud` 并配置 `ARK_API_KEY`。

### Q: Qdrant 是必须的吗？

知识库构建与版本管理功能需要 Qdrant。如果只是使用数据导出等基础功能，可以不配置 Qdrant。

### Q: 不配置 LLM API 可以使用吗？

可以。基础功能（数据采集、清洗、知识库管理）不需要 LLM。导出时的质量评分和评测功能需要配置 API Key。

### Q: 端口被占用？

```bash
docker compose down
```

### Q: 如何导入微信聊天数据？

```bash
cd backend
python scripts/run_etl.py
```

---

## 📝 许可证

MIT License

## 🙏 致谢

- [FastAPI](https://fastapi.tiangolo.com/)
- [Qdrant](https://qdrant.tech/)
- [BGE-M3](https://huggingface.co/BAAI/bge-m3)
- [pgvector](https://github.com/pgvector/pgvector)
- [uv](https://docs.astral.sh/uv/)
- [React](https://react.dev/)
- [TailwindCSS](https://tailwindcss.com/)
