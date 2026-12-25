"""Fetch the app under test at a fixed commit, and build its web page.   python -m tools.setup_app"""
import shutil
import subprocess
from pathlib import Path

REPO = "https://github.com/Lokesh-Sai-Dasari/food-recall-tracker.git"
COMMIT = "e350767"
APP = Path(__file__).resolve().parent.parent / "work" / "app"
NPM = shutil.which("npm") or "npm"


def main() -> None:
    if not APP.exists():
        subprocess.run(["git", "clone", "-q", REPO, str(APP)], check=True)
    subprocess.run(["git", "-C", str(APP), "checkout", "-q", COMMIT], check=True)
    subprocess.run([NPM, "ci", "--no-audit", "--no-fund"], cwd=APP / "frontend", check=True)
    subprocess.run([NPM, "exec", "--", "vite", "build", "--logLevel", "error"], cwd=APP / "frontend", check=True)
    print("ready:", APP)


if __name__ == "__main__":
    main()
