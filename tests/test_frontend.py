"""Browser tests for the real frontend. Only the HTTP responses are simulated."""

import os

import pytest

from backend.app import create_app

pw = pytest.importorskip("playwright.sync_api")
TASK = {"id": "1", "title": "Original", "completed": False}


@pytest.fixture(scope="module")
def browser():
    with pw.sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=os.getenv("TEST_BROWSER_CHANNEL"))
        yield browser
        browser.close()


@pytest.fixture
def ui(browser, monkeypatch):
    monkeypatch.delenv("STATIC_BASE_URL", raising=False)
    client = create_app().test_client()
    page = browser.new_page()
    page.set_default_timeout(3000)
    initial = True
    pending = []
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def serve(route):
        nonlocal initial
        path = route.request.url.removeprefix("http://tasks.test")
        if initial and path == "/api/tasks":
            initial = False
            route.fulfill(json=[TASK])
        elif path.startswith("/api/"):
            pending.append(route)
        else:
            with client.get(path) as response:
                route.fulfill(body=response.data, content_type=response.content_type)

    page.route("**/*", serve)
    page.goto("http://tasks.test/")
    pw.expect(page.locator("li")).to_have_count(1)
    yield page, pending
    page.close()
    assert not errors


def test_confirmation_and_delete(ui):
    page, pending = ui
    check = page.locator("li input")
    check.click()
    pw.expect(check).to_be_disabled()
    pw.expect(check).not_to_be_checked()
    request = pending.pop()
    assert request.request.method == "PUT"
    assert request.request.post_data_json == {"completed": True}
    request.fulfill(json=dict(TASK, completed=True))
    pw.expect(check).to_be_checked()
    pw.expect(page.locator("li")).to_have_class("done")
    page.locator("li button").click()
    pw.expect(check).to_be_disabled()
    pending.pop().fulfill(status=204)
    pw.expect(page.locator("li")).to_have_count(0)
    assert not pending


def test_failed_write_and_refresh(ui):
    page, pending = ui
    check = page.locator("li input")
    check.click()
    pw.expect(check).to_be_disabled()
    pending.pop().fulfill(status=503, json={"error": "failed"})
    pw.expect(page.locator("#status")).to_contain_text("Refresh")
    pw.expect(check).not_to_be_checked()
    page.locator("#refresh").click()
    pw.expect(page.locator("#status")).to_contain_text("Loading")
    pending.pop().fulfill(json=[dict(TASK, completed=True)])
    pw.expect(page.locator("li input")).to_be_checked()


def test_double_submit_and_draft(ui):
    page, pending = ui
    field = page.locator("#task-title")
    field.fill("First")
    page.locator("form").evaluate("form => { form.requestSubmit(); form.requestSubmit(); }")
    pw.expect(page.locator("form button")).to_be_disabled()
    field.fill("Next")
    assert len(pending) == 1
    request = pending.pop()
    assert request.request.post_data_json == {"title": "First"}
    request.fulfill(status=201, json=dict(TASK, id="2", title="First"))
    pw.expect(page.locator("li")).to_have_count(2)
    pw.expect(field).to_have_value("Next")
    assert not pending


@pytest.mark.parametrize("failure", [False, True])
def test_out_of_order_refresh(ui, failure):
    page, pending = ui
    for _ in range(2):
        with page.expect_request("**/api/tasks"):
            page.locator("#refresh").click()
    older, newer = pending
    newer.fulfill(json=[dict(TASK, title="Latest")])
    pw.expect(page.locator("li span")).to_have_text("Latest")
    with page.expect_event("requestfinished", predicate=lambda req: req == older.request):
        if failure:
            older.fulfill(status=500, json={"error": "old error"})
        else:
            older.fulfill(json=[TASK])
    page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    pw.expect(page.locator("li span")).to_have_text("Latest")
    pw.expect(page.locator("#status")).to_be_empty()


def test_lost_post_response_does_not_auto_retry(ui):
    page, pending = ui
    field = page.locator("#task-title")
    field.fill("Keep draft")
    page.locator("form button").click()
    pw.expect(page.locator("form button")).to_be_disabled()
    pending.pop().abort()
    pw.expect(page.locator("#status")).to_contain_text("Refresh")
    pw.expect(field).to_have_value("Keep draft")
    pw.expect(page.locator("form button")).to_be_disabled()
    assert not pending


@pytest.mark.parametrize("status", [502, 503, 504])
def test_read_retries_once_on_gateway_error(ui, status):
    page, pending = ui
    attempts = []

    def gateway(route):
        attempts.append(route.request.method)
        route.fulfill(status=status)

    page.route("**/api/tasks", gateway)
    page.locator("#refresh").click()
    pw.expect(page.locator("#status")).to_contain_text("Could not load")
    assert attempts == ["GET", "GET"]
