#!/usr/bin/env python3
"""Capture the synthetic signed-in console at the reference 1680 x 945 viewport."""

from __future__ import annotations

import json
import time
from pathlib import Path

from run_safari_browser_e2e import (
    E2E_LOGIN_NAME,
    E2E_PASSWORD,
    _SafariWebDriver,
    _temporary_e2e_server,
)

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / "docs" / "design" / "reference-ui-implementation-1680x945.png"


def _set_viewport(browser: _SafariWebDriver, width: int, height: int) -> tuple[int, int]:
    """Adjust the Safari window until the CSS viewport matches the design frame."""
    outer_width, outer_height = width, height + 88
    for _ in range(4):
        browser._request(  # noqa: SLF001 - local browser test helper
            "POST",
            browser._path("/window/rect"),  # noqa: SLF001
            {"width": outer_width, "height": outer_height},
        )
        size = browser.execute("return {width: innerWidth, height: innerHeight};")["value"]
        current_width = int(size["width"])
        current_height = int(size["height"])
        if (current_width, current_height) == (width, height):
            return current_width, current_height
        outer_width += width - current_width
        outer_height += height - current_height
    return current_width, current_height


def main() -> None:
    with (
        _temporary_e2e_server() as (base_url, _files, _dispatcher, _auth_service),
        _SafariWebDriver() as browser,
    ):
        browser.open(base_url)
        browser.wait_for_text("body", "登录后查看工作区")
        browser.execute(
            "localStorage.removeItem('qa-core-chat-workspace-v1');"
            "localStorage.removeItem('qa-core-chat-session-v7');"
            "localStorage.removeItem('qa-core-chat-turns-v7');"
            "localStorage.removeItem('qa-core-global-appearance-v1');"
        )
        browser.execute("document.querySelector('.auth-gate button').click();")
        browser.type('input[autocomplete="username"]', E2E_LOGIN_NAME)
        browser.type('input[autocomplete="current-password"]', E2E_PASSWORD)
        browser.execute("document.querySelector('.dialog__footer .btn--primary').click();")
        browser.wait_for_text(".chat__overview", "你好，负责人")
        browser.execute("document.documentElement.dataset.theme = 'light';")
        browser.execute(
            "window.__qaRuntimeErrors = [];"
            "window.addEventListener('error', (event) => window.__qaRuntimeErrors.push(String(event.message || event.error)));"
            "window.addEventListener('unhandledrejection', (event) => window.__qaRuntimeErrors.push(String(event.reason)));"
        )

        # Exercise the visible controls before returning to the reference state.
        appearance_values = browser.execute(
            "const ranges = document.querySelectorAll('.appearance__range input');"
            "ranges[0].value = '61'; ranges[0].dispatchEvent(new Event('input', {bubbles: true}));"
            "ranges[1].value = '42'; ranges[1].dispatchEvent(new Event('input', {bubbles: true}));"
            "return {surface: getComputedStyle(document.documentElement).getPropertyValue('--app-surface-alpha').trim(),"
            "background: getComputedStyle(document.documentElement).getPropertyValue('--app-background-opacity').trim(),"
            "textOpacity: getComputedStyle(document.querySelector('.chat__overview-heading h1')).opacity};"
        )["value"]
        if appearance_values != {"surface": "0.61", "background": "0.42", "textOpacity": "1"}:
            raise RuntimeError(f"全局透明度没有实时生效：{appearance_values}")

        browser.execute("document.querySelectorAll('.appearance__choices button')[1].click();")
        selected_background = browser.execute(
            "return document.querySelector('.global-background img')?.getAttribute('src') || '';"
        )["value"]
        if selected_background != "/static/profile-media/feedback-settings.png":
            raise RuntimeError(f"内置背景切换失败：{selected_background}")

        upload_path = ROOT / "frontend" / "public" / "profile-media" / "personal-center.png"
        browser.upload(".appearance__upload input", upload_path)
        custom_background = browser.execute(
            "return document.querySelector('.global-background img')?.getAttribute('src') || '';"
        )["value"]
        if not str(custom_background).startswith("blob:"):
            raise RuntimeError("自定义图片没有切换为本机对象 URL。")

        browser.execute("document.querySelector('.appearance__reset').click();")
        browser.execute("document.querySelector('[title^=\"商品与库存\"]').click();")
        browser.wait_for_text("body", "查询已接入商品")
        browser.execute("document.querySelector('[title^=\"智能问答\"]').click();")
        browser.wait_for_text(".chat__overview", "你好，负责人")

        browser.execute("document.querySelector('.topbar__search').click();")
        browser.wait_for_text("dialog[open]", "命令面板")
        browser.execute("document.querySelector('dialog[open] .dialog__close').click();")
        browser.execute("document.querySelector('.topbar__icon-button').click();")
        browser.wait_for_text(".topbar__popover--notice", "系统通知")
        browser.execute("document.querySelector('.topbar__icon-button').click();")
        browser.execute("document.querySelector('.topbar__account').click();")
        browser.wait_for_text(".topbar__popover--account", "个人中心")
        browser.execute("document.querySelector('.topbar__account').click();")
        browser.execute("document.querySelector('.appearance__head button').click();")
        appearance_closed = browser.execute("return !document.querySelector('.appearance');")[
            "value"
        ]
        browser.execute("document.querySelector('.topbar__appearance').click();")
        browser.wait_for_text(".appearance", "全局外观")
        if appearance_closed is not True:
            raise RuntimeError("全局外观面板无法关闭。")

        browser.execute("document.querySelector('.chat__suggestions button').click();")
        suggestion_value = browser.execute(
            "return document.querySelector('#overview-question-input').value;"
        )["value"]
        if suggestion_value != "今天库存还剩多少？":
            raise RuntimeError(f"快捷问题没有写入问答框：{suggestion_value}")
        browser.execute(
            "const input = document.querySelector('#overview-question-input');"
            "input.value = ''; input.dispatchEvent(new Event('input', {bubbles: true}));"
        )

        runtime_errors = browser.execute("return window.__qaRuntimeErrors || [];")["value"]
        if runtime_errors:
            raise RuntimeError(f"浏览器运行时错误：{runtime_errors}")

        viewport = _set_viewport(browser, 1680, 945)
        browser.wait_for_text(".appearance", "全局外观")
        time.sleep(4)
        TARGET.parent.mkdir(parents=True, exist_ok=True)
        TARGET.write_bytes(browser.screenshot())
        diagnostics = browser.execute(
            "return {"
            "viewport: {width: innerWidth, height: innerHeight},"
            "bodyWidth: document.body.scrollWidth,"
            "bodyHeight: document.body.scrollHeight,"
            "horizontalOverflow: document.body.scrollWidth > innerWidth,"
            "overview: Boolean(document.querySelector('.chat__overview'))"
            "};"
        )["value"]
        print(
            json.dumps(
                {
                    "screenshot": str(TARGET),
                    "requestedViewport": viewport,
                    "appearanceControls": "passed",
                    "customImageUpload": "passed",
                    "navigation": "passed",
                    "shellControls": "passed",
                    "quickSuggestion": "passed",
                    "runtimeErrors": runtime_errors,
                    **diagnostics,
                },
                ensure_ascii=False,
            )
        )


if __name__ == "__main__":
    main()
