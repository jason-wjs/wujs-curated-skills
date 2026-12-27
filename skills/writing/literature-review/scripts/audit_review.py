#!/usr/bin/env python3
"""Audit citations, bibliography keys, placeholders, and a literature-review ledger."""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path


CITATION_RE = re.compile(
    r"\\(?:cite|citep|citet|citealp|citeauthor|citeyear|parencite|textcite|autocite|footcite)"
    r"\*?\s*(?:\[[^\]]*\]\s*){0,2}\{([^}]*)\}"
)
BIB_KEY_RE = re.compile(r"(?m)^@\w+\s*\{\s*([^,\s]+)\s*,")
PLACEHOLDER_RE = re.compile(
    r"\b(?:TODO|TBD)\b|\\authorcomment\b|Paper title|Author One|Author Two",
    re.IGNORECASE,
)
REQUIRED_LEDGER_FIELDS = {
    "source_id",
    "bib_key",
    "title",
    "year",
    "url",
    "claims_supported",
    "evidence_location",
    "disclosure_status",
}
VALID_DISCLOSURE_STATES = {
    "reported",
    "derived",
    "inferred",
    "conflicting",
    "not-disclosed",
}


def strip_latex_comments(text: str) -> str:
    return "\n".join(re.sub(r"(?<!\\)%.*$", "", line) for line in text.splitlines())


def project_files(root: Path, suffix: str) -> list[Path]:
    return sorted(
        path
        for path in root.rglob(f"*{suffix}")
        if not {"build", ".git"}.intersection(path.relative_to(root).parts) and path.is_file()
    )


def find_ledger(root: Path, explicit: Path | None) -> Path | None:
    if explicit:
        return explicit
    candidates = [root / "research" / "source-ledger.csv", root / "source-ledger.csv"]
    return next((path for path in candidates if path.exists()), None)


def read_ledger(path: Path, bib_keys: set[str], errors: list[str]) -> tuple[int, set[str]]:
    """Count only well-formed rows. A source may support multiple claims."""
    covered: set[str] = set()
    count = 0
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream, strict=True)
        headers = reader.fieldnames or []
        missing = sorted(REQUIRED_LEDGER_FIELDS.difference(headers))
        if missing:
            errors.append("source ledger missing columns: " + ", ".join(missing))
        duplicates = len(headers) != len(set(headers))
        if duplicates:
            errors.append("duplicate source ledger columns")
        if missing or duplicates:
            return 0, covered

        for row in reader:
            count += 1
            where = f"{path.name}:{reader.line_num}"
            if None in row or None in row.values():
                errors.append(f"{where} wrong number of CSV fields")
                continue
            values = {name: row[name].strip() for name in REQUIRED_LEDGER_FIELDS}
            empty = sorted(
                k for k, v in values.items()
                if not v or v.upper() in {"TODO", "TBD", "?", "-"}
            )
            if empty:
                errors.append(f"{where} missing values: {', '.join(empty)}")
            state = values["disclosure_status"]
            if state and state not in VALID_DISCLOSURE_STATES:
                errors.append(f"{where} invalid disclosure_status: {state}")
            key = values["bib_key"]
            if key and key not in bib_keys:
                errors.append(f"{where} unknown bib_key: {key}")
            if not empty and state in VALID_DISCLOSURE_STATES and key in bib_keys:
                covered.add(key)
    return count, covered


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("project", type=Path, help="Literature-review project root")
    parser.add_argument("--ledger", type=Path, help="Optional source-ledger CSV path")
    parser.add_argument("--require-ledger", action="store_true",
                        help="Require a source ledger and recognized citations for a full review")
    args = parser.parse_args()

    root = args.project.resolve()
    errors: list[str] = []
    warnings: list[str] = []

    tex_files = project_files(root, ".tex")
    if not tex_files:
        errors.append("no .tex files found")

    citation_keys: set[str] = set()
    placeholders: list[str] = []
    for path in tex_files:
        text = strip_latex_comments(path.read_text(encoding="utf-8"))
        for match in CITATION_RE.finditer(text):
            citation_keys.update(
                key.strip() for key in match.group(1).split(",") if key.strip()
            )
        for line_number, line in enumerate(text.splitlines(), start=1):
            if PLACEHOLDER_RE.search(line):
                placeholders.append(f"{path.relative_to(root)}:{line_number}")

    bib_files = project_files(root, ".bib")
    bib_keys: set[str] = set()
    for path in bib_files:
        bib_keys.update(BIB_KEY_RE.findall(path.read_text(encoding="utf-8")))

    if args.require_ledger and not citation_keys:
        errors.append("full review has no recognized citation keys")
    missing_bib = sorted(citation_keys - bib_keys)
    uncited_bib = sorted(bib_keys - citation_keys)
    if missing_bib:
        errors.append(f"citation keys missing from bibliography: {', '.join(missing_bib)}")
    if uncited_bib:
        warnings.append(f"uncited bibliography keys: {', '.join(uncited_bib)}")
    if placeholders:
        errors.append(f"unresolved placeholders: {', '.join(placeholders)}")

    ledger_path = find_ledger(root, args.ledger)
    ledger_rows = 0
    covered: set[str] = set()
    if ledger_path is None:
        (errors if args.require_ledger else warnings).append("source ledger not found")
    else:
        try:
            ledger_rows, covered = read_ledger(ledger_path, bib_keys, errors)
        except (OSError, UnicodeError, csv.Error) as exc:
            errors.append(f"cannot read source ledger {ledger_path}: {exc}")
    if ledger_path is not None or args.require_ledger:
        uncovered = sorted(citation_keys - covered)
        if uncovered:
            errors.append("citation keys missing from valid ledger rows: " + ", ".join(uncovered))

    print(f"TeX files: {len(tex_files)}")
    print(f"Citations: {len(citation_keys)}")
    print(f"Bibliography entries: {len(bib_keys)}")
    print(f"Ledger rows: {ledger_rows}")
    print(f"Covered citation keys: {len(citation_keys & covered)}/{len(citation_keys)}")
    for warning in warnings:
        print(f"WARNING: {warning}")
    for error in errors:
        print(f"ERROR: {error}")

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
