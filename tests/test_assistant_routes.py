"""The assistant may share the console's domain: the proxy must send it every path it serves, and nothing of the console's."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _rule():
    text = (ROOT / "deploy" / "compose.production.yml").read_text(encoding="utf-8")
    rule = re.search(r"routers\.assistant\.rule=(.*)", text).group(1)
    return set(re.findall(r"(?<!Prefix)\(`(/[^`]*)`\)", rule)), re.findall(r"PathPrefix\(`([^`]*)`\)", rule)


def _routed(path):
    exact, prefixes = _rule()
    return path in exact or any(path.startswith(p) for p in prefixes)


def test_every_assistant_path_reaches_the_assistant():
    from mcp_server import editor
    paths = [r.path for r in editor.build("https://content.example.com").streamable_http_app().routes]
    assert "/mcp" in paths and "/register" in paths
    # "/" and "/health" stay with the console; the container's own health check asks itself.
    assert [p for p in paths if p not in ("/", "/health") and not _routed(p)] == []


def test_the_console_keeps_its_own_pages():
    app = ROOT / "console" / "app"
    pages = {d.name for base in (app, app / "(console)") for d in base.iterdir() if d.is_dir() and not d.name.startswith("(")}
    assert "approvals" in pages
    assert [p for p in pages if _routed(f"/{p}")] == []
    assert not _routed("/") and not _routed("/api/anything")
