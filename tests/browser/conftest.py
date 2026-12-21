"""Browser tests: the app served on 127.0.0.1 from a switched test database, driven by Playwright's Chromium.

Every test here is marked browser. Each is skipped, with the reason said, when Playwright or its Chromium is not on
this machine: nothing is downloaded. The page may reach the app's own address only; any other request is refused and
fails the test. The person is signed in by a session cookie signed with the test's own secret, as tools/ui_capture.py
does, so no sign-in provider is asked."""

import base64
import json
import socket
import threading
import time
from urllib.parse import urlparse

import pytest

from app import config
from app.main import create_app
from tests.conftest import settings
from tests.test_rebirth_memory import person, switched  # noqa: F401 - fixtures
from tests.test_web import WEB, seam  # noqa: F401 - a fixture

HOST = "127.0.0.1"


def pytest_configure(config):
    config.addinivalue_line("markers", "browser: drives the page in Chromium (skipped when Chromium is missing)")


def pytest_collection_modifyitems(items):
    for item in items:
        if "tests/browser" in item.nodeid.replace("\\", "/"):
            item.add_marker(pytest.mark.browser)


@pytest.fixture(scope="module")
def chromium():
    """A launched Chromium, or the tests skipped with the reason. Module-wide, never session-wide: Playwright's sync
    API holds an event loop on this thread while it runs, and a later test's asyncio.run would meet it."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        pytest.skip("Playwright is not installed on this machine")
    runner = sync_playwright().start()
    try:
        browser = runner.chromium.launch()
    except Exception as e:  # noqa: BLE001 - any launch failure means no usable Chromium here
        runner.stop()
        pytest.skip(f"Playwright's Chromium is not installed or will not start: {str(e).splitlines()[0][:160]}")
    yield browser
    browser.close()
    runner.stop()


async def _no_fetch(*args, **kwargs):
    raise RuntimeError("the browser tests fetch nothing")


class Served:
    def __init__(self, base_url: str, user_id: int, cookie: str, clock: list):
        self.base_url, self.user_id, self.cookie, self.clock = base_url, user_id, cookie, clock


@pytest.fixture
def served(switched, person, seam):
    """The app on a free local port, on the switched database, with one signed-in person (time zone UTC)."""
    import logging

    import itsdangerous
    import uvicorn

    from app import web

    options, clock = switched
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind((HOST, 0))
    base_url = f"http://{HOST}:{sock.getsockname()[1]}"
    running = settings(**{**WEB, **options, "mcp_resource_url": f"{base_url}/mcp"})
    config.use_settings(running)
    app = create_app(running, fetch=_no_fetch)
    # uvicorn sets its loggers' level, handlers and propagation when it starts: put them back after, so a later
    # test that reads uvicorn.access through the root logger sees it as before.
    loggers = [logging.getLogger(n) for n in ("uvicorn", "uvicorn.error", "uvicorn.access")]
    kept = [(x, x.level, list(x.handlers), x.propagate, x.disabled) for x in loggers]
    # The selector loop, as on Linux: Windows' proactor loop never closes a connection's socket when the browser
    # resets it (asyncio's _call_connection_lost raises at shutdown() before close()), and Python 3.12's
    # Server.wait_closed then waits on it for ever, so the server never stops.
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False, lifespan="on", log_config=None,
                                           loop="asyncio:SelectorEventLoop"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 30
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    assert server.started, "the app did not start"
    data = {web.USER: person, web.SIGNED_IN_AT: int(time.time())}
    cookie = itsdangerous.TimestampSigner(running.session_key).sign(
        base64.b64encode(json.dumps(data).encode())).decode()
    try:
        yield Served(base_url, person, cookie, clock)
    finally:
        server.should_exit = True
        thread.join(timeout=15)
        for x, level, handlers, propagate, disabled in kept:
            x.setLevel(level)
            x.handlers[:] = handlers
            x.propagate, x.disabled = propagate, disabled


class Watched:
    """A page that records every request it makes, refuses any outside the app, and keeps each POST body."""

    def __init__(self, page, base_url: str):
        self.page, self.base_url, self.outside, self.posts = page, base_url, [], []
        host = urlparse(base_url).netloc

        def route(r):
            if urlparse(r.request.url).netloc != host:
                self.outside.append(r.request.url)
                return r.abort()
            return r.continue_()

        page.route("**/*", route)
        page.on("request", lambda req: self.posts.append(req.post_data_buffer or b"") if req.method == "POST" else None)


@pytest.fixture
def page(chromium, served):
    """A fresh signed-in page on the import page's address, its requests watched."""
    context = chromium.new_context(viewport={"width": 1280, "height": 900})
    context.add_cookies([{"name": "spotter_session", "value": served.cookie, "url": served.base_url}])
    tab = context.new_page()
    watched = Watched(tab, served.base_url)
    errors = []
    tab.on("pageerror", lambda e: errors.append(str(e)))
    tab.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    tab.goto(f"{served.base_url}/settings/import")
    tab.wait_for_selector("#import-file:not([hidden])")
    yield watched
    assert watched.outside == [], watched.outside
    assert errors == [], errors
    context.close()
