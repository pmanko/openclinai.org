#!/usr/bin/env python3
"""Render and verify stock OpenELIS common.properties for the clinical sandbox.

Keeps OpenELIS's co-resident FHIR store (org.openelisglobal.fhirstore.uri) on
the private fhir.openelis.org sidecar while pointing external exchange settings
(remote.source.uri and fhir.subscriber) at the dedicated Central HAPI v8 SHR.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

CORESIDENT_FHIRSTORE_URI = "https://fhir.openelis.org:8443/fhir/"
DEFAULT_SHR_FHIR_URL = "http://shr-hapi:8080/fhir/"

FHIRSTORE_KEY = "org.openelisglobal.fhirstore.uri"
REMOTE_SOURCE_KEY = "org.openelisglobal.remote.source.uri"
REMOTE_UPDATE_KEY = "org.openelisglobal.remote.source.updateStatus"
SUBSCRIBER_KEY = "org.openelisglobal.fhir.subscriber"
SUBSCRIBER_HTTP_KEY = "org.openelisglobal.fhir.subscriber.allowHTTP"
SUBSCRIBER_BACKUP_INTERVAL_KEY = "org.openelisglobal.fhir.subscriber.backup.interval"


def normalize_fhir_url(url: str) -> str:
    cleaned = url.strip()
    if not cleaned:
        raise ValueError("SHR FHIR URL must not be empty")
    return cleaned if cleaned.endswith("/") else f"{cleaned}/"


def parse_properties(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("!"):
            continue
        if "=" not in raw_line:
            continue
        key, value = raw_line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def _require_coresident_fhirstore(props: dict[str, str], shr_url: str) -> None:
    actual = props.get(FHIRSTORE_KEY)
    if actual is None:
        raise ValueError(f"missing required property: {FHIRSTORE_KEY}")
    if actual != CORESIDENT_FHIRSTORE_URI:
        raise ValueError(
            f"{FHIRSTORE_KEY} must remain {CORESIDENT_FHIRSTORE_URI} (got: {actual})"
        )
    if normalize_fhir_url(actual) == shr_url:
        raise ValueError(f"{FHIRSTORE_KEY} must not point to the Central SHR ({shr_url})")


def render_properties(source_text: str, shr_fhir_url: str = DEFAULT_SHR_FHIR_URL) -> str:
    shr_url = normalize_fhir_url(shr_fhir_url)
    source_props = parse_properties(source_text)
    _require_coresident_fhirstore(source_props, shr_url)

    updates = {
        REMOTE_SOURCE_KEY: shr_url,
        REMOTE_UPDATE_KEY: "true",
        SUBSCRIBER_KEY: shr_url,
        SUBSCRIBER_HTTP_KEY: "true",
        SUBSCRIBER_BACKUP_INTERVAL_KEY: "1",
    }
    seen: set[str] = set()
    lines: list[str] = []

    for raw_line in source_text.splitlines():
        stripped = raw_line.strip()
        if stripped and not stripped.startswith("#") and not stripped.startswith("!") and "=" in raw_line:
            key = raw_line.split("=", 1)[0].strip()
            if key in updates:
                lines.append(f"{key}={updates[key]}")
                seen.add(key)
                continue
        lines.append(raw_line)

    missing = [key for key in updates if key not in seen]
    if missing:
        if lines and lines[-1] != "":
            lines.append("")
        lines.append("# Clinical sandbox Central SHR exchange overrides")
        for key in missing:
            lines.append(f"{key}={updates[key]}")

    rendered = "\n".join(lines) + "\n"
    verify_properties(rendered, shr_fhir_url=shr_url)
    return rendered


def verify_properties(rendered_text: str, shr_fhir_url: str = DEFAULT_SHR_FHIR_URL) -> None:
    shr_url = normalize_fhir_url(shr_fhir_url)
    props = parse_properties(rendered_text)
    _require_coresident_fhirstore(props, shr_url)

    expected = {
        REMOTE_SOURCE_KEY: shr_url,
        REMOTE_UPDATE_KEY: "true",
        SUBSCRIBER_KEY: shr_url,
        SUBSCRIBER_HTTP_KEY: "true",
        SUBSCRIBER_BACKUP_INTERVAL_KEY: "1",
    }
    for key, wanted in expected.items():
        actual = props.get(key)
        if actual != wanted:
            raise ValueError(f"{key} must be {wanted!r} (got: {actual!r})")


def _read_text(path_arg: str) -> str:
    if path_arg == "-":
        return sys.stdin.read()
    return Path(path_arg).read_text(encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Render or verify OpenELIS common.properties for the clinical sandbox."
    )
    parser.add_argument("--input", help="Source upstream common.properties path.")
    parser.add_argument("--output", help="Destination rendered common.properties path.")
    parser.add_argument(
        "--verify",
        help="Verify a rendered common.properties file (use '-' for stdin).",
    )
    parser.add_argument(
        "--shr-url",
        default=DEFAULT_SHR_FHIR_URL,
        help=f"Central SHR FHIR base URL (default: {DEFAULT_SHR_FHIR_URL}).",
    )
    args = parser.parse_args(argv)

    if args.verify:
        if args.input or args.output:
            parser.error("--verify cannot be combined with --input or --output")
        verify_properties(_read_text(args.verify), shr_fhir_url=args.shr_url)
        print(f"OK: OpenELIS common.properties isolates {CORESIDENT_FHIRSTORE_URI} and routes exchange to {normalize_fhir_url(args.shr_url)}")
        return 0

    if not args.input or not args.output:
        parser.error("either --verify or both --input and --output are required")

    rendered = render_properties(_read_text(args.input), shr_fhir_url=args.shr_url)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(rendered, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
