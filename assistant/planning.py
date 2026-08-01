"""Planning：任务规划（意图路由）。"""
from __future__ import annotations

from dataclasses import dataclass, field

from .perception import PerceptionResult


@dataclass
class PlanStep:
    tool: str
    args: dict = field(default_factory=dict)


@dataclass
class Plan:
    intent: str
    steps: list[PlanStep]
    thought: str = ""


def make_plan(perception: PerceptionResult) -> Plan:
    intent = perception.intent

    if intent == "init":
        return Plan(
            intent=intent,
            thought="初始化用户记忆空间并预热知识库组件",
            steps=[PlanStep("initialize", {"user_id": perception.user_id})],
        )

    if intent == "build_kb":
        return Plan(
            intent=intent,
            thought="加载文档并执行 MinerU→切块→BGE→Milvus 流水线",
            steps=[
                PlanStep(
                    "load_documents",
                    {
                        "user_id": perception.user_id,
                        "files": [str(p) for p in perception.files],
                    },
                )
            ],
        )

    if intent == "chat":
        return Plan(
            intent=intent,
            thought="闲聊/问候短路：跳过 RAG 与向量检索，返回预设答复",
            steps=[
                PlanStep(
                    "chat_reply",
                    {"user_id": perception.user_id, "query": perception.query},
                )
            ],
        )

    if intent in ("qa", "clear_qa", "fuzzy_qa"):
        return Plan(
            intent=intent,
            thought=(
                "专业问答：滑动窗口上下文 → 意图路由(chat/clear/fuzzy) → "
                "ReAct(RAG+充足度+Bing) 或 Plan-and-Solve 澄清 → 约束生成 → 幻觉校验"
            ),
            steps=[
                PlanStep(
                    "answer_question",
                    {"user_id": perception.user_id, "query": perception.query, "top_k": 5},
                )
            ],
        )

    if intent == "note":
        return Plan(
            intent=intent,
            thought="持久化学习笔记",
            steps=[
                PlanStep(
                    "save_note",
                    {"user_id": perception.user_id, "content": perception.query},
                )
            ],
        )

    if intent == "stats":
        return Plan(
            intent=intent,
            thought="汇总学习统计",
            steps=[PlanStep("get_stats", {"user_id": perception.user_id})],
        )

    return Plan(intent="unknown", thought="无法识别意图", steps=[])
