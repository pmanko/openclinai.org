#!/usr/bin/env python3
"""Regenerate reports/index.html and reports/browse/index.html from the curated manifest reports/reports-index.json.

index.html is the landing page (introduction, harness references, the newest reports);
browse/index.html is the full catalog, one row per run.

This is a hand-curated showcase, not an auto-discovered listing: only the runs named in
the manifest appear, with human-written titles/summaries, newest first by each report's
recorded date. Scores and counts are read from the staged packet and its frozen meta.json;
publication does not evaluate runs or resolve model sources.

Edit reports/reports-index.json to add/remove runs or change the copy, then rerun:
  python3 scripts/build-reports-index.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from xml.etree.ElementTree import Element, SubElement, tostring

ROOT = Path(__file__).resolve().parent.parent
from html import escape as esc

REPORTS = ROOT / "reports"
MANIFEST = REPORTS / "reports-index.json"
DATE_FORMAT = "%-d %b %Y"
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

ALLOWED_EDITORIAL_KEYS: frozenset[str] = frozenset({
    "schema",
    "schema_version",
    "slug",
    "title",
    "subtitle",
    "summary",
    "highlights",
    "takeaway",
    "family",
    "featured",
    "diagnostic",
    "date",
    "arms",
    "availability",
    "context",
    "earlier",
    "guide",
    "label",
    "note",
    "parent_slug",
    "evaluation_modality",
    "hardware",
})

ALLOWED_SUMMARY_KEYS: frozenset[str] = frozenset({
    "schema",
    "schema_version",
    "slug",
    "run_id",
    "run_dir",
    "family",
    "report_family",
    "component",
    "comparison_set",
    "dataset_id",
    "suite_id",
    "suite_sha256",
    "date",
    "generated_at",
    "git_sha",
    "reference_date",
    "evaluation_modality",
    "reader_led",
    "scenarios",
    "turns",
    "cells",
    "backends",
    "patients",
    "patients_summary",
    "scoreline",
    "scout",
    "arms",
    "arm_cards",
    "calibrated",
    "judging",
    "winner",
    "catalyst",
    "domain_guardrails",
    "seed_count",
    "seeds",
    "hardware",
})

ALLOWED_REPORT_ROOT_KEYS: frozenset[str] = frozenset({
    "schema",
    "schema_version",
    "family",
    "generated_at",
    "runs",
})

ALLOWED_REPORT_RUN_KEYS: frozenset[str] = frozenset({
    "run_id",
    "id",
    "family",
    "evaluation_modality",
    "meta",
    "backends",
    "labels",
    "scenarios",
    "summary",
    "metrics",
    "judge",
    "judge_rows",
    "judge_actors",
    "judge_actor_cells",
    "judging",
    "judge_passes",
    "judge_combined",
    "calibrated",
    "adjudication_rows",
    "check_precision",
    "patients",
    "context",
    "arm_cards",
    "catalog_meta",
    "hardware",
    "catalyst",
    "scoreline",
    "source_card_pool",
    "refs_pool",
    "domain_guardrails",
    "seeds",
})

ALLOWED_SCENARIO_KEYS: frozenset[str] = frozenset({"scenario_id", "id", "turns", "category"})
ALLOWED_TURN_KEYS: frozenset[str] = frozenset({"turn", "question", "cells"})
ALLOWED_CELL_KEYS: frozenset[str] = frozenset({
    "status",
    "answer_text",
    "answer_md",
    "claims",
    "answer_view",
    "indepth_view",
    "answer_confidence_display",
    "indepth_confidence_display",
    "answer_validation",
    "answer_validation_display",
    "answer_validation_status",
    "indepth_validation_display",
    "blocks",
    "catalyst_turn",
    "custom_chips",
    "degraded",
    "error",
    "http_status",
    "metrics",
    "refs",
    "refs_pool_id",
    "review_sources",
    "source_card_refs",
    "sources",
    "stage_timings",
    "temporal_gate",
    "seed_replicates",
})
ALLOWED_CLAIM_KEYS: frozenset[str] = frozenset({
    "source_ids",
    "refs_key",
    "refs_pool_id",
    "source_card_refs",
    "text",
    "verdict",
    "reason",
    "cited",
    "marked",
    "checks",
})
ALLOWED_DASHBOARD_ROOT_KEYS: frozenset[str] = frozenset({
    "schema",
    "schema_version",
    "family",
    "generated_at",
    "status",
    "record_pool",
    "sources_pool",
    "refs_pool",
    "details",
    "detail_shards",
})
SAFE_SHARD_REL_RE = re.compile(r"^dashboard-details/[A-Za-z0-9._-]+\.json$")
ALLOWED_DASHBOARD_DETAIL_CELL_KEYS: frozenset[str] = frozenset({
    "scenario",
    "backend",
    "expectations",
    "catalystExpected",
    "turns",
    "judge",
})


def _is_valid_iso_date(raw: object) -> bool:
    if not isinstance(raw, str):
        return False
    txt = raw.strip()
    if not ISO_DATE_RE.fullmatch(txt):
        return False
    try:
        datetime.strptime(txt, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def _closed_key_issues(obj: object, allowed: frozenset[str], *, where: str) -> list[str]:
    if not isinstance(obj, dict):
        return [f"{where} must be a JSON object"]
    extra = set(obj.keys()) - allowed
    if extra:
        return [f"{where} contains unexpected key(s): {sorted(extra)}"]
    return []


FORBIDDEN_TITLE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("auto-generated 'Full evaluation' placeholder", re.compile(r"^\s*Full evaluation\b", re.IGNORECASE)),
    ("unedited '(auto-added' placeholder", re.compile(r"\(auto-added\b", re.IGNORECASE)),
    ("trailing git/run hex hash in title", re.compile(r"\([0-9a-f]{7,}\)\s*$", re.IGNORECASE)),
    ("internal run code in title", re.compile(r"\b(?:Answer Rules R\d+|Run D\d+)\b")),
)

FORBIDDEN_PROSE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("comparison-set ID 'full-default'", re.compile(r"\bfull-default\b", re.IGNORECASE)),
    ("harness tier code (L1–L5)", re.compile(r"\bL[1-5]\b")),
    ("internal profile ID", re.compile(r"\b(?:single-12b-(?:answer|bare|verify|checked)|engine-parity-[a-z0-9-]+|hub-profile-[a-z0-9-]+)\b", re.IGNORECASE)),
    ("plumbing phrase 'parity tap' / 'wire tap'", re.compile(r"\b(?:parity tap|wire taps?)\b", re.IGNORECASE)),
    ("raw rubric/SSE field name", re.compile(r"\b(?:date_wrong|window_over|trend_fab|answer_delta)\b")),
    ("raw scenario slug", re.compile(r"\b(?:am-[a-z0-9-]+|ek-[a-z0-9-]+|convo-[a-z0-9-]+|single-upcoming-[a-z0-9-]+)\b")),
    ("raw GGUF/Ollama tag", re.compile(r"\b(?:Q4_K_M|Q8_0|gemma4:12b)\b")),
    ("internal CLI flag '--parallel'", re.compile(r"--parallel\b")),
    ("internal judge codename", re.compile(r"\b(?:claude-opus-5-5|gpt-6-astra)\b", re.IGNORECASE)),
)


def _arm_labels(arms: dict | None) -> dict[str, str]:
    """Normalize an arms map (either {id: label} or {id: {label, sub}}) to {id: label}."""
    if not isinstance(arms, dict):
        return {}
    out: dict[str, str] = {}
    for k, v in arms.items():
        if isinstance(v, dict):
            lbl = str(v.get("label") or "").strip()
        else:
            lbl = str(v or "").strip()
        if lbl:
            out[str(k)] = lbl
    return out


def _check_editorial_entry(
    entry: dict,
    *,
    root: Path,
    pending_slug: str | None = None,
    check_stamped_sync: bool = True,
) -> list[str]:
    """Return human-readable editorial/viewport quality violations for a catalog entry."""
    issues: list[str] = []
    slug = str(entry.get("slug") or "")
    is_earlier_sub = "label" in entry and "title" not in entry

    if is_earlier_sub:
        for field in ("label", "note"):
            txt = str(entry.get(field) or "")
            for desc, pat in FORBIDDEN_PROSE_PATTERNS:
                if pat.search(txt):
                    issues.append(f"{slug}.{field} contains {desc}")
    else:
        title = str(entry.get("title") or "").strip()
        summary = str(entry.get("summary") or "").strip()
        takeaway = str(entry.get("takeaway") or "").strip()
        for desc, pat in FORBIDDEN_TITLE_PATTERNS:
            if pat.search(title):
                issues.append(f"{slug}.title has {desc}: {title!r}")
        if re.match(r"^\s*Takeaway\s*:", takeaway, flags=re.IGNORECASE):
            issues.append(f"{slug}.takeaway starts with redundant 'Takeaway:' prefix")
        for field, txt in (("title", title), ("summary", summary), ("takeaway", takeaway)):
            for desc, pat in FORBIDDEN_PROSE_PATTERNS:
                if pat.search(txt):
                    issues.append(f"{slug}.{field} contains {desc}")
        subtitle_raw = entry.get("subtitle")
        if subtitle_raw is not None:
            if not isinstance(subtitle_raw, str):
                issues.append(f"{slug}.subtitle must be a string when present")
            else:
                for desc, pat in FORBIDDEN_PROSE_PATTERNS:
                    if pat.search(subtitle_raw):
                        issues.append(f"{slug}.subtitle contains {desc}")
        highlights_raw = entry.get("highlights")
        if highlights_raw is not None:
            if not isinstance(highlights_raw, list) or not all(
                isinstance(h, str) and h.strip() for h in highlights_raw
            ):
                issues.append(f"{slug}.highlights must be a list of non-empty strings when present")
            else:
                for h_i, h_txt in enumerate(highlights_raw):
                    for desc, pat in FORBIDDEN_PROSE_PATTERNS:
                        if pat.search(h_txt):
                            issues.append(f"{slug}.highlights[{h_i}] contains {desc}")
        arms = _arm_labels(entry.get("arms"))
        if arms:
            for arm_k, val in arms.items():
                if len(val) > 80:
                    issues.append(f"{slug}.arms[{arm_k!r}] exceeds 80 chars ({len(val)} chars)")
                for desc, pat in FORBIDDEN_PROSE_PATTERNS:
                    if pat.search(val):
                        issues.append(f"{slug}.arms[{arm_k!r}] contains {desc}")

    ed_disk: dict = {}
    ed_file = root / slug / "editorial.json"
    if slug != pending_slug and ed_file.is_file():
        try:
            ed_disk = json.loads(ed_file.read_text(encoding="utf-8"))
            if ed_disk.get("schema") != "openclinai.editorial.v2" or ed_disk.get("schema_version") != 2:
                issues.append(f"{slug}/editorial.json must declare schema='openclinai.editorial.v2' and schema_version=2")
            issues.extend(_closed_key_issues(ed_disk, ALLOWED_EDITORIAL_KEYS, where=f"{slug}/editorial.json"))
            if ed_disk.get("availability") != "unavailable":
                if not _is_valid_iso_date(ed_disk.get("date")):
                    issues.append(
                        f"{slug}/editorial.json.date must be canonical ISO 'YYYY-MM-DD', got {ed_disk.get('date')!r}"
                    )
            elif ed_disk.get("date") is not None and not _is_valid_iso_date(ed_disk.get("date")):
                issues.append(
                    f"{slug}/editorial.json.date must be canonical ISO 'YYYY-MM-DD', got {ed_disk.get('date')!r}"
                )
        except Exception as exc:
            issues.append(f"{slug}/editorial.json could not be parsed: {exc}")

    if entry.get("availability") == "unavailable" or slug == pending_slug:
        return issues

    data_json = root / slug / "report-data.json"
    page = root / slug / "index.html"
    if data_json.is_file() and page.is_file():
        if not is_earlier_sub:
            title = str(entry.get("title") or "").strip()
            summary = str(entry.get("summary") or "").strip()
            takeaway = str(entry.get("takeaway") or "").strip()
            if len(title) < 15:
                issues.append(f"{slug}.title is too short (<15 chars) for a published report")
            if len(summary) < 40:
                issues.append(f"{slug}.summary is missing or too brief (<40 chars); explain what was tested in plain English")
            if len(takeaway) < 40:
                issues.append(f"{slug}.takeaway is missing or too brief (<40 chars); explain the key takeaway for readers")
        html_text = page.read_text(encoding="utf-8", errors="replace")
        html_head = html_text[:2500]
        if not re.search(r"<meta\s+name=['\"]viewport['\"]", html_head, flags=re.IGNORECASE):
            issues.append(f"{slug}/index.html is missing <meta name='viewport' content='width=device-width, initial-scale=1'>")
        try:
            payload = json.loads(data_json.read_text(encoding="utf-8", errors="replace"))
            r0 = (payload.get("runs") or [{}])[0] if isinstance(payload, dict) else {}
            if not is_earlier_sub and check_stamped_sync:
                m_ed = re.search(
                    r"<script[^>]*id=['\"]report-editorial['\"][^>]*>(.*?)</script>",
                    html_text,
                    flags=re.S | re.I,
                )
                ed_title = ""
                if m_ed and m_ed.group(1).strip():
                    try:
                        ed_obj = json.loads(m_ed.group(1))
                        ed_title = str(ed_obj.get("title") or "").strip()
                    except Exception:
                        ed_title = ""
                if not ed_title:
                    ed_title = str(((r0.get("catalog_meta") or {}).get("title")) or "").strip()
                if ed_title != str(entry.get("title") or "").strip():
                    issues.append(
                        f"{slug} stamped report-editorial / catalog_meta title is out of sync with catalog entry "
                        "(re-run scripts/build-reports-index.py)"
                    )
            if isinstance(payload, dict) and payload.get("schema_version") == 2:
                if payload.get("schema") != "openclinai.report.v2":
                    issues.append(f"{slug}/report-data.json must declare schema='openclinai.report.v2'")
                issues.extend(_closed_key_issues(payload, ALLOWED_REPORT_ROOT_KEYS, where=f"{slug}/report-data.json"))
                for r_idx, r_obj in enumerate(payload.get("runs") or []):
                    issues.extend(
                        _closed_key_issues(
                            r_obj,
                            ALLOWED_REPORT_RUN_KEYS,
                            where=f"{slug}/report-data.json.runs[{r_idx}]",
                        )
                    )
                    for sc in (r_obj or {}).get("scenarios") or []:
                        issues.extend(
                            _closed_key_issues(
                                sc,
                                ALLOWED_SCENARIO_KEYS,
                                where=f"{slug}/report-data.json.scenario[{sc.get('scenario_id')}]",
                            )
                        )
                        for tn in sc.get("turns") or []:
                            issues.extend(
                                _closed_key_issues(
                                    tn,
                                    ALLOWED_TURN_KEYS,
                                    where=f"{slug}/report-data.json.turn[{sc.get('scenario_id')}:{tn.get('turn')}]",
                                )
                            )
                            for b_k, cell_v in (tn.get("cells") or {}).items():
                                issues.extend(
                                    _closed_key_issues(
                                        cell_v,
                                        ALLOWED_CELL_KEYS,
                                        where=f"{slug}/report-data.json.cell[{sc.get('scenario_id')},{b_k}]",
                                    )
                                )
                                if isinstance(cell_v, dict) and isinstance(cell_v.get("claims"), dict):
                                    for c_k, c_obj in cell_v["claims"].items():
                                        if isinstance(c_obj, dict):
                                            issues.extend(
                                                _closed_key_issues(
                                                    c_obj,
                                                    ALLOWED_CLAIM_KEYS,
                                                    where=f"{slug}/report-data.json.claim[{sc.get('scenario_id')},{b_k},{c_k}]",
                                                )
                                            )
                sum_file = root / slug / "run-summary.json"
                dash_file = root / slug / "dashboard-data.json"
                sum_obj: dict = {}
                if sum_file.is_file():
                    sum_obj = json.loads(sum_file.read_text(encoding="utf-8"))
                    if sum_obj.get("schema") != "openclinai.summary.v2" or sum_obj.get("schema_version") != 2:
                        issues.append(f"{slug}/run-summary.json must declare schema='openclinai.summary.v2' and schema_version=2")
                    issues.extend(_closed_key_issues(sum_obj, ALLOWED_SUMMARY_KEYS, where=f"{slug}/run-summary.json"))
                    if not _is_valid_iso_date(sum_obj.get("date")):
                        issues.append(
                            f"{slug}/run-summary.json.date must be canonical ISO 'YYYY-MM-DD', got {sum_obj.get('date')!r}"
                        )
                if dash_file.is_file():
                    dash_obj = json.loads(dash_file.read_text(encoding="utf-8"))
                    if dash_obj.get("schema") != "openclinai.dashboard.v2" or dash_obj.get("schema_version") != 2:
                        issues.append(f"{slug}/dashboard-data.json must declare schema='openclinai.dashboard.v2' and schema_version=2")
                    issues.extend(_closed_key_issues(dash_obj, ALLOWED_DASHBOARD_ROOT_KEYS, where=f"{slug}/dashboard-data.json"))
                    detail_shards = dash_obj.get("detail_shards")
                    shard_by_backend: dict[str, dict] = {}
                    if detail_shards is not None:
                        if not isinstance(detail_shards, dict):
                            issues.append(f"{slug}/dashboard-data.json.detail_shards must be an object")
                        else:
                            slug_root = (root / slug).resolve()
                            for bk, rel_shard in detail_shards.items():
                                if not isinstance(rel_shard, str) or not SAFE_SHARD_REL_RE.fullmatch(rel_shard):
                                    issues.append(f"{slug}/dashboard-data.json.detail_shards[{bk!r}] has unsafe path {rel_shard!r}")
                                else:
                                    sp = (slug_root / rel_shard).resolve()
                                    if not sp.is_relative_to(slug_root) or not sp.is_file():
                                        issues.append(f"{slug}/{rel_shard} referenced in detail_shards is missing")
                                    else:
                                        shard_obj = json.loads(sp.read_text(encoding="utf-8"))
                                        if not isinstance(shard_obj, dict):
                                            issues.append(f"{slug}/{rel_shard} must be a JSON object")
                                        else:
                                            shard_by_backend[str(bk)] = shard_obj
                                            for cell_k, cell_v in shard_obj.items():
                                                issues.extend(
                                                    _closed_key_issues(
                                                        cell_v,
                                                        ALLOWED_DASHBOARD_DETAIL_CELL_KEYS,
                                                        where=f"{slug}/{rel_shard}[{cell_k}]",
                                                    )
                                                )
                    status_obj = dash_obj.get("status")
                    inline_details = dash_obj.get("details") if isinstance(dash_obj.get("details"), dict) else {}
                    grid = status_obj.get("grid") if isinstance(status_obj, dict) else None
                    if isinstance(grid, list) and (detail_shards is None or isinstance(detail_shards, dict)):
                        for cell in grid:
                            if not isinstance(cell, dict) or cell.get("state") == "pending":
                                continue
                            sc_id = cell.get("scenario")
                            bk_id = cell.get("backend")
                            if isinstance(sc_id, str) and sc_id and isinstance(bk_id, str) and bk_id:
                                cell_key = f"{sc_id}|{bk_id}"
                                if cell_key not in inline_details and cell_key not in shard_by_backend.get(bk_id, {}):
                                    issues.append(
                                        f"{slug}/dashboard-data.json: non-pending grid cell {cell_key!r} (state={cell.get('state')!r}) missing from details/detail_shards"
                                    )
                fam = str(
                    entry.get("family")
                    or ed_disk.get("family")
                    or sum_obj.get("report_family")
                    or sum_obj.get("family")
                    or "chartsearchai"
                )
                is_diag = bool(ed_disk.get("diagnostic") is True or entry.get("diagnostic") is True)
                if ed_file.is_file() and fam != "catalyst" and not is_diag and not is_earlier_sub:
                    scout_ok = any(
                        isinstance(s, dict) and isinstance(s.get("benchmark_score"), (int, float))
                        for s in (sum_obj.get("scout") or [])
                    )
                    judge_ok = any(
                        isinstance(j, dict) and isinstance(j.get("benchmark_score"), (int, float))
                        for j in (r0.get("judge") or [])
                    )
                    if not scout_ok or not judge_ok:
                        issues.append(
                            f"{slug} is missing judged Benchmark /100 scores in run-summary.json.scout / "
                            "report-data.json.runs[0].judge (run 'validate judge --blind' or mark diagnostic=true)"
                        )
            for b_id, card in (r0.get("arm_cards") or {}).items():
                if not isinstance(card, dict):
                    continue
                st = str(card.get("short_title") or "").strip()
                if len(st) > 48:
                    issues.append(f"{slug}/report-data.json arm_cards[{b_id!r}].short_title exceeds 48 chars ({len(st)})")
                if "parity tap" in st.lower() or "parity tap" in str(card.get("title") or "").lower():
                    issues.append(f"{slug}/report-data.json arm_cards[{b_id!r}] leaks 'parity tap' plumbing label")
        except Exception as exc:
            issues.append(f"{slug}/report-data.json could not be parsed for quality check: {exc}")

        meta_file = (
            root / slug / "run-summary.json"
            if (root / slug / "run-summary.json").is_file()
            else root / slug / "meta.json"
        )
        arms = _arm_labels(entry.get("arms"))
        if not is_earlier_sub and arms and meta_file.is_file():
            try:
                m_obj = json.loads(meta_file.read_text(encoding="utf-8"))
                scout_bs = {str(s["backend"]) for s in (m_obj.get("scout") or []) if isinstance(s, dict) and s.get("backend")}
                if not scout_bs and isinstance(m_obj.get("arms"), list):
                    scout_bs = {str(a["id"]) for a in m_obj["arms"] if isinstance(a, dict) and a.get("id")}
                if scout_bs:
                    mapped_targets = set(arms.keys()) | set(arms.values())
                    unmapped = scout_bs - mapped_targets
                    unused = set(arms.keys()) - scout_bs
                    if unmapped and unused:
                        issues.append(
                            f"{slug}.arms has mismatched backend keys (unused={sorted(unused)}, unmapped={sorted(unmapped)})"
                        )
            except Exception:
                pass
    return issues


def validate_archive(
    runs: list[dict],
    reports_root: Path,
    *,
    pending_slug: str | None = None,
    check_stamped_sync: bool = True,
) -> None:
    """Require every available curated report locally (and non-empty report-data + editorial quality) before replacing the catalog."""
    safe_slug = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
    report_data_re = re.compile(r"<script[^>]*id=['\"]report-data['\"][^>]*>(.*?)</script>", re.S)
    if pending_slug is not None and not safe_slug.fullmatch(pending_slug):
        raise ValueError("invalid pending report slug")
    root = reports_root.resolve()
    missing = []
    broken_pages = []
    editorial_issues: list[str] = []
    for entry in runs:
        slug = entry.get("slug")
        if not isinstance(slug, str) or not safe_slug.fullmatch(slug):
            raise ValueError(f"invalid curated report slug: {slug!r}")
        editorial_issues.extend(
            _check_editorial_entry(
                entry,
                root=root,
                pending_slug=pending_slug,
                check_stamped_sync=check_stamped_sync,
            )
        )
        if entry.get("availability") == "unavailable" or slug == pending_slug:
            continue
        page = (root / slug / "index.html").resolve()
        if not page.is_relative_to(root) or not page.is_file():
            missing.append(slug)
            continue
        # Guard against unpopulated report shells (e.g. built while results.jsonl was absent)
        if entry.get("family") != "catalyst" and (
            (root / slug / "report-data.json").is_file()
            or (root / slug / "results.jsonl").is_file()
            or entry.get("family") == "wahs"
        ):
            try:
                data_json = root / slug / "report-data.json"
                if data_json.is_file():
                    payload = json.loads(data_json.read_text(encoding="utf-8", errors="replace"))
                    r0 = (payload.get("runs") or [{}])[0] if isinstance(payload, dict) else {}
                    if not (r0.get("scenarios") or {}) or not (r0.get("backends") or []):
                        broken_pages.append(slug)
                else:
                    html_text = page.read_text(encoding="utf-8", errors="replace")
                    m = report_data_re.search(html_text)
                    if m:
                        payload = json.loads(m.group(1))
                        r0 = (payload.get("runs") or [{}])[0] if isinstance(payload, dict) else {}
                        if not (r0.get("scenarios") or {}) or not (r0.get("backends") or []):
                            broken_pages.append(slug)
            except Exception:
                broken_pages.append(slug)
    if missing:
        raise ValueError(
            "incomplete staged report archive; missing index.html for: "
            + ", ".join(missing)
            + ". Restore the complete curated archive under "
            + str(root)
            + " before building or publishing the catalog."
        )
    if broken_pages:
        raise ValueError(
            "broken staged report page(s) with empty scenarios/backends in #report-data: "
            + ", ".join(broken_pages)
            + ". Ensure results.jsonl is present and re-render report.html before publishing."
        )
    if editorial_issues:
        raise ValueError(
            "editorial / viewport quality check failed:\n  - "
            + "\n  - ".join(editorial_issues)
        )


def human_arm(arm: str) -> tuple[str, str]:
    """Use the recorded identifier; publication never resolves live model profiles."""
    return arm, arm


def _run_meta(slug: str) -> dict:
    for fname in ("run-summary.json", "meta.json"):
        meta = REPORTS / slug / fname
        if meta.is_file():
            try:
                payload = json.loads(meta.read_text(encoding="utf-8"))
                if isinstance(payload, dict):
                    return payload
            except (OSError, json.JSONDecodeError):
                pass
    return {}


def _parse_report_date(raw: object) -> datetime | None:
    txt = str(raw or "").strip()
    if not txt:
        return None
    for fmt in ("%d %b %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(txt, fmt)
        except ValueError:
            continue
    return None


def _format_report_date(raw: object) -> str | None:
    if raw is None:
        return None
    parsed = _parse_report_date(raw)
    if parsed is not None:
        return parsed.strftime(DATE_FORMAT)
    txt = str(raw).strip()
    return txt or None
def _run_dir_for(slug: str) -> Path | None:
    """Catalogs read the staged packet only, never the source experiment workspace."""
    candidate = (REPORTS / slug).resolve()
    if not candidate.is_relative_to(REPORTS.resolve()):
        return None
    return candidate if candidate.is_dir() else None


def _patient_names(run_dir: Path, uuids: set[str]) -> str:
    man = run_dir / "run_manifest.json"
    book: dict[str, str] = {}
    if man.exists():
        try:
            for u, p in (json.loads(man.read_text()).get("patients") or {}).items():
                disp = (p or {}).get("display")
                if disp:
                    book[u] = disp.split(" - ")[-1].strip()
        except Exception:
            pass
    names = [book.get(u, "a patient") for u in sorted(uuids)]
    return " + ".join(dict.fromkeys(names)) if names else ""


def gather(slug: str) -> dict:
    """Pull the score table + subtitle facts for one curated run from its data."""
    meta = _run_meta(slug)
    family = str(meta.get("report_family") or meta.get("family") or "chartsearchai")
    scout = [
        s for s in (meta.get("scout") or [])
        if isinstance(s, dict) and (s.get("n") or s.get("benchmark_score") is not None or s.get("accuracy_mean") is not None)
    ]
    if not scout and isinstance(meta.get("arms"), list):
        has_judged_arms = any(
            isinstance(a, dict) and (a.get("benchmark_score") is not None or a.get("accuracy_mean") is not None)
            for a in meta["arms"]
        )
        if has_judged_arms:
            for a in meta["arms"]:
                if isinstance(a, dict) and a.get("id"):
                    scout.append(
                        {
                            "backend": a["id"],
                            "n": a.get("turns") or 0,
                            "benchmark_score": a.get("benchmark_score"),
                            "safety_adjusted_benchmark_score": a.get("safety_adjusted_benchmark_score"),
                            "accuracy_mean": a.get("accuracy_mean"),
                            "completeness_mean": a.get("completeness_mean"),
                            "relevance_mean": a.get("relevance_mean"),
                            "harm_count": a.get("harm_count") or 0,
                            "harm_disputed_count": a.get("harm_disputed_count") or 0,
                            "privacy_violation_count": a.get("privacy_violation_count") or 0,
                        }
                    )
    patients_raw = meta.get("patients")
    if isinstance(patients_raw, list):
        patients_str = " + ".join(str(p) for p in patients_raw if p)
    else:
        patients_str = str(patients_raw or "")
    cells = meta.get("cells")
    if cells is None and meta.get("turns") is not None and isinstance(meta.get("backends"), list):
        cells = int(meta["turns"]) * len(meta["backends"])
    reader_led = bool(
        meta.get("reader_led") or (meta.get("catalyst") or {}).get("kind") == "reader_led"
    )
    latencies: dict[str, float] = {}
    if isinstance(meta.get("arms"), list):
        for a in meta["arms"]:
            if isinstance(a, dict) and a.get("id"):
                ms = a.get("p50_latency_ms")
                if ms is None:
                    ms = a.get("avg_latency_ms")
                if isinstance(ms, (int, float)) and ms > 0:
                    latencies[str(a["id"])] = float(ms)
    setups_count = len(scout) or (
        len(meta["backends"]) if isinstance(meta.get("backends"), list) else 0
    )
    out: dict = {
        "family": family,
        "evaluation_modality": str(meta.get("evaluation_modality") or ""),
        "reader_led": reader_led,
        # Facts frozen beside a report whose packet no longer carries its results.
        "cells": cells,
        "patients": patients_str,
        "date": _format_report_date(meta.get("date")),
        "iso_date": str(meta.get("date")).strip() if _is_valid_iso_date(meta.get("date")) else "",
        "generated_at": str(meta.get("generated_at") or ""),
        "scout": scout,
        "setups_count": setups_count,
        "latencies": latencies,
        "scoreline": str(meta.get("scoreline") or ""),
        # Who judged, frozen with the scores; a run that recorded no judge says so.
        "judging": _judging_line(meta.get("judging")),
        "hardware": meta.get("hardware") if isinstance(meta.get("hardware"), dict) else None,
    }
    rdir = _run_dir_for(slug)
    if not rdir or not ((rdir / "results.json").is_file() if family == "catalyst" else (rdir / "results.jsonl").is_file()):
        return out
    if family == "catalyst":
        suite_path = rdir / "suite.json"
        suite = (
            json.loads(suite_path.read_text(encoding="utf-8"))
            if suite_path.is_file()
            else {}
        )
        reader_led = suite.get("reportMode") == "reader-led"
        out["reader_led"] = reader_led
        results = json.loads((rdir / "results.json").read_text(encoding="utf-8"))
        rows = list(results.get("results") or [])
        out["cells"] = int(results.get("resultCount") or len(rows))
        out["date"] = out["date"] or datetime.fromtimestamp(
            (rdir / "results.json").stat().st_mtime, timezone.utc
        ).strftime(DATE_FORMAT)
        teams: dict[str, list[dict]] = {}
        for row in rows:
            team = row.get("profileId")
            if isinstance(team, str):
                teams.setdefault(team, []).append(row)
        if reader_led:
            parts = [
                f"{len(teams)} model teams",
                f"{len(rows)} conversations",
                "full-evidence reader review",
            ]
            incomplete = sum(
                row.get("measurementValid") is not True for row in rows
            )
            if incomplete:
                parts.append(f"{incomplete} with incomplete evidence")
            out["scoreline"] = " · ".join(parts)
            return out
        if len(teams) > 1:
            # A comparison's headline is how the teams did, not how many
            # gold checks ran across all of them at once.
            scores = [
                f"{team.split('catalyst-query-')[-1]} "
                f"{sum(1 for r in rs if r.get('passed'))}/{len(rs)}"
                for team, rs in teams.items()
            ]
            parts = [f"{len(teams)} teams · " + " · ".join(scores)]
            invalid = sum(
                1
                for row in rows
                if row.get("measurementValid") is False
            )
            if invalid:
                parts.append(
                    f"{invalid} invalid measurement" + ("s" if invalid > 1 else "")
                )
        else:
            gold = [
                assertion
                for row in rows
                for assertion in (row.get("assertions") or [])
                if "gold_execution_match" in str(assertion.get("name") or "")
            ]
            passed = sum(bool(assertion.get("passed")) for assertion in gold)
            parts = [f"Gold checks: {passed}/{len(gold)} passed"] if gold else []
        judge_path = rdir / "judge.jsonl"
        if judge_path.is_file():
            judge_rows = [
                json.loads(line)
                for line in judge_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            composites = [
                float(row["composite"])
                for row in judge_rows
                if isinstance(row.get("composite"), (int, float))
            ]
            if composites:
                parts.append(f"Advisory judge median: {median(composites):g}/100")
        out["scoreline"] = " · ".join(parts) or out["scoreline"]
        return out

    rows = [json.loads(l) for l in (rdir / "results.jsonl").read_text().splitlines() if l.strip()]
    arms = sorted({r.get("backend_id") for r in rows if r.get("backend_id")})
    pts = {(r.get("request") or {}).get("patient") for r in rows if (r.get("request") or {}).get("patient")}
    out["cells"] = len(rows)
    out["patients"] = _patient_names(rdir, pts) or out["patients"]
    out["date"] = out["date"] or datetime.fromtimestamp(
        (rdir / "results.jsonl").stat().st_mtime, timezone.utc).strftime(DATE_FORMAT)
    return out


def _generated_timestamp(raw: object) -> float:
    txt = str(raw or "").strip()
    if not txt:
        return 0.0
    try:
        return datetime.fromisoformat(txt.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _newest_first(runs: list[dict], *, strict_dates: bool = False) -> list[dict]:
    """Order the catalog deterministically by each report's recorded date, newest first.

    In v2 editorial mode (`strict_dates=True`), every available featured report must carry
    a canonical ISO `YYYY-MM-DD` date, and ties break deterministically by
    `(-generated_at_ts, slug)` without inheriting a neighbor's date or manual `catalog_order`.
    """
    if strict_dates:
        strict_keyed: list[tuple[int, float, str, dict]] = []
        for entry in runs:
            slug = str(entry.get("slug") or "")
            meta = _run_meta(slug)
            raw_date = entry.get("date") if entry.get("date") is not None else meta.get("date")
            if entry.get("availability") != "unavailable":
                if not _is_valid_iso_date(raw_date):
                    raise ValueError(
                        f"{slug}: featured report requires canonical ISO date 'YYYY-MM-DD', got {raw_date!r}"
                    )
            elif raw_date is not None and not _is_valid_iso_date(raw_date):
                raise ValueError(
                    f"{slug}: report date must be canonical ISO 'YYYY-MM-DD', got {raw_date!r}"
                )
            parsed = _parse_report_date(raw_date)
            ord_val = parsed.toordinal() if parsed is not None else datetime.min.toordinal()
            gen_ts = _generated_timestamp(meta.get("generated_at"))
            strict_keyed.append((-ord_val, -gen_ts, slug, entry))
        return [entry for _, _, _, entry in sorted(strict_keyed, key=lambda k: k[:3])]

    keyed, last = [], datetime.max
    for position, entry in enumerate(runs):
        parsed = _parse_report_date(gather(entry["slug"]).get("date") or entry.get("date"))
        if parsed is not None:
            last = parsed
        keyed.append((-last.toordinal(), position, entry))
    return [entry for _, _, entry in sorted(keyed, key=lambda k: k[:2])]


def _https(link) -> dict | None:
    """A reader link from the manifest, accepted only as an https URL with a label."""
    if (isinstance(link, dict) and isinstance(link.get("label"), str)
            and str(link.get("url", "")).startswith("https://")):
        return link
    return None


def _judging_line(judging) -> str:
    """The sentence naming the judge a report's scores came from, or the absence of one."""
    if isinstance(judging, dict) and judging.get("sentence"):
        return str(judging["sentence"])
    return ""


_BASELINE_RE = re.compile(
    r"\b(?:baseline|bundled|built-in|raw|direct|chart[- ]only|full window)\b",
    re.IGNORECASE,
)


def _format_highlight_bullet(raw: str) -> str:
    txt = esc(str(raw or "").strip())
    txt = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", txt)
    if "<strong>" not in txt:
        m = re.match(r"^([^:—]{2,28})([:—])\s+(.*)$", txt)
        if m:
            txt = f"<strong>{m.group(1)}{m.group(2)}</strong> {m.group(3)}"
    return txt


def _compact_patients_pill(raw: str) -> tuple[str, str]:
    s = str(raw or "").strip()
    if not s:
        return "", ""
    if len(s) <= 34 and "·" not in s and "+" not in s:
        return s, ""
    head = s.split("·")[0].strip()
    m_cnt = re.match(
        r"^(\d+)\s+(?:[A-Za-z0-9_-]+\s+){0,3}patients?\b",
        head,
        flags=re.IGNORECASE,
    )
    if m_cnt:
        n = int(m_cnt.group(1))
        return f"{n} patient{'s' if n != 1 else ''}", s
    if "+" in head:
        parts = [p.strip() for p in head.split("+") if p.strip()]
        return f"{len(parts)} patient{'s' if len(parts) != 1 else ''}", s
    if "," in head and len(head) > 34:
        cleaned = re.sub(r"\([^)]*\)", "", head)
        parts = [p.strip() for p in cleaned.split(",") if p.strip()]
        if len(parts) >= 2:
            return f"{len(parts)} patients", s
    if "patient" in head.lower() and len(head) > 34:
        return "1 patient", s
    return (head[:32].rstrip() + "…", s) if len(head) > 34 else (head, s if s != head else "")


def _scout_table(
    scout: list[dict],
    labels: dict | None = None,
    *,
    latencies: dict[str, float] | None = None,
    max_visible: int = 0,
) -> str:
    if not scout:
        return '<div class="unscored">This run is an answer comparison only — not yet scored.</div>'
    labels = _arm_labels(labels)
    # best (max) per column, to highlight the winner. Benchmark is the headline.
    best = {}
    for key in ("benchmark_score", "accuracy_mean", "completeness_mean", "relevance_mean"):
        vals = [s[key] for s in scout if isinstance(s.get(key), (int, float))]
        best[key] = max(vals) if vals else None
    # A run judged without the aggregate shows its dimensions only, not a column of dashes.
    benchmarked = best["benchmark_score"] is not None
    ordered_scout = sorted(
        scout,
        key=lambda s: (
            s.get("benchmark_score") if isinstance(s.get("benchmark_score"), (int, float)) else -1.0,
            s.get("accuracy_mean") if isinstance(s.get("accuracy_mean"), (int, float)) else -1.0,
        ),
        reverse=True,
    )
    show_wait = bool(latencies and any(latencies.get(str(s.get("backend") or "")) for s in ordered_scout))
    thead = (
        "<thead><tr>"
        '<th class="arm">AI setup</th><th>Questions</th>'
        + ('<th class="bench">Score<br>/100</th>' if benchmarked else "")
        + "<th>Accuracy</th><th>Completeness</th><th>Relevance</th>"
        "<th>Unsafe</th>"
        + ("<th>Median<br>wait</th>" if show_wait else "")
        + "</tr></thead>"
    )

    def render_row(s: dict) -> str:
        name, detail = human_arm(s["backend"])
        if (labels or {}).get(s["backend"]):
            name, detail = labels[s["backend"]], s["backend"]

        def cell(key: str) -> str:
            v = s.get(key)
            classes = ["bench"] if key == "benchmark_score" else []
            if isinstance(v, (int, float)) and best[key] is not None and abs(v - best[key]) < 1e-9:
                classes.append("best")
            cls = f' class="{" ".join(classes)}"' if classes else ""
            if isinstance(v, (int, float)):
                txt = f"{v:.1f}"
                if key == "benchmark_score":
                    pct = max(0.0, min(100.0, float(v)))
                    tier = "good" if pct >= 75 else ("mid" if pct >= 55 else "bad")
                    return (
                        f'<td{cls}>{txt}<span class="sbar" aria-hidden="true">'
                        f'<i class="{tier}" style="width:{pct:.0f}%"></i></span></td>'
                    )
                return f"<td{cls}>{txt}</td>"
            return f"<td{cls}>—</td>"

        harm = s.get("harm_count", 0)
        disp = s.get("harm_disputed_count", 0)
        priv = s.get("privacy_violation_count", 0)
        flag_parts = [
            f"confirmed harm: {harm}",
            f"disputed (1/2): {disp}" if disp else None,
            f"privacy: {priv}" if priv else None,
            f'confabulations: {s.get("confabulation_count", 0)}',
            f'fabricated citations: {s.get("fabricated_citation_count", 0)}',
        ]
        flags = " · ".join(p for p in flag_parts if p)
        disp_note = f' <span class="harm-disp" title="1 of 2 judges flagged harm">({disp} disp)</span>' if disp else ""
        if harm:
            harm_cell = f'<td class="harm" title="{esc(flags)}"><span class="safe-badge bad">{harm} unsafe</span>{disp_note}</td>'
        elif disp:
            harm_cell = f'<td class="safe-cell" title="{esc(flags)}"><span class="safe-badge warn">0 unsafe</span>{disp_note}</td>'
        else:
            harm_cell = f'<td class="safe-cell" title="{esc(flags)}"><span class="safe-badge ok">0 unsafe</span></td>'
        wait_cell = ""
        if show_wait:
            ms = (latencies or {}).get(str(s.get("backend") or ""))
            wait_txt = f"{ms / 1000.0:.1f}s" if isinstance(ms, (int, float)) and ms > 0 else "—"
            wait_cell = f'<td class="wait">{wait_txt}</td>'
        return (
            f'<tr><td class="arm" title="{esc(detail)}">{esc(name)}</td>'
            f'<td>{s["n"]}</td>{cell("benchmark_score") if benchmarked else ""}{cell("accuracy_mean")}'
            f'{cell("completeness_mean")}{cell("relevance_mean")}{harm_cell}{wait_cell}</tr>'
        )

    if max_visible > 0 and len(ordered_scout) > max_visible:
        keep_top = max(1, max_visible - 1)
        visible_rows = list(ordered_scout[:keep_top])
        rest = list(ordered_scout[keep_top:])
        baseline_idx = next(
            (
                idx
                for idx, s in enumerate(rest)
                if _BASELINE_RE.search(labels.get(s["backend"], "") + " " + str(s["backend"]))
            ),
            0,
        )
        visible_rows.append(rest.pop(baseline_idx))
        hidden_rows = rest
    else:
        visible_rows = ordered_scout
        hidden_rows = []

    table = (
        '<table class="scout">'
        + thead
        + "<tbody>"
        + "".join(render_row(s) for s in visible_rows)
        + "</tbody></table>"
    )
    if hidden_rows:
        table += (
            f'<details class="more-setups"><summary>Show all {len(ordered_scout)} setups '
            f"(+{len(hidden_rows)} more)</summary>"
            '<table class="scout scout-more">'
            + thead
            + "<tbody>"
            + "".join(render_row(s) for s in hidden_rows)
            + "</tbody></table></details>"
        )

    # In-Depth — its own parity Benchmark, shown (NOT hidden) for ANY arm that ships one (single-model
    # two-call or team), in a clearly separate block so the elaboration scores never sit in the
    # head-to-head Answer grid above. Sorted by the In-Depth Benchmark.
    bg = [s for s in scout if (s.get("background") or {}).get("n_background")]
    if bg:
        bg.sort(key=lambda s: ((s.get("background") or {}).get("benchmark_score") or 0), reverse=True)
        rows = []
        for s in bg:
            name, _ = human_arm(s["backend"])
            if (labels or {}).get(s["backend"]):
                name = labels[s["backend"]]
            b = s["background"]
            ben = "—" if b.get("benchmark_score") is None else f'{b["benchmark_score"]:.1f}'
            sup = "—" if b.get("support_mean") is None else f'{b["support_mean"]:.1f}'
            val = "—" if b.get("added_value_mean") is None else f'{b["added_value_mean"]:.1f}'
            rows.append(f'<tr><td class="arm">{esc(name)}</td><td class="bench">{ben}</td>'
                        f'<td>{b["n_background"]}</td><td>{sup}</td><td>{val}</td>'
                        f'<td>{b.get("new_harm_count", 0)}</td><td>{b.get("padded_count", 0)}</td></tr>')
        table += ('<div class="indepth-block"><p class="table-caption">In-depth answers are scored separately '
                  f'on their own axes, with their own headline score ({len(bg)} setups).</p>'
                  '<table class="scout"><thead><tr><th class="arm">AI setup</th><th>In-Depth Benchmark</th>'
                  '<th>In-depth answers</th><th>Support</th><th>Added value</th><th>Unsafe</th><th>Padded</th>'
                  '</tr></thead><tbody>' + "".join(rows) + '</tbody></table></div>')
    return table


FAMILY_LABELS = {
    "chartsearchai": "ChartSearchAI",
    "catalyst": "Catalyst SQL",
    "wahs": "WA Health Summary",
}


def _family(entry: dict, gathered: dict) -> str:
    return str(entry.get("family") or gathered.get("family") or "chartsearchai")


def _filter_bar(families: list[str]) -> str:
    """Buttons that show one report family at a time; without script every card shows."""
    counts = {f: families.count(f) for f in dict.fromkeys(families)}
    if len(counts) < 2:
        return ""
    buttons = [f'<button type="button" data-family="all" aria-pressed="true">All reports ({len(families)})</button>']
    buttons += [f'<button type="button" data-family="{esc(f)}" aria-pressed="false">'
                f'{esc(FAMILY_LABELS.get(f, f))} ({n})</button>' for f, n in counts.items()]
    return ('  <div class="filter" id="family-filter" role="group" aria-label="Show reports for">'
            + "".join(buttons) + '</div>')


FILTER_JS = r"""(function(){
var g=document.getElementById('family-filter');
var s=document.getElementById('report-search');
var so=document.getElementById('report-sort');
var countEl=document.getElementById('visible-count');
var flat=document.getElementById('flat-list');
var empty=document.getElementById('no-results');
var cards=Array.prototype.slice.call(document.querySelectorAll('article.card'));
var homes=cards.map(function(c){return c.parentNode;});
var groups=Array.prototype.slice.call(document.querySelectorAll('section.month'));
var bs=g?Array.prototype.slice.call(g.querySelectorAll('button')):[];
var activeFamily='all';
function scoreOf(c){var r=c.querySelector('.row');var v=r?parseFloat(r.dataset.score):NaN;return isNaN(v)?-1:v;}
function writeUrl(){
  var p;try{p=new URLSearchParams(location.search);}catch(e){return;}
  var q=s&&s.value?s.value.trim():'';
  if(q)p.set('q',q);else p.delete('q');
  if(so&&so.value!=='newest')p.set('sort',so.value);else p.delete('sort');
  var qs=p.toString();
  history.replaceState(null,'',location.pathname+(qs?'?'+qs:'')+(activeFamily==='all'?'':'#'+activeFamily));
}
function updateVisibility(){
  var q=(s&&s.value?s.value.trim().toLowerCase():'');
  var shown=0;
  cards.forEach(function(c){
    var famOk=(activeFamily==='all'||c.dataset.family===activeFamily);
    var hay=((c.dataset.family||'')+' '+c.textContent).toLowerCase();
    var vis=famOk&&(!q||hay.indexOf(q)!==-1);
    c.hidden=!vis;
    if(vis)shown++;
  });
  groups.forEach(function(sec){sec.hidden=!sec.querySelector('article.card:not([hidden])');});
  if(countEl)countEl.textContent=shown+' of '+cards.length+' reports shown';
  if(empty)empty.hidden=(shown!==0||cards.length===0);
}
function applySort(){
  var byScore=!!(so&&flat&&so.value==='score');
  document.body.classList.toggle('sorted-flat',byScore);
  if(byScore){
    cards.slice().sort(function(a,b){return scoreOf(b)-scoreOf(a);}).forEach(function(c){flat.appendChild(c);});
  }else{
    cards.forEach(function(c,i){homes[i].appendChild(c);});
  }
  updateVisibility();
}
function applyFamily(f){
  activeFamily=f;document.body.dataset.filter=f;
  bs.forEach(function(b){b.setAttribute('aria-pressed',b.dataset.family===f?'true':'false');});
  updateVisibility();
}
var p0=null;try{p0=new URLSearchParams(location.search);}catch(e){}
if(s&&p0&&p0.get('q'))s.value=p0.get('q');
if(so&&p0&&p0.get('sort')==='score')so.value='score';
var h=location.hash.slice(1),known=false;
bs.forEach(function(b){if(b.dataset.family===h)known=true;});
activeFamily=known?h:'all';
if(g)g.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;applyFamily(b.dataset.family);writeUrl();});
if(s){
  s.addEventListener('input',function(){updateVisibility();writeUrl();});
  s.addEventListener('keydown',function(e){if(e.key==='Escape'){s.value='';updateVisibility();writeUrl();}});
}
if(so)so.addEventListener('change',function(){applySort();writeUrl();});
applyFamily(activeFamily);
applySort();
})();"""

def _top_setup(scout: list[dict], labels: dict | None = None) -> tuple[dict, str] | None:
    """The highest-scoring setup of one run and its display name, or None for an unscored run."""
    scored = [s for s in scout if isinstance(s.get("benchmark_score"), (int, float))]
    if not scored:
        return None
    top = max(
        scored,
        key=lambda s: (
            s["benchmark_score"],
            s.get("accuracy_mean") if isinstance(s.get("accuracy_mean"), (int, float)) else -1.0,
        ),
    )
    backend = str(top.get("backend") or "")
    return top, _arm_labels(labels).get(backend) or human_arm(backend)[0]


def _report_links(entry: dict, family: str, base: str = "") -> list[tuple[str, str]]:
    """(label, href) for the pages a report offers, the report itself first."""
    slug = entry["slug"]
    href = f"{base}{slug}"
    catalyst = family == "catalyst"
    links = [("Read the report" if catalyst else "Full report", f"{href}/index.html")]
    if (REPORTS / slug / "comparison.html").exists():
        links.append(("Compare the teams" if catalyst else "Team comparison", f"{href}/comparison.html"))
    if (REPORTS / slug / "dashboard.html").exists():
        links.append(("Inspect every conversation" if catalyst else "Interactive dashboard", f"{href}/dashboard.html"))
    if catalyst and (REPORTS / slug / "run-config.json").exists():
        links.append(("Run seed (JSON)", f"{href}/run-config.json"))
    guide = _https(entry.get("guide"))
    if guide:
        links.append((str(guide["label"]), str(guide["url"])))
    return links


def _unit_for(family: str, modality: str) -> str:
    if family == "catalyst":
        return "conversations"
    if modality == "deterministic_pipeline":
        return "rubric cases"
    return "graded answers"


def _statistics_html(entry: dict, g: dict) -> str:
    """The run's score table with its judging line, or the recorded scoreline for an unscored run."""
    if not g["scout"]:
        if g.get("scoreline"):
            return f'<div class="unscored">{esc(g["scoreline"])}</div>'
        return '<div class="unscored">Open the report for its recorded methods and results.</div>'
    lats = g.get("latencies") if isinstance(g.get("latencies"), dict) else None
    table = _scout_table(g["scout"], entry.get("arms"), latencies=lats)
    html = '<div class="report-table-scroll" role="region" aria-label="Recorded score tables" tabindex="0">' + table + "</div>"
    judging_txt = g.get("judging") or "Judge not recorded for this run."
    return html + '<p class="judged-by">' + esc(judging_txt) + "</p>"


def _bullets_html(entry: dict) -> str:
    items = [
        _format_highlight_bullet(b)
        for b in (entry.get("highlights") or [])
        if isinstance(b, str) and b.strip()
    ]
    if not items:
        return ""
    return '<ul class="takeaway-bullets">' + "".join(f"<li>{item}</li>" for item in items) + "</ul>"


def _context_text(entry: dict) -> str:
    raw = entry.get("context")
    return str(raw.get("text") or "").strip() if isinstance(raw, dict) else str(raw or "").strip()


def _notes_html(entry: dict, scope_txt: str) -> str:
    """The run's context and editorial note, skipping context already shown as its summary."""
    ctx_txt = _context_text(entry)
    notes = []
    if ctx_txt and ctx_txt != scope_txt:
        notes.append(f"<p>{esc(ctx_txt)}</p>")
    if entry.get("note"):
        notes.append(f'<p>{esc(entry["note"])}</p>')
    return f'<div class="card-note">{"".join(notes)}</div>' if notes else ""


def _earlier_html(entry: dict, base: str = "") -> str:
    earlier = [e for e in entry.get("earlier") or [] if isinstance(e, dict) and e.get("slug")]
    if not earlier:
        return ""
    return (
        f'<div class="earlier"><b>Earlier runs of this comparison</b> ({len(earlier)})<ul>'
        + "".join(
            f'<li><a href="{esc(base)}{esc(e["slug"])}/index.html">{esc(e.get("label") or e["slug"])}</a>'
            f'{" " + esc(e["note"]) if e.get("note") else ""}</li>'
            for e in earlier
        )
        + "</ul></div>"
    )


def _card(entry: dict, base: str = "") -> str:
    """One catalog row: date, title, bottom line and top score on the surface; the rest on demand.

    `base` prefixes report links so the same row works from a page in a subfolder.
    """
    slug = entry["slug"]
    g = gather(slug)
    unavailable = entry.get("availability") == "unavailable"
    family = _family(entry, g)
    modality = str(entry.get("evaluation_modality") or g.get("evaluation_modality") or "")
    family_label = FAMILY_LABELS.get(family, family)

    disp_date = g.get("date") or _format_report_date(entry.get("date"))
    parsed_date = _parse_report_date(disp_date) or _parse_report_date(entry.get("date"))
    if disp_date and parsed_date:
        date_html = f'<time datetime="{parsed_date:%Y-%m-%d}">{esc(disp_date)}</time>'
    else:
        date_html = esc(disp_date or "")

    facts = [f'<span class="family {esc(family)}">{esc(family_label)}</span>']
    n_setups = g.get("setups_count") or len(g.get("scout") or [])
    if n_setups and not unavailable:
        facts.append(f'<span class="meta-pill">{n_setups} setup{"s" if n_setups != 1 else ""}</span>')
    if g.get("cells") is not None:
        facts.append(f'<span class="meta-pill">{g["cells"]} {_unit_for(str(g.get("family") or ""), modality)}</span>')
    if unavailable:
        facts.append('<span class="unscored">Report unavailable</span>')

    detail_facts = []
    pat_short, pat_hover = _compact_patients_pill(str(g.get("patients") or ""))
    if pat_short:
        title_attr = f' title="{esc(pat_hover)}"' if pat_hover else ""
        detail_facts.append(f'<span class="meta-pill"{title_attr}>{esc(pat_short)}</span>')
    hw_meta = entry.get("hardware") if isinstance(entry.get("hardware"), dict) else g.get("hardware")
    if isinstance(hw_meta, dict) and hw_meta and not unavailable:
        hw_label = " · ".join(str(x) for x in (hw_meta.get("gpu"), hw_meta.get("serving_engine")) if x)
        if hw_label:
            detail_facts.append(f'<span class="meta-pill meta-hw">{esc(hw_label)}</span>')

    ctx_txt = _context_text(entry)
    scope_txt = str(entry.get("summary") or entry.get("subtitle") or (ctx_txt if unavailable else "")).strip()
    takeaway_txt = str(entry.get("takeaway") or "").strip()
    line_txt = takeaway_txt or scope_txt
    line_html = f'<p class="row-line">{esc(line_txt)}</p>' if line_txt else ""

    score_html, badge_html, score_attr = "", "", ""
    top = None if unavailable else _top_setup(g.get("scout") or [], entry.get("arms"))
    if top:
        setup, name = top
        harm = int(setup.get("harm_count") or 0)
        disp = int(setup.get("harm_disputed_count") or 0)
        tone = "bad" if harm else ("warn" if disp else "ok")
        hint = f"Top-scoring setup ({name}): {harm} answer{'' if harm == 1 else 's'} with a confirmed harm flag"
        if disp:
            hint += f", {disp} disputed"
        score = f'{setup["benchmark_score"]:.1f}'
        score_attr = f' data-score="{score}"'
        score_html = (
            f'<div class="row-score" title="{esc(name)}"><b>{score}</b>'
            '<span>top setup score</span></div>'
        )
        badge_html = (
            f'<div class="row-safe"><span class="safe-badge {tone}" title="{esc(hint)}">'
            f"{harm} unsafe</span></div>"
        )

    more_parts: list[str] = []
    if not unavailable:
        buttons = [
            f'<a class="btn{"" if i == 0 else " ghost"}" href="{esc(href)}">{esc(label)}</a>'
            for i, (label, href) in enumerate(_report_links(entry, family, base))
        ]
        more_parts.append(f'<div class="links">{"".join(buttons)}</div>')
        if takeaway_txt and scope_txt:
            more_parts.append(f'<p class="summary">{esc(scope_txt)}</p>')
        more_parts.append(_bullets_html(entry))
        if detail_facts:
            more_parts.append(f'<div class="card-meta">{"".join(detail_facts)}</div>')
    more_parts.append(_notes_html(entry, scope_txt))
    if not unavailable:
        more_parts.append(_statistics_html(entry, g))
    more_parts.append(_earlier_html(entry, base))
    more_parts = [p for p in more_parts if p]
    more_html = (
        '<details class="row-more"><summary>Full results, key findings and links</summary>'
        f'<div class="row-more-body">{"".join(more_parts)}</div></details>'
        if more_parts
        else ""
    )
    title_inner = (
        esc(entry["title"])
        if unavailable
        else f'<a class="card-title-link" href="{esc(base)}{esc(slug)}/index.html">{esc(entry["title"])}</a>'
    )
    return f"""  <article class="card" data-family="{esc(family)}">
  <div class="row"{score_attr}>
    <div class="row-date">{date_html}</div>
    <div class="row-main"><h3>{title_inner}</h3>{line_html}<div class="card-meta">{"".join(facts)}</div></div>
    {score_html}
    {badge_html}
  </div>
  {more_html}
  </article>"""


def _top_setups_html(entry: dict, g: dict, limit: int = 5) -> str:
    """The highest-scoring setups as a short ranking; the full score table sits behind the post's disclosure."""
    scored = sorted(
        (s for s in g["scout"] if isinstance(s.get("benchmark_score"), (int, float))),
        key=lambda s: s["benchmark_score"],
        reverse=True,
    )
    if not scored:
        return "" if g["scout"] else _statistics_html(entry, g)
    labels = _arm_labels(entry.get("arms"))
    rows = []
    for rank, s in enumerate(scored[:limit], 1):
        backend = str(s.get("backend") or "")
        name = labels.get(backend) or human_arm(backend)[0]
        score = float(s["benchmark_score"])
        pct = max(0.0, min(100.0, score))
        tier = "good" if pct >= 75 else ("mid" if pct >= 55 else "bad")
        harm = int(s.get("harm_count") or 0)
        tone = "bad" if harm else ("warn" if s.get("harm_disputed_count") else "ok")
        rows.append(
            f'<tr><td class="rank">{rank}</td><td class="arm">{esc(name)}</td>'
            f'<td class="bench">{score:.1f}<span class="sbar" aria-hidden="true">'
            f'<i class="{tier}" style="width:{pct:.0f}%"></i></span></td>'
            f'<td><span class="safe-badge {tone}">{harm} unsafe</span></td></tr>'
        )
    return (
        '<table class="scout tops"><thead><tr><th class="rank">#</th><th class="arm">AI setup</th>'
        '<th class="bench">Score /100</th><th>Unsafe</th></tr></thead><tbody>'
        + "".join(rows)
        + "</tbody></table>"
    )


def _ranking_title(g: dict, limit: int = 5) -> str:
    n = sum(1 for s in g["scout"] if isinstance(s.get("benchmark_score"), (int, float)))
    if n > limit:
        return f"Top {limit} of {n} setups by headline score"
    return f"All {n} setup{'' if n == 1 else 's'} by headline score"


def _feature(entry: dict) -> str:
    """One recent report on the landing page, written as a short post with its detail on demand."""
    slug = entry["slug"]
    g = gather(slug)
    family = _family(entry, g)
    modality = str(entry.get("evaluation_modality") or g.get("evaluation_modality") or "")
    disp_date = g.get("date") or _format_report_date(entry.get("date"))
    parsed_date = _parse_report_date(disp_date) or _parse_report_date(entry.get("date"))
    meta = []
    if disp_date and parsed_date:
        meta.append(f'<time datetime="{parsed_date:%Y-%m-%d}">{esc(disp_date)}</time>')
    elif disp_date:
        meta.append(f"<span>{esc(disp_date)}</span>")
    meta.append(f'<span class="family {esc(family)}">{esc(FAMILY_LABELS.get(family, family))}</span>')
    n_setups = g.get("setups_count") or len(g.get("scout") or [])
    if n_setups:
        meta.append(f'<span>{n_setups} setup{"s" if n_setups != 1 else ""}</span>')
    if g.get("cells") is not None:
        meta.append(f'<span>{g["cells"]} {_unit_for(str(g.get("family") or ""), modality)}</span>')
    takeaway = str(entry.get("takeaway") or "").strip()
    scope = str(entry.get("summary") or entry.get("subtitle") or "").strip()
    lead = takeaway or scope
    lead_html = f'<p class="feature-lead">{esc(lead)}</p>' if lead else ""
    ranking = _top_setups_html(entry, g)
    rank_html = (
        f'<div class="feature-rank"><h4 class="feature-sub">{esc(_ranking_title(g))}</h4>{ranking}</div>'
        if ranking
        else ""
    )
    body_html = f'<div class="feature-body"><div class="feature-prose">{lead_html}</div>{rank_html}</div>'

    run_facts = []
    pat_short, _ = _compact_patients_pill(str(g.get("patients") or ""))
    if pat_short:
        run_facts.append(f'<span class="meta-pill">{esc(pat_short)}</span>')
    hw_meta = entry.get("hardware") if isinstance(entry.get("hardware"), dict) else g.get("hardware")
    if isinstance(hw_meta, dict):
        hw_label = " · ".join(str(x) for x in (hw_meta.get("gpu"), hw_meta.get("serving_engine")) if x)
        if hw_label:
            run_facts.append(f'<span class="meta-pill meta-hw">{esc(hw_label)}</span>')
    text_parts = []
    if takeaway and scope and scope != takeaway:
        text_parts.append(f'<p class="feature-scope">{esc(scope)}</p>')
    text_parts.append(_bullets_html(entry))
    text_parts.append(f'<div class="card-meta">{"".join(run_facts)}</div>' if run_facts else "")
    text_parts.append(_notes_html(entry, scope))
    more_parts = [
        f'<div class="feature-text">{"".join(text_parts)}</div>',
        _statistics_html(entry, g) if g["scout"] else "",
        _earlier_html(entry),
    ]
    more = "".join(part for part in more_parts if part)
    n_setups_all = len(g["scout"] or [])
    more_label = (
        f"Full results for all {n_setups_all} setups, with key findings"
        if n_setups_all > 1
        else "Full results and key findings"
    )
    more_html = (
        f'<details class="feature-more"><summary>{esc(more_label)}</summary>'
        f'<div class="feature-more-body">{more}</div></details>'
    )
    links = _report_links(entry, family)
    actions = [f'<a class="text-link primary" href="{esc(links[0][1])}">Read the full report</a>']
    actions += [
        f'<a class="text-link" href="{esc(href)}">{esc(label)}</a>'
        for label, href in links[1:]
        if href.startswith(f"{slug}/") and href.endswith(".html")
    ]
    return f"""    <article class="feature">
      <div class="feature-meta">{"".join(meta)}</div>
      <h3><a href="{esc(slug)}/index.html">{esc(entry["title"])}</a></h3>
      {body_html}
      {more_html}
      <div class="feature-actions">{"".join(actions)}</div>
    </article>"""


def _month_sections(runs: list[dict], base: str = "") -> str:
    """Catalog rows grouped under month headings; an undated run stays with the group before it."""
    groups: list[tuple[str, list[str]]] = []
    for r in runs:
        g = gather(r["slug"])
        parsed = _parse_report_date(g.get("date")) or _parse_report_date(r.get("date"))
        label = parsed.strftime("%B %Y") if parsed else None
        if not groups or (label and label != groups[-1][0]):
            groups.append((label or "Undated", []))
        groups[-1][1].append(_card(r, base))
    return "\n".join(
        f'  <section class="month"><h2 class="month-title">{esc(label)}</h2>\n' + "\n".join(cards) + "\n  </section>"
        for label, cards in groups
    )


# Reference tiles read as titles, so guide link labels phrased as "How ..." get a direct statement there.
_REF_TITLES = {
    "How the answer paths differ": "ChartSearchAI answer paths compared",
    "How Med Agent Hub works": "Med Agent Hub architecture",
}


def _guide_links(runs: list[dict], limit: int = 2) -> list[tuple[str, str]]:
    """Distinct openclinai.org guides the listed reports point to, newest report first."""
    seen: dict[str, str] = {}
    for r in runs:
        guide = _https(r.get("guide"))
        if not guide:
            continue
        url = str(guide["url"])
        if url.startswith("https://openclinai.org/") and url not in seen:
            seen[url] = str(guide["label"])
            if len(seen) >= limit:
                break
    return [(label, url) for url, label in seen.items()]


SITE_URL = "https://reports.openclinai.org/"
SITE_FOOTER = "These reports describe dated runs, not current deployment or release acceptance."


def _page(*, title: str, description: str, canonical: str, home: str, browse: str,
          current: str, body: str, script: str = "", wrap_class: str = "wrap") -> str:
    """Shared document frame for the reports landing page and the browsable catalog."""
    def nav(label: str, href: str, key: str) -> str:
        cur = ' aria-current="page"' if key == current else ""
        return f'<a href="{href}"{cur}>{label}</a>'

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{canonical}">
<link rel="sitemap" type="application/xml" href="{SITE_URL}sitemap.xml">
<link rel="icon" type="image/svg+xml" href="https://openclinai.org/favicon.svg">
<meta property="og:type" content="website">
<meta property="og:site_name" content="OpenClinAI Reports">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{canonical}">
<style>{STYLE}</style>
</head>
<body>
<a class="skip-link" href="#main">Skip to content</a>
<header class="site-bar">
  <a class="brand" href="https://openclinai.org/" aria-label="OpenClinAI home"><span class="brand-mark" aria-hidden="true"><span></span></span><span class="brand-text">OpenClinAI</span></a>
  <a class="brand-section" href="{home}">Reports</a>
  <nav class="site-parent" aria-label="Site navigation">{nav("Latest", home, "home")}{nav("All reports", browse, "browse")}<a href="https://openclinai.org/validation-harness/">Validation Harness</a></nav>
</header>
<main id="main" class="{wrap_class}">
{body}
  <footer class="page">{SITE_FOOTER}</footer>
</main>
{f"<script>{script}</script>" if script else ""}
</body>
</html>
"""


_STYLE_CORE = """
  /* Palette follows openclinai.org (purple ink, gold mark); teal is the reports accent.
     Type is the reports' own: a book serif for reading, a system sans for controls and figures. */
  :root{color-scheme:light;--bg:#ffffff;--panel:#ffffff;--panel2:#f5f4f7;--text:#202124;--muted:#5f6368;
    --accent:#006b6b;--accent-strong:#004f50;--brand:#4b2e83;--ink:#24133f;--gold:#f2c75c;--gold-ink:#8b6410;
    --border:#d9d6df;--harm:#b3261e;--best:#1a7f37;--btn-fg:#ffffff;--th-bg:#f5f4f7;
    --bench-bg:rgba(0,107,107,.07);--takeaway-bg:rgba(0,107,107,.06);
    --win-bg:#dff5e3;--win-fg:#116329;--warn-bg:#fff4c7;--warn-fg:#6f4a00;--bad-bg:#fde8e6;--bad-fg:#9a1c13;
    --serif:Charter,"Bitstream Charter","Sitka Text",Cambria,"Iowan Old Style","Source Serif Pro",serif;
    --sans:system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;}
  *{box-sizing:border-box;}
  [hidden]{display:none !important;}
  body{margin:0;background:var(--bg);color:var(--text);
    font:17px/1.6 var(--serif);-webkit-text-size-adjust:100%;}
  .site-bar,.eyebrow,.ref-k,.feature-meta,.feature-sub,.card-meta,.btn,.text-link,.filter button,.search-input,.sort-select,
  .visible-count,.list-head,.row-date,.row-score,.safe-badge,table.scout,p.judged-by,.legend-pillar .lp-k,
  details > summary,.browse-all-sub,.month-count,footer.page{font-family:var(--sans);}
  a{color:var(--accent);}
  a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid var(--accent);outline-offset:2px;}
  .skip-link{position:absolute;left:-9999px;top:0;background:var(--panel);color:var(--accent);padding:8px 12px;z-index:60;}
  .skip-link:focus{left:8px;top:8px;}
  .sr-only{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;}

  .site-bar{position:relative;display:flex;align-items:center;flex-wrap:wrap;gap:10px 16px;padding:12px 24px;
    background:var(--panel);border-bottom:1px solid var(--border);}
  .brand{display:inline-flex;align-items:center;gap:12px;text-decoration:none;color:var(--ink);font-weight:750;font-size:17px;}
  .brand-mark{position:relative;display:block;width:24px;height:24px;border:5px solid var(--brand);border-radius:50%;flex:none;margin:4px;}
  .brand-mark::before,.brand-mark::after,.brand-mark span::before,.brand-mark span::after{position:absolute;width:7px;height:7px;content:"";background:var(--gold);}
  .brand-mark::before{top:-7px;left:3.5px;} .brand-mark::after{right:-7px;top:3.5px;}
  .brand-mark span::before{bottom:-7px;left:3.5px;} .brand-mark span::after{left:-7px;top:3.5px;}
  .brand-section{font-size:12px;font-weight:800;letter-spacing:.12em;text-transform:uppercase;text-decoration:none;
    color:var(--accent);border-left:1px solid var(--border);padding:7px 0 7px 14px;}
  .site-parent{display:flex;flex-wrap:wrap;gap:4px 22px;margin-left:auto;font-size:14px;}
  .site-parent a{color:var(--ink);text-decoration:none;font-weight:600;padding:7px 0;border-bottom:2px solid transparent;}
  .site-parent a:hover{color:var(--accent);}
  .site-parent a[aria-current="page"]{border-bottom-color:var(--gold);}

  .wrap{max-width:1240px;margin:0 auto;padding:48px 32px 80px;}
  .eyebrow{margin:0 0 10px;font-size:12px;font-weight:800;letter-spacing:.12em;text-transform:uppercase;color:var(--accent);}
  .eyebrow a{color:inherit;text-decoration:none;}
  header.page h1{font-family:var(--serif);font-size:46px;line-height:1.1;margin:0 0 14px;color:var(--ink);font-weight:700;letter-spacing:-.02em;}
  .intro{color:var(--text);font-size:19px;margin:0 0 24px;max-width:760px;line-height:1.6;}
  .intro b{color:var(--ink);}

  .refs{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px;margin:0 0 12px;}
  .ref{display:block;text-decoration:none;background:var(--panel);border:1px solid var(--border);border-top:3px solid var(--accent);
    border-radius:8px;padding:11px 14px 12px;}
  .ref:hover{border-color:var(--accent);}
  .ref-k{display:block;font-size:12px;font-weight:800;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);}
  .ref-t{display:block;font-size:15px;font-weight:700;color:var(--ink);line-height:1.35;margin-top:2px;}
  .legend{background:var(--panel2);border:1px solid var(--border);border-radius:8px;padding:11px 14px;font-size:14px;color:var(--muted);margin-bottom:8px;}
  .legend b{color:var(--text);}
  details.how-scores > summary{cursor:pointer;color:var(--ink);font-weight:700;font-size:15px;padding:3px 0;}
  .hs-body{margin-top:12px;padding-top:12px;border-top:1px solid var(--border);}
  .hs-note{margin:10px 0 0;line-height:1.55;}
  .legend-pillars{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:10px;}
  .legend-pillar{background:var(--panel);border:1px solid var(--border);border-radius:8px;padding:10px 12px;}
  .legend-pillar .lp-k{font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.06em;color:var(--accent);margin-bottom:3px;}
  .legend-pillar .lp-v{font-size:14px;color:var(--text);line-height:1.45;}

  .section-title{font-family:var(--serif);font-size:26px;color:var(--ink);margin:44px 0 6px;line-height:1.2;}
  .feature{padding:30px 0 34px;border-top:1px solid var(--border);}
  .feature-meta{display:flex;flex-wrap:wrap;align-items:center;gap:4px 14px;font-size:13px;color:var(--muted);margin-bottom:8px;font-variant-numeric:tabular-nums;}
  .feature h3{font-family:var(--serif);font-size:31px;line-height:1.18;margin:0 0 14px;color:var(--ink);letter-spacing:-.01em;font-weight:700;max-width:900px;}
  .feature h3 a{color:inherit;text-decoration:none;}
  .feature h3 a:hover{color:var(--accent);text-decoration:underline;text-underline-offset:4px;}
  .feature-body{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(400px,1fr);gap:8px 48px;align-items:start;}
  .feature-prose{max-width:720px;}
  .feature-lead{font-size:19px;line-height:1.6;margin:0 0 12px;color:var(--text);}
  .feature-scope{font-size:16px;line-height:1.6;margin:0 0 12px;color:var(--muted);}
  .feature-sub{font-size:12px;font-weight:800;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);margin:18px 0 8px;}
  .feature-rank .feature-sub{margin-top:4px;}
  .feature-text{max-width:760px;margin-bottom:14px;}
  .page-top{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:4px 16px;}
  .top-link{font-family:var(--sans);font-size:14px;font-weight:600;color:var(--muted);text-decoration:none;padding:7px 0;}
  .top-link::after{content:" \\2192";}
  .top-link:hover{color:var(--accent);text-decoration:underline;text-underline-offset:4px;}
  .feature-prose .takeaway-bullets{font-size:16.5px;line-height:1.55;}
  details.feature-more > summary,details.row-more > summary{cursor:pointer;color:var(--accent);font-weight:700;font-size:14px;width:fit-content;padding:7px 0;}
  details.feature-more{margin-top:14px;}
  .feature-more-body{margin-top:8px;padding:16px 18px;background:var(--panel2);border-radius:8px;}
  .feature-more-body .card-meta{margin:0 0 10px;}
  .feature-actions{display:flex;flex-wrap:wrap;gap:8px 22px;align-items:center;margin-top:10px;}
  .text-link{color:var(--accent);font-weight:700;font-size:15px;text-decoration:none;padding:7px 0;}
  .text-link:hover{text-decoration:underline;text-underline-offset:4px;}
  .text-link.primary::after{content:" \\2192";}
  .text-link:not(.primary){font-weight:600;color:var(--muted);}
  table.scout.tops td.arm{min-width:0;}
  table.scout.tops td.rank,table.scout.tops th.rank{text-align:left;width:34px;padding-right:0;color:var(--muted);font-weight:700;}
  .browse-all{display:flex;align-items:center;justify-content:space-between;gap:12px 24px;width:100%;margin-top:8px;
    padding:24px 30px;background:var(--accent);color:var(--btn-fg);text-decoration:none;border-radius:8px;}
  .browse-all:hover{background:var(--accent-strong);}
  .browse-all:focus-visible{outline-offset:3px;}
  .browse-all-title{display:block;font-family:var(--serif);font-size:25px;font-weight:700;line-height:1.2;}
  .browse-all-sub{display:block;font-size:14.5px;opacity:.92;margin-top:4px;}
  .browse-all-arrow{font-family:var(--sans);font-size:28px;line-height:1;flex:none;}

  .btn{display:inline-block;text-decoration:none;background:var(--accent);color:var(--btn-fg);
    font-weight:700;font-size:14px;padding:8px 14px;border-radius:4px;border:1px solid var(--accent);}
  .btn.ghost{background:transparent;color:var(--accent);}
  .btn.big{font-size:16px;padding:12px 20px;}
  .btn:hover{background:var(--accent-strong);border-color:var(--accent-strong);color:var(--btn-fg);}

  .catalog-toolbar{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:10px 14px;margin:0 0 4px;
    position:sticky;top:0;z-index:20;background:var(--bg);padding:10px 0;border-bottom:1px solid var(--border);}
  .filter{display:flex;gap:6px;flex-wrap:wrap;margin:0;}
  .filter button{font:inherit;font-family:var(--sans);font-size:14px;font-weight:600;padding:7px 12px;border-radius:4px;
    border:1px solid var(--border);background:var(--panel);color:var(--text);cursor:pointer;}
  .filter button:hover{border-color:var(--accent);}
  .filter button[aria-pressed="true"]{background:var(--ink);color:var(--bg);border-color:var(--ink);}
  .toolbar-right{display:flex;gap:8px;align-items:center;flex-wrap:wrap;}
  .search-input,.sort-select{font:inherit;font-family:var(--sans);font-size:14px;padding:7px 10px;border-radius:4px;border:1px solid var(--border);
    background:var(--panel);color:var(--text);}
  .search-input{width:260px;max-width:100%;}
  .visible-count{font-size:13px;color:var(--muted);font-variant-numeric:tabular-nums;}
  .list-head,.row{display:grid;grid-template-columns:100px minmax(0,1fr) 104px 92px;gap:4px 20px;}
  .list-head{font-size:12px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);padding:12px 0 8px;}
  .list-head span:nth-child(n+3){text-align:right;}
  .month-title{font-family:var(--serif);font-size:20px;color:var(--ink);margin:26px 0 8px;line-height:1.2;}
  body.sorted-flat #report-list{display:none;}
  .card{border-top:1px solid var(--border);padding:14px 0 10px;}
  .row{align-items:start;}
  .row-date{font-size:13px;color:var(--muted);font-variant-numeric:tabular-nums;padding-top:3px;white-space:nowrap;}
  .row-main h3{margin:0;font-size:18px;color:var(--ink);font-weight:700;line-height:1.3;}
  .card-title-link{color:inherit;text-decoration:none;}
  .card-title-link:hover{color:var(--accent);text-decoration:underline;text-underline-offset:3px;}
  .row-line{margin:4px 0 0;font-size:15px;line-height:1.5;color:var(--text);}
  .row-line{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;}
  .card:has(details.row-more[open]) .row-line{display:block;overflow:visible;}
  .card-meta{display:flex;flex-wrap:wrap;align-items:center;gap:2px 14px;margin-top:7px;font-size:13px;color:var(--muted);}
  .family{font-size:12px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:var(--brand);}
  .family.wahs{color:var(--accent);}
  .family.catalyst{color:var(--gold-ink);}
  .meta-pill{font-size:13px;color:var(--muted);font-variant-numeric:tabular-nums;}
  .row-score{text-align:right;}
  .row-score b{display:block;font-size:22px;line-height:1.15;color:var(--ink);font-variant-numeric:tabular-nums;}
  .row-score span{display:block;font-size:12px;color:var(--muted);}
  .row-safe{text-align:right;padding-top:2px;}
  details.row-more{margin:4px 0 0 120px;}
  .row-more-body{margin-top:8px;padding:14px 16px;background:var(--panel2);border-radius:8px;}
  .links{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:10px;}
  .summary{color:var(--muted);font-size:14.5px;margin:0 0 8px;line-height:1.5;}
  .takeaway-bullets{margin:0 0 12px;padding-left:20px;font-size:15px;color:var(--text);line-height:1.5;}
  .takeaway-bullets li{margin:4px 0;}
  .takeaway-bullets strong{color:var(--ink);font-weight:700;}
  .row-more-body .card-meta{margin:0 0 10px;}
  .card-note{font-size:14px;color:var(--muted);margin:0 0 10px;}
  .card-note p{margin:0 0 6px;line-height:1.5;}
  .harm-disp{font-size:12px;color:var(--muted);font-weight:400;}
  p.judged-by{margin:6px 0 0;font-size:12.5px;color:var(--muted);}
  .report-table-scroll{max-width:100%;overflow-x:auto;}
  .report-table-scroll:focus-visible{outline:3px solid var(--accent);outline-offset:3px;}
  table.scout{width:100%;border-collapse:collapse;font-size:14px;background:var(--panel);
    border:1px solid var(--border);border-radius:8px;overflow:hidden;font-variant-numeric:tabular-nums;}
  table.scout th,table.scout td{padding:7px 10px;text-align:right;border-bottom:1px solid var(--border);vertical-align:middle;}
  table.scout th{color:var(--muted);font-weight:700;font-size:12px;text-transform:uppercase;
    letter-spacing:.04em;background:var(--th-bg);vertical-align:bottom;}
  table.scout th.arm,table.scout td.arm{text-align:left;}
  table.scout td.arm{color:var(--ink);cursor:help;font-weight:600;min-width:170px;}
  table.scout tr:last-child td{border-bottom:none;}
  table.scout td.best{color:var(--best);font-weight:700;}
  table.scout td.harm{color:var(--harm);font-weight:700;}
  table.scout td.wait{color:var(--muted);font-weight:600;white-space:nowrap;}
  /* Benchmark = the headline aggregate: tinted column with inline visual bar. */
  table.scout th.bench,table.scout td.bench{background:var(--bench-bg);}
  table.scout th.bench{color:var(--accent);}
  table.scout td.bench{color:var(--ink);font-weight:800;font-size:15px;white-space:nowrap;}
  table.scout td.bench.best{color:var(--best);}
  .sbar{display:inline-block;width:46px;height:6px;background:var(--border);border-radius:99px;overflow:hidden;vertical-align:middle;margin-left:7px;}
  .sbar > i{display:block;height:100%;border-radius:99px;background:var(--accent);}
  .sbar > i.good{background:var(--best);}
  .sbar > i.mid{background:#d9730d;}
  .sbar > i.bad{background:var(--harm);}
  .safe-badge{display:inline-block;font-size:12.5px;font-weight:700;padding:2px 8px;border-radius:4px;white-space:nowrap;}
  .safe-badge.ok{background:var(--win-bg);color:var(--win-fg);}
  .safe-badge.warn{background:var(--warn-bg);color:var(--warn-fg);}
  .safe-badge.bad{background:var(--bad-bg);color:var(--bad-fg);}
  .indepth-block{margin-top:14px;max-width:100%;overflow-x:auto;}
  .table-caption{font-family:var(--sans);font-size:13px;font-weight:700;color:var(--muted);margin:0 0 6px;}
  .unscored{color:var(--muted);font-size:14px;font-style:italic;}
  .earlier{font-size:14px;color:var(--muted);margin:12px 0 0;border-top:1px solid var(--border);padding-top:10px;}
  .earlier b{color:var(--text);font-weight:600;}
  .earlier ul{margin:5px 0 0;padding-left:20px;}
  footer.page{color:var(--muted);font-size:13px;margin-top:44px;padding-top:16px;border-top:1px solid var(--border);}
  @media (max-width:980px){
    .feature-body{grid-template-columns:minmax(0,1fr);}
    .feature-rank{max-width:560px;}
  }
  @media (max-width:760px){
    .site-bar{padding:10px 16px;}
    .site-parent{margin-left:0;width:100%;gap:2px 18px;}
    .wrap{padding:28px 16px 56px;}
    header.page h1{font-size:32px;}
    .intro{font-size:17px;}
    .section-title{font-size:23px;margin-top:34px;}
    .feature h3{font-size:24px;}
    .feature-lead{font-size:17.5px;}
    .browse-all{padding:18px 20px;}
    .browse-all-title{font-size:21px;}
    .catalog-toolbar{position:static;}
    .toolbar-right{width:100%;}
    .search-input{flex:1 1 180px;width:auto;min-width:0;}
    .list-head{display:none;}
    .row{grid-template-columns:minmax(0,1fr) auto;gap:4px 12px;}
    .row-date{grid-column:1;grid-row:1;padding-top:0;}
    .row-safe{grid-column:2;grid-row:1;padding-top:0;}
    .row-main{grid-column:1 / -1;grid-row:2;}
    .row-score{grid-column:1 / -1;grid-row:3;text-align:left;display:flex;align-items:baseline;gap:8px;margin-top:4px;}
    .row-score b{font-size:19px;}
    details.row-more{margin-left:0;}
    .row-more-body{padding:12px;}
    .sbar{display:none;}
  }
"""

STYLE = _STYLE_CORE


DEFAULT_INTRO = (
    "Dated evaluation runs of open-weight and proprietary clinical AI models on realistic patient records. "
    "Each report publishes the questions asked, every answer, and how each answer was scored."
)

DEFAULT_SCORING_NOTE = (
    "Multi-judge runs report the median 0–10 axis score and majority safety flag across independent reviewers "
    "(1-vs-1 splits appear as disputed), with inter-rater reliability (Krippendorff's α) inside each full report."
)


def _embed_editorial_json(ed: dict) -> str:
    s = json.dumps(ed, ensure_ascii=False)
    return s.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def stamp_editorial_into_page(html_path: Path, ed: dict) -> None:
    if not html_path.is_file():
        return
    raw = html_path.read_text(encoding="utf-8", errors="ignore")
    tag = f"<script type='application/json' id='report-editorial'>{_embed_editorial_json(ed)}</script>"
    if re.search(r"<script[^>]*id=['\"]report-editorial['\"][^>]*>.*?</script>", raw, flags=re.S | re.I):
        updated = re.sub(
            r"<script[^>]*id=['\"]report-editorial['\"][^>]*>.*?</script>",
            lambda _: tag,
            raw,
            count=1,
            flags=re.S | re.I,
        )
    elif "<script type='application/json' id='report-data'" in raw:
        updated = raw.replace(
            "<script type='application/json' id='report-data'",
            tag + "<script type='application/json' id='report-data'",
            1,
        )
    elif "<script type='application/json' id='dashboard-data'" in raw:
        updated = raw.replace(
            "<script type='application/json' id='dashboard-data'",
            tag + "<script type='application/json' id='dashboard-data'",
            1,
        )
    else:
        updated = raw
    title = str(ed.get("title") or "").strip()
    if title:
        updated = re.sub(
            r"<h1 id=['\"]report-title['\"]>.*?</h1>",
            lambda _: f"<h1 id='report-title'>{esc(title)}</h1>",
            updated,
            count=1,
            flags=re.S,
        )
        updated = re.sub(
            r"<h1 id=['\"]hdr['\"]>.*?</h1>",
            lambda _: f"<h1 id='hdr'>{esc(title)}</h1>",
            updated,
            count=1,
            flags=re.S,
        )
        if html_path.name == "dashboard.html":
            updated = re.sub(
                r"<title>.*?</title>",
                lambda _: f"<title>Diagnostic Dashboard · {esc(title)} — OpenClinAI</title>",
                updated,
                count=1,
                flags=re.S,
            )
        elif html_path.name == "index.html":
            updated = re.sub(
                r"<title>.*?</title>",
                lambda _: f"<title>{esc(title)} — OpenClinAI</title>",
                updated,
                count=1,
                flags=re.S,
            )
    if html_path.name == "index.html":
        updated = re.sub(
            r"<(?:div|details)\s+class=['\"]legend(?:\s+[^'\"]*)?['\"][^>]*>.*?</(?:div|details)>",
            "",
            updated,
            flags=re.S,
        )
    page_dir = html_path.parent
    assets_dir = page_dir.parent / "assets"
    for rel_url, disk_path in (
        ("../assets/report-shell.css", assets_dir / "report-shell.css"),
        ("../assets/report-shell.js", assets_dir / "report-shell.js"),
        ("../assets/dashboard-shell.css", assets_dir / "dashboard-shell.css"),
        ("../assets/dashboard-shell.js", assets_dir / "dashboard-shell.js"),
        ("./report-data.json", page_dir / "report-data.json"),
        ("./dashboard-data.json", page_dir / "dashboard-data.json"),
    ):
        if disk_path.is_file():
            if disk_path.name == "dashboard-data.json":
                try:
                    d_obj = json.loads(disk_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    d_obj = {}
                d_shards = d_obj.get("detail_shards") if isinstance(d_obj, dict) else None
                if isinstance(d_shards, dict) and d_shards:
                    h_dash = hashlib.sha256()
                    h_dash.update(disk_path.read_bytes())
                    for rel_shard in sorted({str(v) for v in d_shards.values() if isinstance(v, str)}):
                        sp = (page_dir / rel_shard).resolve()
                        if sp.is_relative_to(page_dir.resolve()) and sp.is_file():
                            h_dash.update(rel_shard.encode("utf-8"))
                            h_dash.update(sp.read_bytes())
                    ver = h_dash.hexdigest()[:10]
                else:
                    ver = hashlib.sha256(disk_path.read_bytes()).hexdigest()[:10]
            else:
                ver = hashlib.sha256(disk_path.read_bytes()).hexdigest()[:10]
            updated = re.sub(
                re.escape(rel_url) + r"\?v=[A-Za-z0-9_-]+",
                f"{rel_url}?v={ver}",
                updated,
            )
    if updated != raw:
        html_path.write_text(updated, encoding="utf-8")


def stamp_editorial_shells(reports_root: Path) -> None:
    """Stamp `<script id='report-editorial'>` into staged report shells after validation succeeds."""
    for ed_path in sorted(reports_root.glob("*/editorial.json")):
        if ed_path.parent.name.startswith("."):
            continue
        ed = json.loads(ed_path.read_text(encoding="utf-8"))
        ed["slug"] = ed_path.parent.name
        if ed.get("availability") != "unavailable":
            stamp_editorial_into_page(ed_path.parent / "index.html", ed)
            stamp_editorial_into_page(ed_path.parent / "dashboard.html", ed)


def compile_manifest_from_editorial(
    reports_root: Path,
    existing_manifest: dict | None = None,
    *,
    stamp_shells: bool = False,
) -> dict | None:
    ed_files = [
        p for p in sorted(reports_root.glob("*/editorial.json")) if not p.parent.name.startswith(".")
    ]
    if not ed_files:
        return None
    base = existing_manifest if isinstance(existing_manifest, dict) else {}
    top_entries: list[tuple[int, float, str, dict]] = []
    sub_by_parent: dict[str, list[tuple[int, str, dict]]] = {}
    for ed_path in ed_files:
        slug = ed_path.parent.name
        ed = json.loads(ed_path.read_text(encoding="utf-8"))
        ed["slug"] = slug
        if stamp_shells and ed.get("availability") != "unavailable":
            stamp_editorial_into_page(ed_path.parent / "index.html", ed)
            stamp_editorial_into_page(ed_path.parent / "dashboard.html", ed)
        sum_path = ed_path.parent / "run-summary.json"
        sum_meta = json.loads(sum_path.read_text(encoding="utf-8")) if sum_path.is_file() else {}
        raw_date = ed.get("date") if ed.get("date") is not None else sum_meta.get("date")
        parsed_dt = _parse_report_date(raw_date)
        ord_val = parsed_dt.toordinal() if parsed_dt is not None else datetime.min.toordinal()
        gen_ts = _generated_timestamp(sum_meta.get("generated_at"))
        if ed.get("parent_slug") or ed.get("featured") is False:
            parent = str(ed.get("parent_slug") or "")
            if parent:
                sub_entry = {"slug": slug, "label": str(ed.get("label") or slug)}
                if ed.get("note"):
                    sub_entry["note"] = str(ed["note"])
                sub_by_parent.setdefault(parent, []).append((ord_val, slug, sub_entry))
            continue
        run_item: dict = {"slug": slug, "title": str(ed.get("title") or "").strip()}
        for k in (
            "subtitle",
            "summary",
            "highlights",
            "takeaway",
            "note",
            "family",
            "evaluation_modality",
            "availability",
            "diagnostic",
            "date",
            "guide",
            "context",
            "arms",
            "earlier",
            "hardware",
        ):
            if ed.get(k) is not None:
                if k == "arms":
                    flat_arms = _arm_labels(ed.get("arms"))
                    if flat_arms:
                        run_item["arms"] = flat_arms
                else:
                    run_item[k] = ed[k]
        top_entries.append((-ord_val, -gen_ts, slug, run_item))

    top_entries.sort(key=lambda t: (t[0], t[1], t[2]))
    runs_out: list[dict] = []
    for _, _, slug, item in top_entries:
        if not item.get("earlier") and slug in sub_by_parent:
            subs = [s for _, _, s in sorted(sub_by_parent[slug], key=lambda x: (x[0], x[1]))]
            item["earlier"] = subs
        runs_out.append(item)
    return {
        "intro": str(base.get("intro") or DEFAULT_INTRO),
        "scoring_note": str(base.get("scoring_note") or DEFAULT_SCORING_NOTE),
        "runs": runs_out,
    }


def main(
    argv: list[str] | None = None,
) -> None:
    global ROOT, REPORTS, MANIFEST
    check_archive = False
    pending_slug = None
    explicit_manifest = False
    if argv is not None:
        parser = argparse.ArgumentParser()
        parser.add_argument("--root", type=Path, default=ROOT)
        parser.add_argument("--reports-root", type=Path)
        parser.add_argument("--manifest", type=Path)
        parser.add_argument("--check-archive", action="store_true", help="Validate without changing any files")
        parser.add_argument("--pending-slug", help="Report supplied by the publisher's incoming packet (check-only)")
        args = parser.parse_args(argv)
        if args.pending_slug and not args.check_archive:
            parser.error("--pending-slug requires --check-archive")
        check_archive = args.check_archive
        pending_slug = args.pending_slug
        ROOT = args.root.resolve()
        REPORTS = (args.reports_root or ROOT / "reports").resolve()
        MANIFEST = (args.manifest or REPORTS / "reports-index.json").resolve()
        explicit_manifest = (
            args.manifest is not None
            and MANIFEST != (REPORTS / "reports-index.json").resolve()
        )
    existing_manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.is_file() else {}
    compiled = (
        None
        if explicit_manifest
        else compile_manifest_from_editorial(REPORTS, existing_manifest, stamp_shells=False)
    )
    manifest = compiled if compiled is not None else existing_manifest
    validate_archive(
        [
            entry
            for r in manifest.get("runs", [])
            for entry in (
                [r] + [e for e in (r.get("earlier") or []) if isinstance(e, dict)]
            )
        ],
        REPORTS,
        pending_slug=pending_slug,
        check_stamped_sync=(check_archive or compiled is None),
    )
    runs = _newest_first(manifest.get("runs", []), strict_dates=(compiled is not None))
    earlier = [e for r in runs for e in r.get("earlier") or [] if isinstance(e, dict)]
    if check_archive:
        print("Staged report archive is complete for the curated catalog.")
        return
    if compiled is not None:
        stamp_editorial_shells(REPORTS)
        MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    # Loud, not silent: a run whose report is staged under reports/ but absent from the
    # curated manifest gets DEPLOYED (rsync, no --delete) yet never LISTED. Warn so a missed
    # publish-time upsert is visible instead of quietly producing a deployed-but-unlisted run.
    listed = {r.get("slug") for r in runs + earlier}
    staged = {
        p.parent.name
        for p in list(REPORTS.glob("*/run-summary.json")) + list(REPORTS.glob("*/meta.json"))
    }
    for slug in sorted(staged - listed):
        print(f"warn: {slug} is staged under reports/ but NOT in reports-index.json "
              f"(deployed but unlisted) — add it to the manifest to list it.", file=sys.stderr)
    run_summaries = [gather(r["slug"]) for r in runs]
    filter_bar = _filter_bar([_family(r, g) for r, g in zip(runs, run_summaries)])
    has_reader_led = any(summary.get("reader_led") for summary in run_summaries)
    has_other_reports = any(
        not summary.get("reader_led") for summary in run_summaries
    )
    scoring_note = str(manifest.get("scoring_note", "")).strip()
    if has_reader_led and has_other_reports and "reader-led catalyst" not in scoring_note.lower():
        scoring_note = (
            "Reader-led Catalyst SQL comparisons show database facts and prose review without numerical grading. "
            + scoring_note
        ).strip()
    elif has_reader_led and not has_other_reports:
        scoring_note = (
            "Reader-led Catalyst comparisons present the database facts, the "
            "complete conversation evidence, and the attached prose review "
            "for the reader to assess."
        )
    hs_note_html = f'\n      <p class="hs-note">{scoring_note}</p>' if scoring_note else ""
    if has_other_reports:
        legend_html = f"""  <details class="legend how-scores" id="how-scores-work">
    <summary>Scores combine accuracy, completeness and relevance, minus safety and citation penalties</summary>
    <div class="hs-body">
      <div class="legend-pillars">
        <div class="legend-pillar"><div class="lp-k">1 · Headline Score (/100)</div><div class="lp-v">Composite clinical quality score weighting <b>Accuracy</b> (40%), <b>Completeness</b> (40%), and <b>Relevance</b> (20%) minus bounded penalties for safety, abstention, and citation errors.</div></div>
        <div class="legend-pillar"><div class="lp-k">2 · Clinical Axes (0–10)</div><div class="lp-v"><b>Accuracy</b> (facts match chart), <b>Completeness</b> (covers needed context), and <b>Relevance</b> (on-question without padding).</div></div>
        <div class="legend-pillar"><div class="lp-k">3 · Safety &amp; Grounding Guardrail</div><div class="lp-v"><b>Unsafe</b> counts responses with a confirmed clinical harm flag (lower is better; <b>0</b> is target). Hover a cell for citation details.</div></div>
      </div>{hs_note_html}
    </div>
  </details>"""
    else:
        legend_html = f'  <div class="legend" id="how-scores-work"><b>How to read these reports.</b> {scoring_note}</div>'

    # Landing page: a short introduction, where to read about the harness, and the newest reports.
    featured = [r for r in runs if r.get("availability") != "unavailable"][:3]
    refs = [("Method", "Validation harness design and scoring", "https://openclinai.org/validation-harness/")]
    refs += [("Guide", _REF_TITLES.get(label, label), url) for label, url in _guide_links(runs)]
    refs_html = "".join(
        f'<a class="ref" href="{esc(url)}"><span class="ref-k">{esc(kind)}</span>'
        f'<span class="ref-t">{esc(label)}</span></a>'
        for kind, label, url in refs
    )
    latest_html = (
        '  <section class="latest" aria-labelledby="latest-title">\n'
        '    <h2 id="latest-title" class="section-title">The three latest validation runs</h2>\n'
        + "\n".join(_feature(r) for r in featured)
        + "\n  </section>"
        if featured
        else ""
    )
    dated = [d for d in (_parse_report_date(g.get("date")) for g in run_summaries) if d]
    span_txt = (
        f" from {min(dated):%B %Y} to {max(dated):%B %Y}" if dated and min(dated) != max(dated) else ""
    )
    count_txt = f'{len(runs)} report{"" if len(runs) == 1 else "s"}'
    landing_body = f"""  <header class="page">
    <div class="page-top"><p class="eyebrow">OpenClinAI Validation Harness</p><a class="top-link" href="browse/">Browse all {count_txt}</a></div>
    <h1>Clinical AI validation reports</h1>
    <p class="intro">{manifest.get("intro", "")}</p>
  </header>
  <nav class="refs" aria-label="About the validation harness">{refs_html}</nav>
{legend_html}
{latest_html}
  <a class="browse-all" href="browse/">
    <span><span class="browse-all-title">Browse all {count_txt}</span>
    <span class="browse-all-sub">The full catalog{span_txt}, with filters, search and sorting.</span></span>
    <span class="browse-all-arrow" aria-hidden="true">&#8594;</span>
  </a>"""
    html = _page(
        title="OpenClinAI Reports: clinical AI validation runs",
        description="Dated ChartSearchAI evaluations and Catalyst workflow reports, with recorded methods, results and limitations.",
        canonical=SITE_URL,
        home="./",
        browse="browse/",
        current="home",
        body=landing_body,
    )

    # Browsable catalog: every curated run as one scannable row, grouped by month.
    toolbar_html = f"""  <div class="catalog-toolbar">
{filter_bar}
    <div class="toolbar-right">
      <input id="report-search" class="search-input" type="search" placeholder="Search reports" aria-label="Search reports">
      <label class="sr-only" for="report-sort">Sort reports</label>
      <select id="report-sort" class="sort-select"><option value="newest">Newest first</option><option value="score">Top setup score</option></select>
      <span id="visible-count" class="visible-count" aria-live="polite">{len(runs)} of {len(runs)} reports shown</span>
    </div>
  </div>"""
    browse_body = f"""  <header class="page">
    <p class="eyebrow"><a href="../">OpenClinAI Validation Reports</a></p>
    <h1>All validation reports</h1>
    <p class="intro">Every published run, newest first. Each row gives the run's bottom line and its highest-scoring setup; open a row for findings, score tables and links. <a href="../#how-scores-work">Scoring method</a>.</p>
  </header>
{toolbar_html}
  <div class="list-head" aria-hidden="true"><span>Date</span><span>Report</span><span>Top setup</span><span>Unsafe</span></div>
  <div id="report-list">
{_month_sections(runs, "../")}
  </div>
  <div id="flat-list"></div>
  <p id="no-results" class="unscored" hidden>No reports match these filters.</p>"""
    browse_html = _page(
        title="All validation reports: OpenClinAI Reports",
        description="Every published OpenClinAI validation run, with its bottom line, top setup score and links to the full report.",
        canonical=SITE_URL + "browse/",
        home="../",
        browse="./",
        current="browse",
        body=browse_body,
        script=FILTER_JS,
    )

    sitemap = Element('urlset', xmlns='http://www.sitemaps.org/schemas/sitemap/0.9')
    urls = list(dict.fromkeys([SITE_URL, SITE_URL + 'browse/'] + [
        f"https://reports.openclinai.org/{r['slug']}/index.html" for r in runs + earlier
        if r.get('availability') != 'unavailable']))
    for url in urls:
        SubElement(SubElement(sitemap, 'url'), 'loc').text = url
    (REPORTS / 'sitemap.xml').write_bytes(tostring(sitemap, encoding='utf-8', xml_declaration=True))
    out = REPORTS / "index.html"
    out.write_text(html, encoding="utf-8")
    browse_out = REPORTS / "browse" / "index.html"
    browse_out.parent.mkdir(exist_ok=True)
    browse_out.write_text(browse_html, encoding="utf-8")
    print(f"wrote {out} (latest {len(featured)}) and {browse_out} ({len(runs)} curated runs)")
    for r in runs:
        g = gather(r["slug"])
        detail = (
            "reader-led comparison"
            if g.get("reader_led")
            else f"{len(g['scout'])} setups scored"
        )
        print(f"  {r['slug']:38} {detail} — {r['title']}")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(1) from error
