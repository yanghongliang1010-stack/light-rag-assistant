"""经营总览接入发布数据。演示编辑持久化，实际订单只读不写入经营事实。"""

import copy
import json
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import select

from app.creative_contract import CreativeError, text
from app.creative_service import SEED_PATH, identifier, now
from app.import_models import data_version, order_detail_fact, product


class OverviewService:
    def __init__(self, creative):
        self.creative = creative

    def _demo(self):
        def operation(state, _):
            if "overview" not in state:
                state["overview"] = json.loads(
                    (SEED_PATH.parent / "overview_workspace_public.json").read_text()
                )
            return state["overview"]

        return self.creative.mutate(operation)

    def _orders(self, start="", end=""):
        # 原直接把ISO字符串和DATE列比较，PostgreSQL可能绑定成VARCHAR。
        try:
            start_date = date.fromisoformat(start) if start else None
            end_date = date.fromisoformat(end) if end else None
        except (ValueError, TypeError):
            raise CreativeError("日期格式无效，请使用 YYYY-MM-DD。") from None
        if start_date and end_date and start_date > end_date:
            raise CreativeError("开始日期不能晚于结束日期。")
        if self.creative.demo:
            return self._demo()["orders"]
        with self.creative.engine.connect() as connection:
            rows = (
                connection.execute(
                    select(
                        order_detail_fact, product.c.source_product_id, data_version.c.source_system
                    )
                    # 原隐式join：.join(product).join(data_version)
                    .select_from(order_detail_fact)
                    .join(product, product.c.product_key == order_detail_fact.c.product_key)
                    .join(
                        data_version,
                        data_version.c.data_version_id == order_detail_fact.c.data_version_id,
                    )
                    .where(
                        data_version.c.visibility_state == "published",
                        data_version.c.retired_at.is_(None),
                    )
                    .order_by(order_detail_fact.c.ordered_at_local.desc())
                    .where(
                        order_detail_fact.c.business_date >= start_date if start_date else True,
                        order_detail_fact.c.business_date <= end_date if end_date else True,
                    )
                    .limit(10001)
                )
                .mappings()
                .all()
            )
        if len(rows) > 10000:
            raise CreativeError("当前范围超过 10,000 条明细，请缩小日期；没有返回截断统计。", 413)
        return [
            dict(
                id=r["order_detail_fact_id"],
                source_id=r["source_order_id"],
                product=r["source_product_id"],
                customer="未记录客户",
                channel=r["source_system"],
                amount=float(r["recorded_sales_amount"]),
                quantity=r["item_quantity"],
                status="paid" if r["is_formal_sales_status"] else "unpaid",
                createdAt=r["ordered_at_local"].isoformat(),
                icon="bag",
                color="violet",
                note="已发布销量明细，只读",
                recorded_profit=float(r["recorded_profit_amount"]),
                data_version_id=r["data_version_id"],
            )
            for r in rows
        ]

    def orders(self, options):
        start, end = options.get("from", ""), options.get("to", "")
        rows = self._orders(start, end)
        if start and end and start > end:
            raise CreativeError("开始日期不能晚于结束日期。")
        query = options.get("query", "").strip().lower()
        rows = [
            r
            for r in rows
            if (
                not query
                or any(
                    query in str(r[key]).lower() for key in ("id", "product", "channel", "customer")
                )
            )
            and (not options.get("status") or r["status"] == options["status"])
            and (not start or r["createdAt"][:10] >= start)
            and (not end or r["createdAt"][:10] <= end)
        ]
        rows.sort(
            key=lambda r: r["amount"] if options.get("sort") == "amount-desc" else r["createdAt"],
            reverse=True,
        )
        page, size = int(options.get("page", 1)), int(options.get("pageSize", 6))
        if not 1 <= page <= 100000 or not 1 <= size <= 100:
            raise CreativeError("分页参数无效。")
        return dict(
            source="demo" if self.creative.demo else "api",
            items=rows[(page - 1) * size : page * size],
            total=len(rows),
            page=page,
            pageSize=size,
            editable=self.creative.demo,
        )

    def order(self, key):
        row = next((r for r in self._orders() if r["id"] == key), None)
        if row is None:
            raise CreativeError("订单不存在。", 404)
        return {
            **row,
            "source": "demo" if self.creative.demo else "api",
            "editable": self.creative.demo,
        }

    def overview(self, period="month"):
        if period not in ("month", "week", "year"):
            raise CreativeError("统计周期无效。")
        if self.creative.demo:
            state = self._demo()
            result = copy.deepcopy(state["overview"])
            result.update(source="demo", period=period)
            factor = {"month": 1, "week": 0.24, "year": 8.6}[period]
            for metric in result["metrics"]:
                if metric["format"] != "percent":
                    metric["value"] = round(metric["value"] * factor)
            result["welcome"]["amount"] = round(result["welcome"]["amount"] * factor)
            return result
        today = datetime.now().date()
        start = (
            today - timedelta(days=6)
            if period == "week"
            else today.replace(day=1)
            if period == "month"
            else today.replace(month=1, day=1)
        )
        rows = self._orders(start.isoformat(), today.isoformat())
        selected = [
            r
            for r in rows
            if start.isoformat() <= r["createdAt"][:10] <= today.isoformat()
            and r["status"] == "paid"
        ]
        sales = float(sum((Decimal(str(r["amount"])) for r in selected), Decimal(0)))
        profit = float(sum((Decimal(str(r["recorded_profit"])) for r in selected), Decimal(0)))
        count = len({(r["channel"], r["source_id"]) for r in selected})
        grouped = {}
        for row in selected:
            date = row["createdAt"][:10]
            grouped[date] = grouped.get(date, Decimal(0)) + Decimal(str(row["amount"]))
        budget = self.creative.read().get(
            "operating_budget", {"planned": 0, "spent": 0, "currency": "CNY"}
        )
        metrics = [
            dict(id="orders", label="已付款订单", value=count, format="compact", color="blue"),
            dict(
                id="sales", label="记录销售额", value=sales, format="currencyCompact", color="lime"
            ),
            dict(id="visits", label="访问量待接入", value=None, format="compact", color="cyan"),
            dict(
                id="conversion", label="转化率待接入", value=None, format="percent", color="amber"
            ),
        ]
        for row in metrics:
            row.update(change=None, trend=[], icon="cart")
        return dict(
            source="api",
            period=period,
            welcome=dict(
                description="来自已发布销量版本；缺少访问、归因和成本的数据不估算。",
                amount=sales,
                targetRate=None,
            ),
            metrics=metrics,
            growth=dict(
                rate=None,
                change=None,
                clicks=None,
                clickTarget=1,
                engagement=None,
                engagementTarget=1,
                values=[],
            ),
            salesViews=dict(
                labels=sorted(grouped), sales=[float(grouped[d]) for d in sorted(grouped)], views=[]
            ),
            reach=dict(value=None, change=None, progress=0),
            profit=dict(amount=profit, change=None, values=[]),
            budget=budget,
            data_versions=sorted({r["data_version_id"] for r in selected}),
            scope="选定期间完整已发布明细；记录利润不等于核算净利润。超过 10,000 条需缩小日期，不返回部分统计。",
        )

    def save_order(self, values, key=None):
        if not self.creative.demo:
            raise CreativeError("已发布订单只读，请从商品页上传新的销量明细。", 403)
        text(values.get("product"), "商品名称", 80)
        text(values.get("customer"), "演示客户", 40)
        text(values.get("channel"), "渠道", 40)
        try:
            amount = Decimal(str(values.get("amount")))
            quantity = int(values.get("quantity"))
        except (ValueError, TypeError, InvalidOperation):
            raise CreativeError("订单金额或数量无效。") from None
        if (
            not amount.is_finite()
            or not 0 < amount <= 10000000
            or not 1 <= quantity <= 10000
            or type(values.get("quantity")) is bool
            or Decimal(str(values.get("quantity"))) != quantity
            or values.get("status") not in ("paid", "unpaid", "cancelled")
        ):
            raise CreativeError("订单字段无效。")
        self._demo()

        def operation(state, _):
            orders = state["overview"]["orders"]
            existing = next((r for r in orders if r["id"] == key), None) if key else None
            if key and not existing:
                raise CreativeError("订单不存在。", 404)
            row = {name: values[name] for name in ("product", "customer", "channel", "status")}
            row.update(
                id=key or identifier("DEMO"),
                amount=float(amount),
                quantity=quantity,
                createdAt=existing["createdAt"] if existing else now(),
                icon="bag",
                color="violet",
                note="演示订单，未更新经营事实",
            )
            if existing:
                orders.remove(existing)
            orders.insert(0, row)
            return {**row, "source": "demo"}

        return self.creative.mutate(operation)

    def budget(self, values):
        planned = values.get("planned")
        if type(planned) not in (float, int) or not 0 <= planned <= 100000000:
            raise CreativeError("预算金额无效。")
        if self.creative.demo:
            self._demo()

        def operation(state, _):
            budget = (
                state["overview"]["overview"]["budget"]
                if self.creative.demo
                else state.setdefault(
                    "operating_budget", {"planned": 0, "spent": 0, "currency": "CNY"}
                )
            )
            if planned < budget["spent"]:
                raise CreativeError("计划预算不能低于已使用金额。")
            budget["planned"] = planned
            return {**budget, "source": "demo" if self.creative.demo else "api"}

        return self.creative.mutate(operation)

    def insight(self, period):
        overview = self.overview(period)
        return dict(
            source=overview["source"],
            title="经营数据分析",
            period=period,
            summary="按已读取数据生成的本地规则分析；未调用外部模型。",
            points=[
                dict(title="统计范围", detail=overview.get("scope", "公开合成示例，用于操作体验")),
                dict(
                    title="销售增长" if self.creative.demo else "销售记录",
                    detail=f"期间销售额 ¥{overview['welcome']['amount']:,.2f}。",
                ),
                dict(
                    title="补齐数据", detail="访问、转化、成本和归因缺失时，不推算转化率或净利润。"
                ),
            ],
        )

    def notifications(self, key=None):
        if not self.creative.demo:
            return {"source": "api", "items": []}
        self._demo()

        def operation(state, _):
            rows = state["overview"]["notifications"]
            if key:
                row = next((r for r in rows if r["id"] == key), None)
                if not row:
                    raise CreativeError("通知不存在。", 404)
                row["read"] = True
            return {"source": "demo", "items": rows}

        return self.creative.mutate(operation)
