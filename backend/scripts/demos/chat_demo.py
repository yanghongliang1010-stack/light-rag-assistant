# =============================================================================
# QA Core 模块说明：backend/scripts/demos/chat_demo.py
# 模块职责：提供 QA Core 的受控运维、验收、演练或数据处理入口。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""第 2 阶段演示：先配置 .env，再运行 `python3 chat_demo.py`。"""

from pathlib import Path

from app.chat import answer_question
from app.retrieval import TfidfRetriever, load_chunks


def main() -> None:
    question = "RAG 如何降低大模型编造内容的风险？"
    retriever = TfidfRetriever(load_chunks(Path("data/rag_intro.txt")))
    answer = answer_question(question, retriever)

    print(f"问题：{question}\n")
    print(f"回答：{answer.text}\n")
    print("参考来源：")
    for source in answer.sources:
        print(f"- 文本段 {source.position}：{source.text}")


if __name__ == "__main__":
    main()
