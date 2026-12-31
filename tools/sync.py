#!/usr/bin/env python3
"""Copy shared files into each skill. A skill can only rely on its own folder, so each carries what it uses."""
import pathlib, shutil
ROOT = pathlib.Path(__file__).resolve().parents[1]
USES = {
    "setup": ["references/accounts.md", "references/plan.md", "references/monarch.md", "references/life-changes.md"],
    "tidy": ["scripts/moth.py", "references/monarch.md"],
    "budget": ["scripts/moth.py", "references/framework.md", "references/life-changes.md"],
    "debt": ["scripts/moth.py"],
    "check-in": ["scripts/moth.py", "references/monarch.md", "references/plan.md", "assets/weekly.html"],
    "wrapped": ["scripts/moth.py", "references/monarch.md", "references/wrapped.md", "assets/wrapped.html"],
}
for skill, files in USES.items():
    for f in files:
        to = ROOT / "skills" / skill / f
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / "shared" / f, to)
print("synced", sum(map(len, USES.values())), "files")
