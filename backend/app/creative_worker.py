"""数据库任务执行器：独立于页面，节点租约、并行调度及重启恢复。"""

import copy
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from app.creative_contract import CreativeError, compile_prompt, diagnose
from app.creative_models import creative_media as media
from app.creative_service import STATIC_PATH, find, identifier, now


class CreativeWorker:
    def __init__(self, service_factory):
        self.factory = service_factory
        self.stop_event = threading.Event()
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="creative-node")
        self.futures = set()
        self.thread = None

    def start(self):
        self.thread = threading.Thread(target=self.loop, name="creative-scheduler", daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=3)
        self.pool.shutdown(wait=False, cancel_futures=True)

    def loop(self):
        while not self.stop_event.wait(0.35):
            try:
                self.tick()
            except Exception:
                # 状态保留在数据库；不把用户输入或模型响应写日志。
                continue

    def tick(self):
        self.futures = {f for f in self.futures if not f.done()}
        if len(self.futures) >= 4:
            return
        service = self.factory()
        state = service.read()
        if not any(r["state"] in ("queued", "running") for r in state["runs"]):
            return
        for _ in range(4 - len(self.futures)):
            item = self.claim(service)
            if not item:
                break
            self.futures.add(self.pool.submit(self.execute, service, *item))

    @staticmethod
    def claim(service):
        def operation(state, _):
            for run in state["runs"]:
                if run["state"] not in ("queued", "running"):
                    continue
                steps = {s["id"]: s for s in run["steps"]}
                for step in run["steps"]:
                    if step["state"] == "running" and step.get("lease_until", 0) < time.time():
                        if step.get("remote_id"):
                            step["state"] = "pending"
                        elif run["input"].get("provider", "demo") in ("demo", "local") or step[
                            "kind"
                        ] not in ("image", "video"):
                            step["state"] = "pending"
                        else:
                            step.update(
                                state="failed",
                                error="执行中断，远端受理状态不明。请核对费用后新建任务，系统不会自动重复请求。",
                            )
                            run.update(state="failed", error=step["error"])
                            break
                if run["state"] == "failed":
                    continue
                for step in run["steps"]:
                    if step["state"] != "pending" or step.get("next_poll", 0) > time.time():
                        continue
                    incoming = [e for e in run["workflow"]["edges"] if e["target"] == step["id"]]
                    if not all(
                        steps[e["source"]]["state"] in ("completed", "skipped") for e in incoming
                    ):
                        continue
                    enabled = [
                        e
                        for e in incoming
                        if steps[e["source"]]["state"] != "skipped"
                        and (
                            not steps[e["source"]].get("artifact", {}).get("branch")
                            or steps[e["source"]]["artifact"]["branch"]
                            == e.get("sourceHandle", "yes")
                        )
                    ]
                    if incoming and not enabled:
                        step["state"] = "skipped"
                        continue
                    if step["kind"] == "review":
                        step["state"] = "waiting_confirmation"
                        continue
                    lease = identifier("lease")
                    step.update(
                        state="running",
                        lease=lease,
                        lease_until=time.time() + 180,
                        started_at=now(),
                    )
                    run["state"] = "running"
                    return copy.deepcopy(run), copy.deepcopy(step), lease
                if all(s["state"] in ("completed", "skipped") for s in run["steps"]):
                    run.update(state="completed", completed_at=now())
                elif any(s["state"] == "waiting_confirmation" for s in run["steps"]) and not any(
                    s["state"] in ("pending", "running")
                    for s in run["steps"]
                    if s["kind"] != "save"
                ):
                    run["state"] = "waiting_confirmation"
                elif any(s["state"] == "waiting_confirmation" for s in run["steps"]) and not any(
                    s["state"] == "running" for s in run["steps"]
                ):
                    run["state"] = "waiting_confirmation"
            return None

        return service.mutate(operation)

    @staticmethod
    def references(service, run, step):
        ancestors = CreativeWorker.ancestors(run, step["id"])
        generated = [
            s.get("artifact", {}).get("asset_id")
            for s in run["steps"]
            if s["id"] in ancestors and s["kind"] == "image"
        ]
        ids = [key for key in generated if key] or run["input"].get("asset_ids", [])
        return [CreativeWorker.asset_bytes(service, key) for key in ids]

    @staticmethod
    def asset_bytes(service, key):
        try:
            content, mime, _ = service.content(key)
            return mime, content
        except CreativeError:
            asset = find(service.read(), "assets", key)
            url = asset.get("url", "")
            filename = url.rsplit("/", 1)[-1]
            if not service.demo or filename not in {
                "bottle.svg",
                "bag.svg",
                "candle.svg",
                "product-motion.webm",
                "bag-motion.webm",
                "candle-motion.webm",
            }:
                raise CreativeError("参考素材附件不可用。") from None
            # 官方模型不接受 SVG；演示媒体仅供本机示例工作流。
            return ("image/svg+xml" if filename.endswith("svg") else "video/webm"), (
                STATIC_PATH / filename
            ).read_bytes()

    @staticmethod
    def ancestors(run, key):
        pending, done = [key], set()
        while pending:
            current = pending.pop()
            for edge in run["workflow"]["edges"]:
                if edge["target"] == current and edge["source"] not in done:
                    done.add(edge["source"])
                    pending.append(edge["source"])
        return done

    def execute(self, service, run, step, lease):
        output, binary = None, None
        try:
            node = next(n for n in run["workflow"]["nodes"] if n["id"] == step["id"])
            kind, values = step["kind"], run["input"]
            if kind == "input":
                output = {"product_name": values["product_name"]}
            elif kind == "prompt":
                template = find(
                    {"templates": run["templates"]},
                    "templates",
                    node["data"].get("config", {}).get("template_id") or values.get("template_id"),
                )
                output = dict(
                    prompt=compile_prompt(template, values),
                    template_id=template["id"],
                    template_version=template["version"],
                )
            elif kind == "condition":
                output = {
                    "branch": "yes"
                    if values["mode"] == node["data"].get("config", {}).get("equals", "video")
                    else "no"
                }
            elif kind == "analyze":
                output = diagnose(run["ad_rows"])
                role = node["data"].get("config", {}).get("role")
                if type(role) is int and 0 <= role <= 4:
                    output["agents"] = (
                        output["agents"][4:] if role == 4 else [output["agents"][role]]
                    )
            elif kind in ("image", "video", "compose"):
                if values.get("simulate_failure"):
                    if not service.demo:
                        raise CreativeError("真实环境不支持故障演示参数。")
                    raise CreativeError("演示生成失败。请关闭故障模拟后新建任务。")
                provider = values.get("provider", "demo")
                if provider == "demo":
                    if not service.demo:
                        raise CreativeError("演示生成未开放。", 503)
                    product = values.get("product_id")
                    filename = {"demo-bag": "bag", "demo-candle": "candle"}.get(product, "bottle")
                    if kind != "image":
                        filename = {"bag": "bag-motion", "candle": "candle-motion"}.get(
                            filename, "product-motion"
                        )
                    asset = self.new_asset(run, step, "video" if kind != "image" else "image")
                    asset.update(
                        url=f"/static/creative-demo/{filename}.{'svg' if kind == 'image' else 'webm'}",
                        preview_url=f"/static/creative-demo/{filename}.{'svg' if kind == 'image' else 'webm'}",
                        source="generated_demo",
                        source_label="本机示例生成，未调用外部模型",
                        rights="自制公开示例，不是商品实拍",
                        duration=8 if kind != "image" else None,
                    )
                    output = {"asset": asset, "demonstration": True}
                elif kind == "compose":
                    from app.creative_render import compose

                    ancestors = self.ancestors(run, step["id"])
                    ids = [
                        s["artifact"]["asset_id"]
                        for s in run["steps"]
                        if s["id"] in ancestors
                        and s["kind"] == "video"
                        and s.get("artifact", {}).get("asset_id")
                    ]
                    refs = [self.asset_bytes(service, key) for key in ids] or self.references(
                        service, run, step
                    )
                    content = compose(refs, values)
                    asset = self.new_asset(run, step, "video")
                    binary = (content, "video/mp4")
                    output = {"asset": asset}
                else:
                    from app.creative_providers import download_output, generate, require_provider

                    require_provider(provider, service.demo, values, run["workflow"])
                    ancestors = self.ancestors(run, step["id"])
                    prompts = [
                        s["artifact"]["prompt"]
                        for s in run["steps"]
                        if s["id"] in ancestors and s.get("artifact", {}).get("prompt")
                    ]
                    if not prompts:
                        raise CreativeError("生成节点之前需要提示词模板。")
                    refs = self.references(service, run, step)
                    if any(mime == "image/svg+xml" for mime, _ in refs):
                        raise CreativeError("真实模型请使用 PNG／JPG 等实拍图片，不接受示例 SVG。")
                    result = generate(
                        provider,
                        kind,
                        values,
                        "\n".join(prompts),
                        refs,
                        step.get("remote_id"),
                        model_ids=run.get("model_ids"),
                    )
                    if result.get("pending"):
                        output = result
                    else:
                        binary = download_output(result["url"], kind)
                        output = {"asset": self.new_asset(run, step, kind)}
            elif kind == "save":
                if (
                    not run["review_confirmed"]
                    or run["domain"] == "creative"
                    and not run["result_asset_ids"]
                ):
                    raise CreativeError("没有经过确认的成品。")
                # 按此保存节点的祖先路径保存，不能把另一条尚未确认分支的候选一起发布。
                ancestors = self.ancestors(run, step["id"])
                saved = [
                    s["artifact"]["asset_id"]
                    for s in run["steps"]
                    if s["id"] in ancestors and s.get("artifact", {}).get("asset_id")
                ]
                output = {"saved_asset_ids": saved}
            else:
                raise CreativeError("节点类型无效。")
        except Exception as error:
            message = (
                str(error)
                if isinstance(error, CreativeError)
                else "节点执行异常，请检查服务配置后新建任务。"
            )
            self.finish(service, run["id"], step["id"], lease, error=message)
            return
        self.finish(service, run["id"], step["id"], lease, output=output, binary=binary)

    @staticmethod
    def new_asset(run, step, kind):
        demo = run["input"].get("provider", "demo") == "demo"
        ancestors = CreativeWorker.ancestors(run, step["id"])
        refs = [
            dict(id=s["artifact"]["template_id"], version=s["artifact"]["template_version"])
            for s in run["steps"]
            if s["id"] in ancestors and s.get("artifact", {}).get("template_id")
        ]
        key = identifier("asset")
        return dict(
            id=key,
            name=f"{run['input']['product_name']} · {'图片' if kind == 'image' else '视频'}候选",
            type=kind,
            category="生成图片" if kind == "image" else "生成视频",
            tags=["演示生成"] if demo else ["生成成品"],
            product_id=run["input"].get("product_id", ""),
            product_name=run["input"]["product_name"],
            source="generated",
            source_label="服务端生成",
            rights="请核对商品外观、文案与素材许可后使用",
            status="pending_review",
            favorite=False,
            archived=False,
            version=1,
            created_at=now(),
            run_id=run["id"],
            workflow_id=run["workflow"]["id"],
            workflow_version=run["workflow"]["version"],
            template_refs=refs,
            template_id=refs[0]["id"] if refs else None,
            template_version=refs[0]["version"] if refs else None,
            input_asset_ids=run["input"].get("asset_ids", []),
            model=run.get("model_ids", {}).get(kind) or run["input"].get("provider", "demo"),
            duration=run["input"]["duration"] if kind == "video" else None,
            actual_cost_cents=0 if demo or run["input"].get("provider") == "local" else None,
            preview_url=f"/api/v1/creative/assets/{key}/content",
        )

    @staticmethod
    def finish(service, run_id, step_id, lease, output=None, binary=None, error=None):
        def operation(state, connection):
            run = find(state, "runs", run_id)
            step = next(s for s in run["steps"] if s["id"] == step_id)
            if (
                run["state"] not in ("running", "queued")
                or step.get("lease") != lease
                or step["state"] != "running"
            ):
                return None
            if error:
                step.update(state="failed", error=error)
                run.update(state="failed", error=error)
            elif output.get("pending"):
                step.update(
                    state="pending", remote_id=output["remote_id"], next_poll=time.time() + 5
                )
                step.setdefault("remote_started_at", time.time())
                if time.time() - step["remote_started_at"] > 1800:
                    step.update(
                        state="failed", error="远端任务超过等待上限，请在平台查询状态后处理。"
                    )
                    run.update(state="failed", error=step["error"])
            else:
                artifact = copy.deepcopy(output)
                if "asset" in artifact:
                    asset = artifact.pop("asset")
                    size = len(binary[0]) if binary else 0
                    service._capacity(state, size)
                    asset["size"] = size
                    if binary:
                        asset["mime"] = binary[1]
                        connection.execute(
                            media.insert().values(
                                asset_id=asset["id"], mime=binary[1], content=binary[0]
                            )
                        )
                    state["assets"].append(asset)
                    run["result_asset_ids"].append(asset["id"])
                    artifact["asset_id"] = asset["id"]
                if step["kind"] == "save":
                    for key in artifact["saved_asset_ids"]:
                        find(state, "assets", key)["status"] = "ready"
                step.update(state="completed", artifact=artifact, finish_at=int(time.time() * 1000))
                if all(s["state"] in ("completed", "skipped") for s in run["steps"]):
                    run.update(state="completed", completed_at=now())
            return None

        try:
            service.mutate(operation)
        except CreativeError as exception:
            if not error:
                CreativeWorker.finish(service, run_id, step_id, lease, error=str(exception))
