"""Headless browser integration against a running local app.

Run with BROWSER_URL=http://127.0.0.1:3000 python tests/browser_smoke.py.
The populated case intercepts the API with an explicitly marked test fixture.
"""
import os
from tempfile import TemporaryDirectory
from datetime import datetime, timedelta, timezone

from playwright.sync_api import expect, sync_playwright

URL = os.environ.get("BROWSER_URL", "http://127.0.0.1:3000")

with sync_playwright() as p, TemporaryDirectory() as profile:
    browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH", "/usr/bin/chromium"),
                                args=["--no-sandbox", "--disable-dev-shm-usage"])
    context = p.chromium.launch_persistent_context(profile,
        executable_path=os.environ.get("CHROMIUM_PATH", "/usr/bin/chromium"),
        args=["--no-sandbox", "--disable-dev-shm-usage"], viewport={"width":390,"height":844},
        is_mobile=True,has_touch=True)
    page = context.new_page()
    errors = []
    page.on("pageerror",lambda error: errors.append(str(error)))
    page.goto(URL,wait_until="networkidle")
    expect(page.get_by_role("heading",name="NIFTY 50",exact=True)).to_be_visible()
    expect(page.get_by_text("No observations for this timeframe")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    page.get_by_role("button",name="Toggle dark or light theme").click()
    expect(page.locator("html")).to_have_attribute("data-theme","light")
    page.get_by_role("button",name="5m",exact=True).click()
    expect(page.get_by_role("button",name="5m",exact=True)).to_have_attribute("aria-pressed","true")
    page.get_by_role("link",name="System").click()
    expect(page.get_by_role("heading",name="System health")).to_be_visible()
    response = page.request.get(URL + "/manifest.webmanifest")
    assert response.ok and response.json()["display"] == "standalone"
    page.evaluate("navigator.serviceWorker.ready")
    session = context.new_cdp_session(page)
    errors_result = session.send("Page.getInstallabilityErrors")
    assert not errors_result["installabilityErrors"], errors_result
    context.set_offline(True)
    page.reload(wait_until="load")
    expect(page.get_by_role("heading",name="System health")).to_be_visible()
    context.close()

    context = browser.new_context(viewport={"width":1440,"height":950},service_workers="block")
    page = context.new_page()
    page.on("pageerror",lambda error: errors.append(str(error)))
    now = datetime.now(timezone.utc)
    bars = [{"timestamp":(now-timedelta(days=30-i)).isoformat(),"open":100+i,"high":102+i,
             "low":99+i,"close":101+i,"sma":100+i} for i in range(30)]
    sample = {"generated_at":now.isoformat(),"intervals":{"1d":{"status":"historical","source":"TEST FIXTURE",
              "sample_size":30,"bars":bars}}}
    page.route("**/api/snapshot",lambda route: route.fulfill(json=sample))
    page.goto(URL,wait_until="networkidle")
    expect(page.locator("#index-value")).to_have_text("130")
    page.locator("#overlay").select_option("sma")
    page.locator("#chart").hover(position={"x":150,"y":50})
    expect(page.locator("#hover")).to_be_visible()
    page.get_by_role("link",name="Portfolio").click()
    page.get_by_role("button",name="Paper buy").click()
    expect(page.get_by_text("Manual historical mark")).to_be_visible()
    page.get_by_role("button",name="Paper sell").click()
    expect(page.get_by_text("Manual historical mark")).to_have_count(2)
    assert not errors, errors
    browser.close()
print("Chromium mobile and desktop, offline PWA shell, installability, chart, and paper portfolio checks passed.")
