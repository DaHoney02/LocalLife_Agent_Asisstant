# LocalLife Agent

**基于 LangGraph 的本地生活事务规划助手**

将购物、取快递、购药、维修等日常需求转化为可执行的任务计划，结合地点搜索、路线规划、时间安排和预算约束，帮助用户高效处理多项生活事务。

## 核心功能

- **自然语言理解**：提取用户需求，识别任务、地点、时间及预算约束。
- **任务管理**：支持任务新增、修改、删除及执行顺序调整。
- **地点搜索**：基于高德地图 API 搜索 POI，筛选合适的服务地点。
- **路线规划**：结合任务地点、距离和交通方式规划执行路线。
- **时间与预算**：安排任务时间，计算交通及任务费用，检查约束冲突。
- **计划修改**：支持自然语言修改计划，重新规划并展示修改差异。
- **确认与保存**：用户确认后保存计划，支持历史计划及版本管理。

## 技术栈

| 技术 | 应用 |
|---|---|
| Python | 核心开发语言 |
| LangChain | LLM 调用与工具集成 |
| LangGraph | Agent 工作流编排与状态管理 |
| Pydantic V2 | 数据结构定义与输入校验 |
| Gradio | 用户交互界面 |
| SQLite | 计划持久化与版本管理 |
| 高德地图 API | POI 搜索、地理编码及路线规划 |

## 核心工作流

```mermaid
flowchart TD
    A[用户输入需求] --> B[任务提取]
    B --> C[信息检查]
    C --> D[POI 地点搜索]
    D --> E[路线与时间规划]
    E --> F[计划校验与整理]
    F --> G[生成计划]
    G --> H{用户确认}
    H -->|确认| I[保存计划]
    H -->|修改| B
    H -->|取消| J[结束]
```

## 项目技术亮点

1. **多任务规划**：通过 LangGraph 串联任务提取、地点搜索、路线规划和计划校验。
2. **结构化数据管理**：使用 Pydantic 约束任务和计划数据，降低模型输出不稳定带来的影响。
3. **动态计划修改**：支持字段级及任务级操作，修改后重新规划，避免沿用过期路线和时间数据。
4. **计划版本管理**：通过 SQLite 保存计划版本，结合事务、内容哈希和幂等检查保障数据一致性。
5. **异常与安全控制**：包含输入校验、会话隔离、保存确认及异常日志处理。

## 本地运行

**1. 克隆项目**

```bash
git clone https://github.com/DaHoney02/LocalLife_Agent_Asisstant.git
cd LocalLife_Agent_Asisstant
```

**2. 创建虚拟环境并安装依赖**

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
pip install -r req.txt
```

**3. 配置环境变量**

在项目根目录创建 `.env`：

```env
DASHSCOPE_API_KEY=your_api_key
DASHSCOPE_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
AMAP_API_KEY=your_amap_api_key
GLM_BASE_URL=your_glm_base_url
```

**4. 启动项目**

```bash
python webrun.py
```

## 项目说明

- 已实现自然语言任务提取、地点搜索、路线规划、计划修改及 SQLite 版本保存等核心能力。
- 当前 LangGraph Checkpointer 使用 `InMemorySaver`，工作流状态暂不支持服务重启后恢复。
- 当前 `session_id` 用于会话数据隔离，不等同于完整的用户身份认证体系。
- 天气、预约及日历导出等扩展能力不作为当前已完成的核心功能。

---

**LocalLife Agent：让日常生活事务从自然语言需求转化为清晰、可执行的行动计划。**