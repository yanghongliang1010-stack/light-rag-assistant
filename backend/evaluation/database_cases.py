"""独立生成公开合成账本和期望值；不从生产库或业务聚合器生成答案。"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from app import execution_records  # noqa: F401 -- 注册共享 metadata 的外键目标。
from app.auth_bootstrap import app_user, hash_password, metadata
from app.import_models import (
    data_version,
    expense_detail_fact,
    import_batch,
    lead_pipeline_fact,
    order_detail_fact,
    product,
)
from app.knowledge_store import KnowledgeBasePublisher, KnowledgeDocumentInput
from app.structured_metrics import (
    CRM_METRIC_AGGREGATIONS,
    FINANCE_METRIC_AGGREGATIONS,
    ControlledMetricQueryService,
    MetricName,
)
from sqlalchemy import create_engine

LABELS = {
    MetricName.SALES_AMOUNT: "销售额",
    MetricName.SALES_QUANTITY: "销量",
    MetricName.RECORDED_PROFIT: "记录利润",
    MetricName.RECORDED_PROFIT_RATE: "记录利润率",
    MetricName.EXPENSE_AMOUNT: "报销金额",
    MetricName.LEAD_COUNT: "线索数",
    MetricName.PIPELINE_AMOUNT: "商机金额",
}
DOMAIN = {metric: "retail" for metric in list(LABELS)[:4]} | {
    MetricName.EXPENSE_AMOUNT: "finance",
    MetricName.LEAD_COUNT: "crm",
    MetricName.PIPELINE_AMOUNT: "crm",
}
START = date(2026, 1, 1)
DAYS = tuple(START + timedelta(days=day) for day in range(31))


@dataclass(frozen=True)
class DatabaseCase:
    case_id: str
    question: str
    domain: str
    metric: MetricName
    dates: tuple[date, ...]
    expected: tuple[tuple[date, Decimal | None], ...]


class PublicDatabaseFixture:
    """真实 SQLite，三个业务域；候选、退休、其他来源含显著污染数字。"""

    def __init__(self, directory: Path) -> None:
        self.engine = create_engine(f"sqlite:///{directory / 'chain-public.sqlite3'}")
        metadata.create_all(self.engine)
        self.now = datetime.now(UTC)
        self.user_id = str(uuid4())
        self.gold: dict[MetricName, dict[date, Decimal | None]] = {metric: {} for metric in LABELS}
        self.version_ids: dict[str, str] = {}
        self.versions: dict[str, str] = {}
        self.fact_row_count = 0
        self._seed()
        self.services = {
            domain: ControlledMetricQueryService(
                self.engine, source_system=f"public-chain-{domain}", **options
            )
            for domain, options in {
                "retail": {},
                "finance": {"aggregations": FINANCE_METRIC_AGGREGATIONS},
                "crm": {"aggregations": CRM_METRIC_AGGREGATIONS},
            }.items()
        }
        self.publication = KnowledgeBasePublisher(self.engine).publish(
            version_key="public-chain-policy-v1",
            documents=(
                KnowledgeDocumentInput(
                    source_name="public-delivery-sop",
                    document_kind="SOP",
                    authorization_scope_ref="public-synthetic-only",
                    text="发货规则：标准配送时限为四十八小时，预售以商品页日期为准。",
                ),
                KnowledgeDocumentInput(
                    source_name="public-review-sop",
                    document_kind="SOP",
                    authorization_scope_ref="public-synthetic-only",
                    text="运营SOP：复盘应逐项核对销售额、销量、记录利润与数据版本，再记录改进项。",
                ),
            ),
            now=self.now - timedelta(seconds=1),
        )

    def _seed(self) -> None:
        rng = random.Random(20261004)
        with self.engine.begin() as connection:
            connection.execute(
                app_user.insert().values(
                    user_id=self.user_id,
                    login_name="chain.synthetic",
                    password_hash=hash_password("Public-Chain-Only-2026!"),
                    account_state="active",
                    failed_login_count=0,
                    created_at=self.now,
                )
            )
            product_key = str(uuid4())
            connection.execute(
                product.insert().values(
                    product_key=product_key,
                    source_system="public-chain-retail",
                    source_product_id="PUBLIC-CHAIN-P1",
                    created_at=self.now,
                )
            )
            for domain in ("retail", "finance", "crm"):
                for state in ("published", "candidate", "retired", "other_source"):
                    source = f"public-chain-{domain}" + (
                        "-other" if state == "other_source" else ""
                    )
                    batch_id, version_id = str(uuid4()), str(uuid4())
                    version_key = f"public-chain-{domain}-{state}"
                    visibility = "published" if state in {"other_source", "retired"} else state
                    if state == "published":
                        self.version_ids[domain] = version_id
                        self.versions[domain] = version_key
                    connection.execute(
                        import_batch.insert().values(
                            batch_id=batch_id,
                            submitted_by_user_id=self.user_id,
                            batch_type="HISTORICAL_FULL",
                            source_system=source,
                            source_export_id=version_key,
                            schema_version="qa-core-public-example-v1",
                            idempotency_key=version_key,
                            received_at=self.now,
                            time_basis="business_date",
                            currency="CNY",
                            session_mode="NO_SESSION",
                            business_date_start=DAYS[0],
                            business_date_end=DAYS[-1],
                            complete_snapshot=True,
                            authorization_scope_ref="public-synthetic-only",
                            created_at=self.now,
                            updated_at=self.now,
                        )
                    )
                    connection.execute(
                        data_version.insert().values(
                            data_version_id=version_id,
                            version_key=version_key,
                            origin_batch_id=batch_id,
                            schema_version="qa-core-public-example-v1",
                            source_system=source,
                            session_mode="NO_SESSION",
                            data_date_start=DAYS[0],
                            data_date_end=DAYS[-1],
                            received_at=self.now,
                            visibility_state=visibility,
                            published_at=self.now if visibility == "published" else None,
                            retired_at=self.now if state == "retired" else None,
                            created_at=self.now,
                        )
                    )
                    for day_index, day in enumerate(DAYS):
                        sales, profit, quantity = Decimal(0), Decimal(0), Decimal(0)
                        expense, pipeline, lead_count = Decimal(0), Decimal(0), Decimal(0)
                        for row_index in range(4):
                            # 最后一日是完整快照内无记录日；倒数第二日为真实零值。
                            if day_index == 30 and state == "published":
                                continue
                            formal = row_index != 3
                            amount = Decimal(rng.randrange(1, 800000)) / 100
                            qty = rng.randrange(1, 24)
                            margin = Decimal(rng.randrange(-10000, 40000)) / 100
                            if state != "published" or not formal:
                                amount, margin, qty = (
                                    Decimal("987654.32"),
                                    Decimal("87654.32"),
                                    9999,
                                )
                            if day_index == 29 and state == "published" and formal:
                                amount, margin, qty = Decimal(0), Decimal(0), 0
                            row = {
                                "data_version_id": version_id,
                                "business_date": day,
                                "created_at": self.now,
                            }
                            source_id = f"{domain}-{state}-{day_index}-{row_index}"
                            if domain == "retail":
                                row.update(
                                    order_detail_fact_id=str(uuid4()),
                                    source_order_detail_id=source_id,
                                    source_order_id=source_id,
                                    product_key=product_key,
                                    ordered_at_local=datetime.combine(day, datetime.min.time()),
                                    order_status="已完成" if formal else "已取消",
                                    is_formal_sales_status=formal,
                                    item_quantity=qty,
                                    original_unit_price=Decimal("13.00"),
                                    gross_sales_amount=amount,
                                    discount_amount=Decimal(0),
                                    recorded_sales_amount=amount,
                                    recorded_profit_amount=margin,
                                )
                                table = order_detail_fact
                                if formal:
                                    sales += amount
                                    profit += margin
                                    quantity += qty
                            elif domain == "finance":
                                row.update(
                                    expense_detail_fact_id=str(uuid4()),
                                    source_expense_id=source_id,
                                    expense_category="公开测试",
                                    department_name="合成部门",
                                    expense_status="已完成" if formal else "已取消",
                                    is_formal_expense_status=formal,
                                    applied_at_local=datetime.combine(day, datetime.min.time()),
                                    recorded_expense_amount=amount,
                                )
                                table = expense_detail_fact
                                if formal:
                                    expense += amount
                            else:
                                row.update(
                                    lead_pipeline_fact_id=str(uuid4()),
                                    source_lead_id=source_id,
                                    lead_stage="商机",
                                    source_channel="公开合成",
                                    owner_region="合成区",
                                    lead_status="有效" if formal else "无效",
                                    is_formal_lead_status=formal,
                                    created_at_local=datetime.combine(day, datetime.min.time()),
                                    pipeline_amount=amount,
                                )
                                table = lead_pipeline_fact
                                if formal:
                                    pipeline += amount
                                    lead_count += 1
                            connection.execute(table.insert().values(**row))
                            self.fact_row_count += 1
                        if state == "published":
                            values = {
                                "retail": {
                                    MetricName.SALES_AMOUNT: sales,
                                    MetricName.SALES_QUANTITY: quantity,
                                    MetricName.RECORDED_PROFIT: profit,
                                    MetricName.RECORDED_PROFIT_RATE: profit / sales
                                    if sales
                                    else None,
                                },
                                "finance": {MetricName.EXPENSE_AMOUNT: expense},
                                "crm": {
                                    MetricName.PIPELINE_AMOUNT: pipeline,
                                    MetricName.LEAD_COUNT: lead_count,
                                },
                            }[domain]
                            for metric, value in values.items():
                                self.gold[metric][day] = value

    def cases(self) -> tuple[DatabaseCase, ...]:
        cases = []
        for metric, label in LABELS.items():
            for index, day in enumerate(DAYS):
                # 三种日期写法是不同表达；每个日期指标组合只记一个问题。
                printed_date = (
                    day.isoformat(),
                    f"{day.year}/{day.month}/{day.day}",
                    f"{day.year}-{day.month}-{day.day}",
                )[index % 3]
                dates = (day,)
                cases.append(
                    DatabaseCase(
                        f"db-{metric.value}-day-{index + 1:02}",
                        f"查询{printed_date}的{label}",
                        DOMAIN[metric],
                        metric,
                        dates,
                        tuple((d, self.gold[metric][d]) for d in dates),
                    )
                )
            for index in range(30):
                dates = (DAYS[index], DAYS[index + 1])
                cases.append(
                    DatabaseCase(
                        f"db-{metric.value}-compare-{index + 1:02}",
                        f"比较{dates[0]}与{dates[1]}的{label}",
                        DOMAIN[metric],
                        metric,
                        dates,
                        tuple((d, self.gold[metric][d]) for d in dates),
                    )
                )
            for window in range(2, 32):
                dates = DAYS[-window:]
                cases.append(
                    DatabaseCase(
                        f"db-{metric.value}-trend-{window:02}",
                        f"截至{DAYS[-1]}近{window}天{label}趋势",
                        DOMAIN[metric],
                        metric,
                        dates,
                        tuple((d, self.gold[metric][d]) for d in dates),
                    )
                )
        return tuple(cases)

    def close(self) -> None:
        self.engine.dispose()
