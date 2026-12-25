# web-app-test-automation

An automated test suite for a web app, and a way to find out whether the suite is any good. A green test run only says that the tests passed. To learn what they would miss, this project plants small bugs in the app at random, one at a time, and counts how many the suite notices.

The app under test is my [Food Recall Tracker](https://github.com/Lokesh-Sai-Dasari/food-recall-tracker) (FastAPI, SQLite and React), fetched at a fixed commit.

Built with AI pair-programming (Claude Code); I reviewed and ran it.

## What it found

| | First suite (41 tests) | Improved suite (59 tests) |
|---|---|---|
| Bugs used to improve the suite | 28 of 59 | 57 of 59 |
| **Bugs kept aside and not looked at** | **42 of 67 (63%)** | **54 of 67 (81%)** |

The second row is the honest one, because tests written to catch certain bugs will of course catch them.

- **The first suite was fully green and still missed almost half of the first set of bugs.** The main reason was the test data: every recall event in the sample had exactly one product, so code that mixed up events and products gave the right answer by accident. Four added records fixed that.
- **Error messages, empty lists and the delivery log were not tested at all.** They are now.
- **For bugs in the server, the API tests did all the work.** The browser tests did not catch a single server bug that the API tests had missed. My recommendation is to test server rules through the API, which is faster, and to keep browser tests for what only the page does.
- **No flaky tests:** ten runs in a row, 59 of 59 passed each time, in about 11 seconds.

## Run it

You need Python 3.12, Node 24 and Google Chrome (or set `BROWSER_CHANNEL=` to empty and run `playwright install chromium`).

```bash
pip install -r requirements.txt
python -m tools.setup_app                    # fetch and build the app
pytest -q                                    # everything; add -m api or -m ui for one half
python -m tools.plant_bugs --count 6         # a quick trial with six random bugs
python -m tools.plant_bugs --all-except results/seen_before.json --label mine   # the 67 bugs kept aside
```

## How it works

- `suite/test_api.py` talks to the web API, and `suite/test_ui.py` drives Chrome with Playwright. `suite/pages.py` is the only file that knows how the pages are built, so a change of layout is fixed in one place.
- Expected values are worked out from the raw FDA records where possible, not from the app's own code. If the app were wrong, both sides must not be wrong together.
- Each run starts the app on its own port with a fresh database, and every test starts with an empty watchlist.
- `tools/plant_bugs.py` lists every place where one small slip is possible (`<` for `<=`, `and` for `or`, a missing reset), 126 in all, and tries each in a throwaway copy of the app.

## Limits

Planted bugs are small slips, and real bugs can be larger or stranger. Some planted bugs cannot be noticed by anyone, because they change nothing a user can see, so 100% is not possible. The 13 bugs still missed are listed in `RESULTS.md`; I left them there instead of writing tests for them, so that the score stays honest.
