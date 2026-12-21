
import gradio as gr
import warnings

from dotenv import load_dotenv, find_dotenv
from langchain_core.messages import HumanMessage, AIMessage
from langchain_core._api.beta_decorator import LangChainBetaWarning

from graph.graph import init_app
from utils.helper import save_chat_history, get_thread_id
from database.repository import PlanRepository
import logging
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

warnings.filterwarnings("ignore", category=LangChainBetaWarning)

_ = load_dotenv(find_dotenv())

app = init_app(model_name="qwen3.5-35b-a3b")

# 异步生成器核心
async def process_message(
    user_message,
    chatbot_history,
    debug_history,
    current_session_id,
):
    """
    处理用户消息。

    每个 Gradio 会话使用独立的 LangGraph thread_id，
    避免不同用户共享同一份 Graph State。
    """

    # 1. 确保当前 Gradio 会话拥有独立 ID
    if not current_session_id:
        current_session_id = get_thread_id()

    # 2. 根据当前会话 ID 创建 LangGraph config
    config = {
        "configurable": {
            "thread_id": current_session_id
        }
    }

    print("current_session_id:", current_session_id)

    chatbot_history = chatbot_history or []
    debug_history = debug_history or ""

    chatbot_history.append((user_message, None))

    formatted_user_message = HumanMessage(content=user_message)
    assistant_content=""


    print("formatted_user_message:", formatted_user_message)

    # 3. 执行 LangGraph 流式调用
    async for event in app.astream_events(
            {"messages": formatted_user_message, "session_id": current_session_id},
            config=config,
            version="v1",
    ):
        kind = event["event"]
        metadata = event.get("metadata", {})
        node_name = metadata.get("langgraph_node")

        # 1. 处理最终回复节点的流式输出
        if kind == "on_chat_model_stream":
            if node_name != "generate_response":
                continue

            content = event["data"]["chunk"].content

            if isinstance(content, str) and content:
                assistant_content += content

                chatbot_history[-1] = (
                    chatbot_history[-1][0],
                    assistant_content,
                )

                yield chatbot_history, debug_history, current_session_id

        # 2. 工具开始
        elif kind == "on_tool_start":
            debug_history += (
                f"Starting tool: {event['name']} "
                f"with inputs: {event['data'].get('input')}\n"
            )

            yield chatbot_history, debug_history, current_session_id

        # 3. 工具结束
        elif kind == "on_tool_end":
            debug_history += (
                f"Done tool: {event['name']}\n"
                f"Tool output: {event['data'].get('output')}\n"
                "--\n"
            )

            yield chatbot_history, debug_history, current_session_id

        # 4. 处理普通节点产生的 AI 回复
        elif kind == "on_chain_end":
            if node_name not in {
                "extract_tasks",
                "check_information",
                "generate_response",
            }:
                continue

            output = event["data"].get("output")

            if not isinstance(output, dict):
                continue

            messages = output.get("messages", [])

            if isinstance(messages, (AIMessage, HumanMessage)):
                messages = [messages]

            if not isinstance(messages, list):
                continue

            # 只取当前节点输出中的最后一条 AI 回复
            latest_ai_message = next(
                (
                    message
                    for message in reversed(messages)
                    if isinstance(message, AIMessage)
                ),
                None,
            )

            if latest_ai_message is None:
                continue

            content = latest_ai_message.content

            if not isinstance(content, str) or not content.strip():
                continue

            # 避免流式输出和节点结束事件重复展示
            if content == assistant_content:
                continue

            assistant_content = content

            chatbot_history[-1] = (
                chatbot_history[-1][0],
                content,
            )

            yield chatbot_history, debug_history, current_session_id

def clear_input():
    return ""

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

        # 4. 创建 Gradio 会话状态
        session_id = gr.State(value=None)

        # 5. 页面加载时，为当前 Gradio 会话生成独立 ID
        def init_session():
            new_session_id = get_thread_id()
            print("初始化 Gradio Session:", new_session_id)
            return new_session_id

        demo.load(
            fn=init_session,
            inputs=None,
            outputs=session_id,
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

        with gr.Row(equal_height=True, elem_classes=["main-layout"]) as chat_interface:

            chat_interface.elem_classes = ["full-height"]

            # 左侧 Debug 信息
            with gr.Column(scale=1, elem_classes=["side-panel", "paper-card"]):

                debug_info = gr.Textbox(
                    label="Debug Info",
                    lines=30,
                    interactive=False,
                    elem_id="debug-info",
                )

            # 右侧聊天区域
            with gr.Column(scale=3, elem_classes=["chat-panel", "paper-card"]):

                chatbot = gr.Chatbot(
                    label="User-AI Chat",
                    show_label=False,
                    elem_id="chatbot",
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
                    history_button = gr.Button("📒 我的计划", elem_classes=["history-button"])
                saved_plans = gr.JSON(label="本会话历史计划")

        # 6. 统一定义事件绑定
        def submit_action():
            return (
                process_message,
                [
                    user_input,
                    chatbot,
                    debug_info,
                    session_id,
                ],
                [
                    chatbot,
                    debug_info,
                    session_id,
                ],
            )

        # 点击发送按钮
        submit_click.click(
            *submit_action()
        ).then(
            clear_input,
            inputs=None,
            outputs=user_input,
        )

        # 回车发送
        user_input.submit(
            *submit_action()
        ).then(
            clear_input,
            inputs=None,
            outputs=user_input,
        )

        # Confirmation actions share the same conversation and session pipeline.
        confirm_button.click(
            lambda: "确认",
            outputs=user_input,
        ).then(*submit_action()).then(
            clear_input, inputs=None, outputs=user_input,
        )
        cancel_button.click(
            lambda: "取消",
            outputs=user_input,
        ).then(*submit_action()).then(
            clear_input, inputs=None, outputs=user_input,
        )

        history_button.click(
            lambda current_session_id: PlanRepository().list_for_session(
                current_session_id
            ),
            inputs=session_id,
            outputs=saved_plans,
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
