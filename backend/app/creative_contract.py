"""创作合同：服务端独立校验 DAG、模板变量与确定性金额计算。"""

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation


class CreativeError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def text(value, label, maximum=120):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > maximum:
        raise CreativeError(f"{label}需要填写 1–{maximum} 个字符。")
    return value.strip()


def cents(value):
    if not re.fullmatch(r"\d+(\.\d{1,2})?", str(value)):
        raise CreativeError("金额最多支持两位小数。")
    amount = int(Decimal(str(value)) * 100)
    if amount > 9007199254740991:
        raise CreativeError("金额超出支持范围。")
    return amount


KINDS = {
    "input": ("text", []),
    "prompt": ("text", ["text"]),
    "image": ("image", ["text"]),
    "video": ("video", ["image", "text"]),
    "compose": ("video", ["image", "video", "text"]),
    "analyze": ("report", ["text", "report"]),
    "review": ("any", ["any"]),
    "condition": ("any", ["any"]),
    "save": ("any", ["any"]),
}
VARIABLES = {"product", "facts", "style", "background", "motion", "duration", "ratio"}


def compile_prompt(template, values):
    body = text(template.get("body"), "提示词", 5000)
    keys = re.findall(r"\{\{\s*([^}]+?)\s*\}\}", body)
    if set(keys) - VARIABLES:
        raise CreativeError("模板包含不支持的变量。")
    context = {
        "product": values.get("product_name"),
        **{key: values.get(key) for key in VARIABLES if key != "product"},
    }
    # 不允许客户端 variables 覆盖已确认的商品事实。
    if any(context.get(key) is None or not str(context[key]).strip() for key in keys):
        raise CreativeError("请填写模板所需的全部参数。")
    return re.sub(r"\{\{\s*([^}]+?)\s*\}\}", lambda m: str(context[m[1]]), body)


def validate_workflow(flow):
    text(flow.get("name"), "工作流名称", 80)
    nodes, edges = flow.get("nodes"), flow.get("edges")
    if (
        not isinstance(nodes, list)
        or not isinstance(edges, list)
        or not 2 <= len(nodes) <= 24
        or len(edges) > 80
    ):
        raise CreativeError("工作流需要 2–24 个节点，最多 80 条连线。")
    if any(
        not isinstance(n, dict)
        or not isinstance(n.get("data"), dict)
        or not isinstance(n.get("id"), str)
        for n in nodes
    ):
        raise CreativeError("节点格式错误。")
    by_id = {n["id"]: n for n in nodes}
    kinds = [n["data"].get("kind") for n in nodes]
    if len(by_id) != len(nodes) or any(k not in KINDS for k in kinds):
        raise CreativeError("节点编号重复或包含未知节点。")
    if kinds.count("input") != 1 or "save" not in kinds or "review" not in kinds:
        raise CreativeError("需要唯一输入、人工确认及保存节点。")
    if flow.get("domain") not in ("creative", "ads"):
        raise CreativeError("工作流业务域无效。")
    required = {"image": "image", "video": "video", "promo": "compose", "slideshow": "compose"}
    if flow["domain"] == "creative" and required.get(flow.get("mode")) not in kinds:
        raise CreativeError("缺少与创作类型对应的生成／合成节点。")
    if flow["domain"] == "ads" and "analyze" not in kinds:
        raise CreativeError("投放诊断需要分析节点。")
    incoming = {key: [] for key in by_id}
    outgoing = {key: [] for key in by_id}
    pairs = set()
    for edge in edges:
        if (
            not isinstance(edge, dict)
            or edge.get("source") not in by_id
            or edge.get("target") not in by_id
        ):
            raise CreativeError("连线引用了不存在的节点。")
        a, b = edge["source"], edge["target"]
        pair = (a, edge.get("sourceHandle", "output"), b)
        if pair in pairs:
            raise CreativeError("存在重复连线。")
        pairs.add(pair)
        output = KINDS[by_id[a]["data"]["kind"]][0]
        accepted = KINDS[by_id[b]["data"]["kind"]][1]
        if by_id[b]["data"]["kind"] == "input" or (
            output != "any" and "any" not in accepted and output not in accepted
        ):
            raise CreativeError("节点输入输出类型不匹配。")
        incoming[b].append(edge)
        outgoing[a].append(edge)
    for key, node in by_id.items():
        kind = node["data"]["kind"]
        text(key, "节点编号", 80)
        config = node["data"].get("config", {})
        if not isinstance(config, dict):
            raise CreativeError("节点配置需要是对象。")
        if (
            kind == "analyze"
            and config.get("role") is not None
            and (type(config["role"]) is not int or not 0 <= config["role"] <= 4)
        ):
            raise CreativeError("诊断角色配置无效。")
        text(node["data"].get("label"), "节点名称", 80)
        if (
            kind != "input"
            and not incoming[key]
            or kind != "save"
            and not outgoing[key]
            or kind == "save"
            and outgoing[key]
        ):
            raise CreativeError("节点未连通或保存节点不是终点。")
        if kind == "condition" and not {"yes", "no"} <= {
            e.get("sourceHandle") for e in outgoing[key]
        }:
            raise CreativeError("条件分支需要满足和不满足两条连线。")
    remaining, done, reviewed = set(by_id), set(), {}
    while remaining:
        ready = [key for key in remaining if all(e["source"] in done for e in incoming[key])]
        if not ready:
            raise CreativeError("工作流存在循环。")
        for key in ready:
            kind = by_id[key]["data"]["kind"]
            reviewed[key] = kind == "review" or (
                kind not in ("image", "video", "compose", "analyze")
                and bool(incoming[key])
                and all(reviewed[e["source"]] for e in incoming[key])
            )
            if kind == "save" and not reviewed[key]:
                raise CreativeError("所有结果都必须在生成／分析后经过人工确认。")
            remaining.remove(key)
            done.add(key)


def validate_input(values, flow):
    text(values.get("product_name"), "商品名称", 256)
    text(values.get("facts"), "商品事实", 2000)
    if values.get("confirmed_facts") is not True:
        raise CreativeError("请先确认商品事实。")
    if values.get("ratio") not in ("1:1", "9:16", "16:9"):
        raise CreativeError("输出比例无效。")
    duration = values.get("duration")
    if isinstance(duration, bool) or not isinstance(duration, int) or not 3 <= duration <= 30:
        raise CreativeError("时长需要是 3–30 秒的整数。")
    if values.get("mode") != flow.get("mode") and flow["domain"] != "ads":
        raise CreativeError("创作类型和工作流不匹配。")
    ids = values.get("asset_ids", [])
    if not isinstance(ids, list) or len(ids) > 12 or any(not isinstance(x, str) for x in ids):
        raise CreativeError("参考素材列表无效。")
    if (
        values.get("mode") == "video"
        and not ids
        or values.get("mode") == "slideshow"
        and len(ids) < 2
    ):
        raise CreativeError("请按创作类型选择足够的参考图片。")
    try:
        budget = Decimal(str(values.get("budget")))
    except InvalidOperation as error:
        raise CreativeError("单次预算无效。") from error
    if not budget.is_finite() or not 0 <= budget <= 1000:
        raise CreativeError("单次预算需要在 0–1,000 元之间。")


def diagnose(rows):
    def total(key):
        values = [row.get(key) or 0 for row in rows]
        if any(type(x) is not int or x < 0 for x in values) or sum(values) > 9007199254740991:
            raise CreativeError("报表金额或数量格式错误。")
        return sum(values)

    spend, revenue, refund = [
        total(key) for key in ("spend_cents", "revenue_cents", "refund_cents")
    ]
    impressions, clicks, orders = [total(key) for key in ("impressions", "clicks", "orders")]
    missing = not rows or any(
        row.get("cost_cents") is None or row.get("fees_cents") is None for row in rows
    )
    metric = dict(
        spend_cents=spend,
        revenue_cents=revenue,
        refund_cents=refund,
        impressions=impressions,
        clicks=clicks,
        orders=orders,
        ctr=clicks / impressions if impressions else None,
        cvr=orders / clicks if clicks else None,
        cpa_cents=int((Decimal(spend) / orders).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        if orders
        else None,
        roas=revenue / spend if spend else None,
        contribution_cents=None
        if missing
        else revenue - refund - total("cost_cents") - total("fees_cents") - spend,
        cost_missing=missing,
    )
    issues = []
    if not rows:
        issues.append("当前日期没有报表，请调整日期。")
    if missing:
        issues.append("部分商品成本或履约费用缺失，无法计算贡献收益。")
    if orders < 30:
        issues.append("转化样本较少，建议继续观察。")
    recommendation = (
        "保持预算，补齐数据后复核"
        if issues
        else "检查成本和素材，预演降低预算"
        if metric["contribution_cents"] < 0
        else "贡献收益为正，可预演小幅预算调整"
    )
    details = [
        "；".join(issues) or "期间、金额和报表维度完整。",
        "成本不足，未生成收益数字。"
        if missing
        else f"投放后贡献收益 ¥{metric['contribution_cents'] / 100:,.2f}，已扣除退款、商品和履约费用。",
        "没有消费，收入回报无法计算。"
        if not spend
        else f"广告收入回报 {revenue / spend:.2f}；不代表净利润率。",
        "对照同商品的新旧素材，固定目标，每次改变一个关键变量。",
        recommendation,
        "报告不自动操作广告账户；真实执行需要平台授权、预算上限与确认。",
    ]
    return {
        "metric": metric,
        "issues": issues,
        "recommendation": recommendation,
        "agents": [
            dict(name=name, detail=detail)
            for name, detail in zip(
                [
                    "数据核验",
                    "经营收益分析",
                    "投放效果诊断",
                    "素材表现分析",
                    "策略汇合",
                    "风险审核",
                ],
                details,
                strict=True,
            )
        ],
    }
