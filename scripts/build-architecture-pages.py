#!/usr/bin/env python3
"""Compile Markdown architecture pages in site-src/architecture/ to static HTML in landing/architecture/."""

from __future__ import annotations

import html
from pathlib import Path
import re
import yaml

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "site-src" / "architecture"
FIGURES_DIR = SRC_DIR / "figures"
LANDING_DIR = ROOT / "landing"

PAGE_TARGETS: tuple[tuple[str, str], ...] = (
    ("index.md", "architecture/index.html"),
    ("standards.md", "architecture/standards/index.html"),
    ("sandbox.md", "architecture/sandbox/index.html"),
)

SUBNAV_ITEMS: tuple[tuple[str, str, str], ...] = (
    ("overview", "Overview", "/architecture/index.html"),
    ("standards", "Standards & Auditability", "/architecture/standards/index.html"),
    ("sandbox", "Clinical Sandbox & Datasets", "/architecture/sandbox/index.html"),
)


def render_inline(text: str) -> str:
    """Render inline Markdown (`code`, **bold**, *italic*, [text](url)) with HTML escaping."""
    code_spans: list[str] = []

    def _stash_code(match: re.Match[str]) -> str:
        idx = len(code_spans)
        code_spans.append(f"<code>{html.escape(match.group(1), quote=False)}</code>")
        return f"\x00CODE{idx}\x00"

    working = re.sub(r"`([^`]+)`", _stash_code, text)

    links: list[str] = []

    def _stash_link(match: re.Match[str]) -> str:
        label_raw, href_raw = match.group(1), match.group(2).strip()
        label_html = render_inline(label_raw)
        href_escaped = html.escape(href_raw, quote=True)
        idx = len(links)
        links.append(f'<a href="{href_escaped}">{label_html}</a>')
        return f"\x00LINK{idx}\x00"

    working = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", _stash_link, working)
    working = html.escape(working, quote=False)
    working = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", working)
    working = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", working)

    for idx, link_html in enumerate(links):
        working = working.replace(f"\x00LINK{idx}\x00", link_html)
    for idx, code_html in enumerate(code_spans):
        working = working.replace(f"\x00CODE{idx}\x00", code_html)
    return working


def parse_frontmatter(raw: str) -> tuple[dict, str]:
    if not raw.startswith("---\n"):
        raise ValueError("Markdown source must start with YAML frontmatter ('---')")
    end = raw.find("\n---\n", 4)
    if end == -1:
        raise ValueError("Unterminated YAML frontmatter")
    meta = yaml.safe_load(raw[4:end]) or {}
    body = raw[end + 5 :]
    return meta, body


def _render_table(lines: list[str], aria_label: str) -> str:
    rows: list[list[str]] = []
    for idx, line in enumerate(lines):
        stripped = line.strip().strip("|")
        cells = [cell.strip() for cell in stripped.split("|")]
        if idx == 1 and all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
            continue
        rows.append(cells)
    if not rows:
        return ""
    header = rows[0]
    body_rows = rows[1:]
    thead_cells = "".join(f'<th scope="col">{render_inline(c)}</th>' for c in header)
    tbody_parts: list[str] = []
    for row in body_rows:
        if not row:
            continue
        first = f'<th scope="row">{render_inline(row[0])}</th>'
        rest = "".join(f"<td>{render_inline(c)}</td>" for c in row[1:])
        tbody_parts.append(f"<tr>{first}{rest}</tr>")
    safe_label = html.escape(aria_label, quote=True)
    return (
        f'<div class="strategy-table-wrap" tabindex="0" role="region" aria-label="{safe_label}">\n'
        f'  <table class="strategy-table">\n'
        f"    <thead><tr>{thead_cells}</tr></thead>\n"
        f'    <tbody>{"".join(tbody_parts)}</tbody>\n'
        f"  </table>\n"
        f"</div>"
    )


def _render_cards_block(lines: list[str], cols: int) -> str:
    grid_cls = "strategy-grid-3" if cols == 3 else "strategy-grid-2"
    cards: list[tuple[str, str, str, list[str]]] = []
    current_badge = ""
    current_badge_cls = ""
    current_title = ""
    current_lines: list[str] = []

    def _flush() -> None:
        if current_title:
            cards.append((current_badge, current_badge_cls, current_title, list(current_lines)))

    for line in lines:
        heading_match = re.match(r"^####\s+(?:\[([^\]]+)\]\s+)?(.+)$", line.strip())
        if heading_match:
            _flush()
            raw_badge = (heading_match.group(1) or "").strip()
            if "|" in raw_badge:
                b_text, b_cls = [part.strip() for part in raw_badge.split("|", 1)]
            else:
                b_text, b_cls = raw_badge, ""
            current_badge = b_text
            current_badge_cls = b_cls
            current_title = heading_match.group(2).strip()
            current_lines = []
        else:
            current_lines.append(line)
    _flush()

    rendered_cards: list[str] = []
    for badge, badge_cls, title, body_lines in cards:
        cls_suffix = f" {html.escape(badge_cls)}" if badge_cls else ""
        badge_html = (
            f'<span class="strategy-badge{cls_suffix}">{render_inline(badge)}</span>\n'
            if badge
            else ""
        )
        inner_html = _render_blocks(body_lines, section_title=title)
        rendered_cards.append(
            f'<article class="strategy-card">\n'
            f"  {badge_html}"
            f"  <h3>{render_inline(title)}</h3>\n"
            f"  {inner_html}\n"
            f"</article>"
        )
    return f'<div class="{grid_cls}">\n' + "\n".join(rendered_cards) + "\n</div>"


def _render_steps_block(lines: list[str]) -> str:
    items: list[tuple[str, str, list[str]]] = []
    cur_title = ""
    cur_tag = ""
    cur_body: list[str] = []

    def _flush() -> None:
        if cur_title:
            items.append((cur_title, cur_tag, list(cur_body)))

    for line in lines:
        m = re.match(r"^####\s+(.+?)(?:\s+\[([^\]]+)\])?$", line.strip())
        if m:
            _flush()
            cur_title = m.group(1).strip()
            cur_tag = (m.group(2) or "").strip()
            cur_body = []
        elif line.strip():
            cur_body.append(line.strip())
    _flush()

    li_parts: list[str] = []
    for title, tag, body in items:
        tag_html = f' <span class="step-tag">{render_inline(tag)}</span>' if tag else ""
        p_html = " ".join(body)
        li_parts.append(
            f"<li><h3>{render_inline(title)}{tag_html}</h3>"
            f"<p>{render_inline(p_html)}</p></li>"
        )
    return '<ol class="steps">\n' + "\n".join(li_parts) + "\n</ol>"


def _render_svg_figure(spec: str, figures_dir: Path = FIGURES_DIR) -> str:
    parts = [p.strip() for p in spec.split("|")]
    filename = parts[0]
    aria_label = parts[1] if len(parts) > 1 and parts[1] else "Architecture diagram"
    caption = parts[2] if len(parts) > 2 else ""
    svg_path = figures_dir / filename
    if not svg_path.is_file():
        raise FileNotFoundError(f"Missing SVG figure: {svg_path}")
    svg_markup = svg_path.read_text(encoding="utf-8").strip()
    safe_aria = html.escape(aria_label, quote=True)
    caption_html = f"\n  <figcaption>{render_inline(caption)}</figcaption>" if caption else ""
    return (
        '<figure class="audit-arch-figure">\n'
        f'  <div class="audit-arch-scroll" tabindex="0" role="region" aria-label="{safe_aria}">\n'
        f"    {svg_markup}\n"
        f"  </div>{caption_html}\n"
        "</figure>"
    )


def _render_cta_line(spec: str) -> str:
    links: list[str] = []
    for idx, match in enumerate(re.finditer(r"\[([^\]]+)\]\(([^)]+)\)", spec)):
        label = render_inline(match.group(1))
        href = html.escape(match.group(2).strip(), quote=True)
        cls = "button button-primary" if idx == 0 else "button button-secondary"
        links.append(f'<a class="{cls}" href="{href}">{label}</a>')
    return '<div class="project-actions" style="margin-top: 24px;">' + "".join(links) + "</div>"


def _render_blocks(lines: list[str], *, section_title: str) -> str:
    out: list[str] = []
    i = 0
    n = len(lines)
    table_count = 0

    while i < n:
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue

        # Single-line directives: ::: svg ... and ::: cta ...
        if stripped.startswith("::: svg "):
            out.append(_render_svg_figure(stripped[len("::: svg ") :].strip()))
            i += 1
            continue
        if stripped.startswith("::: cta "):
            out.append(_render_cta_line(stripped[len("::: cta ") :].strip()))
            i += 1
            continue

        # Block directives: ::: cards-2, ::: cards-3, ::: steps
        if stripped.startswith("::: "):
            directive = stripped[4:].strip()
            i += 1
            block_lines: list[str] = []
            while i < n and lines[i].strip() != ":::":
                block_lines.append(lines[i])
                i += 1
            if i < n and lines[i].strip() == ":::":
                i += 1
            if directive in {"cards-2", "cards-3"}:
                cols = 3 if directive.endswith("3") else 2
                out.append(_render_cards_block(block_lines, cols))
            elif directive == "steps":
                out.append(_render_steps_block(block_lines))
            continue

        # Code fence
        if stripped.startswith("```"):
            i += 1
            code_lines: list[str] = []
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1
            escaped = html.escape("\n".join(code_lines), quote=False)
            out.append(f'<pre class="flow-diagram" tabindex="0"><code>{escaped}</code></pre>')
            continue

        # Subheading ###
        if stripped.startswith("### "):
            sub_text = stripped[4:].strip()
            out.append(f'<h3 class="sub-h">{render_inline(sub_text)}</h3>')
            i += 1
            continue

        # Blockquote -> callout
        if stripped.startswith(">"):
            q_lines: list[str] = []
            while i < n and lines[i].strip().startswith(">"):
                q_lines.append(lines[i].strip().lstrip(">").strip())
                i += 1
            out.append(f'<div class="strategy-callout">{render_inline(" ".join(q_lines))}</div>')
            continue

        # Pipe table
        if stripped.startswith("|") and i + 1 < n and lines[i + 1].strip().startswith("|"):
            t_lines: list[str] = []
            while i < n and lines[i].strip().startswith("|"):
                t_lines.append(lines[i])
                i += 1
            table_count += 1
            label = f"{section_title} table {table_count}" if table_count > 1 else f"{section_title} summary"
            out.append(_render_table(t_lines, label))
            continue

        # Unordered list
        if stripped.startswith("- "):
            items: list[str] = []
            while i < n and lines[i].strip().startswith("- "):
                items.append(f"<li>{render_inline(lines[i].strip()[2:].strip())}</li>")
                i += 1
            out.append("<ul>\n" + "\n".join(items) + "\n</ul>")
            continue

        # Ordered list
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\d+\.\s+", lines[i].strip()):
                item_text = re.sub(r"^\d+\.\s+", "", lines[i].strip())
                items.append(f"<li>{render_inline(item_text)}</li>")
                i += 1
            out.append("<ol>\n" + "\n".join(items) + "\n</ol>")
            continue

        # Paragraph
        p_lines: list[str] = []
        while (
            i < n
            and lines[i].strip()
            and not lines[i].strip().startswith(("### ", "```", ":::", ">", "|", "- "))
            and not re.match(r"^\d+\.\s+", lines[i].strip())
        ):
            p_lines.append(lines[i].strip())
            i += 1
        out.append(f"<p>{render_inline(' '.join(p_lines))}</p>")

    return "\n".join(out)


def parse_sections(body: str) -> list[dict[str, object]]:
    sections: list[dict[str, object]] = []
    current: dict[str, object] | None = None

    for line in body.splitlines():
        m = re.match(r"^##\s+(.+?)\s*\{#([a-z0-9-]+)\}\s*$", line.strip())
        if m:
            if current is not None:
                sections.append(
                    {
                        "id": str(current["id"]),
                        "title": str(current["title"]),
                        "toc_title": str(current["toc_title"]),
                        "kicker": str(current["kicker"]),
                        "lines": list(current["lines"]),  # type: ignore[arg-type]
                    }
                )
            current = {
                "title": m.group(1).strip(),
                "toc_title": m.group(1).strip(),
                "id": m.group(2).strip(),
                "kicker": "",
                "lines": [],
            }
            continue

        if current is None:
            continue

        kicker_match = re.match(r"^\[kicker:\s*(.+)\]$", line.strip())
        if kicker_match and not current["lines"]:
            current["kicker"] = kicker_match.group(1).strip()
            continue

        toc_match = re.match(r"^\[toc:\s*(.+)\]$", line.strip())
        if toc_match and not current["lines"]:
            current["toc_title"] = toc_match.group(1).strip()
            continue

        current["lines"].append(line)  # type: ignore[union-attr]

    if current is not None:
        sections.append(
            {
                "id": str(current["id"]),
                "title": str(current["title"]),
                "toc_title": str(current["toc_title"]),
                "kicker": str(current["kicker"]),
                "lines": list(current["lines"]),  # type: ignore[arg-type]
            }
        )
    return sections


def render_page(markdown_text: str) -> str:
    meta, body = parse_frontmatter(markdown_text)
    sections = parse_sections(body)
    if not sections:
        raise ValueError("Expected at least one '## Heading {#id}' section")

    title = html.escape(str(meta["title"]), quote=False)
    description = html.escape(str(meta["description"]), quote=True)
    canonical = html.escape(str(meta["canonical"]), quote=True)
    subnav_active = str(meta.get("subnav_active", "overview"))
    kicker = render_inline(str(meta["kicker"]))
    h1 = render_inline(str(meta["h1"]))
    lead = render_inline(str(meta["lead"]))
    meta_line = render_inline(str(meta.get("meta_line", "")))

    subnav_links: list[str] = []
    for key, label, href in SUBNAV_ITEMS:
        current_attr = ' aria-current="page"' if key == subnav_active else ""
        subnav_links.append(f'<a href="{href}"{current_attr}>{html.escape(label)}</a>')
    subnav_html = "\n        ".join(subnav_links)

    crumbs_cfg = meta.get("breadcrumbs", [])
    crumb_parts = ['<a href="/index.html">OpenClinAI</a>']
    for item in crumbs_cfg:
        crumb_parts.append('<span aria-hidden="true">/</span>')
        if isinstance(item, dict) and item.get("href"):
            crumb_parts.append(
                f'<a href="{html.escape(str(item["href"]), quote=True)}">{html.escape(str(item["label"]))}</a>'
            )
        else:
            label_str = item["label"] if isinstance(item, dict) else str(item)
            crumb_parts.append(f"<span>{html.escape(label_str)}</span>")
    breadcrumbs_html = "\n            ".join(crumb_parts)

    decision_html = ""
    if meta.get("decision_title") and meta.get("decision_items"):
        d_items = "\n              ".join(
            f"<li>{render_inline(str(item))}</li>" for item in meta["decision_items"]
        )
        decision_html = (
            '\n          <div class="decision" role="region" aria-labelledby="arch-principles-title">\n'
            f'            <h2 id="arch-principles-title">{render_inline(str(meta["decision_title"]))}</h2>\n'
            "            <ol>\n"
            f"              {d_items}\n"
            "            </ol>\n"
            "          </div>\n"
        )

    toc_items = "\n          ".join(
        f'<li><a href="#{sec["id"]}">{html.escape(str(sec["toc_title"]))}</a></li>' for sec in sections
    )
    mobile_toc_items = "\n              ".join(
        f'<li><a href="#{sec["id"]}">{html.escape(str(sec["toc_title"]))}</a></li>' for sec in sections
    )
    toc_more = ""
    if meta.get("toc_more"):
        toc_more = f'\n        <p class="doc-toc-more">{render_inline(str(meta["toc_more"]))}</p>'

    rendered_sections: list[str] = []
    for sec in sections:
        sec_id = str(sec["id"])
        heading_id = f"{sec_id}-heading"
        sec_kicker = str(sec["kicker"])
        sec_title = str(sec["title"])
        kicker_html = f'          <p class="section-kicker">{render_inline(sec_kicker)}</p>\n' if sec_kicker else ""
        content_html = _render_blocks(sec["lines"], section_title=sec_title)  # type: ignore[arg-type]
        rendered_sections.append(
            f'        <section class="strategy-section" id="{sec_id}" tabindex="-1" aria-labelledby="{heading_id}">\n'
            f"{kicker_html}"
            f'          <h2 id="{heading_id}">{render_inline(sec_title)}</h2>\n'
            f"{content_html}\n"
            f"        </section>"
        )

    sections_joined = "\n\n".join(rendered_sections)
    meta_p = f'\n          <p class="strategy-meta">{meta_line}</p>' if meta_line else ""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{title}</title>
  <meta name="description" content="{description}" />
  <link rel="canonical" href="{canonical}" />
  <meta property="og:url" content="{canonical}" />
  <meta property="og:title" content="{title}" />
  <meta property="og:description" content="{description}" />
  <meta property="og:image" content="https://openclinai.org/media/openmrs-evidence-poster.webp" />
  <meta name="theme-color" content="#4b2e83" />
  <meta name="twitter:card" content="summary_large_image" />
  <link rel="icon" href="/favicon.svg" type="image/svg+xml" />
  <link rel="stylesheet" href="/styles.css" />
  <link rel="stylesheet" href="/projects.css" />
  <link rel="stylesheet" href="/wahs/strategy.css" />
</head>
<body>
  <a class="skip-link" href="#main-content">Skip to content</a>

  <header class="site-header project-header">
    <a class="brand" href="/index.html" aria-label="OpenClinAI home">
      <span class="brand-mark" aria-hidden="true"><span></span></span>
      <span class="brand-text">OpenClinAI</span>
    </a>

    <nav class="primary-nav" aria-label="Primary">
      <a href="/index.html#project">Client Apps</a>
      <a href="/med-agent-hub/index.html">AI Engine</a>
      <a href="/validation-harness/index.html">Evaluation</a>
      <a href="/architecture/index.html" aria-current="page">Architecture</a>
      <a href="/experiments/index.html">Experiments</a>
      <a href="/projects/index.html">Projects</a>
      <a href="https://reports.openclinai.org/">Reports <span aria-hidden="true">↗</span></a>
      <a href="/index.html#about">About</a>
    </nav>

    <details class="nav-toggle">
      <summary>Menu</summary>
      <nav class="mobile-nav" aria-label="Mobile primary">
        <a href="/index.html#project">Client Apps</a>
        <a href="/med-agent-hub/index.html">AI Engine</a>
        <a href="/validation-harness/index.html">Evaluation</a>
        <a href="/architecture/index.html" aria-current="page">Architecture</a>
        <a href="/experiments/index.html">Experiments</a>
        <a href="/projects/index.html">Projects</a>
        <a href="https://reports.openclinai.org/">Reports <span aria-hidden="true">↗</span></a>
        <a href="/index.html#about">About</a>
      </nav>
    </details>
  </header>

  <div class="wahs-subnav-bar">
    <div class="page-width wahs-subnav-inner">
      <span class="wahs-subnav-label">Platform Architecture</span>
      <nav class="wahs-subnav" aria-label="Platform architecture navigation">
        {subnav_html}
      </nav>
    </div>
  </div>

  <main id="main-content" tabindex="-1">
    <div class="doc-layout">
      <nav class="doc-toc" aria-label="On this page">
        <p class="doc-toc-title">On this page</p>
        <ol>
          {toc_items}
        </ol>{toc_more}
      </nav>

      <div class="doc-body">
        <section class="strategy-intro" id="top">
          <nav class="breadcrumbs" aria-label="Breadcrumb">
            {breadcrumbs_html}
          </nav>

          <p class="section-kicker">{kicker}</p>
          <h1>{h1}</h1>
          <p class="overview-lead">{lead}</p>{meta_p}{decision_html}
          <details class="doc-toc-mobile">
            <summary>On this page</summary>
            <ol>
              {mobile_toc_items}
            </ol>
          </details>
        </section>

{sections_joined}
      </div>
    </div>
  </main>

  <footer class="site-footer">
    <div class="page-width footer-grid">
      <div>
        <a class="brand footer-brand" href="/index.html">
          <span class="brand-mark" aria-hidden="true"><span></span></span>
          <span>Open Clinical AI</span>
        </a>
        <p>
          Open-source tools for clinical questions, reporting and reproducible evaluation from the <a href="https://digi.uw.edu/">University of Washington Digital Initiatives Group at I-TECH (DIGI)</a>.
        </p>
      </div>
      <nav aria-label="Project links">
        <a href="/chartsearchai/index.html">ChartSearchAI</a>
        <a href="/catalyst/index.html">Catalyst</a>
        <a href="/med-agent-hub/index.html">Med Agent Hub</a>
        <a href="/validation-harness/index.html">Validation Harness</a>
        <a href="/architecture/index.html">Architecture &amp; Standards</a>
        <a href="/experiments/index.html">Post-Training &amp; Lab</a>
        <a href="/projects/index.html">Applied Projects</a>
      </nav>
      <p class="footer-disclaimer">
        For research and demonstration. AI output can be inaccurate and requires review.<br />
        <a href="https://reports.openclinai.org/">Evaluation Reports</a> · <a href="/docs/openmrs-upstream/index.html">OpenMRS Upstream PRs</a>
      </p>
    </div>
  </footer>
</body>
</html>
"""


def build_all(src_dir: Path = SRC_DIR, landing_dir: Path = LANDING_DIR) -> list[Path]:
    written: list[Path] = []
    for src_rel, dest_rel in PAGE_TARGETS:
        src_path = src_dir / src_rel
        dest_path = landing_dir / dest_rel
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        html_out = render_page(src_path.read_text(encoding="utf-8"))
        dest_path.write_text(html_out, encoding="utf-8")
        written.append(dest_path)
    return written


if __name__ == "__main__":
    for path in build_all():
        print(f"Built {path.relative_to(ROOT)}")
