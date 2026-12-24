
from langgraph.graph import StateGraph, START, END

from states.state import PublicState
from models.factory import LLMFactory

from agents.task_agent import (
    TaskExtractionAgent,
    extract_tasks_node,
    check_information_node,
)

from graph.response import create_response_node
from langchain_core.messages import AIMessage
from graph.nodes import (
    create_search_places_node,
    create_route_planning_node,
)
from graph.plan_nodes import create_finalize_plan_node

from services.place_adapter import amap_search_adapter
from services.location_adapter import amap_geocode_adapter
from services.route_adapter import amap_route_adapter

def route_after_extraction(state: PublicState) -> str:
    """根据任务提取结果决定工作流走向。"""
    status=state.get("status")
    # 如果提取失败，终止工作流
    if status=="failed":
        return END

    # 普通聊天，直接返回用户
    if status=="general_chat":
        return END

    if status in {"confirm_pending", "plan_cancelled", "plan_confirmed"}:
        return END

    if status=="edit_requested":
        return  "check_information"

    if state.get("awaiting_confirmation"):
        return END

    return "check_information"

def route_after_information_check(state: PublicState) -> str:
    """根据必填信息检查结果决定是否继续。"""

    if state.get("status") == "failed":
        return END

    if state.get("awaiting_user_input", False):
        return END

    return "search_places"

def create_graph(model_name: str, is_async: bool = True):
    """创建本地生活事务规划工作流。"""

    graph = StateGraph(PublicState)

    # 1. 初始化 LLM
    llm = LLMFactory.get_llm(
        model=model_name,
        temperature=0,
    )

    # 2. 初始化 Agent
    task_agent = TaskExtractionAgent(llm=llm)

    # 3. 创建业务节点
    search_places_node = create_search_places_node(
        search_func=amap_search_adapter,
        geocode_func=amap_geocode_adapter,
    )

    route_planning_node = create_route_planning_node(
        geocode_func=amap_geocode_adapter,
        route_func=amap_route_adapter,
    )

    finalize_plan_node = create_finalize_plan_node()

    response_node = create_response_node(llm)

    # 4. 注册节点
    graph.add_node(
        "extract_tasks",
        lambda state: extract_tasks_node(state, task_agent),
    )

    graph.add_node(
        "check_information",
        lambda state: _check_information_with_response(state),
    )

    graph.add_node(
        "search_places",
        search_places_node,
    )

    graph.add_node(
        "plan_routes",
        route_planning_node,
    )

    graph.add_node(
        "finalize_plan",
        finalize_plan_node,
    )

    graph.add_node(
        "generate_response",
        response_node,
    )


    # 5. 设置入口
    graph.add_edge(
        START,
        "extract_tasks",
    )

    # 6. 任务提取后的条件分支
    graph.add_conditional_edges(
        "extract_tasks",
        route_after_extraction,
        {
            "check_information": "check_information",
            END: END,
        },
    )

    # 7. 信息检查后的条件分支
    graph.add_conditional_edges(
        "check_information",
        route_after_information_check,
        {
            "search_places": "search_places",
            END: END,
        },
    )

    # 8. 正常业务流程
    graph.add_node("report_search_failure", _report_search_failure)
    graph.add_conditional_edges(
        "search_places",
        lambda state: "plan_routes" if state.get("status") == "places_found" else "report_search_failure",
        {"plan_routes": "plan_routes", "report_search_failure": "report_search_failure"},
    )
    graph.add_edge("report_search_failure", END)
    graph.add_edge("plan_routes", "finalize_plan")
    graph.add_edge("finalize_plan", "generate_response")
    graph.add_conditional_edges("generate_response", _route_confirmation, {
        "await_confirmation": "await_confirmation", END: END,
    })
    graph.add_node("await_confirmation", _request_confirmation)
    graph.add_edge("await_confirmation", END)

    return graph


def _report_search_failure(state: PublicState) -> dict:
    issues = state.get("errors") or ["暂时无法获取地点，请检查出发地后重试。"]
    return {
        "status": "failed",
        "awaiting_confirmation": False,
        "messages": [AIMessage(content="地点搜索未完成。\n" + "\n".join(issues))],
    }


def _check_information_with_response(state: PublicState) -> dict:
    """在停止等待补充信息前，将需要用户回答的问题写入对话。"""
    result = check_information_node(state)
    if result.get("awaiting_user_input"):
        questions = result.get("clarification_questions", [])
        content = "请补充以下信息后，我再继续规划：\n" + "\n".join(
            f"- {question}" for question in questions
        )
        result["messages"] = [AIMessage(content=content)]
    return result


def _request_confirmation(state: PublicState) -> dict:
    """Mark a valid generated plan as pending the user's explicit approval."""
    return {
        "awaiting_confirmation": True,
        "status": "awaiting_confirmation",
        "messages": [AIMessage(content="计划已通过校验。请回复“确认”保存，或说明要修改的内容；回复“取消”放弃本次计划。")],
    }


def _route_confirmation(state: PublicState) -> str:
    """Only plans that passed validation enter the confirmation step."""
    return "await_confirmation" if state.get("status") == "plan_ready" else END


def init_app(model_name: str, is_async: bool = True):
    """编译 LangGraph 并启用会话级检查点。"""

    graph = create_graph(
        model_name=model_name,
        is_async=is_async,
    )

    from langgraph.checkpoint.memory import InMemorySaver

    memory = InMemorySaver()

    return graph.compile(
        checkpointer=memory,
    )
