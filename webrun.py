
import gradio as gr
import warnings

from dotenv import load_dotenv, find_dotenv
from langchain_core.messages import HumanMessage, AIMessage
from langchain_core._api.beta_decorator import LangChainBetaWarning

from graph.graph import init_app
from utils.helper import save_chat_history, get_thread_id
import logging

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

    with gr.Blocks() as demo:

        gr.Markdown("# 基于 LangGraph 的本地生活规划助手")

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

        with gr.Row(equal_height=True) as chat_interface:

            chat_interface.elem_classes = ["full-height"]

            # 左侧 Debug 信息
            with gr.Column(scale=1):

                debug_info = gr.Textbox(
                    label="Debug Info",
                    lines=30,
                    interactive=False,
                    elem_id="debug-info",
                )

            # 右侧聊天区域
            with gr.Column(scale=3):

                chatbot = gr.Chatbot(
                    label="User-AI Chat",
                    show_label=False,
                    elem_id="chatbot",
                )

                user_input = gr.Textbox(
                    label="Your message",
                    placeholder="Type your message here",
                    lines=3,
                    max_lines=5,
                    show_label=False,
                    elem_id="user-input",
                )

                submit_click = gr.Button("Send")
                with gr.Row():
                    confirm_button = gr.Button("确认计划")
                    cancel_button = gr.Button("取消计划")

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

    demo.launch()


if __name__ == "__main__":
    start_gradio()
