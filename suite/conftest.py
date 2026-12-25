"""Starts the app on its own port with a small database of real records, and cleans up between tests."""
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import sync_playwright

APP = Path(os.environ.get("APP_DIR", Path(__file__).resolve().parent.parent / "work" / "app"))
SEED = ("import json, sys; from recalls import db, sync; conn = db.connect(); "
        "sync.upsert(conn, json.load(open(sys.argv[1], encoding='utf-8'))); conn.commit()")


def test_data() -> list[dict]:
    """46 real FDA records, plus 4 made from them for cases that the real ones happen not to contain."""
    raw = json.loads((APP / "tests" / "fixtures" / "recalls_sample.json").read_text(encoding="utf-8"))
    allergen = next(r for r in raw if re.search(r"undeclared (milk|soy|wheat|egg|peanut|almond)", r["reason_for_recall"], re.I))
    return raw + [
        # In the real sample every event has one product, so a mix-up of events and products would not show.
        {**allergen, "recall_number": "T-0001-2026"}, {**allergen, "recall_number": "T-0002-2026"},
        {**raw[1], "recall_number": "T-0003-2026", "event_id": "T3", "state": "WY",
         "distribution_pattern": "Distributed nationwide to retail stores"},
        # Exactly as long as the list shows before it cuts a name short.
        {**raw[2], "recall_number": "T-0004-2026", "event_id": "T4", "product_description": "Soup " * 21 + "Beans",
         "distribution_pattern": "Sold in Montana only",
         "report_date": max(r["report_date"] for r in raw)},
    ]


@pytest.fixture(scope="session")
def records() -> list[dict]:
    """The raw records. Expected values are worked out from these, never from the app's own code."""
    raw = test_data()
    for r in raw:
        r["day"] = f"{r['report_date'][:4]}-{r['report_date'][4:6]}-{r['report_date'][6:]}"
    return raw


@pytest.fixture(scope="session")
def server(tmp_path_factory):
    folder = tmp_path_factory.mktemp("db")
    env = {**os.environ, "RECALLS_DATA_DIR": str(folder), "RECALLS_DB": str(folder / "test.db")}
    (folder / "records.json").write_text(json.dumps(test_data()), encoding="utf-8")
    subprocess.run([sys.executable, "-c", SEED, str(folder / "records.json")], cwd=APP, env=env, check=True)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    process = subprocess.Popen([sys.executable, "-m", "uvicorn", "recalls.api:app", "--port", str(port),
                                "--log-level", "error"], cwd=APP, env=env, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(url + "/health", timeout=2).is_success:
                break
        except httpx.TransportError:
            pass
        if process.poll() is not None:
            break
        time.sleep(0.1)
    else:
        process.kill()
        pytest.exit("the app did not start", returncode=3)
    if process.poll() is not None:
        pytest.exit("the app did not start", returncode=3)
    yield {"url": url, "db": folder / "test.db"}
    process.kill()
    process.wait()


@pytest.fixture(autouse=True)
def clean_state(server):
    """Every test starts with an empty watchlist. Goes straight to the database, not through the app."""
    yield
    conn = sqlite3.connect(server["db"], timeout=10)
    for table in ("watchlist", "subscriptions", "deliveries"):
        conn.execute(f"DELETE FROM {table}")
    conn.commit()
    conn.close()


@pytest.fixture(scope="session")
def api(server):
    with httpx.Client(base_url=server["url"] + "/api", timeout=10) as client:
        yield client


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=os.environ.get("BROWSER_CHANNEL", "chrome") or None)
        yield browser
        browser.close()


@pytest.fixture
def page(browser, server, request):
    page = browser.new_context(base_url=server["url"]).new_page()
    page.set_default_timeout(4000)
    crashes = []
    page.on("pageerror", lambda error: crashes.append(str(error)))
    yield page
    page.context.close()
    assert not crashes, f"the page threw an error: {crashes[0]}"
