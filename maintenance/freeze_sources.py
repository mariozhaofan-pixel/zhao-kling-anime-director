"""Maintenance only. Refresh content fingerprints after reviewing an intentional source change."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "scripts/chain_manifest.json"


def inventory():
    names = [ROOT / "SKILL.md", *(ROOT / "references").glob("*.md"), *(ROOT / "scripts").glob("*.py")]
    version = re.search(r'(?m)^  version: "([^"]+)"$', names[0].read_text(encoding="utf-8"))[1]
    files = {
        p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        # Match the published order on both Windows and POSIX, regardless of Path ordering.
        for p in sorted(names, key=lambda path: (path.as_posix().casefold(), path.as_posix()))
    }
    return json.dumps({"version": version, "files": files}, ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    current = inventory()
    if args.write:
        TARGET.write_bytes(current.encode("utf-8"))
    elif not TARGET.is_file() or TARGET.read_text(encoding="utf-8") != current:
        sys.exit("Source drift. Review the diff before updating the inventory.")
    print("Source inventory matches.")
