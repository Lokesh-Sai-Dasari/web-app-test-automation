import sqlite3
from collections import Counter

import pytest
from playwright.sync_api import expect

from pages import DashboardScreen, SearchScreen, WatchlistScreen

pytestmark = pytest.mark.ui


def test_menu_opens_each_screen_and_marks_it(page):
    SearchScreen(page)
    for name in ("Dashboard", "Watchlist", "Search"):
        page.get_by_role("navigation", name="Pages").get_by_role("link", name=name).click()
        expect(page.locator("nav a[aria-current=page]")).to_have_text(name)


def test_first_page_shows_the_newest_recalls(page, records):
    screen = SearchScreen(page)
    screen.expect_total(len(records))
    expect(screen.rows).to_have_count(25)
    expect(screen.rows.first).to_contain_text(max(r["day"] for r in records))


def test_filters_narrow_the_list_and_clear_brings_it_back(page, records):
    screen = SearchScreen(page)
    screen.search(State_of_the_firm="FL", Class="Class II")
    want = [r for r in records if r["state"] == "FL" and r["classification"] == "Class II"]
    screen.expect_total(len(want))
    expect(screen.rows).to_have_count(len(want))
    page.get_by_role("button", name="Clear").click()
    screen.expect_total(len(records))
    expect(page.get_by_label("State of the firm")).to_have_value("")


def test_text_and_firm_and_dates_reach_the_server(page, records):
    screen = SearchScreen(page)
    screen.search(Firm_name="inc", Reported_from="2016-01-01", Reported_to="2020-12-31")
    screen.expect_total(sum("inc" in r["recalling_firm"].lower() and "2016" <= r["day"][:4] <= "2020" for r in records))
    screen.search("zzzznothing")
    screen.expect_total(0)
    expect(screen.rows).to_have_count(0)


def test_next_and_previous_move_one_page_and_stop_at_the_ends(page, records):
    screen = SearchScreen(page)
    back, forward = page.get_by_role("button", name="Previous"), page.get_by_role("button", name="Next")
    expect(back).to_be_disabled()
    forward.click()
    expect(page.get_by_text("Page 2 of 2")).to_be_visible()
    expect(screen.rows).to_have_count(len(records) - 25)
    expect(forward).to_be_disabled()
    back.click()
    expect(page.get_by_text("Page 1 of 2")).to_be_visible()


def test_a_new_search_starts_again_at_page_one(page):
    screen = SearchScreen(page)
    page.get_by_role("button", name="Next").click()
    expect(page.get_by_text("Page 2 of 2")).to_be_visible()
    screen.search(Class="Class II")
    expect(page.get_by_text("Page 1 of 2")).to_be_visible()


def test_details_open_with_the_full_record_and_close(page, records):
    screen = SearchScreen(page)
    newest = max(records, key=lambda r: r["day"])
    screen.open(newest["recall_number"])
    expect(screen.detail.get_by_role("heading")).to_have_text(f"Recall {newest['recall_number']}")
    expect(screen.detail).to_contain_text(newest["recalling_firm"].strip())
    screen.detail.get_by_role("button", name="Close").click()
    expect(screen.detail).to_have_count(0)


def test_each_row_shows_a_short_name_and_its_allergens(page, api):
    screen = SearchScreen(page)
    items = api.get("/recalls").json()["items"]
    expect(screen.rows).to_have_count(len(items))
    for row, item in zip(screen.rows.all(), items):
        name = item["product_description"]
        assert row.get_by_role("button").text_content() == (name[:110] + "…" if len(name) > 110 else name)
        reason = row.locator("td").last.locator("small")
        assert reason.all_text_contents() == ([", ".join(item["allergens"])] if item["allergens"] else [])


def test_details_say_so_when_they_cannot_load(page, records):
    screen = SearchScreen(page)
    number = max(records, key=lambda r: r["day"])["recall_number"]
    page.route(f"**/api/recalls/{number}", lambda route: route.fulfill(status=500, json={"detail": "database is down"}))
    screen.open(number)
    expect(screen.detail.get_by_role("alert")).to_have_text("database is down")
    expect(screen.detail).not_to_contain_text("Loading")


def test_details_show_no_error_when_they_load(page, records):
    screen = SearchScreen(page)
    screen.open(max(records, key=lambda r: r["day"])["recall_number"])
    expect(screen.detail.locator("dt").first).to_be_visible()
    expect(screen.detail.get_by_role("alert")).to_have_count(0)
    expect(screen.detail).not_to_contain_text("Loading")


def test_dates_in_the_wrong_order_show_a_message(page):
    screen = SearchScreen(page)
    screen.search(Reported_from="2020-01-02", Reported_to="2020-01-01")
    expect(page.get_by_role("alert")).to_contain_text("date_from")


def test_dashboard_counts_products_and_events(page, records):
    screen = DashboardScreen(page)
    events = {r["event_id"]: r["classification"] for r in records}
    class_one = sum(r["classification"] == "Class I" for r in records)
    expect(screen.tile("Recalled products")).to_have_text(str(len(records)))
    expect(screen.tile("Recall events")).to_have_text(str(len(events)))
    expect(screen.tile("Class I (most serious)")).to_have_text(f"{100 * class_one / len(records):.1f}%")
    screen.count_by("Recall events")
    expect(page.get_by_text("Recall events per year")).to_be_visible()
    class_one_events = len({r["event_id"] for r in records if r["classification"] == "Class I"})
    expect(screen.tile("Class I (most serious)")).to_have_text(f"{100 * class_one_events / len(events):.1f}%")


def test_dashboard_tiles_and_units_follow_the_switch(page, api):
    screen = DashboardScreen(page)
    stats = api.get("/stats").json()
    allergen = next(c for c in stats["by_category"] if c["category"] == "undeclared_allergen")
    tile = page.locator(".tile").filter(has_text="Undeclared allergens")
    for name, field, whole, unit in (("Recall events", "events", stats["events"], "recall events"),
                                     ("Recalled products", "recalls", stats["total"], "recalled products")):
        screen.count_by(name)
        expect(tile.locator("strong")).to_have_text(f"{100 * allergen[field] / whole:.1f}%")
        expect(tile.locator("small")).to_have_text(f"{allergen[field]} {unit}")


@pytest.mark.parametrize("title, key, label, limit", [
    ("Why food is recalled", "by_category", "label", None), ("Which allergens go undeclared", "by_allergen", "allergen", None),
    ("Top 10 states", "by_state", "state", 10)])
def test_dashboard_lists_are_largest_first(page, api, title, key, label, limit):
    DashboardScreen(page)
    rows = page.locator("section").filter(has=page.get_by_role("heading", name=title)).get_by_role("listitem")
    want = sorted((r["recalls"] for r in api.get("/stats").json()[key]), reverse=True)[:limit]
    expect(rows).to_have_count(len(want))
    assert [int(t.split()[0]) for t in rows.locator(".bar-value").all_text_contents()] == want


def test_watch_item_shows_matches_and_can_be_removed(page):
    screen = WatchlistScreen(page)
    expect(screen.watched).to_contain_text("Nothing on the watchlist yet")
    expect(screen.matches).to_contain_text("No recent recall matches")
    screen.watch("keyword", "milk")
    expect(screen.watched.get_by_role("listitem")).to_have_count(1)
    expect(screen.matches.get_by_role("listitem").first).to_contain_text('keyword "milk"')
    expect(screen.matches).not_to_contain_text("No recent recall matches")
    expect(screen.watched.get_by_label("Value")).to_have_value("")
    screen.watched.get_by_role("button", name="Remove keyword milk").click()
    expect(screen.watched.get_by_role("listitem")).to_have_count(0)


def test_a_repeated_watch_item_shows_the_reason(page):
    screen = WatchlistScreen(page)
    screen.watch("state", "WI")
    expect(screen.watched.get_by_role("listitem")).to_have_count(1)
    screen.watch("state", "wi")
    expect(screen.alert).to_contain_text("already on the watchlist")


def test_webhook_secret_is_shown_when_added(page):
    screen = WatchlistScreen(page)
    screen.webhooks.get_by_label("URL to notify").fill("https://example.org/hook")
    screen.webhooks.get_by_role("button", name="Add").click()
    expect(page.get_by_role("status")).to_contain_text("signing secret is shown only now")
    screen.webhooks.get_by_role("button", name="Remove webhook https://example.org/hook").click()
    expect(screen.webhooks.get_by_role("listitem")).to_have_count(0)


def test_the_value_box_gives_an_example_for_each_type(page):
    screen = WatchlistScreen(page)
    for kind, example in (("firm", "Firm name"), ("state", "WI"), ("keyword", "sesame")):
        screen.watched.get_by_label("Type").select_option(kind)
        expect(screen.watched.get_by_label("Value")).to_have_attribute("placeholder", example)


def test_delivery_log_shows_what_happened(page, server):
    log = page.locator("section").filter(has=page.get_by_role("heading", name="Delivery log"))
    WatchlistScreen(page)
    expect(log).to_contain_text("No webhook has been sent yet")
    expect(log.locator("table")).to_have_count(0)
    conn = sqlite3.connect(server["db"], timeout=10)
    conn.executemany("INSERT INTO deliveries (subscription_id, recall_number, attempt, status_code, ok, error, created_at) "
                     "VALUES (1, 'F-1', ?, ?, ?, ?, '2026-12-25T10:00:00')",
                     [(1, None, 0, "timed out"), (2, 503, 0, None), (3, 200, 1, None)])
    conn.commit()
    conn.close()
    page.reload()
    expect(log.locator("tbody tr")).to_have_count(3)
    assert log.locator("tbody tr td:last-child").all_text_contents() == ["Delivered", "Failed (503)", "Failed (timed out)"]
    expect(log).not_to_contain_text("No webhook has been sent yet")
