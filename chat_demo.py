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
