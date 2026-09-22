# =============================================================================
# QA Core 模块说明：backend/benchmarks/run_extended_retrieval_benchmark.py
# 模块职责：执行固定公开样本的性能或稳定性回归。
# 主要流程：由对应入口加载，完成本模块的输入校验、业务处理或回归验证。
# 使用边界：仅处理本模块职责；修改后应运行关联自动化检查。
# =============================================================================
"""扩充语料的本地检索基准：58 篇文档、120 条标注问题。

`run_benchmark.py` 的检索部分只在 5 篇单段文档上评测 20 条问题，有效候选数等于全量语料，
Top-1 命中率没有区分度。本脚本把语料扩到 58 篇、问题扩到 120 条，覆盖零售运营的
物流、退换货、退款、商品、订单、客服、财务分润、会员、发票、直播和数据口径 11 个子域，
用于观察检索在语料变大后的真实表现。

不调用云端模型，只评测本地 TF-IDF 链路。这是可重复的固定样本回归，
不代表真实用户问题的解决率、线上流量表现或 SLA；语料与问题均为公开模拟内容，不含真实业务数据。
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.retrieval import TfidfRetriever  # noqa: E402

RESULT_PATH = ROOT / "benchmarks" / "results" / "extended_retrieval_latest.json"

CORPUS = {
    # 物流与发货
    "shipping_normal.txt": (
        "普通商品在支付成功后四十八小时内安排发货，预售商品以商品详情页标注的发货日期为准。"
        "节假日和大促期间发货时效顺延一至三个工作日。"
    ),
    "shipping_tracking.txt": (
        "物流轨迹超过七十二小时没有更新时，应先联系承运商核验包裹状态，确认丢件后再为顾客补发或退款。"
        "顾客自行要求中途改址的，需要承担二次转运费用。"
    ),
    "shipping_carrier.txt": (
        "合作承运商包括顺丰、中通和圆通，偏远地区默认使用邮政小包。"
        "承运商由系统按收货地址自动匹配，运营人员不得手工指定以规避运费差额。"
    ),
    "shipping_cost.txt": (
        "单笔订单满九十九元包邮，未满额收取八元基础运费。"
        "新疆、西藏、内蒙古等偏远地区统一收取十五元，该费用不计入销售额统计口径。"
    ),
    "shipping_lost.txt": (
        "确认丢件后，补发优先于退款。补发需要在订单备注中记录承运商赔付单号，"
        "同一订单只允许补发一次，二次丢件必须升级为人工处理。"
    ),
    "shipping_address.txt": (
        "发货前顾客可以修改收货地址，发货后只能通过承运商改址。"
        "改址产生的费用由责任方承担，具体以客服工单记录为准。"
    ),
    # 退换货
    "returns_seven_days.txt": (
        "商品签收后七天内可申请无理由退货，起算时间以物流签收时间为准。"
        "无理由退货的商品应当保持完好，不影响二次销售。"
    ),
    "returns_verify.txt": (
        "退款和退货属于高风险写操作，必须经过人工核验身份、订单状态和商品情况，"
        "系统不提供任何直接写入接口。"
    ),
    "returns_quality.txt": (
        "因质量问题退货的，来回运费由商家承担；非质量问题的无理由退货，"
        "退回运费由顾客承担，已产生的发货运费不予退还。"
    ),
    "returns_special.txt": (
        "贴身衣物、食品、定制商品和已拆封的化妆品不支持无理由退货，"
        "商品详情页必须提前标注该限制，未标注的按可退处理。"
    ),
    "returns_process.txt": (
        "退货流程为提交申请、客服审核、顾客寄回、仓库验收、财务退款五个步骤。"
        "任一环节超过五个工作日未流转，系统自动提醒。"
    ),
    "returns_exchange.txt": (
        "换货只在同款商品内进行，颜色和尺码可以更换。换货商品缺货时，"
        "客服应主动告知并转为退货退款处理。"
    ),
    # 退款
    "refund_timing.txt": (
        "仓库验收通过后三个工作日内发起退款，退款到账时间取决于支付渠道，"
        "微信和支付宝通常当日到账，银行卡为一到七个工作日。"
    ),
    "refund_partial.txt": (
        "部分退款仅适用于多件订单中的个别商品，退款金额按商品实付金额计算，"
        "分摊的优惠券金额不予退还。"
    ),
    "refund_reject.txt": (
        "顾客申请退款被驳回时，必须在驳回原因中写明具体条款依据，不允许只写不符合条件。"
        "顾客可以就驳回结果发起一次申诉。"
    ),
    "refund_risk.txt": (
        "同一账号三十天内申请退款超过五次的，标记为高风险账号，"
        "后续退款申请一律转入人工复核，不得由系统自动通过。"
    ),
    "refund_evidence.txt": (
        "退款审核需要留存证据链，包括订单编号、物流签收记录、商品照片和客服沟通记录，"
        "证据缺失时不得直接退款。"
    ),
    # 商品与库存
    "product_price.txt": (
        "商品价格与库存必须通过商品工具读取真实业务数据，不允许根据知识文档猜测。"
        "价格以系统当日快照为准，历史价格仅用于趋势分析。"
    ),
    "product_stock.txt": (
        "库存数据每小时同步一次，秒杀和大促期间改为五分钟同步。"
        "缺货商品应明确显示暂时缺货，不得显示为零库存造成误解。"
    ),
    "product_sku.txt": (
        "每个商品至少维护一个 SKU 编码，SKU 编码一经启用不得修改，"
        "商品下架后编码保留用于历史订单追溯。"
    ),
    "product_category.txt": (
        "商品分为服饰、美妆、食品、家居和数码五个一级类目，类目决定退货规则和运费模板，"
        "调整类目需要运营主管审批。"
    ),
    "product_cost.txt": (
        "商品成本价仅对财务和运营主管可见，客服和主播端不展示成本价。"
        "成本价变更需要保留变更人和变更时间。"
    ),
    "product_offline.txt": (
        "商品下架前应确认没有在途订单，存在未发货订单时必须先处理完毕再下架，"
        "避免出现无法发货的订单。"
    ),
    # 订单
    "order_query.txt": (
        "订单查询需要订单编号，订单状态和物流信息通过只读订单工具获取，不允许聊天服务直接修改订单。"
    ),
    "order_status.txt": (
        "订单状态包括待付款、待发货、已发货、已完成、已取消和退款中六种，"
        "状态流转只能在订单系统内完成，不允许人工跳转状态。"
    ),
    "order_cancel.txt": (
        "待发货状态的订单可以取消，已发货订单不能取消只能走退货流程。取消订单后占用库存自动释放。"
    ),
    "order_merge.txt": (
        "同一收货地址和同一收货人在二十分钟内提交的多笔订单可以合并发货，"
        "合并后只保留一个主订单编号用于物流查询。"
    ),
    "order_remark.txt": (
        "订单备注仅用于记录客户特殊要求，不得写入身份证号、银行卡号等敏感信息，"
        "备注内容会在订单归档时脱敏。"
    ),
    # 售后与客服
    "service_sla.txt": (
        "客服首次响应时间不超过三分钟，复杂问题二十四小时内给出处理方案，"
        "超时未响应的工单升级至客服主管。"
    ),
    "service_complaint.txt": (
        "投诉工单按照服务态度、商品质量、物流时效和售后处理四类归因，"
        "归因结果每月汇总用于改进供应商和承运商考核。"
    ),
    "service_compensation.txt": (
        "赔付标准为订单实付金额的百分之十到百分之三十，单笔赔付上限两百元，"
        "超出上限必须由运营负责人审批。"
    ),
    "service_transfer.txt": (
        "机器人无法解决的问题转人工时，必须携带完整的对话上下文，不允许让顾客重复描述一次问题。"
    ),
    "service_record.txt": (
        "客服沟通记录保存不少于一年，用于售后争议举证，记录中不得包含与业务无关的顾客隐私内容。"
    ),
    "service_escalation.txt": (
        "涉及媒体曝光、平台投诉和批量质量问题的工单，必须在一小时内升级至运营负责人，"
        "不得由一线客服自行处理。"
    ),
    # 财务与分润
    "finance_metric.txt": (
        "销售额指已支付订单的实付金额合计，净销售额需要扣除退款金额和优惠券分摊金额，"
        "两个口径不得混用。"
    ),
    "finance_margin.txt": (
        "毛利率等于净销售额减去商品成本后除以净销售额，"
        "计算时必须使用同一数据日期的成本和销售额快照。"
    ),
    "finance_share.txt": (
        "主播分润按照净销售额乘以约定比例计算，退货订单的分润在退款完成后的次月统一冲减，"
        "不允许当月直接扣减。"
    ),
    "finance_settlement.txt": (
        "结算周期为自然月，次月五日前完成对账，对账差异超过千分之三时必须暂停结算并核查原始数据。"
    ),
    "finance_cost_split.txt": (
        "运费、包装费和平台佣金计入经营成本，不计入商品成本，核算毛利时需要单独列示避免口径混淆。"
    ),
    "finance_audit.txt": (
        "所有金额相关的查询必须返回数据日期和统计口径，无法确认口径的数值不得对外提供。"
    ),
    # 会员与积分
    "member_level.txt": (
        "会员分为普通、银卡、金卡和黑卡四级，升级依据为近十二个月累计实付金额，"
        "降级在每个自然年年初评估一次。"
    ),
    "member_point.txt": (
        "消费一元累计一积分，积分可用于抵扣订单金额，一百积分抵扣一元，"
        "单笔订单抵扣不超过订单金额的百分之三十。"
    ),
    "member_coupon.txt": (
        "优惠券分为满减券和折扣券，不可叠加使用，与积分抵扣可以同时使用，具体以券面说明为准。"
    ),
    "member_privacy.txt": (
        "会员手机号和收货地址属于个人信息，查询和导出必须经过授权，导出文件需要加密并记录导出人。"
    ),
    # 发票
    "invoice_type.txt": (
        "支持开具电子普通发票和增值税专用发票，专用发票需要顾客提供完整的开票资料并经过财务审核。"
    ),
    "invoice_timing.txt": (
        "电子发票在订单完成后自动开具并发送至预留邮箱，专票在审核通过后五个工作日内寄出。"
    ),
    "invoice_red.txt": (
        "退货完成后需要开具红字发票冲销原发票，跨月冲销的必须由财务在税务系统中先行申请。"
    ),
    "invoice_change.txt": (
        "发票抬头或税号填错时，当月可以直接作废重开，跨月只能开具红字发票后重新开具。"
    ),
    # 直播运营
    "live_schedule.txt": (
        "直播排期提前三天确定，包含场次时间、主讲商品和专属优惠，排期变更需要通知运营和客服团队。"
    ),
    "live_stock.txt": (
        "直播专属库存在开播前单独锁定，未售完的库存在直播结束后两小时内释放回公共库存。"
    ),
    "live_price.txt": (
        "直播价不得低于商品成本价，需要低于日常价的必须在排期审批时说明理由和补贴来源。"
    ),
    "live_replay.txt": (
        "直播回放保存三十天，用于复盘和售后举证，回放中涉及的顾客信息在对外使用前需要脱敏。"
    ),
    "live_review.txt": (
        "每场直播结束后需要完成复盘，记录观看人数、成交金额、退款率和主要问题，"
        "复盘结论用于下一场排期调整。"
    ),
    # 数据口径
    "metrics_intent.txt": (
        "经营数据类问题必须由结构化查询计算，规则和说明类问题进入知识库检索，"
        "两类问题不得混用同一个回答链路。"
    ),
    "metrics_trend.txt": (
        "趋势分析默认使用三十一天窗口，对比口径为同比和环比，样本天数不足时不得给出趋势结论。"
    ),
    "metrics_missing.txt": (
        "数据缺失时必须明确说明缺失范围，不允许用零值代替缺失值，也不允许根据历史数据推断当期数值。"
    ),
    "metrics_version.txt": (
        "每个数据版本对应一次导入批次，答案中应当返回数据版本号，便于从结论追溯到原始导入记录。"
    ),
    "metrics_real_time.txt": (
        "实时看板数据仅用于运营观察，不作为结算依据，结算一律以经过对账的月度数据版本为准。"
    ),
}

RETRIEVAL_CASES = [
    # 物流与发货
    ("普通商品多久发货？", "shipping_normal.txt"),
    ("预售商品的发货时间怎么定？", "shipping_normal.txt"),
    ("大促期间发货会延迟吗？", "shipping_normal.txt"),
    ("物流几天不更新该怎么处理？", "shipping_tracking.txt"),
    ("顾客中途改地址费用谁出？", "shipping_tracking.txt"),
    ("丢件之后是补发还是退款？", "shipping_lost.txt"),
    ("合作承运商有哪些？", "shipping_carrier.txt"),
    ("偏远地区用哪家快递？", "shipping_carrier.txt"),
    ("运营能自己指定快递公司吗？", "shipping_carrier.txt"),
    ("多少钱可以包邮？", "shipping_cost.txt"),
    ("偏远地区的运费怎么算？", "shipping_cost.txt"),
    ("发货后还能改收货地址吗？", "shipping_address.txt"),
    # 退换货
    ("七天无理由怎么规定的？", "returns_seven_days.txt"),
    ("无理由退货的七天从哪天算？", "returns_seven_days.txt"),
    ("退款前为什么需要核验？", "returns_verify.txt"),
    ("退货需要检查哪些内容？", "returns_verify.txt"),
    ("质量问题退货运费谁承担？", "returns_quality.txt"),
    ("无理由退货的运费怎么算？", "returns_quality.txt"),
    ("哪些商品不支持无理由退货？", "returns_special.txt"),
    ("商品页没标注不能退货怎么办？", "returns_special.txt"),
    ("退货要经过哪几步？", "returns_process.txt"),
    ("退货流程多久没流转会被提醒？", "returns_process.txt"),
    ("换货可以换别的款式吗？", "returns_exchange.txt"),
    ("换货缺货怎么处理？", "returns_exchange.txt"),
    # 退款
    ("退款多久到账？", "refund_timing.txt"),
    ("微信退款什么时候到？", "refund_timing.txt"),
    ("部分退款怎么算金额？", "refund_partial.txt"),
    ("优惠券部分退不退？", "refund_partial.txt"),
    ("驳回退款要写什么？", "refund_reject.txt"),
    ("退款被拒还能申诉吗？", "refund_reject.txt"),
    ("频繁退款会有什么后果？", "refund_risk.txt"),
    ("退款需要留哪些证据？", "refund_evidence.txt"),
    ("证据不全可以直接退款吗？", "refund_evidence.txt"),
    ("退款审核看哪些材料？", "refund_evidence.txt"),
    # 商品与库存
    ("价格应该从哪里查询？", "product_price.txt"),
    ("库存可以让模型猜测吗？", "product_price.txt"),
    ("历史价格能用来做什么？", "product_price.txt"),
    ("库存数据多久同步一次？", "product_stock.txt"),
    ("缺货时页面怎么显示？", "product_stock.txt"),
    ("SKU 编码可以修改吗？", "product_sku.txt"),
    ("下架商品的编码还保留吗？", "product_sku.txt"),
    ("商品分哪几个一级类目？", "product_category.txt"),
    ("类目会影响什么规则？", "product_category.txt"),
    ("谁可以看商品成本价？", "product_cost.txt"),
    ("成本价变更要记录什么？", "product_cost.txt"),
    ("有未发货订单能直接下架吗？", "product_offline.txt"),
    # 订单
    ("查询订单需要什么信息？", "order_query.txt"),
    ("订单数据通过什么工具获取？", "order_query.txt"),
    ("聊天服务能直接改订单吗？", "order_query.txt"),
    ("订单一共有几种状态？", "order_status.txt"),
    ("订单状态能人工跳过吗？", "order_status.txt"),
    ("什么状态的订单可以取消？", "order_cancel.txt"),
    ("取消订单后库存会释放吗？", "order_cancel.txt"),
    ("多笔订单可以合并发货吗？", "order_merge.txt"),
    ("合并后物流查哪个单号？", "order_merge.txt"),
    ("订单备注不能写什么？", "order_remark.txt"),
    # 售后与客服
    ("客服首次响应要求多久？", "service_sla.txt"),
    ("复杂问题多久要给方案？", "service_sla.txt"),
    ("工单超时会怎么处理？", "service_sla.txt"),
    ("投诉分哪几类归因？", "service_complaint.txt"),
    ("归因结果拿来做什么？", "service_complaint.txt"),
    ("赔付标准是多少？", "service_compensation.txt"),
    ("赔付有上限吗？", "service_compensation.txt"),
    ("转人工时要带上什么？", "service_transfer.txt"),
    ("能让顾客重复描述问题吗？", "service_transfer.txt"),
    ("客服记录保存多久？", "service_record.txt"),
    ("哪些工单要一小时内上报？", "service_escalation.txt"),
    ("一线客服能自己处理舆情吗？", "service_escalation.txt"),
    # 财务与分润
    ("销售额和净销售额的区别？", "finance_metric.txt"),
    ("净销售额要扣掉什么？", "finance_metric.txt"),
    ("毛利率怎么计算？", "finance_margin.txt"),
    ("算毛利要注意什么？", "finance_margin.txt"),
    ("主播分润按什么算？", "finance_share.txt"),
    ("退货后分润怎么处理？", "finance_share.txt"),
    ("结算周期是怎么定的？", "finance_settlement.txt"),
    ("对账差异多大要暂停结算？", "finance_settlement.txt"),
    ("运费属于商品成本吗？", "finance_cost_split.txt"),
    ("平台佣金记在哪个口径？", "finance_cost_split.txt"),
    ("金额查询必须返回什么？", "finance_audit.txt"),
    ("口径不明的数字能对外给吗？", "finance_audit.txt"),
    # 会员与积分
    ("会员有几个等级？", "member_level.txt"),
    ("会员怎么升级？", "member_level.txt"),
    ("会员多久降级一次？", "member_level.txt"),
    ("积分怎么累积？", "member_point.txt"),
    ("积分能抵扣多少钱？", "member_point.txt"),
    ("优惠券可以叠加吗？", "member_coupon.txt"),
    ("优惠券和积分能一起用吗？", "member_coupon.txt"),
    ("导出会员信息要注意什么？", "member_privacy.txt"),
    # 发票
    ("能开哪几种发票？", "invoice_type.txt"),
    ("开专票需要什么？", "invoice_type.txt"),
    ("电子发票什么时候开？", "invoice_timing.txt"),
    ("专票多久寄出？", "invoice_timing.txt"),
    ("退货后发票怎么处理？", "invoice_red.txt"),
    ("跨月冲销发票要做什么？", "invoice_red.txt"),
    ("发票抬头写错了怎么办？", "invoice_change.txt"),
    ("跨月能直接作废发票吗？", "invoice_change.txt"),
    # 直播运营
    ("直播排期提前多久确定？", "live_schedule.txt"),
    ("直播排期包含哪些内容？", "live_schedule.txt"),
    ("直播专属库存怎么管理？", "live_stock.txt"),
    ("未售完的库存什么时候释放？", "live_stock.txt"),
    ("直播价有什么底线？", "live_price.txt"),
    ("低于日常价要说明什么？", "live_price.txt"),
    ("直播回放保存多久？", "live_replay.txt"),
    ("回放对外使用要注意什么？", "live_replay.txt"),
    ("直播复盘要记录什么？", "live_review.txt"),
    ("复盘结论有什么用？", "live_review.txt"),
    # 数据口径
    ("经营数据类问题怎么算？", "metrics_intent.txt"),
    ("规则类问题走哪条链路？", "metrics_intent.txt"),
    ("结构化查询和检索怎么分工？", "metrics_intent.txt"),
    ("趋势分析默认多长窗口？", "metrics_trend.txt"),
    ("比对口径有哪几种？", "metrics_trend.txt"),
    ("样本不够能给趋势结论吗？", "metrics_trend.txt"),
    ("数据缺失时怎么表述？", "metrics_missing.txt"),
    ("能用零代替缺失值吗？", "metrics_missing.txt"),
    ("可以按历史数据推测当期吗？", "metrics_missing.txt"),
    ("数据版本号有什么用？", "metrics_version.txt"),
    ("怎么从结论追溯到导入记录？", "metrics_version.txt"),
    ("答案要返回数据日期吗？", "metrics_version.txt"),
    ("实时看板能用来结算吗？", "metrics_real_time.txt"),
    ("结算以哪个数据为准？", "metrics_real_time.txt"),
]


def _percentile(values: list[float], ratio: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, round((len(ordered) - 1) * ratio)))
    return ordered[index]


def evaluate_extended_retrieval() -> dict[str, object]:
    retriever = TfidfRetriever(list(CORPUS.values()), sources=list(CORPUS.keys()))
    top1_hits = 0
    top3_hits = 0
    reciprocal_ranks: list[float] = []
    latencies_ms: list[float] = []
    misses: list[dict[str, str]] = []
    for question, expected_source in RETRIEVAL_CASES:
        started = time.perf_counter()
        results = retriever.search(question, top_k=3)
        latencies_ms.append((time.perf_counter() - started) * 1000)
        sources = [result.source for result in results]
        top1_hits += int(sources[0] == expected_source)
        top3_hits += int(expected_source in sources)
        rank = sources.index(expected_source) + 1 if expected_source in sources else 0
        reciprocal_ranks.append(1 / rank if rank else 0)
        if not rank:
            misses.append({"question": question, "expected": expected_source, "got": sources})
    count = len(RETRIEVAL_CASES)
    return {
        "corpus_document_count": len(CORPUS),
        "case_count": count,
        "source_hit_at_1": round(top1_hits / count, 4),
        "source_hit_at_3": round(top3_hits / count, 4),
        "mrr_at_3": round(statistics.mean(reciprocal_ranks), 4),
        "latency_ms": {
            "mean": round(statistics.mean(latencies_ms), 4),
            "p50": round(_percentile(latencies_ms, 0.50), 4),
            "p95": round(_percentile(latencies_ms, 0.95), 4),
        },
        "misses": misses,
    }


def main() -> None:
    from datetime import UTC, datetime

    payload = {
        "measured_at": datetime.now(UTC).isoformat(),
        "test_type": "extended_fixed_sample_retrieval_regression",
        "environment": {
            "external_ai_enabled": False,
            "production_or_pilot_data_used": False,
            "public_synthetic_corpus": True,
        },
        "results": evaluate_extended_retrieval(),
        "limitations": [
            "这是固定样本上的本地功能回归，不是生产流量、线上准确率或 SLA 结论。",
            "语料和问题均由项目自行编写，问题与文档一一标注，不代表真实用户提问分布。",
            "只覆盖本地 TF-IDF 链路，不代表 Embedding、Rerank 或云端链路的检索质量。",
        ],
    }
    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULT_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
