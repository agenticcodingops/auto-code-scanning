#!/usr/bin/env python3
"""Assert that a scanner report contains a fixture's expected check IDs."""

import argparse
import json
from pathlib import Path


def reported_ids(scanner: str, report: object) -> set[str]:
    if scanner == "trivy":
        assert isinstance(report, dict)
        return {
            finding[key]
            for result in report.get("Results", [])
            for collection, key in (("Misconfigurations", "ID"), ("Secrets", "RuleID"))
            for finding in result.get(collection, [])
            if finding.get(key)
        }
    if scanner == "checkov":
        reports = report if isinstance(report, list) else [report]
        return {
            finding["check_id"]
            for item in reports
            for finding in item.get("results", {}).get("failed_checks", [])
        }
    if scanner == "semgrep":
        assert isinstance(report, dict)
        return {finding["check_id"] for finding in report.get("results", [])}
    raise ValueError(f"unsupported scanner: {scanner}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("scanner", choices=("trivy", "checkov", "semgrep"))
    parser.add_argument("report", type=Path)
    args = parser.parse_args()

    try:
        ids = json.loads(args.manifest.read_text(encoding="utf-8"))[args.scanner]
        if not isinstance(ids, list) or not ids or not all(
            isinstance(check_id, str) and check_id.strip() for check_id in ids
        ):
            parser.error(f"{args.scanner} expected IDs must be a nonempty list of strings")
        expected = set(ids)
        actual = reported_ids(args.scanner, json.loads(args.report.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, AssertionError) as exc:
        parser.error(f"cannot read {args.scanner} fixture expectation/report: {exc}")
    missing = expected - actual
    if missing:
        parser.error(
            f"{args.scanner} report is missing expected check ID(s): "
            f"{', '.join(sorted(missing))}; found: {', '.join(sorted(actual)) or '(none)'}"
        )
    print(f"PASS: {args.scanner} reported {', '.join(sorted(expected))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
