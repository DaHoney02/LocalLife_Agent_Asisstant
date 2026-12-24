# LocalLife Agent

**基于 LangGraph 的本地生活事务智能规划助手**

将日常生活中的购物、取件、购药、维修、休闲活动等需求，通过自然语言转化为结构化任务，结合地点搜索、路线规划、时间安排与预算约束，生成清晰、可执行的生活计划。

项目采用 LangGraph 编排多节点工作流，实现从需求理解、任务提取到计划生成、自然语言修改、人工确认及历史版本保存的完整流程。

## 核心功能

- **自然语言任务提取**：识别生活事务、地点、时间、预算、执行顺序及其他约束，生成结构化任务。
- **多任务地点匹配**：调用高德地图 API 搜索 POI，获取候选地点并进行匹配。
- **路线与时间规划**：结合任务地点、交通信息和执行顺序，计算路线及任务时间安排。
- **预算计算与计划校验**：汇总任务费用和交通费用，检查时间、预算及路线约束。
- **自然语言计划修改**：识别用户修改意图，支持计划字段及任务级增删改，修改后重新规划。
- **计划差异对比**：对比修改前后的计划，识别任务新增、删除和字段变化。
- **人工确认与保存**：计划通过校验后等待用户确认，确认后写入 SQLite。
- **历史计划与版本管理**：查询历史计划，选择版本查看详情，并通过版本关系追踪修改记录。
- **统一计划展示**：聊天回复、当前计划和历史详情共用路线名称映射，展示地点名称、路线耗时及最终目的地。日程时间按 `YYYY-MM-DD HH:mm` 显示。

## 技术栈

| 技术 | 应用 |
|---|---|
| Python | 核心业务开发 |
| LangChain | 大模型调用、结构化输出 |
| LangGraph | 多节点工作流编排、状态流转 |
| Pydantic V2 | 任务与计划结构定义、数据校验 |
| Gradio | Web 交互界面 |
| SQLite | 计划持久化、历史记录及版本管理 |
| 高德地图 API | POI 搜索、地理编码、路线规划 |
| DashScope | Qwen 等模型接口 |

## 系统工作流

![LangGraph 工作流](WorkFlow.png)

核心业务流程：

```mermaid
flowchart TD
    A([用户输入需求]) --> B[任务提取与结构化输出]
    B --> C{需求类型判断}

    C -->|普通对话| Z([返回回复])
    C -->|生活事务| D[信息完整性检查]

    D -->|信息不足| E[向用户请求补充]
    D -->|信息完整| F[高德 POI 搜索]

    F --> G{地点搜索结果}
    G -->|失败| H[返回异常提示]
    G -->|成功| I[路线规划]

    I --> J[时间安排与预算计算]
    J --> K[计划校验与结构化整理]
    K --> L{是否通过校验}

    L -->|未通过| M[提示问题与风险]
    L -->|通过| N[等待用户确认]

    N -->|确认| O[SQLite 保存计划]
    N -->|修改| P[识别计划修改意图]
    P --> Q[字段合并与任务操作]
    Q --> R[重新规划与差异对比]
    R --> K

    N -->|取消| Z
    O --> S[历史计划与版本记录]
```

## 项目架构

```text
LocalLife_Agent_Asisstant/
│
├── agents/
│   ├── task_agent.py          # 任务提取、结构化输出、计划修改意图识别
│   └── agents.py              # Agent 相关实现
│
├── graph/
│   ├── graph.py               # LangGraph 工作流定义与条件路由
│   ├── nodes.py               # 地点搜索、路线规划节点
│   ├── plan_nodes.py          # 时间、预算、计划校验及最终计划组装
│   └── response.py            # 计划回复、时间格式与路线展示
│
├── states/
│   └── state.py               # 工作流共享状态定义
│
├── schemas/
│   ├── task.py                # 任务数据结构
│   ├── plan.py                # 计划数据结构
│   └── place.py               # 地点数据结构
│
├── services/
│   ├── place_service.py       # 地点搜索服务
│   ├── route_service.py       # 路线规划服务
│   ├── planning_service.py    # 时间安排与规划计算
│   ├── budget_service.py      # 预算计算
│   └── validation_service.py  # 计划约束校验
│
├── tools/
│   ├── places.py              # 地点搜索工具
│   ├── locations.py           # 地理位置工具
│   ├── transportation.py      # 交通路线工具
│   ├── nearby.py              # 附近地点搜索
│   ├── attractions.py         # 活动及景点相关工具
│   └── static_map.py          # 静态地图相关工具
│
├── database/
│   ├── database.py            # SQLite 连接管理
│   └── repository.py          # 计划保存、查询与版本管理
│
├── models/
│   └── factory.py             # 大模型统一初始化
│
├── utils/
│   ├── helper.py              # 通用辅助方法
│   ├── error_handler.py       # 异常处理
│   └── token_tracker.py       # Token 使用量记录
│
├── webrun.py                  # Gradio 应用入口
├── styles.css                 # 前端样式
├── req.txt                    # 项目依赖
├── WorkFlow.png               # 工作流示意图
└── README.md
```

## 核心工程设计

### 1. LangGraph 状态驱动工作流

使用 `PublicState` 统一管理用户消息、结构化任务、地点候选、路线、日程、预算和最终计划。

通过节点与条件边控制流程走向，将任务理解、地点搜索、路线规划和计划校验拆分为独立业务阶段，降低节点之间的耦合。

### 2. 结构化输出与数据校验

通过 LangChain 的 `with_structured_output()` 结合 Pydantic Schema 约束模型输出。

针对结构化解析失败，增加原始工具参数提取及 JSON 兜底解析机制，减少模型返回格式异常对工作流的影响。

模型负责理解自然语言，Python 负责字段合并、业务计算和约束校验。

### 3. 计划修改与重新规划

将计划修改分为意图识别、字段合并、任务级操作和重新规划等环节。

- 识别用户希望修改的目标字段或任务。
- 保留未明确要求修改的原有信息。
- 对任务执行新增、删除和修改操作。
- 重新计算地点、路线、时间及预算。
- 对比修改前后的计划变化。
- 修改未通过校验时恢复修改前的 State 快照。

### 4. SQLite 计划持久化与版本管理

使用 Repository 模式封装数据库访问，将计划保存与业务工作流分离。

通过版本号、父版本 ID、根计划 ID 和内容哈希管理计划版本，并结合 SQLite 事务、唯一索引及幂等检查，降低重复保存和并发版本冲突的风险。

计划保存要求通过业务校验并获得用户明确确认。

### 5. 会话与异常处理

- 使用 session_id 区分不同会话的计划记录。
- 对会话标识、父版本归属及版本读取进行校验。
- 统一处理部分业务异常与外部服务异常。
- 记录模型 Token 使用量，辅助分析模型调用开销。

## 本地运行

### 1. 克隆项目

```bash
git clone https://github.com/DaHoney02/LocalLife_Agent_Asisstant.git

cd LocalLife_Agent_Asisstant
```

### 2. 创建虚拟环境

```bash
python -m venv .venv

# Windows PowerShell
.venv\Scripts\Activate.ps1
```

### 3. 安装依赖

```bash
python -m pip install -r req.txt
```

### 4. 配置环境变量

在项目根目录创建 `.env` 文件：

```env
# DashScope / Qwen
DASHSCOPE_API_KEY=your_dashscope_api_key
DASHSCOPE_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1

# 高德地图
AMAP_API_KEY=your_amap_api_key

# 可选：GLM 模型接口地址
GLM_BASE_URL=your_glm_base_url
```

如使用 OpenAI 官方 GPT 接口，还需配置：

```env
OPENAI_API_KEY=your_openai_api_key
```

模型名称在 `webrun.py` 中配置，需与 `models/factory.py` 支持的模型类型及对应接口配置保持一致。

如需在页面显示调试面板，可在 `.env` 中设置 `LOCALLIFE_DEBUG=true`。默认隐藏，修改后需重启应用。

### 5. 启动应用

```bash
python webrun.py
```

启动后根据终端输出的 Gradio 地址访问 Web 界面。

## 当前实现说明

- 核心生活事务规划流程已实现，包含任务提取、地点搜索、路线规划、时间安排、预算计算及计划校验。
- 已实现自然语言计划修改、重新规划、差异整理、用户确认及 SQLite 计划版本保存。
- 历史计划支持按当前会话查询、排序及选择详情。当前计划和历史详情复用聊天回复的路线展示逻辑。
- LangGraph 当前使用 `InMemorySaver` 管理工作流检查点，进程重启后无法依靠该 Checkpointer 恢复原有 Graph State。
- SQLite 负责已确认计划的持久化，与 LangGraph Checkpointer 的状态持久化是两套不同机制。
- session_id 用于会话记录隔离，不等同于完整的用户身份认证和授权体系。
- 天气、预约、支付及日历导出等能力不属于当前已完成的核心功能。

---

**LocalLife Agent**

让日常生活事务从自然语言需求，转化为清晰、合理、可执行的行动计划。
