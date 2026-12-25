"""Test the tests: plant small random bugs in the app, one at a time, and see whether the suite notices.

    python -m tools.plant_bugs --count 60 --workers 3
"""
import argparse
import ast
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Queue

from .setup_app import APP, NPM

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ["recalls/api.py", "recalls/search.py", "recalls/watchlist.py"]
FRONTEND = ["frontend/src/App.tsx", "frontend/src/api.ts", "frontend/src/pages/SearchPage.tsx",
            "frontend/src/pages/DashboardPage.tsx", "frontend/src/pages/WatchlistPage.tsx",
            "frontend/src/components/Pagination.tsx", "frontend/src/components/DetailPanel.tsx"]
# Each rule swaps one small thing for its opposite, the kind of slip a person makes.
PYTHON_RULES = [(r" == ", " != "), (r" is None", " is not None"), (r"(?<!-)(?<!=)> ", ">= "), (r" >= ", " > "),
                (r" <= ", " < "), (r" and ", " or "), (r" or ", " and "), (r"\bDESC\b", "ASC"), (r" \+ ", " - "),
                (r" - 1", ""), (r"\.upper\(\)", ""), (r"\.lower\(\)", ""), (r"\bnot (?=\()", ""),
                (r"return True", "return False"), (r"return False", "return True"), (r"DISTINCT ", ""),
                (r"\bge=1\b", "ge=0"), (r"\ble=100\b", "le=1000"), (r"conn\.commit\(\)", "pass")]
SCRIPT_RULES = [(r" === ", " !== "), (r" <= ", " < "), (r" >= ", " > "), (r" > ", " >= "), (r" && ", " || "),
                (r" \|\| ", " && "), (r" \?\? ", " && "), (r"page - 1", "page"), (r"page \+ 1", "page"),
                (r"b\.value - a\.value", "a.value - b.value"), (r"setPage\(1\);", ""), (r"setDraft\(EMPTY\);", ""),
                (r"setApplied\(EMPTY\);", ""), (r'setValue\(""\);', ""), (r"await refresh\(\);", ""),
                (r"!cancelled", "cancelled"), (r"\.slice\(0, 10\)", ""), (r"setError\(problem\.message\)", "null")]


def docstring_lines(source: str) -> set[int]:
    """Line numbers of docstrings, where a change would not be a bug."""
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and ast.get_docstring(node):
            found.update(range(node.body[0].lineno, node.body[0].end_lineno + 1))
    return found


def code_part(line: str) -> str:
    """The line without its comment; empty for imports and comment lines."""
    text = re.sub(r"(^|\s)(#|//|\{?/\*|\*)\s.*$", "", line)
    return "" if text.strip().startswith(("import ", "from ")) else text


def every_bug() -> list[dict]:
    bugs = []
    for files, rules, layer in ((BACKEND, PYTHON_RULES, "backend"), (FRONTEND, SCRIPT_RULES, "frontend")):
        for name in files:
            source = (APP / name).read_text(encoding="utf-8")
            skip = docstring_lines(source) if layer == "backend" else set()
            for number, line in enumerate(source.splitlines()):
                code = "" if number + 1 in skip else code_part(line)
                for pattern, new in rules:
                    for hit in re.finditer(pattern, code):
                        changed = line[:hit.start()] + new + line[hit.end():]
                        bugs.append({"file": name, "line": number + 1, "layer": layer,
                                     "before": line.strip(), "after": changed.strip(), "new_line": changed})
    return bugs


def run_suite(app: Path, layer: str) -> tuple[str, str]:
    """Returns (outcome, first failing test)."""
    done = subprocess.run([sys.executable, "-m", "pytest", "-x", "-q", "-m", layer, "-p", "no:cacheprovider", "--tb=no"],
                          cwd=ROOT, env={**os.environ, "APP_DIR": str(app)}, capture_output=True, text=True)
    failed = re.search(r"^(?:FAILED|ERROR) \S+::(\S+)", done.stdout, re.M)
    if done.returncode == 3:
        return "app did not start", ""
    if done.returncode not in (0, 1):
        raise RuntimeError(done.stdout[-1500:] + done.stderr[-500:])
    return ("caught" if done.returncode else "missed"), (failed[1] if failed else "")


def try_bug(bug: dict, copy: Path) -> dict:
    path = copy / bug["file"]
    original = path.read_text(encoding="utf-8")
    lines = original.split("\n")
    lines[bug["line"] - 1] = bug["new_line"]
    dist, result = copy / "frontend" / "dist", {k: v for k, v in bug.items() if k != "new_line"}
    try:
        path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
        if bug["layer"] == "frontend":
            built = subprocess.run([NPM, "exec", "--", "vite", "build", "--logLevel", "error"], cwd=copy / "frontend",
                                   capture_output=True, text=True)
            if built.returncode:
                return {**result, "api": "not run", "ui": "build failed", "test": ""}
            api, by_api = "not run", ""  # a change to the page cannot affect the API
        else:
            api, by_api = run_suite(copy, "api")
        ui, by_ui = run_suite(copy, "ui")
        return {**result, "api": api, "ui": ui, "test": by_api or by_ui}
    finally:
        path.write_text(original, encoding="utf-8", newline="\n")
        if bug["layer"] == "frontend":
            shutil.rmtree(dist, ignore_errors=True)
            shutil.copytree(APP / "frontend" / "dist", dist)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--label", default="bugs")
    parser.add_argument("--only", help="a results file: plant exactly the bugs listed in it")
    parser.add_argument("--all-except", help="a results file: plant every bug that is not in it")
    parser.add_argument("--quiet", action="store_true", help="do not print the bugs, so they stay unseen")
    args = parser.parse_args()
    pool = every_bug()
    rng = random.Random(args.seed)
    name = lambda bug: (bug["file"], bug["line"], bug["after"])
    if args.only or args.all_except:
        listed = {name(b) for b in json.loads(Path(args.only or args.all_except).read_text())["results"]}
        chosen = [b for b in pool if (name(b) in listed) == bool(args.only)]
    else:
        chosen = [bug for layer in ("backend", "frontend")
                  for bug in rng.sample([b for b in pool if b["layer"] == layer], args.count // 2)]
    print(f"{len(pool)} possible bugs, {len(chosen)} chosen", flush=True)
    copies: Queue = Queue()
    for i in range(args.workers):
        copy = ROOT / "work" / f"copy{i}"
        shutil.rmtree(copy, ignore_errors=True)
        shutil.copytree(APP, copy, ignore=shutil.ignore_patterns(".git"))
        copies.put(copy)
    assert run_suite(ROOT / "work" / "copy0", "api or ui")[0] == "missed", "the suite must pass on the unchanged app"

    def job(bug: dict) -> dict:
        copy = copies.get()
        try:
            result = try_bug(bug, copy)
        finally:
            copies.put(copy)
        if not args.quiet:
            print(f"{result['api']:>18} {result['ui']:>18}  {bug['file']}:{bug['line']}  {bug['after'][:90]}", flush=True)
        return result

    began = time.perf_counter()
    with ThreadPoolExecutor(args.workers) as workers:
        results = list(workers.map(job, chosen))
    out = ROOT / "out"
    out.mkdir(exist_ok=True)
    caught = sum("caught" in (r["api"], r["ui"]) for r in results)
    print(f"{caught} of {len(results)} caught")
    (out / f"{args.label}.json").write_text(json.dumps(
        {"possible": len(pool), "seconds": round(time.perf_counter() - began), "results": results}, indent=2))


if __name__ == "__main__":
    main()
