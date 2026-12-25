# Results

Run on 2026-12-25 on a Windows 11 laptop (Intel i7-11800H, 16 GB RAM), Python 3.12.4, Playwright 1.66.1, Chrome 159.

App under test: food-recall-tracker at commit `e350767`, with 46 real FDA records and 4 made from them.

Suite: 59 tests. Ten runs in a row: 59 passed each time, 10.5 to 10.8 seconds.

126 possible bugs were found in the app's code. 59 were drawn at random and used to improve the suite. The other 67 were scored but not looked at until the final run.

| Set | Suite | Caught | Server bugs | Page bugs |
|---|---|---|---|---|
| Used for improving (59) | first | 28 | 13 of 29 | 15 of 30 |
| Used for improving (59) | improved | 57 | 27 of 29 | 30 of 30 |
| Kept aside (67) | first | 42 | 24 of 32 | 18 of 35 |
| Kept aside (67) | improved | 54 | 26 of 32 | 28 of 35 |

Server bugs caught by the browser tests but not by the API tests: 0, in both sets and with both suites.

The raw results are in `results/`. The first random draw had 60 bugs; one was dropped because it fell inside a comment, and the tool now skips those. "First suite" is the version with 41 tests, before any planted bug was looked at.

## Still missed, from the set kept aside

- `api.py` 57: the name used for a request in the metrics
- `search.py` 42: which of two equally good text matches comes first
- `search.py` 103: the order of categories in the API reply (the page sorts them again)
- `watchlist.py` 33, 34, 35: state codes that are also English words, such as IN and OR
- `SearchPage.tsx` 40 (two), 58, 126, 141: the faded look while loading, one reset, the empty table, the highlighted row
- `DashboardPage.tsx` 16: the message when statistics cannot load
- `Pagination.tsx` 8: page buttons when there is only one page

The two missed in the other set (`watchlist.py` 43 and 53) cannot be reached through the app, because the API refuses such input first.
