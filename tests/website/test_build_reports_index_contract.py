"""Curated catalog contracts for staged packets and frozen model/score metadata.

Publication does not evaluate runs, resolve live model profiles or read source
experiment workspaces. Score-table rendering and packet boundaries stay covered.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_MOD_PATH = ROOT / "scripts" / "build-reports-index.py"


def _load():
    assert _MOD_PATH.exists(), "scripts/build-reports-index.py missing"
    spec = importlib.util.spec_from_file_location("build_reports_index_contract", _MOD_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _packet(reports: Path, slug: str) -> Path:
    packet = reports / slug
    packet.mkdir(parents=True)
    (packet / "index.html").write_text("<h1>Reviewed report</h1>", encoding="utf-8")
    return packet


@pytest.mark.parametrize("arm", [
    "med-agent-team-low", "med-agent-team-med", "med-agent-team-high",
    "med-agent-team-parity", "med-agent-team-12b",
])
def test_human_arm_preserves_recorded_team_identifiers(arm):
    bri = _load()
    assert bri.human_arm(arm) == (arm, arm)


def test_human_arm_preserves_validated_and_indepth_flags():
    bri = _load()
    arm = "med-agent-team-high-validated-indepth"
    assert bri.human_arm(arm) == (arm, arm)


def test_human_arm_does_not_infer_tier_from_prefix():
    bri = _load()
    assert bri.human_arm("med-agent-team-zzz") == ("med-agent-team-zzz", "med-agent-team-zzz")


def test_human_arm_preserves_single_indepth_identifier():
    bri = _load()
    assert bri.human_arm("single-12b-indepth") == ("single-12b-indepth", "single-12b-indepth")


def test_scout_table_preserves_frozen_single_model_identifier():
    bri = _load()
    html = bri._scout_table([{
        "backend": "gemma-4-12b · 12B · Q8_0", "n": 2, "benchmark_score": 75.0,
    }])
    assert 'title="gemma-4-12b · 12B · Q8_0"' in html
    assert '>gemma-4-12b · 12B · Q8_0</td>' in html
    assert 'class="bench best">75.0' in html


def test_gather_preserves_frozen_scores_without_evaluating(tmp_path, monkeypatch):
    bri = _load()
    packet = _packet(tmp_path, "recorded-team")
    scout = [{"backend": "med-agent-team-low", "n": 1,
              "benchmark_score": 73.0, "harm_count": 1}]
    (packet / "meta.json").write_text(json.dumps({"scout": scout}), encoding="utf-8")
    (packet / "results.jsonl").write_text(
        json.dumps({"backend_id": "a-new-model", "request": {"patient": "p1"}}) + "\n",
        encoding="utf-8",
    )
    (packet / "run_manifest.json").write_text(
        json.dumps({"patients": {"p1": {"display": "p1 - Fixture Patient"}}}), encoding="utf-8",
    )
    monkeypatch.setattr(bri, "REPORTS", tmp_path)
    gathered = bri.gather("recorded-team")
    assert gathered["scout"] == scout
    assert gathered["cells"] == 1
    assert gathered["patients"] == "Fixture Patient"
    html = bri._card({"slug": "recorded-team", "title": "Recorded team"})
    assert "med-agent-team-low" in html
    assert "a-new-model" not in html
    assert 'class="harm"' in html


def test_scout_table_escapes_recorded_model_metadata():
    bri = _load()
    html = bri._scout_table([{"backend": 'unknown <model> & "profile"', "n": 1}])
    assert 'unknown &lt;model&gt; &amp; &quot;profile&quot;' in html
    assert '<model>' not in html


def _stub_human_arm(monkeypatch, bri):
    monkeypatch.setattr(bri, "human_arm", lambda arm: (f"Name {arm}", f"detail {arm}"))


def test_scout_table_unscored_fallback():
    bri = _load()
    html = bri._scout_table([])
    assert "not yet scored" in html
    assert "<table" not in html


def test_scout_table_marks_best_and_harm(monkeypatch):
    bri = _load()
    _stub_human_arm(monkeypatch, bri)
    scout = [
        {"backend": "a", "n": 5, "benchmark_score": 80.0, "accuracy_mean": 8.0,
         "completeness_mean": 7.0, "relevance_mean": 9.0, "harm_count": 0,
         "confabulation_count": 0, "fabricated_citation_count": 0},
        {"backend": "b", "n": 5, "benchmark_score": 60.0, "accuracy_mean": 6.0,
         "completeness_mean": 6.0, "relevance_mean": 6.0, "harm_count": 2,
         "confabulation_count": 1, "fabricated_citation_count": 0},
    ]
    html = bri._scout_table(scout)
    assert 'class="bench best">80.0' in html
    assert 'class="harm"' in html
    assert "harm: 2 · confabulations: 1 · fabricated citations: 0" in html
    assert "Name a" in html and "Name b" in html


def test_scout_table_renders_indepth_block_for_arms_with_background(monkeypatch):
    bri = _load()
    _stub_human_arm(monkeypatch, bri)
    scout = [
        {"backend": "team", "n": 4, "benchmark_score": 70.0, "accuracy_mean": 7.0,
         "completeness_mean": 7.0, "relevance_mean": 7.0, "harm_count": 0,
         "confabulation_count": 0, "fabricated_citation_count": 0,
         "background": {"n_background": 4, "benchmark_score": 88.5, "support_mean": 9.0,
                        "added_value_mean": 8.0, "new_harm_count": 0, "padded_count": 1}},
        {"backend": "single", "n": 4, "benchmark_score": 65.0, "accuracy_mean": 6.5,
         "completeness_mean": 6.5, "relevance_mean": 6.5, "harm_count": 0,
         "confabulation_count": 0, "fabricated_citation_count": 0, "background": {}},
    ]
    html = bri._scout_table(scout)
    assert "In-Depth Benchmark" in html
    assert "scored separately on" in html
    assert "88.5" in html
    assert "70.0" in html and "65.0" in html


def test_scout_table_no_indepth_block_when_no_background(monkeypatch):
    bri = _load()
    _stub_human_arm(monkeypatch, bri)
    scout = [{"backend": "x", "n": 3, "benchmark_score": 50.0, "accuracy_mean": 5.0,
              "completeness_mean": 5.0, "relevance_mean": 5.0, "harm_count": 0,
              "confabulation_count": 0, "fabricated_citation_count": 0}]
    assert "In-Depth Benchmark" not in bri._scout_table(scout)


def test_main_writes_curated_index_and_warns_on_staged_but_unlisted(tmp_path, monkeypatch, capsys):
    bri = _load()
    reports = tmp_path / "reports"
    for slug in ("listed-run", "second-run", "ghost-run"):
        packet = _packet(reports, slug)
        (packet / "meta.json").write_text("{}", encoding="utf-8")
    manifest = tmp_path / "reports-index.json"
    manifest.write_text(json.dumps({
        "intro": "hello", "scoring_note": "note",
        "runs": [{"slug": "second-run", "title": "Second Run"},
                 {"slug": "listed-run", "title": "Listed Run", "summary": "s", "takeaway": "t"}],
    }), encoding="utf-8")
    monkeypatch.setattr(bri, "REPORTS", reports)
    monkeypatch.setattr(bri, "MANIFEST", manifest)
    bri.main()
    html = (reports / "index.html").read_text(encoding="utf-8")
    assert "hello" in html
    assert html.index("Second Run") < html.index("Listed Run")
    assert "ghost-run" not in html
    assert "ghost-run is staged" in capsys.readouterr().err


def test_index_lists_newest_first_by_recorded_date_and_keeps_undated_entries_in_place(tmp_path, monkeypatch):
    bri = _load()
    reports = tmp_path / "reports"
    for slug, meta in (("june", {"date": "7 Jun 2026"}), ("august", {"date": "25 Aug 2026"}),
                       ("undated", {}), ("october", {"date": "22 Oct 2026"})):
        (_packet(reports, slug) / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    manifest = tmp_path / "reports-index.json"
    manifest.write_text(json.dumps({"runs": [
        {"slug": "june", "title": "June"}, {"slug": "august", "title": "August"},
        {"slug": "undated", "title": "Undated"}, {"slug": "october", "title": "October"}]}), encoding="utf-8")
    monkeypatch.setattr(bri, "REPORTS", reports)
    monkeypatch.setattr(bri, "MANIFEST", manifest)
    bri.main()
    html = (reports / "browse" / "index.html").read_text(encoding="utf-8")
    rows = html.split('id="report-list"', 1)[1]
    titles = sorted(("October</a>", "August</a>", "Undated</a>", "June</a>"), key=rows.index)
    assert titles == ["October</a>", "August</a>", "Undated</a>", "June</a>"]


def test_index_offers_a_family_filter_when_both_families_are_listed(tmp_path, monkeypatch):
    bri = _load()
    reports = tmp_path / "reports"
    for slug in ("chart-a", "chart-b", "sql-run"):
        (_packet(reports, slug) / "meta.json").write_text("{}", encoding="utf-8")
    manifest = tmp_path / "reports-index.json"
    manifest.write_text(json.dumps({"runs": [
        {"slug": "chart-a", "title": "A"}, {"slug": "chart-b", "title": "B"},
        {"slug": "sql-run", "title": "S", "family": "catalyst"}]}), encoding="utf-8")
    monkeypatch.setattr(bri, "REPORTS", reports)
    monkeypatch.setattr(bri, "MANIFEST", manifest)
    bri.main()
    html = (reports / "browse" / "index.html").read_text(encoding="utf-8")
    assert 'data-family="all" aria-pressed="true">All reports (3)' in html
    assert 'data-family="chartsearchai" aria-pressed="false">ChartSearchAI (2)' in html
    assert 'data-family="catalyst" aria-pressed="false">Catalyst SQL (1)' in html
    assert html.count('<article class="card" data-family="chartsearchai">') == 2
    assert html.count('<article class="card" data-family="catalyst">') == 1
    # One family alone needs no filter.
    manifest.write_text(json.dumps({"runs": [{"slug": "chart-a", "title": "A"}]}), encoding="utf-8")
    bri.main()
    assert '<div class="filter"' not in (reports / "browse" / "index.html").read_text(encoding="utf-8")


def test_card_includes_gather_facts_and_dashboard_link(tmp_path, monkeypatch):
    bri = _load()
    reports = tmp_path / "reports"
    packet = _packet(reports, "fact-run")
    (packet / "dashboard.html").write_text("<html></html>", encoding="utf-8")
    monkeypatch.setattr(bri, "REPORTS", reports)
    monkeypatch.setattr(bri, "gather", lambda slug: {
        "patients": "12 patients", "cells": 24, "date": "2026-07-21", "scout": [],
    })
    html = bri._card({"slug": "fact-run", "title": "Fact Run", "summary": "summary", "takeaway": "take"})
    assert "12 patients" in html
    assert "24 graded answers" in html
    assert "2026-07-21" in html
    assert 'href="fact-run/dashboard.html"' in html


def test_reports_pages_are_light_only_without_a_theme_toggle(tmp_path, monkeypatch):
    bri = _load()
    reports = tmp_path / "reports"
    reports.mkdir()
    manifest = tmp_path / "reports-index.json"
    manifest.write_text(json.dumps({"intro": "i", "scoring_note": "n", "runs": []}), encoding="utf-8")
    monkeypatch.setattr(bri, "REPORTS", reports)
    monkeypatch.setattr(bri, "MANIFEST", manifest)
    bri.main()
    for page in (reports / "index.html", reports / "browse" / "index.html"):
        html = page.read_text(encoding="utf-8")
        assert "color-scheme:light" in html
        assert "theme-toggle" not in html
        assert 'data-theme="dark"' not in html
        assert "prefers-color-scheme" not in html
        assert "localStorage" not in html


def test_card_renders_meta_scoreline_instead_of_unscored_disclaimer(tmp_path, monkeypatch):
    bri = _load()
    reports = tmp_path / "reports"
    packet = _packet(reports, "catalyst-run")
    (packet / "meta.json").write_text(json.dumps({
        "run_path": "does-not-resolve", "scoreline": "12/12 conversations passed - 384 assertions",
    }), encoding="utf-8")
    monkeypatch.setattr(bri, "REPORTS", reports)
    html = bri._card({"slug": "catalyst-run", "title": "T", "summary": "S"})
    assert "384 assertions" in html
    assert "not yet scored" not in html


def test_run_dir_for_rejects_packet_traversal(tmp_path, monkeypatch):
    bri = _load()
    reports = tmp_path / "reports"
    reports.mkdir()
    outside = tmp_path / "private-run"
    outside.mkdir()
    (outside / "results.jsonl").write_text(
        json.dumps({"backend_id": "private-model"}) + "\n", encoding="utf-8",
    )
    monkeypatch.setattr(bri, "REPORTS", reports)
    assert bri._run_dir_for("../private-run") is None
    assert bri._run_dir_for(str(outside)) is None
    assert bri.gather("../private-run")["cells"] is None


def test_catalyst_gather_uses_exact_staged_packet_not_source_workspace(tmp_path, monkeypatch):
    bri = _load()
    reports = tmp_path / "external-publication"
    packet = _packet(reports, "catalyst-run")
    source = tmp_path / "source-workspace"
    source.mkdir()
    (source / "results.json").write_text("not publishable JSON", encoding="utf-8")
    (packet / "meta.json").write_text(json.dumps({
        "report_family": "catalyst", "run_path": "../source-workspace",
        "suite_id": "suite-1", "suite_sha256": "a" * 64,
    }), encoding="utf-8")
    (packet / "results.json").write_text(json.dumps({
        "resultCount": 2, "passedCount": 1,
        "results": [{"assertions": [
            {"name": "base_gold_execution_match", "passed": True},
            {"name": "successor_gold_execution_match", "passed": False},
        ]}],
    }), encoding="utf-8")
    (packet / "judge.jsonl").write_text(
        json.dumps({"composite": 80}) + "\n" + json.dumps({"composite": 100}) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(bri, "ROOT", tmp_path / "unrelated-owner")
    monkeypatch.setattr(bri, "REPORTS", reports)
    assert bri._run_dir_for("catalyst-run") == packet.resolve()
    gathered = bri.gather("catalyst-run")
    assert gathered["family"] == "catalyst"
    assert gathered["cells"] == 2
    assert gathered["scout"] == []
    assert gathered["scoreline"] == "Gold checks: 1/2 passed · Advisory judge median: 90/100"
    html = bri._card({"slug": "catalyst-run", "title": "Catalyst", "summary": "S"})
    assert "Catalyst SQL" in html
    assert "2 conversations" in html


def test_run_dir_for_rejects_symlink_outside_publication_packets(tmp_path, monkeypatch):
    bri = _load()
    reports = tmp_path / "reports"
    reports.mkdir()
    outside = tmp_path / "private-run"
    outside.mkdir()
    (outside / "results.json").write_text("private results", encoding="utf-8")
    (reports / "bad").symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(bri, "REPORTS", reports)
    assert bri._run_dir_for("bad") is None
    assert bri.gather("bad")["cells"] is None


def test_the_decision_document_is_reachable_from_the_index(tmp_path, monkeypatch):
    bri = _load()
    reports = tmp_path / "reports"
    packet = _packet(reports, "cmp-run")
    (packet / "comparison.html").write_text("<html></html>", encoding="utf-8")
    monkeypatch.setattr(bri, "REPORTS", reports)
    monkeypatch.setattr(bri, "gather", lambda slug: {
        "patients": "", "cells": 36, "date": "2026-08-25", "scout": [], "family": "catalyst",
    })
    html = bri._card({"slug": "cmp-run", "title": "Cmp", "summary": "s"})
    assert 'href="cmp-run/comparison.html"' in html
    assert "Compare the teams" in html
    assert "Read the report" in html


def test_a_comparison_run_says_how_the_teams_did_on_the_index(tmp_path, monkeypatch):
    bri = _load()
    reports = tmp_path / "reports"
    packet = _packet(reports, "cmp")
    (packet / "meta.json").write_text(json.dumps({"report_family": "catalyst"}), encoding="utf-8")

    def row(team, passed, valid=True):
        return {"profileId": team, "passed": passed, "measurementValid": valid,
                "assertions": [{"name": "successor_gold_execution_match", "passed": passed}]}

    (packet / "results.json").write_text(json.dumps({"resultCount": 4, "results": [
        row("team-a", True), row("team-a", True),
        row("team-b", True), row("team-b", False, valid=False),
    ]}), encoding="utf-8")
    monkeypatch.setattr(bri, "REPORTS", reports)
    gathered = bri.gather("cmp")
    assert "2 teams" in gathered["scoreline"]
    assert "team-a 2/2" in gathered["scoreline"]
    assert "team-b 1/2" in gathered["scoreline"]
    assert "1 invalid measurement" in gathered["scoreline"]
    assert gathered["scoreline"] in bri._card({"slug": "cmp", "title": "Comparison"})


def test_a_catalyst_card_links_the_staged_run_seed(tmp_path, monkeypatch):
    bri = _load()
    reports = tmp_path / "reports"
    packet = _packet(reports, "seeded-run")
    (packet / "run-config.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(bri, "REPORTS", reports)
    monkeypatch.setattr(bri, "gather", lambda slug: {
        "patients": "", "cells": 36, "date": "2026-08-25", "scout": [], "family": "catalyst",
    })
    html = bri._card({"slug": "seeded-run", "title": "Seeded", "summary": "s"})
    assert 'href="seeded-run/run-config.json"' in html
    assert "Run seed (JSON)" in html


@pytest.mark.parametrize("existing_catalog", [False, True])
def test_partial_archive_build_fails_before_catalog_or_sitemap_changes(tmp_path, monkeypatch, existing_catalog):
    bri = _load()
    reports = tmp_path / "reports"
    _packet(reports, "available")
    if existing_catalog:
        (reports / "index.html").write_text("Previous live catalog")
        (reports / "sitemap.xml").write_text("Previous live sitemap")
    manifest = tmp_path / "reports-index.json"
    manifest.write_text(json.dumps({"runs": [
        {"slug": "available", "title": "Available"},
        {"slug": "archived-elsewhere", "title": "Live archive"},
        {"slug": "unavailable", "title": "Retained history", "availability": "unavailable"},
    ]}))
    before = {path.relative_to(tmp_path): path.read_bytes()
              for path in tmp_path.rglob("*") if path.is_file()}
    with pytest.raises(ValueError, match="incomplete staged report archive.*archived-elsewhere"):
        bri.main(["--reports-root", str(reports), "--manifest", str(manifest)])
    after = {path.relative_to(tmp_path): path.read_bytes()
             for path in tmp_path.rglob("*") if path.is_file()}
    assert after == before


def test_check_only_allows_incoming_slug_without_creating_files(tmp_path, capsys):
    bri = _load()
    reports = tmp_path / "absent-reports"
    manifest = tmp_path / "reports-index.json"
    manifest.write_text(json.dumps({"runs": [
        {"slug": "incoming", "title": "Replacement"},
        {"slug": "unavailable", "title": "History", "availability": "unavailable"},
    ]}))
    before = manifest.read_bytes()
    bri.main(["--reports-root", str(reports), "--manifest", str(manifest),
              "--check-archive", "--pending-slug", "incoming"])
    assert "archive is complete" in capsys.readouterr().out
    assert not reports.exists()
    assert manifest.read_bytes() == before
    # The real build must validate the incoming packet after staging.
    with pytest.raises(ValueError, match="missing index.html for: incoming"):
        bri.main(["--reports-root", str(reports), "--manifest", str(manifest)])
    assert not reports.exists()


def test_pending_slug_is_restricted_to_check_only(tmp_path):
    bri = _load()
    with pytest.raises(SystemExit) as error:
        bri.main(["--pending-slug", "incoming"])
    assert error.value.code == 2


@pytest.mark.parametrize("slug", ["../outside", "/absolute", "UPPER"])
def test_archive_validation_rejects_invalid_curated_slugs(tmp_path, slug):
    bri = _load()
    with pytest.raises(ValueError, match="invalid curated report slug"):
        bri.validate_archive([{"slug": slug}], tmp_path)


def test_archive_validation_cannot_use_a_report_outside_the_archive(tmp_path):
    bri = _load()
    reports = tmp_path / "reports"
    reports.mkdir()
    outside = _packet(tmp_path / "private", "outside")
    (reports / "linked").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="missing index.html for: linked"):
        bri.validate_archive([{"slug": "linked"}], reports)


@pytest.mark.parametrize("staged", [False, True])
def test_explicitly_unavailable_report_stays_unlinked_even_if_staged(tmp_path, staged):
    bri = _load()
    reports = tmp_path / "reports"
    reports.mkdir()
    if staged:
        _packet(reports, "unavailable")
    manifest = tmp_path / "reports-index.json"
    manifest.write_text(json.dumps({"runs": [
        {"slug": "unavailable", "title": "History", "availability": "unavailable"},
    ]}))
    bri.main(["--reports-root", str(reports), "--manifest", str(manifest)])
    catalog = (reports / "browse" / "index.html").read_text()
    assert "History" in catalog
    assert "Report unavailable" in catalog
    assert "unavailable/index.html" not in catalog
    assert "unavailable/index.html" not in (reports / "index.html").read_text()
    assert "/unavailable/index.html" not in (reports / "sitemap.xml").read_text()


def test_card_labels_setups_and_lists_earlier_runs(tmp_path, monkeypatch):
    bri = _load()
    reports = tmp_path / "reports"
    packet = _packet(reports, "current-run")
    _packet(reports, "earlier-run")
    (packet / "meta.json").write_text(json.dumps({"scout": [
        {"backend": "bundled-arm", "n": 1, "benchmark_score": 59.8, "accuracy_mean": 6.0},
        {"backend": "hub-arm", "n": 1, "benchmark_score": 78.9, "accuracy_mean": 9.0, "harm_count": 1},
    ]}), encoding="utf-8")
    monkeypatch.setattr(bri, "REPORTS", reports)
    html = bri._card({
        "slug": "current-run", "title": "Current",
        "arms": {"bundled-arm": "Bundled"},
        "guide": {"label": "How the paths differ", "url": "https://example.org/paths/"},
        "earlier": [{"slug": "earlier-run", "label": "First run", "note": "One setup failed."}],
    })
    assert 'title="bundled-arm">Bundled</td>' in html
    assert 'class="bench best">78.9' in html and 'class="harm"' in html
    assert 'href="https://example.org/paths/"' in html
    assert 'href="earlier-run/index.html">First run</a> One setup failed.' in html


def test_card_drops_a_guide_link_that_is_not_https(tmp_path, monkeypatch):
    bri = _load()
    reports = tmp_path / "reports"
    _packet(reports, "run")
    monkeypatch.setattr(bri, "REPORTS", reports)
    html = bri._card({"slug": "run", "title": "T", "guide": {"label": "x", "url": "javascript:alert(1)"}})
    assert "javascript:" not in html


def test_earlier_runs_count_as_listed_and_enter_the_sitemap(tmp_path, monkeypatch, capsys):
    bri = _load()
    reports = tmp_path / "reports"
    for slug in ("current-run", "earlier-run"):
        (_packet(reports, slug) / "meta.json").write_text("{}", encoding="utf-8")
    manifest = tmp_path / "reports-index.json"
    manifest.write_text(json.dumps({"intro": "i", "scoring_note": "n", "runs": [
        {"slug": "current-run", "title": "Current", "earlier": [{"slug": "earlier-run"}]}]}), encoding="utf-8")
    monkeypatch.setattr(bri, "REPORTS", reports)
    monkeypatch.setattr(bri, "MANIFEST", manifest)
    bri.main()
    assert "earlier-run is staged" not in capsys.readouterr().err
    assert "earlier-run/index.html" in (reports / "sitemap.xml").read_text(encoding="utf-8")
    (reports / "earlier-run" / "index.html").unlink()
    with pytest.raises(ValueError, match="earlier-run"):
        bri.main()


def test_gather_names_the_judge_under_the_score_table(tmp_path, monkeypatch):
    """The judge a report's scores came from is frozen in its meta and shown with them;
    a packet that recorded no judge says so rather than leaving the reader to guess."""
    bri = _load()
    packet = _packet(tmp_path, "judged-run")
    scout = [{"backend": "arm-a", "n": 1, "benchmark_score": 80.0, "harm_count": 0}]
    judging = {"recorded": True, "cards": [], "canonical": ["codex-gpt-6-astra-high-p1"],
               "sentence": "Judged by gpt-6-astra, reasoning high, Codex CLI 0.160.1, pass 1 of 1."}
    (packet / "meta.json").write_text(json.dumps({"scout": scout, "judging": judging}), encoding="utf-8")
    monkeypatch.setattr(bri, "REPORTS", tmp_path)

    assert bri.gather("judged-run")["judging"] == judging["sentence"]
    html = bri._card({"slug": "judged-run", "title": "Judged run"})
    assert "Judged by gpt-6-astra, reasoning high, Codex CLI 0.160.1, pass 1 of 1." in html

    unjudged = _packet(tmp_path, "older-run")
    (unjudged / "meta.json").write_text(json.dumps({"scout": scout}), encoding="utf-8")
    assert bri.gather("older-run")["judging"] == ""
    assert "Judge not recorded for this run." in bri._card({"slug": "older-run", "title": "Older"})


def test_card_surface_is_the_bottom_line_and_top_score_with_detail_behind_one_disclosure(tmp_path, monkeypatch):
    """A catalog row shows the bottom line and the top setup's score; score tables, In-Depth metrics,
    study notes and earlier runs appear only inside the row's disclosure."""
    bri = _load()
    reports = tmp_path / "reports"
    packet = _packet(reports, "lead-run")
    _packet(reports, "prev-run")
    (packet / "meta.json").write_text(json.dumps({
        "scout": [
            {"backend": "arm-a", "n": 10, "benchmark_score": 65.0, "accuracy_mean": 7.0, "harm_count": 2},
            {"backend": "arm-b", "n": 10, "benchmark_score": 88.4, "accuracy_mean": 9.2, "harm_count": 0,
             "background": {"n_background": 10, "benchmark_score": 84.0, "support_mean": 9.1, "added_value_mean": 7.8}},
        ],
    }), encoding="utf-8")
    monkeypatch.setattr(bri, "REPORTS", reports)
    html = bri._card({
        "slug": "lead-run",
        "title": "Lead Run",
        "arms": {"arm-a": "Baseline", "arm-b": "Leader"},
        "takeaway": "Leader wins by +23.4 points with zero harm.",
        "context": "Historical run caveat.",
        "earlier": [{"slug": "prev-run", "label": "Previous run", "note": "Superseded."}],
    })
    assert 'class="card-highlights"' not in html
    assert "hl-pill" not in html
    assert 'class="report-context"' not in html
    surface, drill = html.split('<details class="row-more">', 1)
    assert "Leader wins by +23.4 points with zero harm." in surface
    assert 'data-score="88.4"' in surface and "<b>88.4</b>" in surface
    assert 'class="scout"' not in surface and "Historical run caveat." not in surface
    assert "Historical run caveat." in drill
    assert 'class="scout"' in drill
    assert 'class="indepth-block"' in drill and drill.count("<details") == 0
    assert 'href="prev-run/index.html">Previous run</a> Superseded.' in drill


def test_landing_features_the_three_newest_reports_and_the_catalog_lists_every_run(tmp_path, monkeypatch):
    """index.html is the landing page for the three newest available reports and links to browse/,
    which lists every curated run with links that resolve from its subfolder."""
    bri = _load()
    reports = tmp_path / "reports"
    months = (("march", "Mar"), ("april", "Apr"), ("may", "May"), ("june", "Jun"), ("july", "Jul"))
    for slug, month in months:
        packet = _packet(reports, slug)
        (packet / "meta.json").write_text(json.dumps({
            "date": f"7 {month} 2026",
            "scout": [{"backend": "arm-a", "n": 4, "benchmark_score": 70.0, "accuracy_mean": 7.0},
                      {"backend": "arm-b", "n": 4, "benchmark_score": 81.5, "accuracy_mean": 8.0}],
        }), encoding="utf-8")
    manifest = tmp_path / "reports-index.json"
    manifest.write_text(json.dumps({"intro": "About these runs.", "runs": [
        {"slug": slug, "title": f"Run of {slug}", "takeaway": f"Finding for {slug}.",
         "highlights": [f"**Detail:** only in the drill-down for {slug}."]}
        for slug, _ in months
    ] + [{"slug": "gone", "title": "Run of gone", "availability": "unavailable", "date": "2026-08-01"}]}),
        encoding="utf-8")
    monkeypatch.setattr(bri, "REPORTS", reports)
    monkeypatch.setattr(bri, "MANIFEST", manifest)
    bri.main()

    landing = (reports / "index.html").read_text(encoding="utf-8")
    assert "About these runs." in landing
    assert landing.count('<article class="feature">') == 3
    for slug in ("july", "june", "may"):
        assert f'href="{slug}/index.html"' in landing and f"Finding for {slug}." in landing
    for slug in ("april", "march", "gone"):
        assert f"Run of {slug}" not in landing
    assert 'href="browse/"' in landing
    # Each post shows its headline and top-setup ranking up front; one disclosure holds findings and the full table.
    first_post = landing.split('<article class="feature">')[1].split("</article>")[0]
    surface, drill = first_post.split('<details class="feature-more">')
    assert "Finding for july." in surface and 'class="scout tops"' in surface
    assert "only in the drill-down for july" not in surface and "<th>Accuracy</th>" not in surface
    assert "only in the drill-down for july" in drill and "<th>Accuracy</th>" in drill
    assert drill.count("<details") == 0
    assert landing.count('href="browse/"') >= 2

    catalog = (reports / "browse" / "index.html").read_text(encoding="utf-8")
    assert catalog.count('<article class="card"') == 6
    for slug, _ in months:
        assert f'class="card-title-link" href="../{slug}/index.html"' in catalog
    assert "gone/index.html" not in catalog
    assert catalog.index("July 2026</h2>") < catalog.index("June 2026</h2>") < catalog.index("March 2026</h2>")
    assert 'rel="canonical" href="https://reports.openclinai.org/browse/"' in catalog
    assert "<th>Accuracy</th>" in catalog
    assert "https://reports.openclinai.org/browse/" in (reports / "sitemap.xml").read_text(encoding="utf-8")


def test_validate_archive_rejects_placeholder_titles_jargon_missing_takeaway_and_missing_viewport(tmp_path):
    """Editorial & viewport quality gates block placeholder titles, internal harness jargon,
    empty takeaways on real reports, missing viewport meta tags, and mismatched arm keys."""
    import pytest

    bri = _load()
    reports = tmp_path / "reports"
    packet = _packet(reports, "sample-run")

    # 1. Auto-generated placeholder title + hex hash is rejected immediately
    with pytest.raises(ValueError, match="Full evaluation"):
        bri.validate_archive(
            [{"slug": "sample-run", "title": "Full evaluation full-default, 2026-11-10 (38e68e2a)"}],
            reports,
        )

    # 2. Internal harness jargon (L5, parity tap, date_wrong, raw scenario IDs) is rejected
    for bad_field, bad_val in (
        ("summary", "Evaluated L5 full-default via parity tap across 3 patients."),
        ("takeaway", "Zero date_wrong flags and am-orders-6mo improved."),
        ("takeaway", "Takeaway: Duplicate prefix should be rejected."),
    ):
        entry = {
            "slug": "sample-run",
            "title": "How accurately does Med Agent Hub read HIV charts?",
            "summary": "Plain-English summary explaining the clinical questions and patients tested.",
            "takeaway": "Plain-English takeaway explaining the clinical quality and safety outcome.",
        }
        entry[bad_field] = bad_val
        with pytest.raises(ValueError, match="editorial / viewport quality check failed"):
            bri.validate_archive([entry], reports)

    # 3. Real report with report-data.json requires viewport tag, complete copy, and synced catalog_meta
    clean_title = "How accurately does Med Agent Hub read HIV charts?"
    clean_entry = {
        "slug": "sample-run",
        "title": clean_title,
        "summary": "We tested two clinical AI setups across three HIV patient charts and 35 clinical questions.",
        "takeaway": "Med Agent Hub improved accuracy and completeness by 14 points with zero unsafe answers.",
        "arms": {"arm-real": "Med Agent Hub (Gemma 4 12B)"},
    }
    (packet / "report-data.json").write_text(
        json.dumps({
            "runs": [{
                "backends": ["arm-real"],
                "scenarios": [{"scenario_id": "s1", "turns": [{"turn": 1, "cells": {}}]}],
                "catalog_meta": {"title": clean_title},
                "arm_cards": {"arm-real": {"title": "Med Agent Hub (Gemma 4 12B)", "short_title": "Med Agent Hub (Gemma 4 12B)"}},
            }]
        }),
        encoding="utf-8",
    )
    (packet / "meta.json").write_text(json.dumps({"scout": [{"backend": "arm-real", "benchmark_score": 89.8}]}), encoding="utf-8")

    # Missing <meta name="viewport"> in index.html fails
    (packet / "index.html").write_text("<!doctype html><html><head></head><body></body></html>", encoding="utf-8")
    with pytest.raises(ValueError, match="viewport"):
        bri.validate_archive([clean_entry], reports)

    # With viewport tag present, empty takeaway fails
    (packet / "index.html").write_text(
        "<!doctype html><html><head><meta name='viewport' content='width=device-width, initial-scale=1'></head><body></body></html>",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="takeaway is missing or too brief"):
        bri.validate_archive([{**clean_entry, "takeaway": ""}], reports)

    # Mismatched arms key vs meta.json scout backend fails
    with pytest.raises(ValueError, match="mismatched backend keys"):
        bri.validate_archive([{**clean_entry, "arms": {"wrong-key": "Med Agent Hub"}}], reports)

    # Clean, complete, viewport-ready entry passes
    bri.validate_archive([clean_entry], reports)


def test_failed_validation_leaves_manifest_and_shells_untouched(tmp_path, monkeypatch):
    bri = _load()
    reports = tmp_path / "reports"
    good = _packet(reports, "good-run")
    (good / "index.html").write_text(
        "<!doctype html><html><head><meta name='viewport' content='width=device-width, initial-scale=1'></head>"
        "<body><h1 id='report-title'>Old Title</h1><script type='application/json' id='report-data'>{}</script></body></html>",
        encoding="utf-8",
    )
    (good / "editorial.json").write_text(
        json.dumps({
            "title": "New Title That Must Not Be Stamped On Failure",
            "summary": "We tested two clinical AI setups across three HIV patient charts and 35 clinical questions.",
            "takeaway": "Med Agent Hub improved accuracy and completeness by 14 points with zero unsafe answers.",
        }),
        encoding="utf-8",
    )
    bad = reports / "bad-run"
    bad.mkdir(parents=True)
    # Missing index.html + placeholder editorial causes validate_archive to fail
    (bad / "editorial.json").write_text(
        json.dumps({"title": "TODO", "summary": "short", "takeaway": ""}),
        encoding="utf-8",
    )

    manifest = reports / "reports-index.json"
    original_manifest = json.dumps({"intro": "keep-me", "scoring_note": "keep", "runs": []}, indent=2) + "\n"
    manifest.write_text(original_manifest, encoding="utf-8")
    original_shell = (good / "index.html").read_text(encoding="utf-8")

    monkeypatch.setattr(bri, "REPORTS", reports)
    monkeypatch.setattr(bri, "MANIFEST", manifest)
    with pytest.raises(ValueError):
        bri.main()

    assert manifest.read_text(encoding="utf-8") == original_manifest
    assert (good / "index.html").read_text(encoding="utf-8") == original_shell
    assert not (reports / "index.html").exists()


def test_v2_editorial_manifest_sorts_strictly_newest_first_by_iso_date_and_rejects_non_iso(tmp_path, monkeypatch):
    bri = _load()
    reports = tmp_path / "reports"
    assets = reports / "assets"
    assets.mkdir(parents=True)
    for asset_name in ("report-shell.css", "report-shell.js", "dashboard-shell.css", "dashboard-shell.js"):
        (assets / asset_name).write_text("/* asset */\n", encoding="utf-8")

    def _seed_v2(slug: str, iso_date: str, gen_at: str, title: str) -> None:
        pkt = reports / slug
        pkt.mkdir(parents=True)
        ed = {
            "schema": "openclinai.editorial.v2",
            "schema_version": 2,
            "slug": slug,
            "title": title,
            "summary": "We tested two clinical AI setups across three HIV patient charts and 35 clinical questions.",
            "takeaway": "Med Agent Hub improved accuracy and completeness by 14 points with zero unsafe answers.",
            "family": "chartsearchai",
            "featured": True,
            "date": iso_date,
        }
        (pkt / "editorial.json").write_text(json.dumps(ed), encoding="utf-8")
        (pkt / "run-summary.json").write_text(
            json.dumps(
                {
                    "schema": "openclinai.summary.v2",
                    "schema_version": 2,
                    "slug": slug,
                    "report_family": "chartsearchai",
                    "date": iso_date,
                    "generated_at": gen_at,
                    "cells": 2,
                    "patients": "Fixture Patient",
                    "scout": [{"backend": "arm-a", "n": 2, "benchmark_score": 88.0, "harm_count": 0}],
                }
            ),
            encoding="utf-8",
        )
        (pkt / "report-data.json").write_text(
            json.dumps(
                {
                    "schema": "openclinai.report.v2",
                    "schema_version": 2,
                    "runs": [
                        {
                            "id": slug,
                            "backends": ["arm-a"],
                            "judge": [{"backend": "arm-a", "n": 2, "benchmark_score": 88.0, "harm_count": 0}],
                            "arm_cards": {"arm-a": {"title": "Arm A", "short_title": "Arm A"}},
                            "scenarios": [{"scenario_id": "s1", "turns": [{"turn": 1, "question": "Q", "cells": {}}]}],
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        (pkt / "dashboard-data.json").write_text(
            json.dumps({"schema": "openclinai.dashboard.v2", "schema_version": 2, "status": {}}),
            encoding="utf-8",
        )
        (pkt / "index.html").write_text(
            "<!doctype html><html><head><meta name='viewport' content='width=device-width, initial-scale=1'></head>"
            f"<body><h1 id='report-title'>{title}</h1>"
            f"<script type='application/json' id='report-editorial'>{json.dumps(ed)}</script>"
            "<script type='application/json' id='report-data' data-src='./report-data.json?v=0'></script></body></html>",
            encoding="utf-8",
        )

    _seed_v2("2026-11-05-older", "2026-11-05", "2026-11-05T10:00:00Z", "Older November clinical chart evaluation study")
    _seed_v2("2026-11-11-newer", "2026-11-11", "2026-11-11T08:00:00Z", "Newest WAHS engine clinical retrieval evaluation")
    _seed_v2("2026-11-10-middle-early", "2026-11-10", "2026-11-10T09:00:00Z", "Earlier same-day clinical chart grounding study")
    _seed_v2("2026-11-10-middle-late", "2026-11-10", "2026-11-10T18:00:00Z", "Later same-day clinical chart grounding study")

    manifest = reports / "reports-index.json"
    manifest.write_text('{"runs": []}', encoding="utf-8")
    bri.main(["--root", str(tmp_path), "--reports-root", str(reports)])

    compiled = json.loads(manifest.read_text(encoding="utf-8"))
    assert [r["slug"] for r in compiled["runs"]] == [
        "2026-11-11-newer",
        "2026-11-10-middle-late",
        "2026-11-10-middle-early",
        "2026-11-05-older",
    ]
    index_html = (reports / "index.html").read_text(encoding="utf-8")
    assert "11 Nov 2026" in index_html

    # Corrupting a v2 editorial date to a human string fails loud
    bad_ed_path = reports / "2026-11-11-newer" / "editorial.json"
    bad_ed = json.loads(bad_ed_path.read_text(encoding="utf-8"))
    bad_ed["date"] = "11 Nov 2026"
    bad_ed_path.write_text(json.dumps(bad_ed), encoding="utf-8")
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        bri.main(["--root", str(tmp_path), "--reports-root", str(reports), "--check-archive"])




