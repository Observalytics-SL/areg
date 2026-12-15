#!/usr/bin/env python3
"""
Validate AREG documents against their JSON Schema.

    python tools/validate.py                 every example in examples/
    python tools/validate.py entry.json ...  the files named

The schema is chosen from the document: a registry entry or a registry
description. For the checks a schema cannot express (the digest, the
signatures, the match with the agent definition) use `python -m areg check`.
"""
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))

from areg import schema_errors, schema_name  # noqa: E402


def main() -> None:
    paths = [Path(arg) for arg in sys.argv[1:]] or sorted((REPO_ROOT / "examples").glob("*.json"))
    if not paths:
        sys.exit("No examples found")
    passed = failed = 0
    for path in paths:
        with path.open(encoding="utf-8") as handle:
            document = json.load(handle)
        errors = schema_errors(document)
        if errors:
            failed += 1
            print(f"  FAIL  {path.name}  ({schema_name(document)}.schema.json)")
            for error in errors:
                print(f"        {error}")
        else:
            passed += 1
            print(f"  PASS  {path.name}  ({schema_name(document)}.schema.json)")
    print(f"\n{passed} valid, {failed} failed")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
