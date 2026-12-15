"""Regression tests for Markdown-first /architecture/ and /architecture/standards/ compilation."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_builder():
    path = ROOT / "scripts" / "build-architecture-pages.py"
    spec = importlib.util.spec_from_file_location("build_architecture_pages", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_compiled_architecture_pages_match_markdown_sources():
    """Invariant: landing/architecture/** HTML pages are deterministically generated from site-src/architecture/*.md."""
    builder = _load_builder()
    for src_rel, dest_rel in builder.PAGE_TARGETS:
        src_path = builder.SRC_DIR / src_rel
        dest_path = builder.LANDING_DIR / dest_rel
        assert src_path.is_file(), src_path
        assert dest_path.is_file(), dest_path
        expected = builder.render_page(src_path.read_text(encoding="utf-8"))
        actual = dest_path.read_text(encoding="utf-8")
        assert actual == expected, f"{dest_rel} is out of sync with {src_rel}; re-run scripts/build-architecture-pages.py"


def test_architecture_tables_have_accessible_scroll_regions_and_header_scopes():
    """Accessibility invariant: compiled Markdown tables and SVG figures expose keyboard-scrollable regions and scoped headers."""
    builder = _load_builder()
    for src_rel, _ in builder.PAGE_TARGETS:
        rendered = builder.render_page((builder.SRC_DIR / src_rel).read_text(encoding="utf-8"))
        assert 'class="strategy-table-wrap" tabindex="0" role="region"' in rendered
        assert 'class="audit-arch-scroll" tabindex="0" role="region"' in rendered
        assert '<svg class="audit-arch-svg"' in rendered
        assert '<th scope="col">' in rendered
        assert '<th scope="row">' in rendered
        # Subnav lists only the two /architecture/* sibling pages
        assert '<a href="/med-agent-hub/index.html">Med Agent Hub</a>\n      </nav>' not in rendered

