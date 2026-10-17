"""广告只读规范化接口。地址与令牌只从本机配置读取，不接受页面任意 URL。"""

import os
from urllib.parse import urlsplit

import httpx

from app.creative_contract import CreativeError


def connector_status():
    endpoint = os.getenv("QA_CORE_CREATIVE_ADS_REPORT_URL", "")
    parsed = urlsplit(endpoint)
    host = os.getenv("QA_CORE_CREATIVE_ADS_ALLOWED_HOST", "")
    ready = (
        os.getenv("QA_CORE_CREATIVE_ADS_READ_ENABLED") == "true"
        and bool(host)
        and parsed.hostname == host
        and parsed.scheme == "https"
        and not parsed.username
        and not parsed.password
        and parsed.port in (None, 443)
        and bool(os.getenv("QA_CORE_CREATIVE_ADS_TOKEN"))
    )
    return {
        "configured": ready,
        "name": os.getenv("QA_CORE_CREATIVE_ADS_NAME", "广告报表只读接口"),
        "mode": "read_only",
        "executed_on_platform": False,
    }


def fetch_reports():
    if not connector_status()["configured"]:
        raise CreativeError("广告报表接口尚未配置或未授权，请先导入报表。", 503)
    parsed = urlsplit(os.environ["QA_CORE_CREATIVE_ADS_REPORT_URL"])
    # 管理员白名单也不能指向回环／本地网络 IP 或非 HTTPS 端口。
    import ipaddress
    import socket

    try:
        addresses = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise CreativeError("广告报表地址不是允许的公网服务。", 503)
        with (
            httpx.Client(timeout=30, follow_redirects=False, trust_env=False) as client,
            client.stream(
                "GET",
                os.environ["QA_CORE_CREATIVE_ADS_REPORT_URL"],
                headers={"Authorization": "Bearer " + os.environ["QA_CORE_CREATIVE_ADS_TOKEN"]},
            ) as response,
        ):
            if response.status_code != 200:
                raise CreativeError(f"广告报表读取失败（HTTP {response.status_code}）。", 502)
            content = bytearray()
            for chunk in response.iter_bytes():
                content.extend(chunk)
                if len(content) > 5 * 1024 * 1024:
                    raise CreativeError("广告报表超过 5 MB，请缩小接口返回期间。", 413)
        import json

        payload = json.loads(content)
        if not isinstance(payload, dict):
            raise CreativeError("报表接口需要返回 plans/rows 规范化结构。", 502)
        return payload
    except (httpx.HTTPError, ValueError, OSError):
        raise CreativeError("广告只读接口连接或格式异常，未切换演示数据。", 502) from None
