import gradio as gr
import warnings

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

warnings.filterwarnings("ignore", category=LangChainBetaWarning)

_ = load_dotenv(find_dotenv())

app = init_app(model_name="qwen3.5-35b-a3b")


def _message_text(content) -> str:
    """Normalize string and block-based message content for Gradio Chatbot."""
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




# ★ 修复 5：让 debug_history 有内容可写，便于观测确认/取消流程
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
        # 节点状态包含普通消息、澄清和确认结果，无需依赖模型流事件。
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
        yield snapshot(), debug, current_session_id, plan
    except Exception:
        logging.exception("process_message 失败")
        history[-1]["content"] = "本轮处理失败，请查看后端日志并重试。"
        debug += _dbg_line("ERROR", "工作流执行失败")
        yield snapshot(), debug, current_session_id, None


def clear_input():
    return ""


def load_session_history(current_session_id):
    """Return history for this browser session with a visible empty/error state."""
    if not current_session_id:
        return {"提示": "会话尚未初始化，请刷新页面后再查看。"}
    try:
        plans = PlanRepository().list_for_session(current_session_id)
        if not plans:
            return {
                "提示": (
                    "当前浏览器会话没有已确认并保存的计划。"
                    "请确认计划后再查看；如果刚刷新过页面，旧会话记录会由本地会话 ID 自动恢复。"
                )
            }
        return plans
    except Exception as exc:
        logging.exception("读取当前会话计划历史失败")
        return {"读取失败": str(exc)}


def restore_session(session_code):
    """仅恢复已有计划的会话，避免将其他会话的记录混入当前历史。"""
    code = (session_code or "").strip()
    if len(code) != 32 or any(c not in "0123456789abcdef" for c in code):
        return gr.skip(), gr.skip(), gr.skip(), gr.skip(), gr.skip(), "请输入有效的会话编号。"
    try:
        plans = PlanRepository().list_for_session(code)
        if not plans:
            return gr.skip(), gr.skip(), gr.skip(), gr.skip(), gr.skip(), "该会话没有已保存的计划。"
    except Exception:
        logging.exception("恢复会话失败")
        return gr.skip(), gr.skip(), gr.skip(), gr.skip(), gr.skip(), "恢复失败，请查看后端日志。"
    return code, code, [], None, plans, "已恢复会话，历史计划已载入。"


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

        # ★ 修复 3：BrowserState 负责跨刷新持久化；State 负责本页面生命周期内的强引用。
        #          load_session_history 与 process_message 都从 State 读，杜绝"两个来源读到不同值"。
        browser_session_id = gr.BrowserState(
            default_value=None,
            storage_key="locallife-session-id",
            secret="locallife-browser-session-v1",
        )
        session_id = gr.State(None)

        def init_session(existing_session_id):
            sid = existing_session_id or get_thread_id()
            return sid, sid  # 一个写回 BrowserState，一个写进 State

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

        # ★ 修复 6：不再手动覆盖 elem_classes，避免把 main-layout 冲掉导致布局/溢出问题
        with gr.Row(equal_height=True, elem_classes=["main-layout", "full-height"]):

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
                # ★ 修复 4：显式声明 messages 类型，与后端构造一致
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
                    history_button = gr.Button("📒 我的计划", elem_classes=["history-button"])
                current_plan = gr.JSON(label="当前计划 · 路线 / 日程 / 预算", visible=True)
                # ★ 修复 6：加 elem_id 便于 CSS 定位，防止被父容器裁剪
                saved_plans = gr.JSON(label="本会话历史计划", elem_id="saved-plans")
                with gr.Accordion("恢复已有会话", open=False):
                    session_code = gr.Textbox(label="原会话编号", placeholder="输入原会话的 32 位编号")
                    restore_button = gr.Button("恢复会话")
                    restore_status = gr.Textbox(label="恢复结果", interactive=False)

        # 6. 统一定义事件绑定
        def submit_action():
            return (
                process_message,
                [user_input, chatbot, debug_info, session_id],
                [chatbot, debug_info, session_id, current_plan],
            )

        # 点击发送按钮
        submit_click.click(*submit_action()).then(
            clear_input, inputs=None, outputs=user_input,
        )

        # 回车发送
        user_input.submit(*submit_action()).then(
            clear_input, inputs=None, outputs=user_input,
        )

        # 确认 / 取消：同样走 process_message，session 缺失会在函数内部以可见错误提示呈现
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

        # ★ 修复 1：输出到 saved_plans 前已用 _to_jsonable 处理
        history_button.click(
            load_session_history,
            inputs=session_id,
            outputs=saved_plans,
        )
        restore_button.click(
            restore_session,
            inputs=session_code,
            outputs=[browser_session_id, session_id, chatbot, current_plan, saved_plans, restore_status],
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
