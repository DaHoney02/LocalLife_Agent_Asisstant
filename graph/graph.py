from langgraph.graph import StateGraph, START, END

from states.state import PublicState
from models.factory import LLMFactory
from agents.task_agent import (
    TaskExtractionAgent,
    extract_tasks_node,
    check_information_node,
)
from graph.response import create_response_node
from graph.nodes import create_search_places_node
from services.place_adapter import amap_search_adapter


def route_after_information_check(state: PublicState) -> str:
    """
    根据任务信息完整性决定下一步执行方向。
    """

    # 存在错误时结束当前流程
    if state.get("status") == "failed":
        return END

    # 需要用户补充信息时暂停当前流程
    if state.get("awaiting_user_input", False):
        return END

    # 信息完整，进入地点搜索
    return "search_places"


def create_graph(model_name: str, is_async: bool = True):
    """
    创建生活事务助手工作流。

    工作流：
        任务提取
          ↓
        信息检查
          ↓
        地点搜索
    """

    graph = StateGraph(PublicState)

    # 1. 初始化模型
    llm = LLMFactory.get_llm(
        model=model_name,
        temperature=0,
    )
    response_node = create_response_node(llm)

    # 2. 初始化任务提取 Agent
    task_agent = TaskExtractionAgent(llm=llm)

    # 3. 创建地点搜索节点
    search_places_node = create_search_places_node(
        search_func=amap_search_adapter
    )

    # 4. 注册 Graph 节点

    # 任务提取
    graph.add_node(
        "extract_tasks",
        lambda state: extract_tasks_node(state, task_agent),
    )

    # 信息完整性检查
    graph.add_node(
        "check_information",
        check_information_node,
    )

    # 地点搜索
    graph.add_node(
        "search_places",
        search_places_node,
    )
    graph.add_node(
        "generate_response",
        response_node,
    )

    # 5. 设置工作流连接

    graph.add_edge(
        START,
        "extract_tasks",
    )

    graph.add_edge(
        "extract_tasks",
        "check_information",
    )

    graph.add_conditional_edges(
        "check_information",
        route_after_information_check,
        {
            "search_places": "search_places",
            END: END,
        },
    )

    graph.add_edge(
        "search_places",
        "generate_response",
    )

    graph.add_edge(
        "generate_response",
        END,
    )

    return graph


def init_app(model_name: str, is_async: bool = True):
    """
    初始化并编译 LangGraph。
    """

    graph = create_graph(
        model_name=model_name,
        is_async=is_async,
    )

    from langgraph.checkpoint.memory import InMemorySaver

    memory = InMemorySaver()

    app = graph.compile(
        checkpointer=memory,
    )

    return app