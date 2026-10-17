"""共享创作服务。所有写入事务化，工作区 CAS 防止跨进程丢失更新。"""

import copy
import hashlib
import io
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from uuid import uuid4

from PIL import Image, UnidentifiedImageError
from sqlalchemy import delete, inspect, select, update
from sqlalchemy.exc import IntegrityError, OperationalError

from app.creative_contract import (
    CreativeError,
    cents,
    compile_prompt,
    diagnose,
    text,
    validate_input,
    validate_workflow,
)
from app.creative_models import creative_definition_history as history
from app.creative_models import creative_media as media
from app.creative_models import creative_workspace as workspace

ACTIVE = ("queued", "running", "waiting_confirmation")
SEED_PATH = Path(__file__).resolve().parents[1] / "data/examples/creative_workspace_public.json"
STATIC_PATH = Path(__file__).parent / "static/creative-demo"


def now():
    return datetime.now(UTC).isoformat()


def identifier(prefix):
    return f"{prefix}-{uuid4()}"


def find(state, kind, key):
    row = next((row for row in state[kind] if row["id"] == key), None)
    if row is None:
        raise CreativeError("记录不存在。", 404)
    return row


class CreativeService:
    def __init__(self, engine):
        self.engine = engine
        # 本进程先串行提交，避免 SQLite 的并行读→写升级反复互锁。
        # 跨进程仍由数据库 revision CAS 保证不丢更新，生成计算不持有此锁。
        self.mutation_lock = RLock()
        if not inspect(engine).has_table("creative_workspace"):
            raise CreativeError("创作数据库尚未升级，请完成 0041 迁移。", 503)
        self.demo = os.getenv("QA_CORE_CREATIVE_DEMO_ENABLED", "false").lower() == "true"
        self._seed()

    def _seed(self):
        state = json.loads(SEED_PATH.read_text())
        # 模板、内置流程可用于真实业务；商品、报表和成品必须显式开放演示。
        if not self.demo:
            for kind in ("products", "assets", "campaigns", "reports"):
                state[kind] = []
        else:
            last = max(row["date"] for row in state["reports"])
            shift = datetime.now().date() - datetime.fromisoformat(last).date()
            for row in state["reports"]:
                row["date"] = (datetime.fromisoformat(row["date"]).date() + shift).isoformat()
                row["id"] = row["campaign_id"] + "-" + row["date"]
                row["source"] = "demo"
            for row in state["campaigns"]:
                row["source"] = "demo"
        for asset in state["assets"]:
            asset.update(version=1, created_at=now(), preview_url=asset["url"])
        state["source"] = "demo" if self.demo else "api"
        state["settings"] = {"ad_source": "demo" if self.demo else "none"}
        try:
            with self.engine.begin() as connection:
                if connection.execute(select(workspace.c.id)).first() is None:
                    connection.execute(workspace.insert().values(id=1, revision=1, body=state))
        except IntegrityError:
            pass

    def read(self):
        with self.engine.connect() as connection:
            return copy.deepcopy(
                connection.execute(select(workspace.c.body).where(workspace.c.id == 1)).scalar_one()
            )

    def mutate(self, operation):
        with self.mutation_lock:
            return self._mutate(operation)

    def _mutate(self, operation):
        for attempt in range(5):
            try:
                with self.engine.begin() as connection:
                    row = (
                        connection.execute(select(workspace).where(workspace.c.id == 1))
                        .mappings()
                        .one()
                    )
                    state = copy.deepcopy(row["body"])
                    result = operation(state, connection)
                    changed = connection.execute(
                        update(workspace)
                        .where(workspace.c.id == 1, workspace.c.revision == row["revision"])
                        .values(revision=row["revision"] + 1, body=state)
                    )
                    if changed.rowcount != 1:
                        raise CreativeError("工作区已变化，请刷新重试。", 409)
                    return result
            except OperationalError:
                if attempt == 4:
                    raise CreativeError("工作区暂时繁忙，请稍后重试。", 503) from None
                time.sleep(0.02 * (attempt + 1))
            except CreativeError as error:
                if (
                    error.status != 409
                    or str(error) != "工作区已变化，请刷新重试。"
                    or attempt == 4
                ):
                    raise
        raise CreativeError("工作区暂时繁忙。", 503)

    def snapshot(self):
        from app.catalog_models import catalog_entry
        from app.creative_providers import model_status
        from app.import_models import product

        state = self.read()
        with self.engine.connect() as connection:
            rows = (
                connection.execute(
                    select(
                        catalog_entry.c.product_key,
                        catalog_entry.c.name,
                        catalog_entry.c.description,
                        catalog_entry.c.category_name,
                        product.c.source_product_id,
                    ).join(product)
                )
                .mappings()
                .all()
            )
        products = [
            dict(
                id=r["product_key"],
                name=r["name"],
                facts=r["description"]
                or f"商品名称：{r['name']}；分类：{r['category_name']}。请补充并核对商品事实。",
                product_id=r["source_product_id"],
                image="",
            )
            for r in rows
        ]
        return {
            key: state[key] for key in ("assets", "categories", "templates", "workflows", "plugins")
        } | {
            "products": products + (state["products"] if self.demo else []),
            "models": model_status(self.demo),
            "source": state["source"],
            "storage": "server",
            "shared_workspace": True,
            "settings": state["settings"],
        }

    def definitions(self, kind, key):
        if kind not in ("template", "workflow"):
            raise CreativeError("定义类型无效。")
        # 原只从活动目录查找，删除后历史版本不可读取。
        current = next(
            (
                row
                for row in self.read()["templates" if kind == "template" else "workflows"]
                if row["id"] == key
            ),
            None,
        )
        with self.engine.connect() as connection:
            rows = [
                dict(r)
                for r in connection.execute(
                    select(history)
                    .where(history.c.kind == kind, history.c.reference == key)
                    .order_by(history.c.version.desc())
                ).mappings()
            ]
        if current is None and not rows:
            raise CreativeError("定义不存在。", 404)
        if current and not any(r["version"] == current["version"] for r in rows):
            rows.insert(
                0, dict(kind=kind, reference=key, version=current["version"], snapshot=current)
            )
        return rows

    def save_definition(self, kind, values, options):
        if not isinstance(values, dict) or not isinstance(options, dict):
            raise CreativeError("定义或选项格式错误。")
        collection = "templates" if kind == "template" else "workflows"
        name = text(values.get("name"), "名称", 80)
        if kind == "template":
            body = text(values.get("body"), "提示词", 5000)
            compile_prompt(
                {"body": body},
                dict(
                    product_name="校验",
                    facts="校验",
                    style="校验",
                    background="校验",
                    motion="校验",
                    duration=8,
                    ratio="1:1",
                ),
            )
            if values.get("mode") not in ("image", "video", "promo", "slideshow"):
                raise CreativeError("模板类型无效。")
        elif options.get("publish"):
            validate_workflow(values)
        if len(json.dumps(values)) > 100000:
            raise CreativeError("定义文件过大。")

        def operation(state, connection):
            old = (
                None
                if options.get("duplicate") or not values.get("id")
                else find(state, collection, values["id"])
            )
            if old and old["version"] != values.get("version"):
                raise CreativeError("定义已被其他页面修改，请刷新后保存。", 409)
            if kind == "workflow" and old and old.get("builtin"):
                raise CreativeError("请复制内置流程后修改。")
            if len(state[collection]) >= 500 and old is None:
                raise CreativeError("定义数量达到上限，请归档整理。")
            if kind == "template":
                row = dict(
                    id=old["id"] if old else identifier(kind),
                    name=name,
                    body=body,
                    mode=values["mode"],
                    variables=values.get("variables", []),
                    description=str(values.get("description", ""))[:500],
                )
            else:
                row = {
                    key: copy.deepcopy(values.get(key))
                    for key in ("nodes", "edges", "domain", "mode")
                }
                row.update(
                    id=old["id"] if old else identifier("flow"),
                    name=name,
                    builtin=False,
                    schema_version="creative-v1",
                    status="published" if options.get("publish") else "draft",
                )
            row.update(version=(old["version"] if old else 0) + 1, archived=False, updated_at=now())
            if old:
                exists = connection.execute(
                    select(history.c.version).where(
                        history.c.kind == kind,
                        history.c.reference == old["id"],
                        history.c.version == old["version"],
                    )
                ).first()
                if not exists:
                    connection.execute(
                        history.insert().values(
                            kind=kind, reference=old["id"], version=old["version"], snapshot=old
                        )
                    )
                state[collection].remove(old)
            connection.execute(
                history.insert().values(
                    kind=kind, reference=row["id"], version=row["version"], snapshot=row
                )
            )
            state[collection].append(row)
            return row

        return self.mutate(operation)

    def archive_definition(self, kind, key, archived=True):
        def operation(state, _):
            row = find(state, "templates" if kind == "template" else "workflows", key)
            if kind == "workflow" and row.get("builtin"):
                raise CreativeError("内置流程保留，请归档自己的流程。")
            row["archived"] = archived
            return row

        return self.mutate(operation)

    def delete_workflow(self, key):
        """删除用户创建的目录项；既有运行和版本快照保留。"""

        def operation(state, _):
            row = find(state, "workflows", key)
            if row.get("builtin"):
                raise CreativeError("系统默认流程不能删除，请创建自己的副本。")
            state["workflows"].remove(row)
            return {"id": key, "deleted": True}

        return self.mutate(operation)

    def category(self, name, remove=False):
        name = text(name, "分类名称", 40)

        def operation(state, _):
            if remove:
                if any(a["category"] == name for a in state["assets"]):
                    raise CreativeError("分类内还有素材，请先移动素材。")
                state["categories"] = [x for x in state["categories"] if x != name]
            else:
                if name in state["categories"]:
                    raise CreativeError("分类已存在。", 409)
                if len(state["categories"]) >= 100:
                    raise CreativeError("分类数量达到上限。")
                state["categories"].append(name)
            return {"name": name}

        return self.mutate(operation)

    def upload(self, files, fields):
        category = text(fields.get("category", "商品原图"), "分类", 40)
        rights = text(fields.get("rights"), "使用权限说明", 500)
        if not 1 <= len(files) <= 12:
            raise CreativeError("一次上传 1–12 个文件。")
        rows, binaries = [], []
        for name, mime, content in files:
            kind, detected = sniff_media(content)
            if not kind or not content or len(content) > 25 * 1024 * 1024:
                raise CreativeError("文件内容格式不支持或超过 25 MB。")
            if mime != detected and not (mime == "image/jpg" and detected == "image/jpeg"):
                raise CreativeError("声明格式与文件内容不一致。")
            key = identifier("asset")
            row = dict(
                id=key,
                name=text(name, "素材名称", 120),
                type=kind,
                category=category,
                tags=[],
                product_id=fields.get("product_id", ""),
                product_name=fields.get("product_name", ""),
                source="upload",
                source_label="个人上传 · 服务端保存",
                rights=rights,
                status="ready",
                archived=False,
                favorite=False,
                size=len(content),
                mime=detected,
                hash=hashlib.sha256(content).hexdigest(),
                version=1,
                created_at=now(),
                preview_url=f"/api/v1/creative/assets/{key}/content",
            )
            rows.append(row)
            binaries.append((key, detected, content))

        def operation(state, connection):
            self._validate_product(state, fields.get("product_id", ""), connection)
            hashes = {a.get("hash") for a in state["assets"] if not a["archived"]}
            if len({r["hash"] for r in rows}) != len(rows) or any(
                r["hash"] in hashes for r in rows
            ):
                raise CreativeError("存在相同内容素材，请去掉重复文件。", 409)
            self._capacity(state, sum(r["size"] for r in rows))
            if category not in state["categories"]:
                state["categories"].append(category)
            for key, mime, content in binaries:
                connection.execute(media.insert().values(asset_id=key, mime=mime, content=content))
            state["assets"].extend(rows)
            return rows

        return self.mutate(operation)

    @staticmethod
    def _capacity(state, size):
        if (
            len(state["assets"]) >= 1000
            or sum(a.get("size", 0) for a in state["assets"]) + size > 200 * 1024 * 1024
        ):
            raise CreativeError("素材容量上限为 200 MB／1000 项，请整理后重试。", 413)

    @staticmethod
    def _validate_product(state, key, connection):
        if not key or any(p["id"] == key for p in state["products"]):
            return
        from app.catalog_models import catalog_entry

        if not connection.execute(
            select(catalog_entry.c.product_key).where(catalog_entry.c.product_key == key)
        ).first():
            raise CreativeError("关联商品不存在，请从商品目录选择。")

    def update_asset(self, key, values):
        def operation(state, connection):
            row = find(state, "assets", key)
            if values.get("version") is not None and values["version"] != row["version"]:
                raise CreativeError("素材已被修改，请刷新。", 409)
            row["name"] = text(values.get("name", row["name"]), "素材名称")
            row["category"] = text(values.get("category", row["category"]), "分类", 40)
            tags = values.get("tags", row.get("tags", []))
            if not isinstance(tags, list) or len(tags) > 12:
                raise CreativeError("最多 12 个标签。")
            row["tags"] = [text(tag, "标签", 30) for tag in tags]
            for field in ("rights", "product_id", "product_name", "favorite"):
                if field in values:
                    row[field] = values[field]
            row["rights"] = text(row.get("rights"), "使用权限说明", 500)
            self._validate_product(state, row.get("product_id"), connection)
            row["version"] += 1
            if row["category"] not in state["categories"]:
                state["categories"].append(row["category"])
            return row

        return self.mutate(operation)

    def archive_asset(self, key, archived):
        def operation(state, _):
            row = find(state, "assets", key)
            if archived and any(
                r["state"] in ACTIVE and key in r["input"].get("asset_ids", [])
                for r in state["runs"]
            ):
                raise CreativeError("素材被进行中的任务引用，请完成或取消任务后归档。", 409)
            row["archived"] = archived
            return row

        return self.mutate(operation)

    def delete_asset(self, key):
        def operation(state, connection):
            row = find(state, "assets", key)
            if not row["archived"] or row.get("product_id"):
                raise CreativeError("请先归档并取消商品关联。", 409)
            if any(
                key in r.get("result_asset_ids", []) + r["input"].get("asset_ids", [])
                for r in state["runs"]
            ) or any(c.get("asset_id") == key for c in state["campaigns"]):
                raise CreativeError("素材被历史任务或计划引用，请保留归档。", 409)
            state["assets"].remove(row)
            connection.execute(delete(media).where(media.c.asset_id == key))
            return {"deleted": True}

        return self.mutate(operation)

    def content(self, key):
        state = self.read()
        asset = find(state, "assets", key)
        with self.engine.connect() as connection:
            row = (
                connection.execute(select(media).where(media.c.asset_id == key))
                .mappings()
                .one_or_none()
            )
        if row:
            return row["content"], row["mime"], asset["name"]
        raise CreativeError("此素材使用公开预览地址，没有私有附件。", 404)

    def external_search(self, query):
        from app.creative_providers import search_materials

        if os.getenv("QA_CORE_CREATIVE_MATERIAL_SEARCH_ENABLED", "false") == "true":
            return search_materials(text(query, "搜索关键词", 100))
        if self.demo:
            seed = json.loads(SEED_PATH.read_text())
            return {
                "source": "demo",
                "notice": "网络搜索尚未开启；当前为自制公开候选。",
                "items": [
                    {**a, "external_id": a["id"]}
                    for a in seed["assets"]
                    if not query or query in a["name"]
                ],
            }
        return {
            "source": "api",
            "items": [],
            "notice": "网络素材搜索尚未配置，请在设置中查看接入条件。",
        }

    def external_import(self, key):
        if not self.demo or not key.startswith("asset-seed-"):
            raise CreativeError("请下载获准使用的素材后手动上传；网络候选不等于商业授权。")
        seed = find(json.loads(SEED_PATH.read_text()), "assets", key)

        def operation(state, _):
            row = {
                **seed,
                "id": identifier("asset"),
                "product_id": "",
                "product_name": "",
                "category": "背景与声音",
                "created_at": now(),
                "version": 1,
                "preview_url": seed["url"],
            }
            state["assets"].append(row)
            return row

        return self.mutate(operation)

    def start_run(self, flow_id, values, actor):
        if not isinstance(values, dict):
            raise CreativeError("任务输入格式错误。")
        validate_input(values, find(self.read(), "workflows", flow_id))

        def operation(state, connection):
            workflow = find(state, "workflows", flow_id)
            if workflow.get("archived") or workflow.get("status") != "published":
                raise CreativeError("请选择已发布工作流。")
            validate_workflow(workflow)
            if (
                values.get("expected_workflow_version")
                and values["expected_workflow_version"] != workflow["version"]
            ):
                raise CreativeError("工作流版本已变化，请重新确认。", 409)
            self._validate_product(state, values.get("product_id", ""), connection)
            provider = values.get("provider", "demo")
            estimated_cost = 0
            if workflow["domain"] == "creative":
                from app.creative_providers import require_provider

                estimated_cost = require_provider(provider, self.demo, values, workflow)
            for key in values.get("asset_ids", []):
                asset = find(state, "assets", key)
                if asset["archived"] or asset["status"] != "ready" or asset["type"] != "image":
                    raise CreativeError("参考图片不可用。")
            chosen = []
            for node in workflow["nodes"]:
                if node["data"]["kind"] != "prompt":
                    continue
                template_id = node["data"].get("config", {}).get("template_id") or values.get(
                    "template_id"
                )
                template = find(state, "templates", template_id)
                if template.get("archived"):
                    raise CreativeError("模板已归档。")
                expected = values.get("expected_template_versions", {}).get(template_id)
                if expected and expected != template["version"]:
                    raise CreativeError("模板版本已变化，请重新确认。", 409)
                compile_prompt(template, values)
                if template not in chosen:
                    chosen.append(copy.deepcopy(template))
            request_key = text(values.get("client_request_id"), "请求编号", 80)
            request_hash = hashlib.sha256(
                json.dumps({"flow": flow_id, "input": values}, sort_keys=True).encode()
            ).hexdigest()
            existing = next(
                (
                    r
                    for r in state["runs"]
                    if r["client_request_id"] == request_key and r["actor"] == actor
                ),
                None,
            )
            if existing:
                if existing["request_hash"] != request_hash:
                    raise CreativeError("请求编号已用于不同内容，请新建请求。", 409)
                return existing
            if len(state["runs"]) >= 500:
                raise CreativeError("任务记录达到上限，请联系管理员制定留存策略。", 413)
            if sum(r["state"] in ("queued", "running") for r in state["runs"]) >= 4:
                raise CreativeError("最多同时处理 4 个任务，请稍后提交。", 429)
            ad_rows = (
                [
                    r
                    for r in state["reports"]
                    if (
                        not values.get("campaign_ids") or r["campaign_id"] in values["campaign_ids"]
                    )
                    and (not values.get("campaign_id") or r["campaign_id"] == values["campaign_id"])
                    and (not values.get("start") or r["date"] >= values["start"])
                    and (not values.get("end") or r["date"] <= values["end"])
                ]
                if workflow["domain"] == "ads"
                else []
            )
            run = dict(
                id=identifier("run"),
                actor=actor,
                request_hash=request_hash,
                client_request_id=request_key,
                name=workflow["name"],
                domain=workflow["domain"],
                workflow=copy.deepcopy(workflow),
                templates=chosen,
                input=copy.deepcopy(values),
                # 保存非敏感型号快照；不把 API Key 放入任务。
                model_ids={
                    kind: os.getenv(f"QA_CORE_CREATIVE_{provider.upper()}_{kind.upper()}_MODEL", "")
                    for kind in ("image", "video")
                },
                ad_rows=ad_rows,
                state="queued",
                created_at=now(),
                result_asset_ids=[],
                review_confirmed=False,
                steps=[
                    dict(
                        id=n["id"],
                        kind=n["data"]["kind"],
                        label=n["data"]["label"],
                        state="pending",
                    )
                    for n in workflow["nodes"]
                ],
                actual_cost_cents=0 if provider in ("demo", "local") else None,
                estimated_cost_cents=estimated_cost,
            )
            state["runs"].append(run)
            return run

        return self.mutate(operation)

    # 原runs不区分账号，返回全部运行正文。
    def runs(self, actor=None):
        rows = self.read()["runs"]
        return sorted(
            (r for r in rows if actor is None or r.get("actor") == actor),
            key=lambda row: row["created_at"],
            reverse=True,
        )

    # 新版在同一写事务中核对运行所属账号。
    def action_run(self, key, action, actor=None):
        def operation(state, _):
            run = find(state, "runs", key)
            if actor is not None and run.get("actor") != actor:
                raise CreativeError("任务不存在或不属于当前账号。", 404)
            if action == "approve":
                if run["state"] != "waiting_confirmation":
                    raise CreativeError("任务当前不等待确认。", 409)
                for step in run["steps"]:
                    if step["state"] == "waiting_confirmation":
                        step.update(
                            state="completed", confirmed=True, finish_at=int(time.time() * 1000)
                        )
                run.update(state="running", review_confirmed=True)
            else:
                if run["state"] not in ACTIVE:
                    raise CreativeError("此任务不能取消。", 409)
                run["state"] = "cancelled"
                for step in run["steps"]:
                    if step["state"] not in ("completed", "skipped"):
                        step["state"] = "cancelled"
                # 取消本地推进；若远端已受理，已产生费用不会退回。
                run["cancel_notice"] = "本地流程已停止；已受理的外部任务可能继续计费。"
            return run

        return self.mutate(operation)

    def ads(self, start="", end=""):
        state = self.read()
        rows = [
            r
            for r in state["reports"]
            if (not start or r["date"] >= start) and (not end or r["date"] <= end)
        ]
        return dict(
            campaigns=state["campaigns"],
            rows=rows,
            dates=sorted({r["date"] for r in state["reports"]}),
            proposals=sorted(state["proposals"], key=lambda r: r["created_at"], reverse=True),
            source=state["settings"]["ad_source"],
            **diagnose(rows),
        )

    def preview_proposal(self, key, budget):
        amount = cents(budget)

        def operation(state, _):
            campaign = find(state, "campaigns", key)
            if campaign.get("source") != "demo":
                raise CreativeError("真实广告账户执行尚未授权；当前仅支持只读诊断。", 403)
            if (
                not 10000 <= amount <= 1000000
                or abs(amount - campaign["budget_cents"]) * 10 > campaign["budget_cents"] * 3
            ):
                raise CreativeError("预算需在 100–10,000 元，单次变化不超过 30%。")
            row = dict(
                id=identifier("proposal"),
                campaign_id=key,
                campaign_name=campaign["name"],
                old_budget_cents=campaign["budget_cents"],
                new_budget_cents=amount,
                expected_version=campaign["version"],
                state="pending",
                created_at=now(),
                expires_at=int(time.time() * 1000) + 600000,
            )
            state["proposals"].append(row)
            state["proposals"] = state["proposals"][-500:]
            return row

        return self.mutate(operation)

    def confirm_proposal(self, key):
        def operation(state, _):
            row = find(state, "proposals", key)
            if row["state"] == "simulated":
                return {"source": "demo", "executed_on_platform": False}
            if row["state"] != "pending" or row["expires_at"] < time.time() * 1000:
                raise CreativeError("方案已处理或过期。", 409)
            campaign = find(state, "campaigns", row["campaign_id"])
            if campaign.get("source") != "demo":
                raise CreativeError("真实账户执行尚未授权。", 403)
            if campaign["version"] != row["expected_version"]:
                raise CreativeError("计划已变化，请重新预演。", 409)
            campaign.update(budget_cents=row["new_budget_cents"], version=campaign["version"] + 1)
            row.update(state="simulated", confirmed_at=now())
            return {"source": "demo", "executed_on_platform": False}

        return self.mutate(operation)

    def import_reports(self, payload, source="import"):
        campaigns, reports = payload.get("campaigns"), payload.get("rows")
        if (
            not isinstance(campaigns, list)
            or not isinstance(reports, list)
            or len(campaigns) > 500
            or len(reports) > 10000
        ):
            raise CreativeError("报表结构或数量无效。")
        ids = set()
        for campaign in campaigns:
            text(campaign.get("id"), "计划编号", 80)
            text(campaign.get("name"), "计划名称")
            if campaign["id"] in ids or campaign.get("scene") not in ("live", "commerce"):
                raise CreativeError("计划编号重复或场景无效。")
            ids.add(campaign["id"])
        report_keys = set()
        for row in reports:
            if (
                row.get("campaign_id") not in ids
                or row.get("currency") != "CNY"
                or row.get("timezone") != "Asia/Shanghai"
            ):
                raise CreativeError("计划引用、币种或时区不匹配。")
            try:
                date = datetime.strptime(row["date"], "%Y-%m-%d").date()
            except (KeyError, ValueError, TypeError) as error:
                raise CreativeError("报表日期无效。") from error
            if date > datetime.now().date() or (row["campaign_id"], row["date"]) in report_keys:
                raise CreativeError("日期为未来或报表重复。")
            report_keys.add((row["campaign_id"], row["date"]))
            for key in (
                "spend_cents",
                "revenue_cents",
                "refund_cents",
                "impressions",
                "clicks",
                "orders",
            ):
                if type(row.get(key)) is not int or row[key] < 0:
                    raise CreativeError("报表金额需以非负整数分，数量需非负整数。")
            text(row.get("attribution"), "归因说明", 200)
            for key in ("cost_cents", "fees_cents"):
                if row.get(key) is not None and (type(row[key]) is not int or row[key] < 0):
                    raise CreativeError("成本和费用需要非负整数分，未提供时为 null。")
            diagnose([row])

        def operation(state, _):
            state["campaigns"] = [
                {
                    **c,
                    "source": source,
                    "version": 1,
                    "status": c.get("status", "unknown"),
                    "budget_cents": c.get("budget_cents", 0),
                    "channel": c.get("channel", "已导入报表"),
                }
                for c in campaigns
            ]
            state["reports"] = [
                {**r, "source": source, "id": r["campaign_id"] + "-" + r["date"]} for r in reports
            ]
            state["settings"]["ad_source"] = source
            return {
                "campaigns": len(campaigns),
                "rows": len(reports),
                "source": source,
                "executed_on_platform": False,
            }

        return self.mutate(operation)

    def sync_reports(self):
        from app.creative_ads_connector import fetch_reports

        # 同步只读 API，完整校验后原子替换本系统快照；不写广告平台。
        return self.import_reports(fetch_reports(), source="api")


def sniff_media(content):
    if len(content) > 25 * 1024 * 1024:
        return None, None
    try:
        with Image.open(io.BytesIO(content)) as image:
            if image.width * image.height > 36000000:
                return None, None
            fmt = image.format
            image.verify()
        mime = {
            "PNG": "image/png",
            "JPEG": "image/jpeg",
            "WEBP": "image/webp",
            "GIF": "image/gif",
        }.get(fmt)
        if mime:
            return "image", mime
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        pass
    if content[:4] == b"\x1aE\xdf\xa3" and len(content) > 100:
        return "video", "video/webm"
    if content[4:8] == b"ftyp" and len(content) > 100:
        return "video", "video/mp4"
    if content[:4] == b"RIFF" and content[8:12] == b"WAVE" and len(content) > 44:
        return "audio", "audio/wav"
    if content[:4] == b"OggS" and len(content) > 100:
        return "audio", "audio/ogg"
    if content[:3] == b"ID3" and len(content) > 100:
        return "audio", "audio/mpeg"
    return None, None
