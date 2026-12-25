"""One class per screen. Tests say what a person does; only this file knows how the page is built."""
import re

from playwright.sync_api import Page, expect


class SearchScreen:
    def __init__(self, page: Page):
        self.page = page
        page.goto("/#/search")
        self.count = page.get_by_role("status")
        self.rows = page.locator("table tbody tr")
        self.detail = page.locator("aside")
        expect(self.count).to_contain_text("recalls found")

    def search(self, text="", **filters):
        self.page.get_by_label("Search text").fill(text)
        for label, value in filters.items():
            # The label wraps its control, so its text also holds the options of a drop-down list.
            box = self.page.locator("label").filter(has_text=re.compile("^" + label.replace("_", " ")))
            if box.locator("select").count():
                box.locator("select").select_option(value)
            else:
                box.locator("input").fill(value)
        self.page.get_by_role("button", name="Search").click()

    def expect_total(self, total: int):
        expect(self.count).to_have_text(f"{total:,} recalls found")

    def open(self, recall_number: str):
        self.page.get_by_role("button", name=f"Details for {recall_number}").click()


class DashboardScreen:
    def __init__(self, page: Page):
        self.page = page
        page.goto("/#/dashboard")
        expect(page.get_by_role("heading", name="Dashboard")).to_be_visible()

    def tile(self, title: str):
        return self.page.locator(".tile").filter(has=self.page.get_by_text(title, exact=True)).locator("strong")

    def count_by(self, name: str):
        self.page.get_by_role("radio", name=name).check()


class WatchlistScreen:
    def __init__(self, page: Page):
        self.page = page
        page.goto("/#/watchlist")
        card = lambda title: page.locator("section").filter(has=page.get_by_role("heading", name=title))
        self.watched, self.matches, self.webhooks = card("Watched items"), card("Recent matches"), card("Webhooks")
        self.alert = page.get_by_role("alert")

    def watch(self, kind: str, value: str):
        self.watched.get_by_label("Type").select_option(kind)
        self.watched.get_by_label("Value").fill(value)
        self.watched.get_by_role("button", name="Add").click()
