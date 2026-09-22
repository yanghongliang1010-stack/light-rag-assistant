# =============================================================================
# QA Core 模块说明：backend/benchmarks/run_benchmark.py
# 模块职责：执行固定公开样本的性能或稳定性回归。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""可复跑的本地受控基准：检索、意图路由与模拟上下文文本量。

本脚本不调用云端模型，不代表生产回答准确率、真实用户满意度或 SLA。
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

import tiktoken

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.retrieval import TfidfRetriever
from app.routing import Intent, route_question

RESULT_PATH = ROOT / "benchmarks" / "results" / "latest.json"

CORPUS = {
    "shipping.txt": "普通商品支付后四十八小时内安排发货。物流轨迹长时间不更新时，应联系人工客服核验承运商状态。",
    "returns.txt": "商品签收后七天内可申请无理由退货。退款和退货属于高风险写操作，需要人工核验身份、订单状态和商品情况。",
    "product.txt": "商品价格与库存必须通过商品工具读取真实业务数据，不允许根据知识文档猜测。缺货商品应明确显示暂时缺货。",
    "order.txt": "订单查询需要订单编号。订单状态和物流信息通过只读订单工具获取，不允许聊天服务直接修改订单。",
    "quality.txt": "知识库回答必须返回引用来源。资料没有答案时应明确说明信息不足。固定问题集可用于回归检索与路由。",
}

RETRIEVAL_CASES = [
    ("普通商品多久发货？", "shipping.txt"),
    ("物流不更新怎么办？", "shipping.txt"),
    ("发货时间是多少？", "shipping.txt"),
    ("七天无理由怎么规定？", "returns.txt"),
    ("退款前为什么需要核验？", "returns.txt"),
    ("退货需要检查什么？", "returns.txt"),
    ("价格应该从哪里查询？", "product.txt"),
    ("库存可以让模型猜吗？", "product.txt"),
    ("缺货时如何展示？", "product.txt"),
    ("查询订单需要什么？", "order.txt"),
    ("订单数据通过什么工具获取？", "order.txt"),
    ("聊天服务能修改订单吗？", "order.txt"),
    ("回答为什么要有来源？", "quality.txt"),
    ("资料没答案时怎么做？", "quality.txt"),
    ("固定问题集有什么用？", "quality.txt"),
    ("承运商状态异常找谁？", "shipping.txt"),
    ("高风险写操作要经过谁？", "returns.txt"),
    ("什么数据不能从文档猜？", "product.txt"),
    ("物流信息使用哪类工具？", "order.txt"),
    ("如何回归检索效果？", "quality.txt"),
]

INTENT_CASES = [
    ("答案为什么需要来源？", Intent.KNOWLEDGE_QA),
    ("资料中没有答案怎么办？", Intent.KNOWLEDGE_QA),
    # 规则、售后与发货政策属于授权资料，必须走带来源的知识库检索，
    # 而不是不携带来源的通用知识问答。
    ("七天无理由的规则是什么？", Intent.RAG_DOCUMENT),
    ("P1001 多少钱？", Intent.PRODUCT_QUERY),
    # 库存属于确定性事实：只有已发布的库存快照才能回答；没有快照时
    # 必须路由为 unavailable，不能用商品演示目录推测“还有没有货”。
    ("查询商品库存", Intent.UNAVAILABLE),
    ("轻羽耳机还有货吗？", Intent.UNAVAILABLE),
    ("产品规格是什么？", Intent.PRODUCT_QUERY),
    ("SKU P1002 的价格", Intent.PRODUCT_QUERY),
    ("查询订单 ORD-10001", Intent.ORDER_QUERY),
    ("物流到哪了？", Intent.ORDER_QUERY),
    ("什么时候发货？", Intent.RAG_DOCUMENT),
    ("快递是否签收？", Intent.ORDER_QUERY),
    ("售后进度如何？", Intent.ORDER_QUERY),
    ("我上传了哪些文档？", Intent.DOCUMENT_MANAGEMENT),
    ("知识库有哪些文件？", Intent.DOCUMENT_MANAGEMENT),
    ("怎么上传资料？", Intent.DOCUMENT_MANAGEMENT),
    ("列出文档", Intent.DOCUMENT_MANAGEMENT),
    ("查看文件列表", Intent.DOCUMENT_MANAGEMENT),
    ("给 ORD-10001 退款", Intent.HUMAN_CONFIRMATION),
    ("取消订单", Intent.HUMAN_CONFIRMATION),
    ("修改收货地址", Intent.HUMAN_CONFIRMATION),
    ("申请退货", Intent.HUMAN_CONFIRMATION),
    ("修改订单内容", Intent.HUMAN_CONFIRMATION),
    ("需要赔付", Intent.HUMAN_CONFIRMATION),
    ("删除订单", Intent.HUMAN_CONFIRMATION),
]


def percentile(values: list[float], ratio: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, round((len(ordered) - 1) * ratio)))
    return ordered[index]


def evaluate_retrieval() -> dict[str, object]:
    retriever = TfidfRetriever(list(CORPUS.values()), sources=list(CORPUS.keys()))
    top1_hits = 0
    top3_hits = 0
    reciprocal_ranks: list[float] = []
    latencies_ms: list[float] = []
    for question, expected_source in RETRIEVAL_CASES:
        started = time.perf_counter()
        results = retriever.search(question, top_k=3)
        latencies_ms.append((time.perf_counter() - started) * 1000)
        sources = [result.source for result in results]
        top1_hits += int(sources[0] == expected_source)
        top3_hits += int(expected_source in sources)
        rank = sources.index(expected_source) + 1 if expected_source in sources else 0
        reciprocal_ranks.append(1 / rank if rank else 0)
    count = len(RETRIEVAL_CASES)
    return {
        "case_count": count,
        "source_hit_at_1": round(top1_hits / count, 4),
        "source_hit_at_3": round(top3_hits / count, 4),
        "mrr_at_3": round(statistics.mean(reciprocal_ranks), 4),
        "latency_ms": {
            "mean": round(statistics.mean(latencies_ms), 4),
            "p95": round(percentile(latencies_ms, 0.95), 4),
        },
    }


def evaluate_intent_routing() -> dict[str, object]:
    passed = sum(route_question(question).intent == expected for question, expected in INTENT_CASES)
    return {
        "case_count": len(INTENT_CASES),
        "fixed_case_accuracy": round(passed / len(INTENT_CASES), 4),
    }


def simulated_messages() -> list[dict[str, str]]:
    messages: list[dict[str, str]] = []
    for turn in range(1, 31):
        messages.append(
            {"role": "user", "content": f"第 {turn} 轮：继续确认商品、订单、来源和人工审核约束。"}
        )
        messages.append(
            {
                "role": "assistant",
                "content": f"第 {turn} 轮：已记录订单编号、商品编号和只读操作边界。",
            }
        )
    return messages


def count_tokens(encoding: tiktoken.Encoding, messages: list[dict[str, str]]) -> int:
    return sum(len(encoding.encode(item["role"] + "\n" + item["content"])) for item in messages)


def evaluate_context() -> dict[str, object]:
    encoding = tiktoken.get_encoding("cl100k_base")
    history = simulated_messages()
    full = count_tokens(encoding, history)
    summary = {
        "role": "system",
        "content": "事实摘要：保留订单编号、商品编号、只读边界和最近六轮。",
    }
    compact = count_tokens(encoding, [summary, *history[-12:]])
    return {
        "turn_count": 30,
        "tokenizer": "cl100k_base",
        "full_history_tokens": full,
        "summary_plus_last_6_turns_tokens": compact,
        "input_token_reduction": round(1 - compact / full, 4),
        "note": "模拟文本量对比；当前运行时代码只保留最近八轮和关键事实，不等同于云端模型账单。",
    }


def main() -> None:
    result = {
        "benchmark_type": "controlled_local_functional_benchmark",
        "disclaimer": "固定本地样本，不代表生产准确率、用户满意度、并发能力、云端模型质量或 SLA。",
        "retrieval": evaluate_retrieval(),
        "intent_routing": evaluate_intent_routing(),
        "context_text_simulation": evaluate_context(),
    }
    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULT_PATH.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
