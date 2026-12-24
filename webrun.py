import os

import gradio as gr
import warnings
import json
from datetime import datetime

from dotenv import load_dotenv, find_dotenv
from langchain_core.messages import HumanMessage, AIMessage
from langchain_core._api.beta_decorator import LangChainBetaWarning

from graph.graph import init_app
from utils.helper import get_thread_id
from database.repository import PlanRepository
import logging
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
SHOW_DEBUG = (
    os.getenv("LOCALLIFE_DEBUG", "false").lower() == "true"
)

warnings.filterwarnings("ignore", category=LangChainBetaWarning)

_ = load_dotenv(find_dotenv())

app = init_app(model_name="qwen3.5-35b-a3b")


def _message_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [
            item.get("text", "")
            for item in content
            if isinstance(item, dict) and isinstance(item.get("text"), str)
        ]
        return "".join(parts)
    return ""


def normalize_plan_data(plan):
    """统一计划数据类型，并过滤不符合预期的字段。"""

    if hasattr(plan, "model_dump"):
        plan = plan.model_dump(mode="json")

    if isinstance(plan, str):
        try:
            plan = json.loads(plan)
        except json.JSONDecodeError:
            logging.warning("计划 JSON 解析失败")
            return {}

    if not isinstance(plan, dict):
        return {}

    normalized = dict(plan)

    # 日程必须是列表
    if not isinstance(normalized.get("schedule"), list):
        normalized["schedule"] = []

    # 路线执行顺序必须是列表
    if not isinstance(normalized.get("execution_order"), list):
        normalized["execution_order"] = []

    # 预算必须是字典
    if not isinstance(normalized.get("budget_summary"), dict):
        if not isinstance(normalized.get("budget"), dict):
            normalized["budget_summary"] = {}

    # 提示信息必须是列表
    if not isinstance(normalized.get("warnings"), list):
        normalized["warnings"] = []

    return normalized

def format_display_datetime(value):
    """统一格式化计划中的日期时间。"""

    if value is None or value == "":
        return "时间待定"

    if isinstance(value, datetime):
        dt = value

    elif isinstance(value, str):
        try:
            dt = datetime.fromisoformat(
                value.strip().replace("Z", "+00:00")
            )
        except ValueError:
            return value

    else:
        return str(value)

    return dt.strftime("%Y-%m-%d %H:%M")

from decimal import Decimal, InvalidOperation


def format_display_money(value):
    """统一格式化金额，避免重复添加货币符号。"""

    if value is None or value == "":
        return "暂未提供"

    if isinstance(value, bool):
        return "金额格式异常"

    if isinstance(value, str):
        raw_value = value.strip().replace("¥", "").replace("￥", "")
        raw_value = raw_value.replace(",", "")

    else:
        raw_value = str(value)

    try:
        amount = Decimal(raw_value)

        if not amount.is_finite():
            return "金额格式异常"

        return f"¥{amount:.2f}"

    except (InvalidOperation, ValueError):
        # 对于已经格式化的金额字符串，不再重复添加货币符号
        if isinstance(value, str) and value.strip().startswith(("¥", "￥")):
            return value.strip()

        return str(value)


def format_current_plan(plan) -> str:
    """将结构化计划转换为用户可读的 Markdown 内容。"""

    if not plan:
        return "### 暂无计划\n\n完成需求描述后，这里将展示规划结果。"

    plan = normalize_plan_data(plan)

    if not plan:
        return "### 计划暂时无法展示\n\n请重新生成计划。"

    lines = []

    # 1. 计划基本信息
    lines.append("## 当前生活计划")
    lines.append("")
    lines.append(f"**{plan.get('summary') or '今日生活安排'}**")
    lines.append("")

    start_location = plan.get("start_location")

    if start_location:
        lines.append(f"📍 **出发地点：** {start_location}")

    start_time = plan.get("start_time")

    if start_time:
        lines.append(
            f"🕒 **开始时间：** {format_display_datetime(start_time)}"
        )

    lines.append("")

    # 2. 日程安排
    schedule = plan.get("schedule") or []

    lines.append("### 日程安排")

    valid_schedule = [
        item for item in schedule
        if isinstance(item, dict)
    ]

    if valid_schedule:
        for index, item in enumerate(valid_schedule, 1):

            title = (
                item.get("title")
                or item.get("task_title")
                or item.get("place_name")
                or f"任务 {index}"
            )

            start = format_display_datetime(item.get("start_time"))
            end = format_display_datetime(item.get("end_time"))

            if start != "时间待定" and end != "时间待定":
                time_text = f"{start} - {end}"
            elif start != "时间待定":
                time_text = start
            elif end != "时间待定":
                time_text = f"结束时间：{end}"
            else:
                time_text = "时间待定"

            lines.append(f"**{index}. {title}**")
            lines.append(f"   - 时间：{time_text}")

            duration = item.get("duration")

            if duration is not None:
                lines.append(f"   - 预计停留：{duration} 分钟")

            lines.append("")

    else:
        lines.append("暂无详细日程安排。")
        lines.append("")

    # 3. 出行路线
    lines.append("### 出行路线")

    route_names = []

    # 优先从日程中提取地点名称
    for item in valid_schedule:

        title = (
            item.get("place_name")
            or item.get("title")
            or item.get("task_title")
        )

        if title and str(title) not in route_names:
            route_names.append(str(title))

    # 日程没有可用地点时，回退到执行顺序
    if not route_names:

        execution_order = plan.get("execution_order") or []

        for item in execution_order:

            if isinstance(item, dict):
                name = (
                    item.get("place_name")
                    or item.get("task_title")
                    or item.get("title")
                )

                if name and str(name) not in route_names:
                    route_names.append(str(name))

            elif isinstance(item, str):
                if item and item not in route_names:
                    route_names.append(item)

    if route_names:

        route_text = " → ".join(route_names)

        if start_location:
            route_text = f"{start_location} → {route_text}"

        lines.append(route_text)

    else:
        lines.append("路线信息暂未整理，请参考下方日程安排。")

    lines.append("")

    # 4. 预算概览
    lines.append("### 预算概览")

    budget_summary = plan.get("budget_summary")
    budget = plan.get("budget")

    # 优先使用非空的 budget_summary，否则回退到 budget
    if isinstance(budget_summary, dict) and budget_summary:
        budget = budget_summary
    elif isinstance(budget, dict):
        pass
    else:
        budget = {}

    budget_fields = [
        ("total_budget", "总预算"),
        ("task_cost", "任务费用"),
        ("transport_cost", "交通费用"),
        ("known_cost", "已知费用"),
        ("remaining_budget", "剩余预算"),
    ]

    has_budget = False

    for field, label in budget_fields:

        value = budget.get(field)

        if value is not None:
            lines.append(
                f"- **{label}：** {format_display_money(value)}"
            )
            has_budget = True

    if budget.get("has_unknown_cost"):
        lines.append("- 部分项目费用尚未确认，请以实际价格为准。")
        has_budget = True

    if not has_budget:
        lines.append("暂未提供预算明细。")

    # 5. 注意事项
    warnings = plan.get("warnings") or []

    if warnings:
        lines.append("")
        lines.append("### 温馨提示")

        for warning in warnings:
            lines.append(f"- {warning}")

    return "\n".join(lines)



def _dbg_line(state: str, msg: str) -> str:
    return f"{state:>10} | {msg}\n"


async def process_message(user_message, chatbot_history, debug_history, current_session_id):
    """用工作流实际产生的消息和计划更新界面。"""
    history = list(chatbot_history or [])
    debug = debug_history or ""
    if not user_message or not user_message.strip():
        yield history, debug, current_session_id, None
        return

    history.extend([
        {"role": "user", "content": user_message},
        {"role": "assistant", "content": ""},
    ])
    if not current_session_id:
        history[-1]["content"] = "会话尚未初始化，请刷新页面后重试。"
        yield history, debug, current_session_id, None
        return

    def snapshot():
        return [dict(message) for message in history]

    config = {"configurable": {"thread_id": current_session_id}}
    debug += _dbg_line("USER", f"session={current_session_id}")
    yield snapshot(), debug, current_session_id, None
    final_state = {}
    try:
        async for state in app.astream(
            {"messages": [HumanMessage(content=user_message)], "session_id": current_session_id},
            config=config,
            stream_mode="values",
        ):
            final_state = state
            replies = []
            for message in reversed(state.get("messages", [])):
                if isinstance(message, HumanMessage):
                    break
                if isinstance(message, AIMessage):
                    text = _message_text(message.content).strip()
                    if text:
                        replies.append(text)
            reply = "\n\n".join(reversed(replies))
            if reply and reply != history[-1]["content"]:
                history[-1]["content"] = reply
                yield snapshot(), debug, current_session_id, None

        status = final_state.get("status", "")
        plan = final_state.get("final_plan") if status in {
            "awaiting_confirmation", "plan_ready", "plan_needs_review", "plan_confirmed"
        } else None
        if not history[-1]["content"]:
            errors = final_state.get("errors") or []
            history[-1]["content"] = "\n".join(map(str, errors)) or "本轮未生成可显示的回复，请检查需求后重试。"
        debug += _dbg_line("DONE", f"status={status}, final_len={len(history[-1]['content'])}")
        yield (
            snapshot(),
            debug,
            current_session_id,
            format_current_plan(plan) if plan else None,
        )
    except Exception:
        logging.exception("process_message 失败")
        history[-1]["content"] = "本轮处理失败，请查看后端日志并重试。"
        debug += _dbg_line("ERROR", "工作流执行失败")
        yield snapshot(), debug, current_session_id, None


def clear_input():
    return ""


def get_history_sort_key(item):
    """生成历史计划排序键，优先按创建时间倒序。"""

    created_at = item.get("created_at")

    timestamp = 0.0

    if isinstance(created_at, datetime):
        try:
            timestamp = created_at.timestamp()
        except (ValueError, OSError, OverflowError):
            timestamp = 0.0

    elif isinstance(created_at, str):
        try:
            timestamp = datetime.fromisoformat(
                created_at.strip().replace("Z", "+00:00")
            ).timestamp()
        except (ValueError, TypeError, OSError, OverflowError):
            timestamp = 0.0

    try:
        version = int(item.get("version") or 1)
    except (ValueError, TypeError):
        version = 1

    return timestamp, version


def load_history_data(current_session_id):
    """展开历史计划区域时，加载历史记录并自动展示最新一条。"""

    if not current_session_id:
        return (
            gr.update(choices=[], value=None, interactive=False),
            [],
            "### 会话尚未初始化\n\n请刷新页面后重试。",
        )

    try:
        plans = PlanRepository().list_for_session(current_session_id)

        if not plans:
            return (
                gr.update(choices=[], value=None, interactive=False),
                [],
                "### 暂无历史计划\n\n确认并保存计划后，这里会保留历史版本。",
            )

        # 按版本/时间倒序，确保最新计划排在最前
        plans = sorted(
            plans,
            key=get_history_sort_key,
            reverse=True,
        )

        choices = []

        for index, item in enumerate(plans):
            plan = normalize_plan_data(item.get("plan"))

            summary = (
                item.get("summary")
                or plan.get("summary")
                or "生活计划"
            )

            created_at = item.get("created_at") or "时间未知"

            if hasattr(created_at, "strftime"):
                created_at = created_at.strftime("%Y-%m-%d")
            else:
                created_at = str(created_at)[:10]

            version = item.get("version", 1)

            label = f"{summary} · V{version} · {created_at}"

            choices.append((label, str(index)))

        # 默认选中最新一条，直接显示详情
        first_plan = normalize_plan_data(plans[0].get("plan"))
        detail_md = (
            format_current_plan(first_plan)
            if first_plan
            else "该历史记录没有有效的计划详情。"
        )

        return (
            gr.update(
                choices=choices,
                value="0",
                interactive=True,
            ),
            plans,
            detail_md,
        )

    except Exception:
        logging.exception("加载历史计划失败")

        return (
            gr.update(choices=[], value=None, interactive=False),
            [],
            "### 加载失败\n\n历史计划暂时无法读取，请稍后重试。",
        )


def show_history_detail(selected_index, history_records):
    """展示用户当前选中的历史计划详情。"""

    if selected_index is None or selected_index == "":
        return ""

    if not isinstance(history_records, list) or not history_records:
        return "历史计划数据为空，请重新展开加载。"

    try:
        index = int(selected_index)

        if not 0 <= index < len(history_records):
            return "所选计划不存在，请重新加载历史记录。"

        record = history_records[index]

        if not isinstance(record, dict):
            return "历史记录数据格式异常。"

        plan = normalize_plan_data(record.get("plan"))

        if not plan:
            return "该历史记录没有有效的计划详情。"

        return format_current_plan(plan)

    except (ValueError, TypeError, IndexError):
        logging.exception("读取选中历史计划失败")
        return "历史计划详情读取失败，请重新选择。"


def start_gradio():
    css_path = Path(__file__).with_name("styles.css")
    css = css_path.read_text(encoding="utf-8") if css_path.exists() else ""

    with gr.Blocks(css=css, title="LocalLife · 城市生活手账", theme=gr.themes.Soft()) as demo:

        gr.Markdown(
            "<header class='topbar'><div class='brand-mark'>☀️ 🏡</div>"
            "<div class='brand-name'>LocalLife <span>城市生活手账</span></div>"
            "<nav>🌿 开始规划　　📒 我的计划</nav></header>",
            elem_classes=["site-header"],
        )
        gr.Markdown(
            "<section class='welcome'><div class='welcome-copy'>"
            "<div class='eyebrow'>CITY LIFE JOURNAL · 今日灵感</div>"
            "<h1>今天去哪里玩？</h1><p>把想做的事告诉我，一起安排轻松的一天。</p>"
            "<div class='welcome-stickers'>✦　☁️　🌼</div></div>"
            "<div class='welcome-art' aria-hidden='true'>🌳　🏠　🌳<br>☁️　🛤️　🌷</div></section>"
        )

        browser_session_id = gr.BrowserState(
            default_value=None,
            storage_key="locallife-session-id",
            secret="locallife-browser-session-v1",
        )
        session_id = gr.State(None)

        def init_session(existing_session_id):
            sid = existing_session_id or get_thread_id()
            return sid, sid

        demo.load(
            fn=init_session,
            inputs=browser_session_id,
            outputs=[browser_session_id, session_id],
        )

        gr.Markdown("### ✨ 选一个灵感，或直接写下你的计划")
        with gr.Row(elem_classes=["scene-row"]):
            scene_buttons = [
                gr.Button("☕ 咖啡美食", elem_classes=["scene-card", "peach"]),
                gr.Button("🌿 户外漫游", elem_classes=["scene-card", "green"]),
                gr.Button("🛍️ 逛街购物", elem_classes=["scene-card", "yellow"]),
                gr.Button("🎨 展览活动", elem_classes=["scene-card", "purple"]),
                gr.Button("👨‍👩‍👧 亲子活动", elem_classes=["scene-card", "blue"]),
                gr.Button("🎈 朋友聚会", elem_classes=["scene-card", "pink"]),
            ]

        with gr.Row(equal_height=True, elem_classes=["main-layout", "full-height"]):

            with gr.Column(scale=1, elem_classes=["side-panel", "paper-card"]):
                debug_info = gr.Textbox(
                    label="开发调试信息",
                    lines=20,
                    interactive=False,
                    visible=SHOW_DEBUG,
                    elem_id="debug-info",
                )

            with gr.Column(scale=3, elem_classes=["chat-panel", "paper-card"]):
                chatbot = gr.Chatbot(
                    label="User-AI Chat",
                    show_label=False,
                    elem_id="chatbot",
                    type="messages",
                )

                user_input = gr.Textbox(
                    label="Your message",
                    placeholder="说说你想去哪里……",
                    lines=3,
                    max_lines=5,
                    show_label=False,
                    elem_id="user-input",
                )

                submit_click = gr.Button("🌱 开始规划", elem_classes=["primary-button"])
                with gr.Row():
                    confirm_button = gr.Button("✓ 确认计划", elem_classes=["confirm-button"])
                    cancel_button = gr.Button("× 取消计划", elem_classes=["cancel-button"])

                current_plan = gr.Markdown(
                    value="## 当前生活计划\n\n完成规划后，这里将展示路线、日程与预算。",
                    elem_id="current-plan",
                )

                with gr.Accordion(
                    "📒 我的历史计划",
                    open=False,
                ) as history_accordion:
                    history_records = gr.State([])

                    # 优化点：隐藏 label 和 info，去掉重复提示文字
                    history_selector = gr.Dropdown(
                        label="历史计划",
                        show_label=False,
                        choices=[],
                        value=None,
                        interactive=True,
                        allow_custom_value=False,
                    )

                    history_detail = gr.Markdown(
                        value="",
                        elem_id="history-detail",
                    )

        def submit_action():
            return (
                process_message,
                [user_input, chatbot, debug_info, session_id],
                [chatbot, debug_info, session_id, current_plan],
            )

        submit_click.click(*submit_action()).then(
            clear_input, inputs=None, outputs=user_input,
        )

        user_input.submit(*submit_action()).then(
            clear_input, inputs=None, outputs=user_input,
        )

        confirm_button.click(
            lambda: "确认", outputs=user_input,
        ).then(*submit_action()).then(
            clear_input, inputs=None, outputs=user_input,
        )
        cancel_button.click(
            lambda: "取消", outputs=user_input,
        ).then(*submit_action()).then(
            clear_input, inputs=None, outputs=user_input,
        )

        # 展开时加载历史，并自动展示最新一条
        history_accordion.expand(
            fn=load_history_data,
            inputs=session_id,
            outputs=[
                history_selector,
                history_records,
                history_detail,
            ],
        )

        # 用户切换下拉选项时更新详情
        history_selector.input(
            fn=show_history_detail,
            inputs=[
                history_selector,
                history_records,
            ],
            outputs=history_detail,
        )

        scene_prompts = {
            "☕ 咖啡美食": "帮我安排一次咖啡美食探索，",
            "🌿 户外漫游": "帮我规划一次户外漫游，",
            "🛍️ 逛街购物": "帮我安排逛街购物，",
            "🎨 展览活动": "帮我找展览或文化活动，",
            "👨‍👩‍👧 亲子活动": "帮我安排亲子活动，",
            "🎈 朋友聚会": "帮我规划朋友聚会，",
        }
        for button, prompt in zip(scene_buttons, scene_prompts.values()):
            button.click(lambda value=prompt: value, outputs=user_input)

    demo.launch()


if __name__ == "__main__":
    start_gradio()