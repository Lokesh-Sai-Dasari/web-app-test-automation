import re
from collections import Counter

import pytest

pytestmark = pytest.mark.api


def numbers(reply):
    return {item["recall_number"] for item in reply.json()["items"]}


def expected(records, keep):
    return {r["recall_number"] for r in records if keep(r)}


def test_pages_cover_every_recall_once_newest_first(api, records):
    seen = []
    for page in (1, 2, 3, 4, 5):
        body = api.get("/recalls", params={"page": page, "page_size": 10}).json()
        assert (body["total"], body["pages"], body["page"]) == (len(records), 5, page)
        seen += body["items"]
    assert len(seen) == len(records) == len({i["recall_number"] for i in seen})
    days = [i["report_date"] for i in seen]
    assert days == sorted(days, reverse=True)
    # On the same day, the one stored last comes first.
    position = {r["recall_number"]: i for i, r in enumerate(records)}
    assert seen == sorted(seen, key=lambda i: (i["report_date"], position[i["recall_number"]]), reverse=True)


@pytest.mark.parametrize("name, value, field", [
    ("state", "FL", "state"), ("state", "fl", "state"), ("classification", "Class I", "classification"),
    ("classification", "Class III", "classification"), ("status", "Ongoing", "status")])
def test_each_filter_returns_exactly_the_right_recalls(api, records, name, value, field):
    got = numbers(api.get("/recalls", params={name: value, "page_size": 100}))
    assert got == expected(records, lambda r: r[field].lower() == value.lower()) != set()


def test_date_range_includes_both_ends(api, records):
    days = sorted({r["day"] for r in records})
    first, last = days[5], days[15]
    got = numbers(api.get("/recalls", params={"date_from": first, "date_to": last, "page_size": 100}))
    assert got == expected(records, lambda r: first <= r["day"] <= last)


def test_firm_filter_ignores_case_and_treats_percent_as_text(api, records):
    got = numbers(api.get("/recalls", params={"firm": "INC", "page_size": 100}))
    assert got == expected(records, lambda r: "inc" in r["recalling_firm"].lower()) != set()
    assert api.get("/recalls", params={"firm": "%"}).json()["total"] == \
        len(expected(records, lambda r: "%" in r["recalling_firm"]))


def test_filters_combine(api, records):
    got = numbers(api.get("/recalls", params={"state": "CA", "classification": "Class II", "page_size": 100}))
    assert got == expected(records, lambda r: r["state"] == "CA" and r["classification"] == "Class II")


def test_text_search_needs_every_word_and_survives_odd_characters(api, records):
    one = numbers(api.get("/recalls", params={"q": "milk", "page_size": 100}))
    both = numbers(api.get("/recalls", params={"q": "milk undeclared", "page_size": 100}))
    assert both <= one and one
    assert api.get("/recalls", params={"q": 'milk" OR ('}).status_code == 200
    assert api.get("/recalls", params={"q": "zzzznothing"}).json()["total"] == 0


@pytest.mark.parametrize("params", [
    {"page": 0}, {"page_size": 101}, {"page_size": 0}, {"state": "FLA"}, {"classification": "Class 9"},
    {"date_from": "2020-01-02", "date_to": "2020-01-01"}, {"date_from": "soon"}])
def test_bad_input_is_refused(api, params):
    assert api.get("/recalls", params=params).status_code == 422


def test_one_day_range_is_allowed(api):
    assert api.get("/recalls", params={"date_from": "2020-01-01", "date_to": "2020-01-01"}).status_code == 200


def test_detail_matches_the_source_record(api, records):
    source = records[0]
    got = api.get(f"/recalls/{source['recall_number']}").json()
    assert got["product_description"].split() == source["product_description"].split()
    assert (got["state"], got["classification"], got["report_date"]) == \
        (source["state"], source["classification"], source["day"])
    assert api.get("/recalls/F-0000-0000").status_code == 404


def test_statistics_add_up(api, records):
    s = api.get("/stats").json()
    assert (s["total"], s["events"]) == (len(records), len({r["event_id"] for r in records}))
    assert (s["first_report_date"], s["last_report_date"]) == (min(r["day"] for r in records), max(r["day"] for r in records))
    assert {c["classification"]: c["recalls"] for c in s["by_class"]} == Counter(r["classification"] for r in records)
    assert {y["year"]: y["recalls"] for y in s["by_year"]} == Counter(r["day"][:4] for r in records)
    assert {x["state"]: x["recalls"] for x in s["by_state"]} == Counter(r["state"] for r in records if len(r["state"]) == 2)
    assert sum(c["recalls"] for c in s["by_category"]) == len(records)
    counts = [x["recalls"] for x in s["by_state"]]
    assert counts == sorted(counts, reverse=True)


def test_statistics_count_each_event_once(api, records):
    s = api.get("/stats").json()
    event = {r["recall_number"]: r["event_id"] for r in records}
    items = api.get("/recalls", params={"page_size": 100}).json()["items"]

    def events(keep):
        return len({event[i["recall_number"]] for i in items if keep(i)})

    for row in s["by_class"]:
        assert row["events"] == events(lambda i: i["classification"] == row["classification"])
    for row in s["by_year"]:
        assert row["events"] == events(lambda i: i["report_date"][:4] == row["year"])
    for row in s["by_state"]:
        assert row["events"] == events(lambda i: i["state"] == row["state"])
    for row in s["by_category"]:
        assert row["events"] == events(lambda i: i["category"] == row["category"])
    for row in s["category_by_year"]:
        assert row["events"] == events(lambda i: (i["report_date"][:4], i["category"]) == (row["year"], row["category"]))
    for row in s["by_allergen"]:
        assert row["events"] == events(lambda i: row["allergen"] in i["allergens"])


def test_watchlist_add_repeat_delete(api):
    made = api.post("/watchlist", json={"kind": "state", "value": " wi "})
    assert made.status_code == 201 and made.json()["value"] == "WI"
    assert api.post("/watchlist", json={"kind": "state", "value": "WI"}).status_code == 409
    assert [i["value"] for i in api.get("/watchlist").json()] == ["WI"]
    assert api.delete(f"/watchlist/{made.json()['id']}").status_code == 204
    assert api.delete(f"/watchlist/{made.json()['id']}").status_code == 404
    assert api.get("/watchlist").json() == []


@pytest.mark.parametrize("item", [
    {"kind": "state", "value": "Wisconsin"}, {"kind": "keyword", "value": " a "}, {"kind": "color", "value": "red"}])
def test_bad_watch_items_are_refused(api, item):
    assert api.post("/watchlist", json=item).status_code == 422


def test_keyword_matches_whole_words_newest_first(api, records):
    api.post("/watchlist", json={"kind": "keyword", "value": "milk"})
    got = api.get("/watchlist/matches", params={"limit": 100}).json()
    whole = re.compile(r"\bmilks?\b", re.I)
    assert {m["recall_number"] for m in got} == \
        expected(records, lambda r: whole.search(r["product_description"] + " " + r["reason_for_recall"])) != set()
    assert [m["report_date"] for m in got] == sorted((m["report_date"] for m in got), reverse=True)
    assert got[0]["matched"] == [{"kind": "keyword", "value": "milk"}]


def test_watched_words_and_firms_ignore_case(api, records):
    firm = records[0]["recalling_firm"]
    for kind, value in (("keyword", "MILK"), ("firm", firm.upper())):
        api.post("/watchlist", json={"kind": kind, "value": value})
    got = api.get("/watchlist/matches", params={"limit": 100}).json()
    kinds = {m["kind"] for item in got for m in item["matched"]}
    assert kinds == {"keyword", "firm"}


@pytest.mark.parametrize("code, name", [("FL", "florida"), ("MT", "montana"), ("WY", "wyoming")])
def test_state_matches_where_the_food_was_sent(api, records, code, name):
    api.post("/watchlist", json={"kind": "state", "value": code})
    got = {m["recall_number"] for m in api.get("/watchlist/matches", params={"limit": 100}).json()}
    sent = re.compile(rf"nation ?wide|\b{name}\b|\b(?-i:{code})\b", re.I)
    assert got == expected(records, lambda r: r["state"] == code or sent.search(r["distribution_pattern"])) != set()


def test_match_limit_is_respected(api):
    api.post("/watchlist", json={"kind": "state", "value": "FL"})
    assert len(api.get("/watchlist/matches", params={"limit": 2}).json()) == 2


@pytest.mark.parametrize("path, params", [
    ("/watchlist/matches", {"limit": 0}), ("/watchlist/matches", {"limit": 101}),
    ("/watchlist/matches", {"scan": 0}), ("/watchlist/matches", {"scan": 5001}),
    ("/deliveries", {"limit": 0}), ("/deliveries", {"limit": 501})])
def test_limits_out_of_range_are_refused(api, path, params):
    assert api.get(path, params=params).status_code == 422


def test_webhook_secret_is_shown_once(api):
    made = api.post("/subscriptions", json={"url": "https://example.org/hook"})
    assert made.status_code == 201 and len(made.json()["secret"]) >= 32
    assert api.post("/subscriptions", json={"url": "https://example.org/hook"}).status_code == 409
    listed = api.get("/subscriptions").json()
    assert len(listed) == 1 and "secret" not in listed[0]
    assert api.delete(f"/subscriptions/{listed[0]['id']}").status_code == 204
    assert api.delete(f"/subscriptions/{listed[0]['id']}").status_code == 404
