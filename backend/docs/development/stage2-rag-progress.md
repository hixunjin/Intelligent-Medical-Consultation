# 阶段二：RAG 基础设施 —— 开发进度与待办记录

> 记录时间：2026-08-24。用于跨会话/跨天恢复上下文，避免重复排查已知问题。

## 一、当前状态总览

代码层已基本写完，**但全部未经过实际运行验证**（数据库迁移未生成、镜像未构建成功、依赖未安装成功）。当前卡点是 Docker 镜像构建阶段 `pip install -r requirements.txt` 失败/耗时过长。

## 二、已完成的代码（未验证）

### 基础设施
- `docker-compose.dev.yml`：Postgres 镜像已切换为 `pgvector/pgvector:pg16`
- `app/core/config.py`：新增 DashScope / DeepSeek 相关配置项
- `requirements.txt`：新增/变更依赖（见下方"待解决问题"，版本号存疑）

### 数据模型
- `app/models/knowledge_chunk.py`：`knowledge_chunks` 表，含 `Vector(1536)` embedding 列 + `TSVECTOR` 全文检索列
- `app/models/llm_call_log.py`：`llm_call_logs` 表
- `app/models/rag_query_log.py`：`rag_query_logs` 表
- 三个表对应的 backoffice 响应 schema：`app/schemas/backoffice/{knowledge_chunk,llm_call_log,rag_query_log}.py`

### 服务层
- `app/services/common/tokenizer.py`：jieba 中文分词（供 `plainto_tsquery('simple', ...)` 使用）
- `app/services/common/chunking_service.py`：Markdown 标题感知切分 + `RecursiveCharacterTextSplitter(400/60)` 二次切分
- `app/services/common/rag_service.py`：混合检索核心（向量 cosine + 全文 tsvector，RRF 融合，可选 DashScope rerank，异步写 `rag_query_logs`）
- `app/services/common/llm_service.py`：DeepSeek 调用封装（tenacity 重试、Redis 每日 token 预算熔断、超时降级文案、写 `llm_call_logs`）
- `app/services/common/content_review.py`：输出内容审核（免责声明检测 + 越界诊断关键词检测）
- `app/services/common/prompt_loader.py` + `app/prompts/version.json`：Prompt 文件化加载（Jinja2 渲染 + 版本记录）

### 异常类型
- `app/exceptions/http_exceptions.py` 新增：`BudgetExceededError`(1007)、`LLMServiceError`(1008)、`InputTooLongError`(1009)、`ContentReviewError`(1010)

### 文档
- `docs/project-plan.md`：已将最终确定的阶段二方案合并进 3.8 / 5.4 / 5.6.6 及"开发顺序建议"章节

## 三、尚未开始的代码

- `app/schedule/jobs/knowledge_embed.py`（Celery 任务：切分→embedding→批量写入 `knowledge_chunks`，需注册进 `app/core/celery_app.py` 的 `include`）
- backoffice 路由 `POST /api/v1/backoffice/knowledge`（superadmin 权限，参考 `app/api/backoffice/v1/department.py` 的内联角色检查模式），需注册进 `app/route/router_registry.py` 的 `BACKOFFICE_ROUTES`
- `scripts/seed_knowledge.py`（种子知识库数据）
- Alembic 迁移未生成（三个新表 + `CREATE EXTENSION IF NOT EXISTS vector` 需手动补充到 `upgrade()`）

## 四、当前 Bug / 卡点

### 卡点 1：Docker 镜像构建，`pip install -r requirements.txt` 失败

**现象**：
```
=> ERROR [app stage-0 6/9] RUN --mount=type=cache,target=/root/.cache/pip pip install --upgrade pip && pip install -r requirements.txt
```
第一次跑到 77.7s 报错（具体错误内容当时未获取到完整输出）。第二次重跑卡在 180+ 秒没有输出，用户用 Ctrl+C 手动中断，所以也没看到 pip 真正打印的 `ERROR:` 堆栈。

**根因推测（未证实）**：`requirements.txt` 中以下三个版本号是本次会话在 WebFetch/WebSearch 对 `docs.langchain.com`、`pypi.org` 均被拒绝访问、搜索工具持续返回 403 的情况下，凭经验"估的"版本号，没有做最终核实：
```
langchain==1.3.16
langchain-openai==1.6.0
langchain-text-splitters==1.1.2
openai==1.109.1
```
怀疑是这几个版本号本身不存在，或者互相之间 / 与 `pydantic==2.11.3` 的依赖范围冲突，导致 pip 的依赖解析进入长时间回溯（backtracking），最终报 `ResolutionImpossible` 或 `Could not find a version that satisfies the requirement`。

**下一步排查计划**：
1. 在远程主机（`ssh liuqianwei@192.168.86.137`，项目挂载于 `/mnt/hgfs/Template`）重新执行构建命令，**这次不要中断**，让 pip 完整跑完并打印出真正的 `ERROR:` 堆栈：
   ```
   cd /mnt/hgfs/Template && sudo docker compose -f docker-compose.yml -f docker-compose.dev.yml build app 2>&1 | tee /tmp/build.log
   ```
2. 把 `/tmp/build.log` 中 `ERROR:` 之后的完整内容发回，用于定位具体是哪个包版本不存在/冲突。
3. 或者更快的路径：直接用 PyPI 官方 JSON API 核实这几个包的真实最新版本号（不依赖不稳定的 WebSearch/WebFetch）：
   ```
   curl -s https://pypi.org/pypi/langchain/json | python3 -c "import json,sys; print(sorted(json.load(sys.stdin)['releases'].keys())[-5:])"
   ```
   对 `langchain`、`langchain-openai`、`langchain-text-splitters`、`openai` 四个包分别执行，拿到真实存在的最新版本号后再改 `requirements.txt`。

### 待确认：DashScope SDK 调用方式未经核实

`rag_service.py` 中 `_embed()`/`_rerank()` 对 DashScope API 的返回结构假设（`response.output["embeddings"][0]["embedding"]`、`response.output["results"]` 含 `relevance_score`/`index`）是凭一般知识写的，**没有对照真实文档核实**（本次会话 WebFetch/WebSearch 对相关文档域名访问受限）。等镜像构建成功、拿到真实 DashScope API Key 后，务必用一次真实调用验证返回结构是否吻合，否则 `search()` 会在解析响应时直接抛异常。

## 五、恢复工作时的入口点

1. 先解决卡点 1（镜像构建/依赖版本），确认 `docker compose build` 成功
2. `alembic revision --autogenerate -m "add_rag_infrastructure"`，检查生成的迁移文件，手动在 `upgrade()` 顶部插入 `op.execute("CREATE EXTENSION IF NOT EXISTS vector")`，然后 `alembic upgrade head`
3. 跑一次 import 健康检查：`python -c "from app.route.route import create_app; app = create_app(); print('OK', len(app.routes))"`
4. 补全 `knowledge_embed.py` Celery 任务 + backoffice 上传路由 + `scripts/seed_knowledge.py`
5. 端到端验证：上传知识库 → Celery 任务成功 → `knowledge_chunks` 有数据（含 `content_tsv`）→ `rag_service.search()` 混合检索/rerank 开关对比 → `rag_query_logs` 有记录
