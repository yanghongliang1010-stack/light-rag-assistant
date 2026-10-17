"""独立模型接入：官方固定地址、显式外发授权、有限超时和费用上限。"""

import base64
import os
from urllib.parse import urlsplit

import httpx

from app.creative_contract import CreativeError, cents

ARK = "https://ark.cn-beijing.volces.com/api/v3"
WAN = "https://dashscope.aliyuncs.com/api/v1"


def model_status(demo):
    rows = [
        {
            "id": "demo",
            "name": "本机示例生成器",
            "configured": demo,
            "modes": ["image", "video", "promo", "slideshow"],
            "source": "demo",
        }
    ]
    rows.append(
        {
            "id": "local",
            "name": "本机实拍拼接 · 无模型费用",
            "configured": True,
            "modes": ["slideshow"],
            "source": "local",
        }
    )
    for key, name in (("seedance", "火山 Seedream／Seedance"), ("wan", "阿里云万相")):
        prefix = f"QA_CORE_CREATIVE_{key.upper()}_"
        enabled = os.getenv("QA_CORE_CREATIVE_EXTERNAL_ENABLED") == "true"
        modes = []
        if enabled and os.getenv(prefix + "API_KEY"):
            for kind in ("image", "video"):
                try:
                    cost = int(os.getenv(prefix + kind.upper() + "_COST_CENTS", "0"))
                except ValueError:
                    cost = 0
                if os.getenv(prefix + kind.upper() + "_MODEL") and 1 <= cost <= 100000:
                    modes.append(kind)
        if "image" in modes and "video" in modes:
            modes.append("promo")
        configured = bool(modes)
        rows.append(
            dict(
                id=key,
                name=name + ("" if configured else " · 尚未配置"),
                configured=configured,
                source="api",
                modes=modes,
            )
        )
    return rows


def require_provider(key, demo, values, workflow):
    selected = next((m for m in model_status(demo) if m["id"] == key), None)
    if not selected or not selected["configured"]:
        raise CreativeError("所选生成服务尚未配置或未开放。", 503)
    if key == "demo":
        return 0
    if key == "local":
        if any(n["data"]["kind"] in ("image", "video") for n in workflow["nodes"]):
            raise CreativeError("本机拼接只能处理现有实拍素材，不能替代图片／视频生成模型。")
        return 0
    if values.get("external_consent") is not True:
        raise CreativeError("请确认将本次商品文字与选定图片发送到所选模型。", 403)
    prefix = f"QA_CORE_CREATIVE_{key.upper()}_"
    estimate = 0
    try:
        for node in workflow["nodes"]:
            kind = node["data"]["kind"]
            if kind in ("image", "video"):
                cost = int(os.getenv(prefix + kind.upper() + "_COST_CENTS", "0"))
                if not os.getenv(prefix + kind.upper() + "_MODEL") or not 1 <= cost <= 100000:
                    raise ValueError()
                estimate += cost
    except ValueError:
        raise CreativeError("请配置经确认的每次模型费用上限。", 503) from None
    if estimate > cents(values["budget"]):
        raise CreativeError("本次全部生成节点的费用上限超过预算。")
    if key == "wan" and values["duration"] not in (5, 10, 15):
        raise CreativeError("万相视频时长请选择 5、10 或 15 秒。")
    if key == "wan" and values.get("mode") == "image" and values.get("asset_ids"):
        raise CreativeError("当前万相接入为纯文字生图，参考图编辑请选择火山 Seedream。")
    if key == "seedance" and values["duration"] > 15:
        raise CreativeError("当前 Seedance 接入视频时长上限为 15 秒。")
    return estimate


def _json(method, url, key, payload=None, headers=None):
    try:
        with httpx.Client(timeout=60, follow_redirects=False, trust_env=False) as client:
            response = client.request(
                method,
                url,
                json=payload,
                headers={"Authorization": f"Bearer {key}", **(headers or {})},
            )
            if response.status_code == 429:
                raise CreativeError("模型限流，请稍后新建任务。", 503)
            if response.status_code >= 400:
                raise CreativeError(
                    f"模型请求失败（HTTP {response.status_code}），请检查配置与账户权限。", 502
                )
            data = response.json()
            if data.get("error") or data.get("code"):
                raise CreativeError("模型返回错误，请检查配置和内容限制。", 502)
            return data
    except (httpx.HTTPError, ValueError):
        # 不回显响应正文、URL、请求或凭据；不自动重试费用不明的 POST。
        raise CreativeError("模型连接或响应异常，未自动重复付费请求。", 502) from None


def generate(provider, kind, values, prompt, references, remote_id=None, model_ids=None):
    prefix = f"QA_CORE_CREATIVE_{provider.upper()}_"
    key = os.getenv(prefix + "API_KEY", "")
    models = model_ids or {}
    encoded = [
        f"data:{mime};base64,{base64.b64encode(content).decode()}" for mime, content in references
    ]
    if any(len(content) > 10 * 1024 * 1024 for _, content in references):
        raise CreativeError("模型参考图片不能超过 10 MB。")
    if provider == "seedance":
        if kind == "image":
            size = {"1:1": "2048x2048", "9:16": "1440x2560", "16:9": "2560x1440"}[values["ratio"]]
            body = dict(
                model=models.get("image") or os.getenv(prefix + "IMAGE_MODEL"),
                prompt=prompt,
                size=size,
                response_format="url",
                watermark=True,
            )
            if encoded:
                body["image"] = encoded
            data = _json("POST", ARK + "/images/generations", key, body)
            if not data.get("data") or not data["data"][0].get("url"):
                raise CreativeError("图片服务没有返回可用成品。", 502)
            return {"url": data["data"][0]["url"], "kind": "image"}
        if not remote_id:
            content = [{"type": "text", "text": prompt}]
            if encoded:
                content.append(
                    {"type": "image_url", "image_url": {"url": encoded[0]}, "role": "first_frame"}
                )
            data = _json(
                "POST",
                ARK + "/contents/generations/tasks",
                key,
                dict(
                    model=models.get("video") or os.getenv(prefix + "VIDEO_MODEL"),
                    content=content,
                    ratio=values["ratio"],
                    duration=values["duration"],
                    watermark=True,
                ),
            )
            return {"remote_id": _remote_id(data.get("id")), "pending": True}
        data = _json("GET", ARK + "/contents/generations/tasks/" + _remote_id(remote_id), key)
        if data.get("status") in ("failed", "cancelled", "expired"):
            raise CreativeError("视频服务未生成成品，请检查内容或账户。", 502)
        if data.get("status") != "succeeded":
            return {"remote_id": remote_id, "pending": True}
        return {"url": data.get("content", {}).get("video_url"), "kind": "video"}
    if provider == "wan":
        if not remote_id:
            input_values = {"prompt": prompt}
            if kind == "video" and encoded:
                input_values["img_url"] = encoded[0]
            parameters = (
                {
                    "size": {"1:1": "1024*1024", "9:16": "768*1280", "16:9": "1280*768"}[
                        values["ratio"]
                    ],
                    "n": 1,
                }
                if kind == "image"
                else {"resolution": "720P", "duration": values["duration"]}
            )
            path = (
                "/services/aigc/text2image/image-synthesis"
                if kind == "image"
                else "/services/aigc/video-generation/video-synthesis"
            )
            data = _json(
                "POST",
                WAN + path,
                key,
                dict(
                    model=models.get(kind) or os.getenv(prefix + kind.upper() + "_MODEL"),
                    input=input_values,
                    parameters=parameters,
                ),
                {"X-DashScope-Async": "enable"},
            )
            return {"remote_id": _remote_id(data.get("output", {}).get("task_id")), "pending": True}
        data = _json("GET", WAN + "/tasks/" + _remote_id(remote_id), key)
        output = data.get("output", {})
        if output.get("task_status") in ("FAILED", "CANCELED", "UNKNOWN"):
            raise CreativeError("万相任务失败或无法查询。", 502)
        if output.get("task_status") != "SUCCEEDED":
            return {"remote_id": remote_id, "pending": True}
        url = (
            output.get("video_url")
            if kind == "video"
            else (output.get("results") or [{}])[0].get("url")
        )
        return {"url": url, "kind": kind}
    raise CreativeError("模型提供方无效。")


def _remote_id(value):
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 120
        or any(
            c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"
            for c in value
        )
    ):
        raise CreativeError("模型任务编号格式异常。", 502)
    return value


def download_output(url, kind):
    parsed = urlsplit(url or "")
    # 外部生成结果下载只允许固定厂商 CDN；禁止私网、跳转及任意 URL。
    allowed = ("volces.com", "byteimg.com", "aliyuncs.com", "alicdn.com")
    if (
        parsed.scheme != "https"
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 443)
        or not any(
            parsed.hostname == host or (parsed.hostname or "").endswith("." + host)
            for host in allowed
        )
    ):
        raise CreativeError("模型成品地址不在受控下载范围。", 502)
    try:
        with (
            httpx.Client(timeout=60, follow_redirects=False, trust_env=False) as client,
            client.stream("GET", url) as response,
        ):
            if response.status_code != 200:
                raise CreativeError("模型成品下载失败。", 502)
            content = bytearray()
            for chunk in response.iter_bytes():
                content.extend(chunk)
                if len(content) > 25 * 1024 * 1024:
                    raise CreativeError("生成成品超过 25 MB。", 413)
        from app.creative_service import sniff_media

        detected_kind, mime = sniff_media(bytes(content))
        if detected_kind != kind:
            raise CreativeError("模型成品类型不匹配。", 502)
        return bytes(content), mime
    except httpx.HTTPError:
        raise CreativeError("生成成品下载连接异常。", 502) from None


def search_materials(query):
    # Wikimedia 只返回检索候选与许可页面；不自动下载或宣称可商用。
    try:
        with httpx.Client(timeout=15, follow_redirects=False, trust_env=False) as client:
            response = client.get(
                "https://commons.wikimedia.org/w/api.php",
                params={
                    "action": "query",
                    "format": "json",
                    "generator": "search",
                    "gsrsearch": query,
                    "gsrnamespace": 6,
                    "gsrlimit": 12,
                    "prop": "imageinfo",
                    "iiprop": "url|extmetadata",
                    "iiurlwidth": 400,
                },
                headers={"User-Agent": "QA-Core-Material-Search/1.0"},
            )
            response.raise_for_status()
            pages = response.json().get("query", {}).get("pages", {})
        items = []
        for page in pages.values():
            info = (page.get("imageinfo") or [{}])[0]
            items.append(
                dict(
                    id=str(page["pageid"]),
                    external_id=str(page["pageid"]),
                    name=page["title"],
                    type="image",
                    url=info.get("thumburl", ""),
                    source="wikimedia",
                    rights="请打开来源确认作者、许可及肖像权",
                    source_url=info.get("descriptionurl", ""),
                    source_label="Wikimedia Commons 候选",
                )
            )
        return {
            "source": "wikimedia",
            "items": items,
            "notice": "候选素材需要核对许可；打开来源后下载并上传，不自动导入。",
        }
    except (httpx.HTTPError, ValueError):
        raise CreativeError("网络素材搜索失败，请稍后重试。", 502) from None
