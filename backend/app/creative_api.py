"""创作 API 装配：共享既有登录／CSRF；同步领域服务在线程池中执行。"""

import threading

from fastapi import APIRouter, Body, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from app.creative_contract import CreativeError
from app.creative_service import CreativeService
from app.web_security import require_csrf


def install_creative_api(app, engine_factory):
    router = APIRouter(prefix="/api/v1/creative", tags=["创作与投放"])
    cache, lock = {}, threading.Lock()

    def service():
        engine = engine_factory()
        if engine is None:
            raise CreativeError("创作需要已配置的登录数据库。", 503)
        with lock:
            if cache.get("engine") is not engine:
                cache.update(engine=engine, service=CreativeService(engine))
            return cache["service"]

    def actor(request, write=False):
        key = getattr(request.state, "user_id", None)
        if not key:
            raise HTTPException(401, "需要登录。")
        if write:
            require_csrf(request)
        return key

    def call(request, method, *args, write=False):
        actor(request, write)
        try:
            return getattr(service(), method)(*args)
        except CreativeError as error:
            raise HTTPException(error.status, str(error)) from error

    @router.get("/workspace")
    def get_workspace(request: Request):
        return call(request, "snapshot")

    @router.get("/capabilities")
    def capabilities(request: Request):
        data = call(request, "snapshot")
        from app.creative_ads_connector import connector_status

        return {
            "models": data["models"],
            "storage": "server",
            "shared_workspace": True,
            "ad_source": data["settings"]["ad_source"],
            "material_search_enabled": __import__("os").getenv(
                "QA_CORE_CREATIVE_MATERIAL_SEARCH_ENABLED"
            )
            == "true",
            "ad_execution_enabled": False,
            "ads_connection": connector_status(),
        }

    @router.get("/definitions/{kind}/{reference}/versions")
    def versions(kind: str, reference: str, request: Request):
        return call(request, "definitions", kind, reference)

    @router.post("/assets", status_code=201)
    async def upload_assets(
        request: Request,
        files: list[UploadFile] = File(),
        category: str = Form("商品原图"),
        rights: str = Form(),
        product_id: str = Form(""),
        product_name: str = Form(""),
    ):
        actor(request, True)
        if not 1 <= len(files) <= 12:
            raise HTTPException(400, "一次上传 1–12 个文件。")
        blobs = []
        total = 0
        for file in files:
            try:
                data = await file.read(25 * 1024 * 1024 + 1)
                total += len(data)
                if len(data) > 25 * 1024 * 1024 or total > 200 * 1024 * 1024:
                    raise HTTPException(413, "文件超过上传容量上限。")
                blobs.append((file.filename, file.content_type, data))
            finally:
                await file.close()
        return await run_in_threadpool(
            call,
            request,
            "upload",
            blobs,
            dict(
                category=category, rights=rights, product_id=product_id, product_name=product_name
            ),
            write=True,
        )

    @router.get("/assets/search/external")
    def search_assets(request: Request, query: str = Query("", max_length=100)):
        return call(request, "external_search", query)

    @router.post("/assets/external", status_code=201)
    def import_asset(request: Request, body: dict = Body()):
        return call(request, "external_import", body.get("external_id", ""), write=True)

    @router.get("/assets/{key}/content")
    def get_content(key: str, request: Request):
        data, mime, _ = call(request, "content", key)
        start, end, status, headers = (
            0,
            len(data) - 1,
            200,
            {
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
                "Accept-Ranges": "bytes",
            },
        )
        range_header = request.headers.get("range")
        if range_header:
            import re

            match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header)
            if not match or not any(match.groups()):
                return Response(status_code=416, headers={"Content-Range": f"bytes */{len(data)}"})
            if not match[1]:
                start = max(0, len(data) - int(match[2]))
            else:
                start = int(match[1])
                end = min(end, int(match[2]) if match[2] else end)
            if start > end or start >= len(data):
                return Response(status_code=416, headers={"Content-Range": f"bytes */{len(data)}"})
            status = 206
            headers["Content-Range"] = f"bytes {start}-{end}/{len(data)}"
        return Response(data[start : end + 1], media_type=mime, status_code=status, headers=headers)

    @router.patch("/assets/{key}")
    def edit_asset(key: str, request: Request, body: dict = Body()):
        return call(request, "update_asset", key, body, write=True)

    @router.post("/assets/{key}/archive")
    def archive_asset(key: str, request: Request, body: dict = Body()):
        if type(body.get("archived")) is not bool:
            raise HTTPException(400, "归档状态无效。")
        return call(request, "archive_asset", key, body["archived"], write=True)

    @router.delete("/assets/{key}")
    def remove_asset(key: str, request: Request):
        return call(request, "delete_asset", key, write=True)

    @router.post("/asset-categories")
    def add_category(request: Request, body: dict = Body()):
        return call(request, "category", body.get("name"), write=True)

    @router.delete("/asset-categories/{name}")
    def remove_category(name: str, request: Request):
        return call(request, "category", name, True, write=True)

    @router.post("/prompt-templates")
    def save_template(request: Request, body: dict = Body()):
        return call(
            request,
            "save_definition",
            "template",
            body.get("input", {}),
            body.get("options") or {},
            write=True,
        )

    @router.post("/workflow-definitions")
    def save_workflow(request: Request, body: dict = Body()):
        return call(
            request,
            "save_definition",
            "workflow",
            body.get("input", {}),
            body.get("options") or {},
            write=True,
        )

    @router.post("/prompt-templates/{key}/archive")
    def archive_template(key: str, request: Request, body: dict = Body()):
        return call(
            request, "archive_definition", "template", key, body.get("archived", True), write=True
        )

    @router.post("/workflow-definitions/{key}/archive")
    def archive_workflow(key: str, request: Request):
        return call(request, "archive_definition", "workflow", key, write=True)

    @router.delete("/workflow-definitions/{key}")
    def delete_workflow(key: str, request: Request):
        return call(request, "delete_workflow", key, write=True)

    @router.post("/workflow-runs", status_code=201)
    def start_run(request: Request, body: dict = Body()):
        return call(
            request,
            "start_run",
            body.get("workflow_id"),
            body.get("input", {}),
            actor(request, True),
            write=True,
        )

    @router.get("/workflow-runs")
    def list_runs(request: Request):
        return call(request, "runs", actor(request))

    @router.post("/workflow-runs/{key}/approve")
    def approve_run(key: str, request: Request):
        return call(request, "action_run", key, "approve", actor(request, True), write=True)

    @router.post("/workflow-runs/{key}/cancel")
    def cancel_run(key: str, request: Request):
        return call(request, "action_run", key, "cancel", actor(request, True), write=True)

    @router.get("/ads")
    def get_ads(request: Request, start: str = "", end: str = ""):
        return call(request, "ads", start, end)

    @router.post("/ads/reports")
    def import_reports(request: Request, body: dict = Body()):
        return call(request, "import_reports", body, write=True)

    @router.post("/ads/sync")
    def sync_reports(request: Request):
        return call(request, "sync_reports", write=True)

    @router.post("/ads/proposals")
    def preview_proposal(request: Request, body: dict = Body()):
        return call(
            request, "preview_proposal", body.get("campaign_id"), body.get("budget"), write=True
        )

    @router.post("/ads/proposals/{key}/confirm")
    def confirm_proposal(key: str, request: Request):
        return call(request, "confirm_proposal", key, write=True)

    # 原装配：app.include_router(router)
    # 当前 FastAPI 使用延迟 IncludedRouter；旧健康／门禁审计读取平铺路由目录。
    # 本路由已携带完整 prefix/tags，保留同一 APIRoute 实例用于匹配与 OpenAPI。
    app.router.routes.extend(router.routes)
    # 经营总览沿用同一个登录数据库及事务工作区，避免独立演示状态重复维护。
    from app.overview_service import OverviewService

    overview = APIRouter(prefix="/api/v1/overview", tags=["经营总览"])

    def overview_call(request, method, *args, write=False):
        actor(request, write)
        try:
            return getattr(OverviewService(service()), method)(*args)
        except CreativeError as error:
            raise HTTPException(error.status, str(error)) from error

    @overview.get("")
    def get_overview(request: Request, period: str = "month"):
        return overview_call(request, "overview", period)

    @overview.get("/orders")
    def get_orders(
        request: Request,
        page: int = Query(1, ge=1),
        pageSize: int = Query(6, ge=1, le=100),
        query: str = "",
        status: str = "",
        sort: str = "date-desc",
    ):
        return overview_call(
            request,
            "orders",
            {
                **dict(request.query_params),
                "page": page,
                "pageSize": pageSize,
                "query": query,
                "status": status,
                "sort": sort,
            },
        )

    @overview.get("/orders/{key}")
    def get_order(key: str, request: Request):
        return overview_call(request, "order", key)

    @overview.post("/orders", status_code=201)
    def create_order(request: Request, body: dict = Body()):
        return overview_call(request, "save_order", body, write=True)

    @overview.patch("/orders/{key}")
    def update_order(key: str, request: Request, body: dict = Body()):
        return overview_call(request, "save_order", body, key, write=True)

    @overview.put("/budget")
    def update_budget(request: Request, body: dict = Body()):
        return overview_call(request, "budget", body, write=True)

    @overview.post("/insights")
    def get_insight(request: Request, body: dict = Body()):
        return overview_call(request, "insight", body.get("period", "month"), write=True)

    @overview.get("/notifications")
    def get_notifications(request: Request):
        return overview_call(request, "notifications")

    @overview.patch("/notifications/{key}")
    def read_notification(key: str, request: Request):
        return overview_call(request, "notifications", key, write=True)

    # 原装配：app.include_router(overview)
    app.router.routes.extend(overview.routes)
    from app.creative_worker import CreativeWorker

    worker = CreativeWorker(service)

    @app.on_event("startup")
    def start_worker():
        worker.start()

    @app.on_event("shutdown")
    def stop_worker():
        worker.stop()

    return service, worker
