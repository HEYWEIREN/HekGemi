"""Lazy Playwright browser host with explicit sensitive-action confirmation."""

from pathlib import Path
from typing import Any


class BrowserHost:
    def __init__(self):
        self._playwright = None
        self._browser = None
        self._page = None
        self.console_messages: list[dict[str, str]] = []
        self.requests: list[dict[str, str]] = []

    def _ensure(self):
        if self._page is not None:
            return self._page
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as error:
            raise RuntimeError("Install Playwright and its browser to enable browser automation") from error
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(headless=True)
        self._page = self._browser.new_page()
        self._page.on(
            "console",
            lambda message: self.console_messages.append({"type": message.type, "text": message.text}),
        )
        self._page.on(
            "request",
            lambda request: self.requests.append({"method": request.method, "url": request.url}),
        )
        return self._page

    def action(self, action: str, *, confirmed: bool = False, **arguments) -> dict[str, Any]:
        if action in {"click", "type", "submit", "upload", "computer_click", "computer_type"} and not confirmed:
            raise PermissionError(f"Browser action '{action}' requires explicit confirmation")
        page = self._ensure()
        if action == "open":
            page.goto(arguments["url"])
            return {"url": page.url, "title": page.title()}
        if action == "click":
            page.click(arguments["selector"])
        elif action == "type":
            page.fill(arguments["selector"], arguments.get("text", ""))
        elif action == "screenshot":
            path = Path(arguments["path"]).resolve()
            path.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(path), full_page=bool(arguments.get("fullPage")))
            return {"path": str(path), "url": page.url}
        elif action == "content":
            return {"url": page.url, "title": page.title(), "content": page.locator("body").inner_text()}
        elif action == "console":
            return {"messages": self.console_messages[-500:]}
        elif action == "network":
            return {"requests": self.requests[-500:]}
        elif action == "computer_click":
            page.mouse.click(float(arguments["x"]), float(arguments["y"]))
        elif action == "computer_type":
            page.keyboard.type(arguments["text"])
        else:
            raise ValueError(f"Unknown browser action: {action}")
        return {"url": page.url, "title": page.title()}

    def close(self) -> None:
        if self._browser:
            self._browser.close()
        if self._playwright:
            self._playwright.stop()
