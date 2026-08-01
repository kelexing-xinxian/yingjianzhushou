"""
讯飞星火智能办公本小助手 — Gradio Web UI
参考：PDF 智能学习助手交互（初始化 → 加载文档 → RAG 问答 / 笔记 / 统计）
启动：python -m assistant.app
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config
from assistant.agent import OfficeBookAgent

try:
    import gradio as gr
except ImportError as exc:  # pragma: no cover
    raise SystemExit("请先安装 Gradio：pip install gradio") from exc


agent = OfficeBookAgent()


def _file_paths(files) -> list[str]:
    if not files:
        return []
    paths: list[str] = []
    for f in files:
        if isinstance(f, str):
            paths.append(f)
        else:
            # gradio File 对象
            paths.append(getattr(f, "name", str(f)))
    return paths


def ui_init(user_id: str):
    result = agent.initialize(user_id or "web_user")
    return result.get("message", str(result))


def ui_load(user_id: str, files):
    paths = _file_paths(files)
    if not paths:
        return "请先选择 PDF/DOCX 文档后再点击「加载文档」。"
    try:
        result = agent.load_documents(user_id or "web_user", paths)
        return result.get("message", str(result))
    except Exception as exc:  # noqa: BLE001
        return f"[错误] 文档加载失败：{exc}"


def ui_ask(user_id: str, query: str, top_k: int, history: list):
    history = history or []
    if not (query or "").strip():
        return history, "", "请输入问题。"
    result = agent.ask(user_id or "web_user", query.strip(), top_k=int(top_k or 5))
    answer = result.get("answer", "")
    evidence = result.get("evidence_markdown", "")
    history = history + [
        {"role": "user", "content": query.strip()},
        {"role": "assistant", "content": answer},
    ]
    return history, "", evidence


def ui_save_note(user_id: str, note: str):
    result = agent.save_note(user_id or "web_user", note)
    if not result.get("ok"):
        return result.get("message", "保存失败"), note
    listed = agent.list_notes(user_id or "web_user")
    return listed.get("message", "已保存"), ""


def ui_refresh_notes(user_id: str):
    return agent.list_notes(user_id or "web_user").get("message", "")


def ui_stats(user_id: str):
    return agent.stats(user_id or "web_user").get("message", "")


def build_demo() -> gr.Blocks:
    title = "讯飞星火智能办公本小助手"
    with gr.Blocks(title=title, theme=gr.themes.Soft()) as demo:
        gr.Markdown(
            f"""
# {title}
基于 **Hello-Agents** 五组件思想构建的办公本知识助理（感知 / 规划 / 行动 / 记忆 / 角色）  
核心能力：知识库构建、RAG 智能问答、学习笔记、学习统计  
参考教程：[Hello-Agents](https://hello-agents.datawhale.cc/#/./README)
"""
        )

        with gr.Tabs():
            # -------- Tab 1 开始使用 --------
            with gr.Tab("开始使用"):
                gr.Markdown("### 1) 初始化助手")
                uid_in = gr.Textbox(label="用户 ID", value="web_user")
                init_btn = gr.Button("初始化助手", variant="primary")
                init_status = gr.Markdown("尚未初始化。")

                gr.Markdown("### 2) 加载 PDF/DOCX 文档，构建知识库")
                files = gr.File(
                    label="选择文档（可多选）",
                    file_count="multiple",
                    file_types=[".pdf", ".docx", ".doc"],
                )
                load_btn = gr.Button("加载文档", variant="primary")
                load_status = gr.Markdown("等待加载文档…")
                gr.Markdown(
                    "提示：可使用仓库内样例 `T2使用说明书.pdf`、`全套资料.docx`。"
                    "首次加载需调用 MinerU 并向量化，耗时取决于文档页数与网络。"
                )

                init_btn.click(ui_init, inputs=[uid_in], outputs=[init_status])
                load_btn.click(ui_load, inputs=[uid_in, files], outputs=[load_status])

            # -------- Tab 2 智能问答 --------
            with gr.Tab("智能问答"):
                chatbot = gr.Chatbot(label="对话", height=420, type="messages")
                with gr.Row():
                    q = gr.Textbox(
                        label="请输入问题",
                        placeholder="例如：如何开机？电磁笔怎么用？X3 Pro 和 X5 Pro 区别？",
                        scale=4,
                    )
                    top_k = gr.Slider(1, 8, value=5, step=1, label="TopK")
                ask_btn = gr.Button("提问", variant="primary")
                evidence = gr.Markdown(label="检索依据")
                ask_btn.click(
                    ui_ask,
                    inputs=[uid_in, q, top_k, chatbot],
                    outputs=[chatbot, q, evidence],
                )
                q.submit(
                    ui_ask,
                    inputs=[uid_in, q, top_k, chatbot],
                    outputs=[chatbot, q, evidence],
                )

            # -------- Tab 3 学习笔记 --------
            with gr.Tab("学习笔记"):
                note_in = gr.Textbox(label="写一条学习笔记", lines=3)
                note_btn = gr.Button("保存笔记", variant="primary")
                note_refresh = gr.Button("刷新笔记列表")
                note_view = gr.Markdown("暂无笔记")
                note_btn.click(ui_save_note, inputs=[uid_in, note_in], outputs=[note_view, note_in])
                note_refresh.click(ui_refresh_notes, inputs=[uid_in], outputs=[note_view])

            # -------- Tab 4 学习统计 --------
            with gr.Tab("学习统计"):
                stats_btn = gr.Button("刷新统计", variant="primary")
                stats_view = gr.Markdown("点击刷新查看统计")
                stats_btn.click(ui_stats, inputs=[uid_in], outputs=[stats_view])

        gr.Markdown(
            f"<sub>工作目录：`{config.ROOT}` · Collection：`{config.COLLECTION_NAME}` · "
            f"Embedding：`{config.BGE_MODEL_ID}`</sub>"
        )
    return demo


def main() -> None:
    config.ensure_dirs()
    demo = build_demo()
    demo.queue().launch(server_name="127.0.0.1", server_port=7860, inbrowser=True)


if __name__ == "__main__":
    main()
