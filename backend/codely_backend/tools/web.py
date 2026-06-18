"""web_fetch — pull a URL and return readable text (HTML stripped)."""

from __future__ import annotations

import re

import httpx

from .spec import ToolSpec


def _strip_html(html: str) -> str:
    html = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    html = re.sub(r"(?s)<[^>]+>", " ", html)
    html = re.sub(r"[ \t]{2,}", " ", html)
    html = re.sub(r"\n{3,}", "\n\n", html)
    return html.strip()


async def _web_fetch(args: dict, session) -> str:
    url = args["url"]
    if not url.startswith(("http://", "https://")):
        return "Error: url must start with http:// or https://"
    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as c:
            r = await c.get(url, headers={"User-Agent": "Codely/0.1"})
    except Exception as e:
        return f"Error: {e}"
    body = r.text
    if "html" in r.headers.get("content-type", ""):
        body = _strip_html(body)
    return f"[{r.status_code}] {url}\n\n{body[:20_000]}"


SPECS = [
    ToolSpec(
        name="web_fetch",
        description="Fetch a URL over HTTP(S) and return its text content (HTML tags stripped).",
        input_schema={
            "type": "object",
            "properties": {"url": {"type": "string"}},
            "required": ["url"],
        },
        handler=_web_fetch,
    ),
]
