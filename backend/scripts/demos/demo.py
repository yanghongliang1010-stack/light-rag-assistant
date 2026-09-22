# =============================================================================
# QA Core 模块说明：backend/scripts/demos/demo.py
# 模块职责：提供 QA Core 的受控运维、验收、演练或数据处理入口。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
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
