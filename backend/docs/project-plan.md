# 医疗预约诊疗系统 - 项目开发规划书

## 一、项目概述

基于本 FastAPI 脚手架开发的医疗预约诊疗系统，覆盖"预约挂号 → 医生接诊开处方 → 药房发药 → 收费结算 → 患者查记录"完整业务闭环，并接入两个 AI Agent（预约分诊、报告解读）与 RAG 检索能力，作为脚手架 + AI 编程的示范项目。

**定位**：求职/演示项目，使用虚构测试数据，不接入真实患者数据和医保接口。所有 AI 输出均需标注"仅供参考，以医生诊断为准"。

**技术栈**：复用脚手架现有能力，不引入新的重型组件——

- FastAPI + PostgreSQL（SQLAlchemy 异步）+ Alembic
- Redis：会话上下文缓存、Celery broker
- Celery：耗时任务异步化（AI 解读、通知、知识库导入）
- pgvector（Postgres 扩展）：RAG 向量检索，不引入独立向量库
- **LangChain**：Agent 编排框架（会话管理、Function Calling、Prompt 模板）
- **DeepSeek**：LLM 推理（deepseek-chat，支持 Function Calling）
- **阿里 DashScope**：文本向量化（text-embedding-v3，1536 维）

---

## 二、角色与权限设计

复用脚手架已有的双 Token 体系，不新增鉴权机制：

| 角色 | 对应模型 | 走哪套 API | 说明 |
|---|---|---|---|
| 患者 | `User`（已有） | client 端 | 挂号、查记录、和分诊 Agent 对话 |
| 医生 | `Admin`，`role="doctor"` | backoffice 端 | 接诊、开处方 |
| 药师 | `Admin`，`role="pharmacist"` | backoffice 端 | 发药 |
| 收费员 | `Admin`，`role="cashier"` | backoffice 端 | 收费结算 |
| 检验科 | `Admin`，`role="lab"` | backoffice 端 | 上传报告 |
| 超级管理员 | `Admin`，`role="superadmin"` | backoffice 端 | 基础数据维护 |

`Admin.role` 字段已存在（[app/models/admin.py](../app/models/admin.py)），无需改表结构，靠角色值区分权限即可，权限校验在 `get_current_admin` 之后按 `role` 做二次判断。

---

## 三、数据库表设计

以下均继承 `BaseModel`（[app/models/base.py](../app/models/base.py)），自动带 `created_at` / `updated_at`（`TIMESTAMPTZ`），字段命名统一用下划线。

### 3.1 基础字典表

```python
departments                 科室字典
  id: Integer, primary_key=True, autoincrement=True
  name: String(100), unique=True, nullable=False, index=True
  description: Text, nullable=True
  # 继承 BaseModel: created_at, updated_at

doctors                      医生字典
  id: Integer, primary_key=True, autoincrement=True
  admin_id: Integer, ForeignKey('admins.id'), unique=True, nullable=False, index=True
  department_id: Integer, ForeignKey('departments.id'), nullable=False, index=True
  title: String(50), nullable=True        # 职称：主任医师、副主任医师等
  introduction: Text, nullable=True       # 个人介绍、擅长方向
  # 继承 BaseModel: created_at, updated_at
```

### 3.2 预约挂号

```python
appointments                预约记录
  id: Integer, primary_key=True, autoincrement=True
  patient_id: Integer, ForeignKey('users.id'), nullable=False, index=True
  doctor_id: Integer, ForeignKey('doctors.id'), nullable=False, index=True
  department_id: Integer, ForeignKey('departments.id'), nullable=False, index=True
  appointment_time: TIMESTAMP(timezone=True), nullable=False, index=True
  status: String(20), nullable=False, default='pending', index=True
    # pending: 待确认, confirmed: 已确认, completed: 已完成, cancelled: 已取消
  # 继承 BaseModel: created_at, updated_at
```

### 3.3 接诊与处方

```python
medical_records              电子病历
  id: Integer, primary_key=True, autoincrement=True
  appointment_id: Integer, ForeignKey('appointments.id'), nullable=False, index=True
  patient_id: Integer, ForeignKey('users.id'), nullable=False, index=True
  doctor_id: Integer, ForeignKey('doctors.id'), nullable=False, index=True
  diagnosis: String(500), nullable=False  # 诊断结果
  content: Text, nullable=True            # 病历详细内容
  # 继承 BaseModel: created_at, updated_at

prescriptions                处方
  id: Integer, primary_key=True, autoincrement=True
  appointment_id: Integer, ForeignKey('appointments.id'), nullable=False, index=True
  doctor_id: Integer, ForeignKey('doctors.id'), nullable=False, index=True
  status: String(20), nullable=False, default='pending', index=True
    # pending: 待发药, dispensed: 已发药
  # 继承 BaseModel: created_at, updated_at

prescription_items           处方明细
  id: Integer, primary_key=True, autoincrement=True
  prescription_id: Integer, ForeignKey('prescriptions.id'), nullable=False, index=True
  drug_name: String(200), nullable=False
  dosage: String(100), nullable=False     # 用法用量
  quantity: Integer, nullable=False       # 数量
  # 继承 BaseModel: created_at, updated_at
```

### 3.4 药房发药

```python
dispense_records             发药记录
  id: Integer, primary_key=True, autoincrement=True
  prescription_id: Integer, ForeignKey('prescriptions.id'), nullable=False, index=True
  pharmacist_id: Integer, ForeignKey('admins.id'), nullable=False, index=True
  dispensed_at: TIMESTAMP(timezone=True), nullable=False
  status: String(20), nullable=False, default='dispensed'
  # 继承 BaseModel: created_at, updated_at
```

### 3.5 收费结算

```python
bills                        账单
  id: Integer, primary_key=True, autoincrement=True
  patient_id: Integer, ForeignKey('users.id'), nullable=False, index=True
  appointment_id: Integer, ForeignKey('appointments.id'), nullable=False, index=True
  amount: DECIMAL(10, 2), nullable=False  # 金额，精确到分
  status: String(20), nullable=False, default='unpaid', index=True
    # unpaid: 未支付, paid: 已支付
  paid_at: TIMESTAMP(timezone=True), nullable=True
  # 继承 BaseModel: created_at, updated_at
```

### 3.6 检查检验报告（含 AI 解读字段）

```python
reports                      检查检验报告
  id: Integer, primary_key=True, autoincrement=True
  patient_id: Integer, ForeignKey('users.id'), nullable=False, index=True
  appointment_id: Integer, ForeignKey('appointments.id'), nullable=True, index=True
  type: String(50), nullable=False        # 报告类型：血常规、尿常规、X光等
  content: JSON, nullable=False           # 报告内容（结构化 JSON 或纯文本）
  ai_interpretation: Text, nullable=True  # AI 解读结果
  interpretation_status: String(20), nullable=False, default='pending', index=True
    # pending: 待解读, completed: 已完成, failed: 解读失败
  interpretation_at: TIMESTAMP(timezone=True), nullable=True
  referenced_chunks: JSON, nullable=True  # 引用的 knowledge_chunks.id 列表（可追溯性）
  # 继承 BaseModel: created_at, updated_at
```

### 3.7 预约分诊 Agent（属于多轮对话）

```python
triage_sessions              分诊会话
  id: Integer, primary_key=True, autoincrement=True
  patient_id: Integer, ForeignKey('users.id'), nullable=False, index=True
  status: String(20), nullable=False, default='active', index=True
    # active: 进行中, closed: 已结束
  duration_seconds: Integer, nullable=True    # 会话时长（秒）
  turn_count: Integer, nullable=True          # 对话轮次
  recommended_department_id: Integer, ForeignKey('departments.id'), nullable=True
  recommended_doctor_id: Integer, ForeignKey('doctors.id'), nullable=True
  # 继承 BaseModel: created_at, updated_at

triage_messages              分诊对话记录（Celery 异步落库）
  id: Integer, primary_key=True, autoincrement=True
  session_id: Integer, ForeignKey('triage_sessions.id'), nullable=False, index=True
  role: String(20), nullable=False  # user: 患者, assistant: Agent
  content: Text, nullable=False
  # 继承 BaseModel: created_at, updated_at
```

### 3.8 RAG 知识库

```python
knowledge_chunks             知识片段
  id: Integer, primary_key=True, autoincrement=True
  source: String(500), nullable=False     # 来源文档路径或标题
  content: Text, nullable=False           # 知识片段文本内容
  embedding: Vector(1536), nullable=False # 向量 embedding（需启用 pgvector 扩展）
    # 1536 是阿里 DashScope text-embedding-v3 的输出维度
  metadata: JSON, nullable=True           # source_type(分诊指引/医学参考资料)、section_title(切分时保留的标题路径) 等
  content_tsv: TSVECTOR, nullable=True    # 全文检索列，混合检索用（GIN 索引）
  # 继承 BaseModel: created_at, updated_at
```

**切分策略（Chunking）**：结构感知切分 + 二次切分，避免机构规则（如"胸痛患者优先心内科"）被硬切断：
- 第一步：`LangChain MarkdownHeaderTextSplitter` 按标题层级切分知识文档，保留标题路径
- 第二步：超长段落用 `RecursiveCharacterTextSplitter(chunk_size=400, chunk_overlap=60)` 二次切分（中文场景，字符数近似字数）
- 每个 chunk 落库时打上 `metadata`：`source_type`（分诊指引/医学参考资料）、`section_title`（标题路径）、`source`（原文档标题/路径）

**检索策略（Retrieval）**：`rag_service.search(query, top_k=5, source_type=None, rerank=False)`
- **混合检索**：向量分支（pgvector cosine 距离）+ 全文分支（Postgres `plainto_tsquery` 对 `content_tsv`），双路候选按 **RRF（Reciprocal Rank Fusion）** 融合排序 —— 不引入独立向量库（如 Milvus/Elasticsearch），复用 Postgres 原生能力，降低架构复杂度
- **Rerank（可选，当前生产链路关闭）**：`rerank=True` 时可调用 DashScope `gte-rerank` 对融合后的候选池重排。当前离线评测显示其未提升召回率，MRR 和 nDCG 反而下降，并增加约 200ms 延迟，因此分诊、报告解读和报告追问均使用混合检索 + RRF；公共实现和评测能力保留，待知识库扩大后重新评估
- **top-k 选择靠评估驱动**：不拍脑袋定死默认值，而是通过 `scripts/eval_agents.py` 的 RAG hit-rate 测试集（问题→期望知识片段）反复跑评估来确定，先给出默认值（`top_k=5`/`top_k=3`）跑通功能，评估后如需调整记录在 `docs/rag-tuning-log.md`

### 3.9 AI 应用工程化相关表（可选）

```python
llm_call_logs                LLM 调用日志（用于成本监控和可观测性）
  id: Integer, primary_key=True, autoincrement=True
  agent_type: String(50), nullable=False  # triage / report_interpret
  prompt_hash: String(64), nullable=True  # prompt 内容的 hash（用于缓存判断）
  input_tokens: Integer, nullable=False
  output_tokens: Integer, nullable=False
  latency_ms: Integer, nullable=False     # 延迟（毫秒）
  status: String(20), nullable=False      # success / error / timeout
  error_message: Text, nullable=True
  # 继承 BaseModel: created_at, updated_at

rag_query_logs               RAG 检索日志（用于检索质量监控）
  id: Integer, primary_key=True, autoincrement=True
  query: Text, nullable=False
  top_k: Integer, nullable=False
  result_ids: JSON, nullable=False        # 返回的 knowledge_chunks.id 列表
  latency_ms: Integer, nullable=False
  # 继承 BaseModel: created_at, updated_at
```

---

## 四、API 接口设计

路由注册方式沿用 [app/route/router_registry.py](../app/route/router_registry.py) 的 `RouteConfig` 模式，新增模块只需在 `CLIENT_ROUTES` / `BACKOFFICE_ROUTES` 里各加一行。

### 4.1 Client 端（患者）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/departments` | 科室列表 |
| GET | `/api/v1/doctors` | 医生列表/详情 |
| POST | `/api/v1/appointments` | 发起预约 |
| GET | `/api/v1/appointments` | 我的预约列表 |
| DELETE | `/api/v1/appointments/{id}` | 取消预约 |
| GET | `/api/v1/medical-records` | 我的病历 |
| GET | `/api/v1/reports` | 我的报告（含 AI 解读） |
| GET | `/api/v1/bills` | 我的账单 |
| POST | `/api/v1/bills/{id}/pay` | 在线支付（模拟） |
| POST | `/api/v1/triage/chat` | 分诊 Agent 对话（同步，多轮） |

### 4.2 Backoffice 端（医护/管理）

| 方法 | 路径 | 角色 | 说明 |
|---|---|---|---|
| GET | `/api/v1/backoffice/appointments` | doctor | 待接诊列表 |
| POST | `/api/v1/backoffice/medical-records` | doctor | 录入病历 |
| POST | `/api/v1/backoffice/prescriptions` | doctor | 开处方 |
| GET | `/api/v1/backoffice/prescriptions` | pharmacist | 待发药列表 |
| POST | `/api/v1/backoffice/prescriptions/{id}/dispense` | pharmacist | 发药 |
| POST | `/api/v1/backoffice/bills/{id}/settle` | cashier | 收费结算 |
| POST | `/api/v1/backoffice/reports` | lab | 上传报告（触发 Celery 异步 AI 解读） |
| POST | `/api/v1/backoffice/knowledge` | superadmin | 上传知识库文档（触发 Celery 异步 embedding） |

---

## 五、两个 Agent 的技术方案

### 5.1 预约分诊 Agent —— 对话型 Agent

**Agent 类型**：多轮对话型，患者和 Agent 实时交互，Agent 根据对话内容逐步引导，最终推荐科室和医生。

**交互流程示例**：
```
患者：我最近总是头晕，还有点胸闷
Agent：请问头晕是持续的还是间歇性的？大概持续多久了？
患者：间歇性的，最近一周比较频繁
Agent：[调用 function: search_knowledge("头晕 胸闷 间歇性")]
      [调用 function: get_departments()]
      根据您的症状，建议挂心血管内科或神经内科。请问您最近有没有高血压或心脏病史？
患者：没有，但是最近工作压力比较大
Agent：[调用 function: get_doctors(department_id=心血管内科)]
      考虑到您的情况，建议优先挂心血管内科做个心电图和血压监测。
      我们有以下医生可选：
      - 张医生（主任医师，擅长高血压、冠心病）
      - 李医生（副主任医师，擅长心律失常）
```

**技术实现细节**：

- **调用方式**：同步调用 LLM（可选流式输出），患者要的是即时对话体验，不走 Celery
- **会话上下文管理**：
  - 当轮对话状态存 Redis（TTL 30分钟），自己管理消息列表结构（`[{"role": ..., "content": ...}, ...]`），不借助 LangChain 的 `ConversationBufferMemory`
  - 只保留最近 N 轮消息（如 6-8 条），避免多轮之后 prompt 无限增长、拖累 `MAX_INPUT_LENGTH` 校验和 token 成本
  - 对话历史通过 Celery 异步写入 `triage_messages` 表（不阻塞响应，用于审计和后续分析）
- **Function Calling（工具调用）**：
  - 自己定义工具的 JSON Schema（DeepSeek 是 OpenAI 兼容接口，`tools` 参数格式与 OpenAI Function Calling 一致），不借助 LangChain 的 `@tool` 装饰器：
    
    三个工具
    - `get_departments()` — 获取所有科室列表
    - `get_doctors(department_id)` — 获取指定科室的医生列表（含职称、擅长方向）
    - `search_knowledge(query)` — 检索分诊指引知识库（可选，如果包装成 function）



  - 自建的轻量 function-calling 循环：调用 `llm_service.call()` 拿到 `tool_calls`，代码里手动执行对应工具函数、把结果拼回 messages，再调一次 `llm_service.call()` 拿最终回复（详见 5.1 末尾"不使用 LangChain 的 Agent 编排层"说明）
  
  - **关键约束**：Agent 必须通过 function calling 查询真实的 `departments` / `doctors` 表数据再推荐，**禁止凭训练数据编造科室或医生名称**——这是防止幻觉的核心机制
- **RAG 融入方式**：
  - **触发时机**：每轮对话前，用患者最新输入（症状描述）作为查询词
  - **检索方式**：开发者代码固定执行 `rag_service.search(query, top_k=3)`，通过 DashScope Embedding API 将查询转向量，pgvector 相似度检索"本院分诊指引"知识片段
  - **结果注入**：将检索到的 top-3 片段拼装到 system prompt 中，让模型的推荐依据医院自己的分诊规则，而非通用医学常识
  - 例如：某医院规定"胸痛患者优先心内科，排除心脏问题后转呼吸科"，这类机构特有规则通过 RAG 注入
- **不使用 LangChain 的 Agent 编排层（`AgentExecutor`/`ConversationBufferMemory`）**：

  本项目不使用 LangChain `AgentExecutor` 作为核心编排层。分诊场景的执行流程较为固定，并且涉及医疗安全约束，因此采用代码驱动的轻量工作流编排：程序固定执行会话加载、RAG 检索、真实科室查询、Prompt 构造、LLM 生成、内容审核和科室匹配。所有模型请求统一经过 `llm_service`，集中处理 Token 预算、调用日志、超时、重试和降级。

  当前版本未实现模型自主 Function Calling。对于知识检索和科室查询等必经步骤，由程序强制执行比交给模型自主选择更稳定、可控，也能减少重复工具调用和额外 Token 消耗。后续只有在工具数量和任务分支明显增加时，才考虑基于 DeepSeek `tools/tool_calls` 实现自建工具调用循环，或引入 LangGraph 等状态图编排方案。

  LangChain 目前仅用于知识文档切分，不参与 Agent 的核心执行流程。因此对外应描述为“DeepSeek + 自定义工作流编排 + RAG”，而不是“LangChain Agent”或“DeepSeek Function Calling Agent”。

### 5.2 报告解读 Agent —— 任务型 Agent

**Agent 类型**：单次生成型，检验科提交报告后异步触发，不涉及患者交互，患者打开报告时直接看到预先生成好的解读文本。

**输入输出示例**：
```
输入（reports.content）：
{
  "report_type": "血常规",
  "items": [
    {"name": "白细胞计数", "value": 12.5, "unit": "10^9/L", "reference": "3.5-9.5"},
    {"name": "血红蛋白", "value": 110, "unit": "g/L", "reference": "115-150"},
    {"name": "血小板计数", "value": 180, "unit": "10^9/L", "reference": "125-350"}
  ]
}

输出（reports.ai_interpretation）：
根据您的血常规报告，发现以下异常项：
1. 白细胞计数偏高（12.5，参考范围 3.5-9.5）：可能提示感染、炎症或应激反应
2. 血红蛋白偏低（110，参考范围 115-150）：提示轻度贫血

建议：请携带报告咨询医生，进一步明确诊断。

【参考资料】本解读参考了《临床血液学检验标准》相关章节。

⚠️ 仅供参考，以医生诊断为准。
```

**技术实现细节**：

- **调用方式**：检验科通过 `POST /backoffice/reports` 提交报告后，触发 Celery 任务 `report_interpret.delay(report_id)` 异步调用 LLM 生成解读，不等患者点开才现算（避免并发压力和等待时间）
- **幂等性**：任务开始时先查 `interpretation_status`，已经是 `completed` 直接返回，避免 Celery 重试或重复触发导致同一份报告调两次 LLM（多花钱、`referenced_chunks` 也可能不一致）
- **重试策略**：`llm_service.call()` 内部已用 tenacity 做 3 次指数退避重试，Celery 任务层**不再**对 `LLMServiceError` 做外层重试（否则变成 3×3=9 次调用才彻底失败），捕获后直接标记 `failed`
- **落库**：写回 `reports.ai_interpretation`，`interpretation_status` 从 `pending` 置为 `completed`，`interpretation_at` 记录完成时间
- **通知**：解读完成后复用脚手架现有邮件能力（`app/services/common/email.py`），推送"报告已解读"通知给患者
- **RAG 融入方式**：
  - **触发时机**：Celery 任务开始时，从报告内容中提取关键检验项名称（如"白细胞计数""血红蛋白"）作为查询词
  - **检索方式**：开发者代码固定执行 `rag_service.search(query, top_k=5)`，通过 DashScope Embedding API 转向量，pgvector 检索"医学参考资料"知识片段（如检验项的临床意义、常见病因）
  - **结果注入**：将检索到的 top-5 片段拼装到 prompt 中，作为解读的权威依据，让生成的解读内容可追溯、有据可查
  - **可追溯性实现**：在 `reports` 表增加 `referenced_chunks` 字段（JSON 类型），存储本次解读引用的 `knowledge_chunks.id` 列表，方便后续审计
- **强制要求**：
  - 解读内容末尾必须带 "⚠️ 仅供参考，以医生诊断为准" 提示（写死在 prompt 模板里）
  - 禁止输出"您患有XX病""建议服用XX药"等越界诊断或用药建议，只能描述"可能提示XX""建议咨询医生"

### 5.3 两个 Agent 的对比

| 维度 | 预约分诊 Agent | 报告解读 Agent |
|---|---|---|
| **Agent 类型** | 对话型（多轮交互） | 任务型（单次生成） |
| **用户感知** | 实时聊天，像咨询导医 | 打开报告直接看结果，无交互 |
| **调用方式** | 同步 API 调用 | Celery 异步任务 |
| **会话管理** | 需要（Redis 存上下文） | 不需要（无会话概念） |
| **Function Calling** | ✅ 有（查 departments/doctors 表） | ❌ 无（固定流程生成） |
| **RAG 使用方式** | 每轮对话前固定检索分诊指引 | 任务开始时固定检索医学资料 |
| **结果形式** | 对话回复（可流式输出） | 静态文本写入数据库 |
| **适用场景** | 患者不知道挂什么科，需要引导 | 检验报告已出，提前生成解读 |
| **是否工具型 Agent** | ✅ 是（LLM 自主调用查询函数） | ❌ 不是（开发者代码固定流程） |


### 5.4 新增服务模块建议

```
app/services/common/chunking_service.py -- 结构感知切分（MarkdownHeaderTextSplitter + RecursiveCharacterTextSplitter）
app/services/common/rag_service.py     -- DashScope Embedding + pgvector 检索，混合检索（向量+全文 RRF 融合）+ 可选 rerank
app/services/common/llm_service.py     -- DeepSeek LLM 调用封装（含日志记录、重试、超时处理、成本熔断、缓存）
app/services/common/content_review.py -- 输出内容审核（免责声明检测、越界诊断关键词检测）
app/services/client/triage.py          -- 分诊 Agent 业务逻辑（自建 function-calling 循环、会话管理、工具定义，不用 LangChain Agent）
app/schedule/jobs/report_interpret.py  -- 报告解读 Celery 任务（RAG 检索 + DeepSeek 调用 + 结果落库）
app/schedule/jobs/knowledge_embed.py   -- 知识库导入 Celery 任务（文档切片 + DashScope embedding 向量化）
scripts/seed_data.py                   -- 按业务依赖顺序批量生成测试数据
scripts/seed_knowledge.py              -- 灌入种子知识库数据（分诊指引 + 医学参考资料样例）
scripts/eval_agents.py                 -- 分诊准确率 / RAG 命中率 / LLM-as-judge 评估脚本
```

### 5.5 测试数据与效果评估

- **测试数据**：`scripts/seed_data.py` 按依赖顺序生成（科室/医生 → 患者 → 预约/病历/处方/报告），基础字段用 Faker，业务字段（症状描述、报告内容）用 AI 按 prompt 批量生成；分诊场景的种子数据要故意混入症状模糊、可能对应多个科室的边界案例，保证后续评估有区分度。
- **效果评估**：`scripts/eval_agents.py` 分三块——分诊 Agent 用"症状描述→期望科室"测试集算准确率；RAG 检索单独用"问题→期望知识片段"测试集算 hit rate；报告解读 Agent 无客观 ground truth，用 LLM-as-judge 按规则清单（是否越界诊断、是否带免责声明）打分。方法论详见 [Agent 项目设计方法论](./agent-project-methodology.md) 第五、六步。**建议开发过程中同步写这个脚本，不要等两个 Agent 都写完再补**——哪怕先放 10-20 条测试用例，边开发边跑，能更早暴露 prompt/工具设计的问题。

### 5.6 AI 应用工程化最佳实践（生产环境建议）

以下措施不是 MVP 必须实现的，但对于生产环境或展示工程化能力的求职项目来说，值得考虑和设计：

#### 5.6.1 可观测性

**LLM 调用监控**：
- **指标**：调用次数、token 消耗（输入/输出）、延迟（P50/P95/P99）、错误率、重试次数
- **落地方案**：在 `app/services/common/llm_service.py` 封装 LLM 调用，每次调用后记录到 `llm_call_logs` 表（包含 agent_type、prompt_hash、tokens、latency_ms、status）或写入结构化日志，结合现有的日志系统分析
- **用途**：成本控制（每日 token 消耗预算告警）、性能优化（识别慢查询）、故障诊断（错误率异常时快速定位）

**RAG 检索质量监控**：
- **指标**：检索延迟、top-k 命中率（在线评估，需要标注少量真实查询的期望结果）、知识库覆盖率（未命中查询的比例）
- **落地方案**：在 `rag_service.search()` 里记录每次检索的查询词、top-k 结果 ID、检索耗时，写入 `rag_query_logs` 表
- **用途**：识别知识库盲区（哪些类型的查询经常查不到结果，需要补充知识）、优化检索参数（top-k 该设多少）

**Agent 会话监控**：
- **指标**：会话时长、对话轮次分布、完成率（最终是否推荐了科室/医生）、用户满意度（可选，加个满意度评分按钮）
- **落地方案**：在 `triage_sessions` 表增加 `duration_seconds`、`turn_count`、`status`（completed/abandoned）字段，会话结束时更新
- **用途**：识别 Agent 的引导效率（平均几轮能推荐科室）、发现高放弃率的环节（用户在哪一步不愿意继续了）

#### 5.6.2 Prompt 版本化管理

**问题**：Prompt 写死在代码里，调整后无法回溯历史版本，也无法 A/B 测试不同 prompt 的效果。

**方案1（轻量）**：Prompt 模板文件化
```
app/prompts/
  triage_system.md          -- 分诊 Agent 的 system prompt
  report_interpret.md       -- 报告解读 Agent 的 prompt 模板
  version.json              -- 记录每个 prompt 的版本号和修改历史
```
- Markdown 格式支持标题、列表、代码块，结构化 Prompt 更清晰（如分离 system/user/example 部分）
- 代码里读取文件内容，用 Jinja2 做变量替换（注入 RAG 检索结果、用户输入等）
- 每次调整 prompt 时更新 version.json，记录版本号、修改时间、修改原因
- Git 历史天然就是版本管理系统，可以回溯任何历史版本

**方案2（重型）**：Prompt 配置表
```sql
prompt_templates
  id, name, version, content, is_active, created_at
```
- 数据库存储 prompt 模板，代码里按 name 查询 `is_active=True` 的最新版本
- 支持同时启用多个版本做 A/B 测试（分流策略：用户 ID % 2 决定用哪个版本）
- 修改 prompt 不需要重新部署代码，直接插入新版本记录即可

**建议**：求职项目用方案1（文件化 + version.json），简单够用，Git 历史就是版本管理；生产环境可以考虑方案2。

#### 5.6.3 成本控制

**Token 消耗预算监控**：
- 设置每日/每周/每月 token 消耗上限（比如每日 100 万 tokens）
- 达到 80% 时告警，达到 100% 时熔断（拒绝非核心请求或降级到小模型）
- 落地方案：基于 5.6.1 的 `llm_call_logs` 表，定时任务统计当日消耗，写入 Redis 计数器

**缓存策略**：
- 对于分诊 Agent，相同症状描述 24 小时内返回缓存结果（key = hash(症状描述)）
- 对于报告解读 Agent，相同报告内容不重复解读（检查 `reports.ai_interpretation` 是否已有值）
- 落地方案：Redis 缓存，key 设置合理的 TTL

**模型降级**：
- 核心场景（分诊推荐科室）用大模型（Claude Opus / GPT-4）
- 非核心场景（寒暄、确认信息）用小模型（Claude Haiku / GPT-3.5）
- 落地方案：在 prompt 模板里标注场景优先级，LLM 调用时根据优先级选模型

#### 5.6.4 异常处理与降级

**LLM API 超时重试**：
- 指数退避重试（1s → 2s → 4s），最多重试 3 次
- 超时阈值设为 30 秒（分诊 Agent）或 60 秒（报告解读 Agent）
- 落地方案：`llm_service.py` 里用 `tenacity` 库做装饰器

**降级方案**：
- **分诊 Agent**：LLM 不可用时，返回预设回复"系统繁忙，请稍后重试或直接咨询导医台"，不能让对话直接中断
- **报告解读 Agent**：LLM 不可用时，`interpretation_status` 标记为 `failed`，邮件通知患者"报告解读失败，请直接咨询医生"
- 落地方案：在异常捕获里判断错误类型（超时、限流、服务不可用），执行对应的降级逻辑

**幻觉检测**：
- Function calling 返回空结果时（比如查询某个科室 ID，数据库里不存在），Agent 不能凭空编造，必须告知用户"未找到相关科室"
- 落地方案：在 function calling 的执行层检查返回结果，如果为空，在返回给 LLM 的 message 里明确标注"查询无结果"

#### 5.6.5 安全与合规

**敏感信息过滤**：
- 患者姓名、身份证号、手机号不传给 LLM（可以用"患者 A""138****1234"替代）
- 落地方案：在构造 prompt 前，用正则表达式或 NLP 模型识别敏感字段并脱敏

**输入长度限制**：
- 分诊 Agent：单轮输入不超过 500 字（防止恶意超长输入导致高额 token 消耗）
- 报告解读 Agent：报告内容不超过 5000 字（超长报告需要先做摘要提取）
- 落地方案：API 层校验，超长输入直接返回 400 错误

**输出内容审核**：
- 报告解读 Agent 必须带免责声明（5.2 已强制要求）
- 检测是否输出了越界诊断（"您患有XX病""建议服用XX药"等），如果检测到，拒绝返回该结果，重新生成或标记为失败
- 落地方案：输出后用正则表达式或分类模型检测敏感词，不通过则触发人工审核

#### 5.6.6 实施优先级（已确认，覆盖上述"建议优先级"）

本项目定位是求职/演示项目，但要求 RAG 和 Agent **真正具备工程化**，而不是规划书里写写就算。因此以下措施按"全部实现 vs 按需"分类，**不按 MVP 精简**：

**全部实现**（5.6.1 - 5.6.4）：
- ✅ 可观测性：`llm_call_logs`、`rag_query_logs` 落库，覆盖调用次数/token/延迟/错误率
- ✅ Prompt 版本化管理：`app/prompts/*.md` 文件化 + `version.json`
- ✅ 成本控制：Redis 每日 token 预算熔断（80% 告警、100% 熔断）+ 缓存策略（分诊症状描述 24h 缓存、报告解读避免重复生成）
- ✅ 异常处理与降级：`tenacity` 指数退避重试 + 分诊/解读各自的降级文案、幻觉检测（function calling 空结果显式标注）

**按需实现（轻量版）**（5.6.5）：
- 输出内容审核（免责声明检测、越界诊断关键词检测）—— 做基础正则版本，不做 NLP 级复杂实现
- 输入长度限制 —— API 层直接校验并返回 400
- PII 脱敏 —— 暂不写代码，靠 阶段三 prompt 构造时人工遵守"不传患者姓名/手机号"规则


---

## 六、开发顺序建议

按 MVP 闭环 → RAG 基础设施 → Agent 的顺序推进，每步都能独立验证，且每步建表后紧跟灌入种子数据再验证接口：

### 阶段一：传统业务闭环（验证基础架构）

1. **基础数据模块**：`departments`、`doctors` 及对应 CRUD（superadmin 维护）+ 种子数据
   - 生成迁移、建表
   - 实现 Model、Schema、Service、Route
   - 测试增删改查接口
   
2. **预约挂号闭环**：`appointments` 的创建/查询/取消（client）+ 医生接诊列表（backoffice）+ 种子数据
   - 实现预约创建、查询、取消逻辑
   - 实现医生端的接诊列表
   - 测试完整预约流程
   
3. **处方与发药闭环**：`medical_records` → `prescriptions` → `dispense_records` + 种子数据
   - 实现病历录入、处方开具、发药记录
   - 测试"医生开处方 → 药师发药"流程
   
4. **收费结算闭环**：`bills` 创建与结算，跑通"预约→接诊→处方→发药→收费→患者查记录"全链路 + 种子数据
   - 实现账单生成、支付、查询
   - 测试完整业务闭环

**阶段目标**：验证脚手架的基础能力（ORM、迁移、API、认证），建好数据库表和服务层，为 Agent 开发打好基础。

### 阶段二：RAG 基础设施（为 Agent 做准备）

5. **RAG 能力**：启用 pgvector，建 `knowledge_chunks` 及工程化日志表（`llm_call_logs`、`rag_query_logs`）
   - **基础设施准备**：
     - Postgres 镜像切换：`docker-compose.dev.yml` 的 `image: postgres:16-alpine` → `image: pgvector/pgvector:pg16`（基于官方 postgres:16 预编译 vector 扩展，兼容现有数据）
     - 依赖新增（`requirements.txt`）：`pgvector`、`langchain`、`langchain-openai`、`dashscope`、`tenacity`
     - 配置新增（`app/core/config.py`）：`DASHSCOPE_API_KEY`、`DASHSCOPE_EMBEDDING_MODEL`、`DASHSCOPE_RERANK_MODEL`、`DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`、`LLM_DAILY_TOKEN_BUDGET`、`LLM_TIMEOUT_SECONDS`，`.env`/`.env.example` 同步
   - 建 `knowledge_chunks`、`llm_call_logs`、`rag_query_logs` 三张表（字段见 3.8/3.9 节），迁移文件手动补 `op.execute("CREATE EXTENSION IF NOT EXISTS vector")`（autogenerate 无法探测扩展启用）
   - 实现 `app/services/common/chunking_service.py`（结构感知切分 + overlap，见 3.8 节"切分策略"）
   - 实现 `app/services/common/rag_service.py`（混合检索 + RRF 融合 + 可选 rerank + 检索日志埋点，见 3.8 节"检索策略"）
   - 实现 `app/services/common/llm_service.py`（DeepSeek 调用封装 + tenacity 重试 + 调用日志 + 成本熔断 + 缓存 hook，见 5.6.1/5.6.3/5.6.4）
   - 实现 `app/services/common/content_review.py`（免责声明检测 + 越界诊断关键词检测，见 5.6.5）
   - 搭建 `app/prompts/version.json` 目录结构（具体 prompt 内容留给阶段三）
   - 实现 `app/schedule/jobs/knowledge_embed.py`（知识库导入 Celery 任务：切分 → embedding → 批量写入 `knowledge_chunks`），注册进 `celery_app.py` 的 `include`
   - 实现 backoffice 路由 `POST /api/v1/backoffice/knowledge`（superadmin 权限，触发导入任务）
   - 编写 `scripts/seed_knowledge.py` 灌入测试知识库（分诊指引 + 医学参考资料，覆盖机构规则如"胸痛患者优先心内科"）
   - 验证：导入成功 → `knowledge_chunks` 有数据 → `rag_service.search()` 混合检索/rerank 开关前后对比 → `rag_query_logs` 写入正常

**阶段目标**：RAG 系统可以独立测试和使用，且具备可观测性、成本控制、异常降级等工程化能力，为两个 Agent 提供知识检索能力。

### 阶段三：Agent 开发（依赖前两阶段）

6. **报告模块 + AI 解读 Agent**：先做报告基础 CRUD + 种子数据，再接入 Celery 异步解读
   - 实现 `reports` 表的 CRUD
   - 实现 `app/schedule/jobs/report_interpret.py`（报告解读 Celery 任务）
     - RAG 检索医学资料片段
     - 调用 LLM 生成解读
     - 写回 `reports.ai_interpretation`
     - 记录 `referenced_chunks`（可追溯性）
   - 实现 Prompt 文件化（`app/prompts/report_interpret.md` + `version.json`）
   - 实现 LLM 调用日志记录（写入 `llm_call_logs`）
   - 跑评估脚本测解读质量（LLM-as-judge）
   
7. **预约分诊 Agent**：接入 LLM，实现多轮问诊 + 真实数据查询
   - 建 `triage_sessions`、`triage_messages` 表
   - 实现 `app/services/client/triage.py`（会话管理、function calling 定义）
     - Function calling：`get_departments()`、`get_doctors(department_id)`
     - RAG 检索分诊指引
     - 会话上下文存 Redis
     - 对话历史异步写入数据库
   - 实现 Prompt 文件化（`app/prompts/triage_system.md`）
   - 构造含边界案例的测试集（症状模糊、多科室对应）
   - 跑评估脚本测科室判断准确率

**阶段目标**：两个 Agent 完整实现，包括核心工程化措施（Prompt 版本化、日志记录、效果评估）。

---

**每步完成后**用 `alembic revision --autogenerate` 生成迁移、`alembic upgrade head` 验证建表，跑通对应接口并（若涉及 Agent/RAG）跑一遍评估脚本，确认无误后进入下一步。

**开发建议**：
- 阶段一可以快速推进（复用脚手架 CRUD 模板）
- 阶段二的 RAG 是关键基础设施，要先测试通过（独立于 Agent 测试检索功能）
- 阶段三的两个 Agent 可以串行开发，建议先做报告解读 Agent（技术栈相对简单，不需要会话管理和 function calling）

---
