"""第 1 阶段演示：运行 `python3 demo.py`。"""

from pathlib import Path

from app.retrieval import TfidfRetriever, load_chunks


def main() -> None:
    question = "如何降低大模型回答时编造内容的风险？"
    chunks = load_chunks(Path("data/rag_intro.txt"))
    results = TfidfRetriever(chunks).search(question, top_k=3)

    print(f"问题：{question}\n")
    print("三段最相关文本：")
    for result in results:
        print(f"\n[{result.position}] 相似度：{result.score:.3f}")
        print(result.text)


if __name__ == "__main__":
    main()
