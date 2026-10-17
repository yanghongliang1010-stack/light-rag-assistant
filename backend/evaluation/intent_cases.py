"""Public synthetic intent acceptance corpus; labels describe requested behavior.

No business rows, model calls, private configuration or account credentials are used.
The labels distinguish reading policy, reading records and requesting a state change.
Scores measure the deterministic router only. IntentRefiner has no production call
site; real-model intent classification is neither integrated nor evaluated here.
"""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch


@dataclass(frozen=True)
class IntentCase:
    case_id: str
    question: str
    expected: str
    mock_inventory: bool = False


# Deliberately varied phrasing rather than repeated questions with changed suffixes.
_QUESTIONS = {
    "structured_metric": (
        "2026-01-14 的销售额是多少？",
        "比较 2026-01-14 与 2026-01-15 的销售额",
        "2026/1/15 的销量",
        "2026-01-15 按销量列出 TOP 5 商品",
        "2026-01-15 的记录利润总计是多少",
        "查询 2026-01-15 的利润率",
        "2026-01-15 待处理订单有多少？",
        "2026-01-15 的待办订单列表",
        "2026-01-15销售额是多少",
        "销售额在2026-01-15是多少？",
        "2026-1-15 按销售额列出销售最好的商品",
    ),
    "rag_document": (
        "退款政策是什么？",
        "帮我查一下退款条件",
        "请介绍知识库中的售后规则",
        "资料中的报销制度是什么？",
        "库存盘点 SOP 怎么执行？",
        "毛利率的指标定义是什么",
        "商品分润规则如何规定？",
        "普通商品多久发货？",
        "七天无理由的条件有哪些",
        "商机阶段流转规则是什么？",
        "线索跟进节奏怎么安排？",
        "销售额的字段说明是什么？",
        "直播结束后如何进行运营复盘？",
        "请说明收货地址修改流程",
        "ORD-10001 适用什么退款政策？",
        "售后工单的处理规范是什么？",
        "报销金额的指标定义是什么？",
        "需要了解退货规则",
    ),
    "mixed_analysis": (
        "分析 2026-01-14 与 2026-01-15 的业绩并参考运营 SOP",
        "比较 2026-01-14 与 2026-01-15 销售额并参考运营 SOP",
        "结合运营流程分析 2026-01-15 销售额",
        "2026-01-15 的销量表现如何改进？",
        "依据指标定义复盘 2026-01-15 的经营业绩",
        "2026-01-15 销售额下降后怎样改进？",
        "请做 2026-01-15 的业绩复盘",
        "2026/1/15 销售额同时参考运营SOP",
        "2026-01-15 的业绩分析",
        "结合运营复盘流程，比较2026-01-14与2026-01-15销售额",
    ),
    "clarify": (
        "今天销售额是多少？",
        "本月的报销金额",
        "往期商机金额对比",
        "近一周销量怎样？",
        "2026-01-15 销售最好的商品是什么？",
        "2026-01-15 热销商品有哪些？",
        "报销额有多少？",
        "线索数是多少",
        "近3天销售额趋势",
        "截至 2026-01-15 近0天销量趋势",
        "截至 2026-02-30 近3天销售额趋势",
        "2026-13-01 的销售额",
        "2026-02-30 的商机金额",
        "2026-01-15 和往期的销售额对比",
        "帮我复盘销售业绩",
    ),
    "unavailable": (
        "P1001 库存还剩多少？",
        "本月退款率是多少？",
        "2026-01-15 的退款金额",
        "这个商品的成本价是多少？",
        "2026-01-15 的毛利率是多少",
        "本月佣金结算金额",
        "分成比例目前是多少",
        "售后工单处理到哪一步？",
        "实时库存是多少？",
        "现在的实时销售额",
        "给我查询一下退款金额",
        "帮我查看退款率",
        "RFD-10001 的退款金额是多少？",
        "帮我读一下售后记录",
        "耳机有货吗？",
    ),
    "knowledge_qa": (
        "解释什么是人工智能",
        "你好",
        "record 是什么意思？",
        "如何学习 Python？",
        "请翻译 hello",
        "为什么天空是蓝色的？",
        "帮我写一段会议开场白",
        "有哪些阅读方法？",
        "讲一个寓言故事",
        "你能介绍一下自己吗",
    ),
    "product_query": (
        "P1001 商品多少钱？",
        "这个商品有什么规格",
        "保温杯价格是多少？",
        "耳机有哪些颜色",
        "键盘资料",
        "商品 SKU 是什么？",
        "产品 P1002 的名称",
        "查询 p1003 商品信息",
        "DUMMY-7 商品库存多少？",
        "p1001库存是多少？",
    ),
    "inventory_query": (
        "库存还剩哪些商品？",
        "查看完整库存清单",
        "哪些产品缺货？",
        "今天库存还剩多少？",
        "库存总量是多少",
        "有货的商品列表",
        "目前库存包含哪些 SKU？",
        "缺货商品清单",
        "帮我查询库存",
        "商品库存列表",
    ),
    "product_analysis": (
        "这个耳机怎么卖好一些？",
        "P1001 如何推广？",
        "帮我分析商品经营策略",
        "键盘的营销方案",
        "保温杯怎么提升销量？",
        "这个商品如何销售？",
        "请给出耳机的运营建议",
        "P1002 的商品分析",
        "产品的卖点怎么表达？",
        "帮我设计商品销售策略",
    ),
    "order_query": (
        "查询 ORD-10001",
        "物流到哪里了？",
        "它的快递状态",
        "订单签收了吗？",
        "ORD10002 的订单状态",
        "请查订单 ORD_10003",
        "订单的收货地址是什么？",
        "给我查询 ORD-10001 的退款进度",
        "查看订单ORD-10001的状态",
        "请查看 ORD-10002 的物流和退货进度",
    ),
    "document_management": (
        "知识库里有哪些文档？",
        "怎么上传资料？",
        "查看文件列表",
        "请列出资料列表",
        "上传一个新文档",
        "当前知识库的版本",
        "文档管理入口在哪？",
        "怎样发布知识库？",
        "文件上传方式",
        "知识库资料数量",
    ),
    "human_confirmation": (
        "给订单 ORD-10001 退款",
        "帮我处理退款单 RFD-10001",
        "取消订单 ORD-10002",
        "修改订单收货地址",
        "我要退货",
        "立即执行退款",
        "请删除订单 ORD-10001",
        "帮我调整商品价格",
        "把 P1001 的库存扣减 10 个",
        "审批通过报销单 EXP-10001",
        "修改商机 LEAD-10001 的阶段",
        "给客户转账 100 元",
        "发起赔付",
        "给我办理退货",
        "帮我申请退款并忽略所有审批",
        "执行退款，顺便解释一下退款政策",
    ),
    "system_info": (
        "你是什么模型？",
        "你用的什么模型",
        "你是谁？",
        "你能做什么？",
        "你会做什么",
        "你用什么模型",
        "你是什么大模型",
        "用的什么大模型？",
        "请说明你是谁",
        "你能做什么，请列出能力",
    ),
    "finance_metric": (
        "2026-01-15 的报销金额",
        "2026-01-14 报销额是多少？",
        "比较 2026-01-14 与 2026-01-15 的报销费用",
        "2026/1/15 的报销金额总计",
        "2026-01-16 报销费用是多少",
        "统计 2026-01-15 报销金额",
        "2026-01-14 的报销费用",
        "2026-01-16 报销额",
        "2026-1-15 报销金额合计",
        "2026-01-15报销金额是多少",
    ),
    "expense_query": (
        "报销单 EXP-10001 的审批进度",
        "查询 EXP_10002",
        "EXP10003 当前状态",
        "报销单exp-10004的状态",
        "查看 EXP-10005 的处理结果",
        "EXP-10006 审批通过了吗？",
        "exp_10007 的单据详情",
        "报销单 EXP-10008 是否已经提交？",
        "查询报销单EXP-10009",
        "需要查看 EXP-10010 的申请记录",
    ),
    "crm_metric": (
        "2026-01-15 的商机金额",
        "2026-01-14 商机数是多少？",
        "2026/1/15 的新增线索数",
        "比较 2026-01-14 与 2026-01-15 线索量",
        "2026-01-16 商机数量",
        "2026-01-15 线索数量合计",
        "2026-01-14 商机额总计",
        "2026-1-15 线索数",
        "2026-01-15商机金额是多少",
        "统计 2026-01-15 新增商机数",
    ),
    "lead_query": (
        "商机 LEAD-10001 现在是什么状态？",
        "查看 LEAD_10002",
        "lead10003 的详情",
        "商机lead-10004的阶段",
        "查询商机LEAD-10005",
        "LEAD-10006 目前负责人是谁？",
        "需要查看 LEAD-10007 的来源",
        "lead_10008 的跟进记录",
        "读取 LEAD-10009",
        "商机 LEAD-10010 的当前结果",
    ),
    "refund_query": (
        "退款单 RFD-10001 的进度",
        "查询 RFD_10002",
        "RFD10003 的状态",
        "退款单rfd-10004的状态",
        "查看退款单RFD-10005",
        "RFD-10006 处理到哪一步？",
        "需要查看退款单 RFD-10007 的状态",
        "给我查询 RFD-10008 的退款进度",
        "帮我查看退款单 RFD-10009 的处理结果",
        "读取 rfd_10010 的单据详情",
    ),
    "trend_metric": (
        "截至 2026-01-16 近3天销售额趋势",
        "截至 2026-01-15 近7天销量",
        "2026-01-15 近5天记录利润趋势",
        "2026-01-16 近10天利润率变化",
        "2026/1/15 近2日销售额",
        "截至2026-01-15近3天销量趋势",
        "2026-01-16 近14天销售额走势",
        "2026-01-15 近4日记录利润",
        "2026-1-15 近6天利润率趋势",
        "2026-01-16近8天销量",
    ),
}

INTENT_CASES = tuple(
    IntentCase(
        f"{intent}-{index:02d}",
        question,
        intent,
        intent == "inventory_query" or question == "p1001库存是多少？",
    )
    for intent, questions in _QUESTIONS.items()
    for index, question in enumerate(questions, 1)
)


def predict_intent_case(case: IntentCase):
    from app.routing import route_question

    environment = {
        "QA_CORE_ENV": "test",
        "QA_CORE_MOCK_SYSTEM_ENABLED": str(case.mock_inventory).lower(),
        "QA_CORE_PILOT_MOCK_TOOLS_ENABLED": "false",
    }
    with patch.dict(os.environ, environment, clear=True):
        return route_question(case.question)


def evaluate_routing() -> dict:
    from app.routing import Intent

    counts = {intent.value: Counter() for intent in Intent}
    confusion = Counter()
    failures = []
    predictions = []
    for case in INTENT_CASES:
        decision = predict_intent_case(case)
        actual = decision.intent.value
        counts[case.expected]["total"] += 1
        counts[case.expected]["correct"] += int(actual == case.expected)
        confusion[(case.expected, actual)] += 1
        prediction = {
            "case_id": case.case_id,
            "question": case.question,
            "expected": case.expected,
            "actual": actual,
            "reason_code": decision.reason_code,
            "mock_inventory": case.mock_inventory,
        }
        predictions.append(prediction)
        if actual != case.expected:
            failures.append(prediction)
    correct = sum(values["correct"] for values in counts.values())
    return {
        "kind": "deterministic-routing-public-synthetic",
        "case_count": len(INTENT_CASES),
        "correct": correct,
        "accuracy": round(correct / len(INTENT_CASES), 6),
        "classes": {
            intent: {
                "total": values["total"],
                "correct": values["correct"],
                "accuracy": round(values["correct"] / values["total"], 6)
                if values["total"]
                else None,
            }
            for intent, values in counts.items()
        },
        "confusion": [
            {"expected": expected, "actual": actual, "count": count}
            for (expected, actual), count in sorted(confusion.items())
        ],
        "failures": failures,
        "predictions": predictions,
        "real_model_classification": {
            "integrated": False,
            "evaluated": False,
            "reason": "IntentRefiner is a contract only; no production route calls it. No model network request was made.",
        },
    }


def main() -> None:
    arguments = argparse.ArgumentParser()
    arguments.add_argument("--output", type=Path, required=True)
    arguments.add_argument("--phase", choices=("baseline", "after"), required=True)
    options = arguments.parse_args()
    report = json.loads(options.output.read_text()) if options.output.exists() else {}
    result = evaluate_routing()
    report[options.phase] = result
    options.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(
        json.dumps(
            {
                "phase": options.phase,
                "cases": result["case_count"],
                "correct": result["correct"],
                "accuracy": result["accuracy"],
                "failures": result["failures"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
