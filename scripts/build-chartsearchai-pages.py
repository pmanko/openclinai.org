#!/usr/bin/env python3
"""Compile canonical Markdown sources in docs/chartsearchai/ into static HTML pages
under landing/chartsearchai/.

Keeping prose, rankings, and the 34-scenario catalog Markdown-first allows the
same reviewed files to be reused directly on the OpenMRS Wiki and ai.openmrs.org.
"""

from __future__ import annotations

import html
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = ROOT / "docs" / "chartsearchai"
LANDING_DIR = ROOT / "landing" / "chartsearchai"

PAGE_TARGETS: dict[str, Path] = {
    "overview.md": LANDING_DIR / "index.html",
    "models.md": LANDING_DIR / "models" / "index.html",
    "questions.md": LANDING_DIR / "questions" / "index.html",
    "comparing-answer-paths.md": LANDING_DIR / "comparing-answer-paths" / "index.html",
}

MD_ROUTE_MAP: dict[str, str] = {
    "overview.md": "/chartsearchai/index.html",
    "models.md": "/chartsearchai/models/index.html",
    "questions.md": "/chartsearchai/questions/index.html",
    "comparing-answer-paths.md": "/chartsearchai/comparing-answer-paths/index.html",
}

SUBNAV_ITEMS: list[tuple[str, str, str]] = [
    ("overview", "Overview & Setup", "/chartsearchai/index.html"),
    ("models", "Model Selection", "/chartsearchai/models/index.html"),
    ("questions", "34 Test Questions", "/chartsearchai/questions/index.html"),
    ("methodology", "Architecture & Methodology", "/chartsearchai/comparing-answer-paths/index.html"),
]


def slugify(text: str) -> str:
    cleaned = re.sub(r"`([^`]+)`", r"\1", text)
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", cleaned.strip().lower())
    return cleaned.strip("-")


def rewrite_href(href: str) -> str:
    if href.startswith(("http://", "https://", "mailto:", "/", "#")):
        return href
    path_part, sep, frag = href.partition("#")
    if path_part in MD_ROUTE_MAP:
        target = MD_ROUTE_MAP[path_part]
        return f"{target}#{frag}" if sep else target
    return href


def render_inline(text: str) -> str:
    tokens: list[str] = []

    def stash(fragment: str) -> str:
        idx = len(tokens)
        tokens.append(fragment)
        return f"@@CSTOK{idx}@@"

    # Protect inline code spans first.
    def repl_code(match: re.Match[str]) -> str:
        return stash(f"<code>{html.escape(match.group(1))}</code>")

    text = re.sub(r"`([^`]+)`", repl_code, text)

    # Auto-style bold /100 scores as colored pills.
    def repl_score(match: re.Match[str]) -> str:
        val_str = match.group(1)
        val = float(val_str)
        band = "high" if val >= 84.5 else ("mid" if val >= 70.0 else "low")
        return stash(f'<span class="cs-score-pill {band}">{html.escape(val_str)} / 100</span>')

    text = re.sub(r"\*\*(\d+(?:\.\d+)?)\s*/\s*100\*\*", repl_score, text)

    def repl_br(_match: re.Match[str]) -> str:
        return stash("<br />")

    text = re.sub(r"<br\s*/?>", repl_br, text)

    # Markdown links [label](href) — reuse outer token table so code spans inside link labels expand cleanly.
    def repl_link(match: re.Match[str]) -> str:
        raw_label = html.escape(match.group(1), quote=False)
        raw_label = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", raw_label)
        raw_label = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", raw_label)
        raw_href = rewrite_href(match.group(2).strip())
        return stash(f'<a href="{html.escape(raw_href, quote=True)}">{raw_label}</a>')

    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", repl_link, text)

    text = html.escape(text, quote=False)

    # Bold & italic
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", text)

    for _ in range(3):
        if "@@CSTOK" not in text:
            break
        for idx, fragment in enumerate(tokens):
            text = text.replace(f"@@CSTOK{idx}@@", fragment)
    return text


def split_frontmatter(raw: str) -> tuple[dict, str]:
    if not raw.startswith("---\n"):
        raise ValueError("Markdown file must start with YAML frontmatter ('---').")
    end = raw.find("\n---\n", 4)
    if end == -1:
        raise ValueError("Unterminated YAML frontmatter.")
    meta = yaml.safe_load(raw[4:end]) or {}
    body = raw[end + 5 :]
    return meta, body


def parse_heading(line: str) -> tuple[int, str, str] | None:
    match = re.match(r"^(#{2,3})\s+(.+?)(?:\s+\{#([a-zA-Z0-9_-]+)\})?\s*$", line)
    if not match:
        return None
    level = len(match.group(1))
    title_md = match.group(2).strip()
    anchor = match.group(3) or slugify(title_md)
    return level, title_md, anchor


def split_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def compile_markdown_body(body: str) -> str:
    lines = body.splitlines()
    out: list[str] = []
    section_open = False
    i = 0
    n = len(lines)

    def ensure_section() -> None:
        nonlocal section_open
        if not section_open:
            out.append('<section class="cs-section page-width">')
            section_open = True

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Raw HTML block wrapped in <!-- html:start --> ... <!-- html:end -->
        if stripped == "<!-- html:start -->":
            ensure_section()
            i += 1
            raw_lines: list[str] = []
            while i < n and lines[i].strip() != "<!-- html:end -->":
                raw_lines.append(lines[i])
                i += 1
            i += 1  # consume <!-- html:end -->
            out.append("\n".join(raw_lines))
            continue

        # Heading (## or ###)
        heading = parse_heading(stripped)
        if heading:
            level, title_md, anchor = heading
            if level == 2:
                if section_open:
                    out.append("</section>")
                out.append(f'<section id="{anchor}" class="cs-section page-width">')
                section_open = True
                out.append(f"  <h2>{render_inline(title_md)}</h2>")
            else:
                ensure_section()
                out.append(f'  <h3 id="{anchor}">{render_inline(title_md)}</h3>')
            i += 1
            continue

        # Fenced code block
        if stripped.startswith("```"):
            ensure_section()
            i += 1
            code_lines: list[str] = []
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1
            escaped_code = html.escape("\n".join(code_lines))
            out.append(f'  <pre class="cs-pre"><code>{escaped_code}</code></pre>')
            continue

        # GitHub-style alert / blockquote
        if stripped.startswith(">"):
            ensure_section()
            bq_lines: list[str] = []
            while i < n and lines[i].strip().startswith(">"):
                bq_lines.append(re.sub(r"^>\s?", "", lines[i].strip()))
                i += 1
            first = bq_lines[0] if bq_lines else ""
            alert_match = re.match(r"^\[!(NOTE|IMPORTANT|WARNING)\]\s*(.*)$", first)
            kind = "note"
            label = "Note"
            paragraphs: list[str] = []
            if alert_match:
                tag = alert_match.group(1)
                rest = alert_match.group(2).strip()
                kind = {"NOTE": "note", "IMPORTANT": "important", "WARNING": "warning"}[tag]
                label = {"NOTE": "Note", "IMPORTANT": "Key Point", "WARNING": "Setup & Safety Notice"}[tag]
                if rest:
                    label = rest
                body_lines = bq_lines[1:]
            else:
                body_lines = bq_lines
            curr: list[str] = []
            for bl in body_lines:
                if not bl:
                    if curr:
                        paragraphs.append(" ".join(curr))
                        curr = []
                else:
                    curr.append(bl)
            if curr:
                paragraphs.append(" ".join(curr))
            out.append(f'  <div class="cs-callout {kind}">')
            out.append(f'    <p class="cs-callout-title">{render_inline(label)}</p>')
            for p_txt in paragraphs:
                out.append(f"    <p>{render_inline(p_txt)}</p>")
            out.append("  </div>")
            continue

        # GFM Table
        if stripped.startswith("|") and i + 1 < n and re.match(r"^\|\s*:?-{2,}", lines[i + 1].strip()):
            ensure_section()
            headers = split_table_row(lines[i])
            i += 2  # skip header + separator
            rows: list[list[str]] = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append(split_table_row(lines[i]))
                i += 1
            out.append('  <div class="cs-table-wrap" tabindex="0">')
            out.append('    <table class="cs-table">')
            out.append("      <thead>")
            out.append("        <tr>" + "".join(f'<th scope="col">{render_inline(h)}</th>' for h in headers) + "</tr>")
            out.append("      </thead>")
            out.append("      <tbody>")
            for row in rows:
                if not row:
                    continue
                first_cell = f'<th scope="row">{render_inline(row[0])}</th>'
                rest_cells = "".join(f"<td>{render_inline(c)}</td>" for c in row[1:])
                out.append(f"        <tr>{first_cell}{rest_cells}</tr>")
            out.append("      </tbody>")
            out.append("    </table>")
            out.append("  </div>")
            continue

        # Unordered list
        if re.match(r"^-\s+", stripped):
            ensure_section()
            items: list[str] = []
            while i < n and re.match(r"^-\s+", lines[i].strip()):
                items.append(re.sub(r"^-\s+", "", lines[i].strip()))
                i += 1
            out.append("  <ul>")
            for item in items:
                out.append(f"    <li>{render_inline(item)}</li>")
            out.append("  </ul>")
            continue

        # Ordered list
        if re.match(r"^\d+\.\s+", stripped):
            ensure_section()
            items = []
            while i < n and re.match(r"^\d+\.\s+", lines[i].strip()):
                items.append(re.sub(r"^\d+\.\s+", "", lines[i].strip()))
                i += 1
            out.append("  <ol>")
            for item in items:
                out.append(f"    <li>{render_inline(item)}</li>")
            out.append("  </ol>")
            continue

        # Paragraph
        ensure_section()
        para_lines: list[str] = []
        while i < n:
            cand = lines[i].strip()
            if (
                not cand
                or cand == "<!-- html:start -->"
                or cand.startswith(("```", ">", "|", "- "))
                or re.match(r"^\d+\.\s+", cand)
                or parse_heading(cand)
            ):
                break
            para_lines.append(cand)
            i += 1
        out.append(f'  <p>{render_inline(" ".join(para_lines))}</p>')

    if section_open:
        out.append("</section>")
    return "\n".join(out)


def render_page(meta: dict, body_html: str) -> str:
    nav_key = meta["nav_key"]
    subnav_links = []
    for key, label, href in SUBNAV_ITEMS:
        current = ' aria-current="page"' if key == nav_key else ""
        subnav_links.append(f'        <a href="{href}"{current}>{html.escape(label)}</a>')
    subnav_links.append(
        '        <a href="https://reports.openclinai.org/#chartsearchai">Benchmark Reports <span aria-hidden="true">↗</span></a>'
    )
    subnav_html = "\n".join(subnav_links)

    breadcrumb_leaf = meta.get("breadcrumb_leaf")
    if breadcrumb_leaf:
        breadcrumbs = (
            '      <nav class="breadcrumbs" aria-label="Breadcrumb">\n'
            '        <a href="/index.html">OpenClinAI</a>\n'
            '        <span aria-hidden="true">/</span>\n'
            '        <a href="/chartsearchai/index.html">ChartSearchAI</a>\n'
            '        <span aria-hidden="true">/</span>\n'
            f"        <span>{html.escape(breadcrumb_leaf)}</span>\n"
            "      </nav>"
        )
    else:
        breadcrumbs = (
            '      <nav class="breadcrumbs" aria-label="Breadcrumb">\n'
            '        <a href="/index.html#project">Client Apps</a>\n'
            '        <span aria-hidden="true">/</span>\n'
            "        <span>ChartSearchAI</span>\n"
            "      </nav>"
        )

    actions_html = ""
    actions = meta.get("actions") or []
    if actions:
        btns = []
        for act in actions:
            cls = "button button-primary" if act.get("primary") else "button button-secondary"
            href = rewrite_href(act["href"])
            btns.append(f'          <a class="{cls}" href="{html.escape(href, quote=True)}">{html.escape(act["label"])}</a>')
        actions_html = '        <div class="project-actions">\n' + "\n".join(btns) + "\n        </div>\n"

    title_str = html.escape(meta["title"])
    meta_title = html.escape(meta.get("meta_title", f"{meta['title']} · OpenClinAI"))
    desc = html.escape(meta["description"], quote=True)
    canonical = html.escape(meta["canonical"], quote=True)
    kicker = html.escape(meta.get("kicker", "OpenMRS ChartSearchAI"))
    lead = render_inline(meta["lead"])

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{meta_title}</title>
  <meta name="description" content="{desc}" />
  <link rel="canonical" href="{canonical}" />
  <meta property="og:url" content="{canonical}" />
  <meta property="og:title" content="{meta_title}" />
  <meta property="og:description" content="{desc}" />
  <meta property="og:image" content="https://openclinai.org/media/openmrs-evidence-poster.webp" />
  <meta name="theme-color" content="#4b2e83" />
  <meta name="twitter:card" content="summary_large_image" />
  <link rel="icon" href="/favicon.svg" type="image/svg+xml" />
  <link rel="stylesheet" href="/styles.css" />
  <link rel="stylesheet" href="/projects.css" />
  <link rel="stylesheet" href="/chartsearchai/guide.css" />
</head>
<body>
  <a class="skip-link" href="#main-content">Skip to content</a>

  <header class="site-header project-header">
    <a class="brand" href="/index.html" aria-label="OpenClinAI home">
      <span class="brand-mark" aria-hidden="true"><span></span></span>
      <span class="brand-text">OpenClinAI</span>
    </a>

    <nav class="primary-nav" aria-label="Primary navigation">
      <a href="/index.html#project" aria-current="page">Client Apps</a>
      <a href="/med-agent-hub/index.html">AI Engine</a>
      <a href="/validation-harness/index.html">Evaluation</a>
      <a href="/experiments/index.html">Experiments</a>
      <a href="/projects/index.html">Projects</a>
      <a href="https://reports.openclinai.org/">Reports <span aria-hidden="true">↗</span></a>
      <a href="/index.html#about">About</a>
    </nav>

    <details class="nav-toggle">
      <summary>Menu</summary>
      <nav class="mobile-nav" aria-label="Mobile navigation">
        <a href="/index.html#project">Client Apps</a>
        <a href="/med-agent-hub/index.html">AI Engine</a>
        <a href="/validation-harness/index.html">Evaluation</a>
        <a href="/experiments/index.html">Experiments</a>
        <a href="/projects/index.html">Projects</a>
        <a href="https://reports.openclinai.org/">Reports <span aria-hidden="true">↗</span></a>
        <a href="/index.html#about">About</a>
      </nav>
    </details>
  </header>

  <div class="wahs-subnav-bar">
    <div class="page-width wahs-subnav-inner">
      <span class="wahs-subnav-label">OpenMRS ChartSearchAI</span>
      <nav class="wahs-subnav" aria-label="ChartSearchAI section navigation">
{subnav_html}
      </nav>
    </div>
  </div>

  <main id="main-content" tabindex="-1">
    <section class="cs-intro page-width">
{breadcrumbs}
      <p class="section-kicker">{kicker}</p>
      <h1>{title_str}</h1>
      <p class="cs-lead">{lead}</p>
{actions_html}    </section>

{body_html}
  </main>

  <footer class="site-footer">
    <div class="page-width footer-grid">
      <div>
        <a class="brand footer-brand" href="/index.html">
          <span class="brand-mark" aria-hidden="true"><span></span></span>
          <span>OpenClinAI</span>
        </a>
        <p>Open-source tools for clinical questions, reporting and reproducible evaluation.</p>
      </div>
      <nav aria-label="Project links">
        <a href="/chartsearchai/index.html">ChartSearchAI</a>
        <a href="/catalyst/index.html">Catalyst</a>
        <a href="/med-agent-hub/index.html">Med Agent Hub</a>
        <a href="/validation-harness/index.html">Validation Harness</a>
        <a href="/experiments/index.html">Post-Training &amp; Lab</a>
        <a href="/projects/index.html">Applied Projects</a>
      </nav>
      <p class="footer-disclaimer">For research and demonstration. AI output can be inaccurate and requires clinical review.<br />
        <a href="https://digi.uw.edu/">DIGI at the University of Washington</a>
      </p>
    </div>
  </footer>
</body>
</html>
"""


def main() -> None:
    for md_name, html_target in PAGE_TARGETS.items():
        src = DOCS_DIR / md_name
        meta, body = split_frontmatter(src.read_text(encoding="utf-8"))
        body_html = compile_markdown_body(body)
        rendered = render_page(meta, body_html)
        html_target.parent.mkdir(parents=True, exist_ok=True)
        html_target.write_text(rendered, encoding="utf-8")
        print(f"Compiled {src.relative_to(ROOT)} -> {html_target.relative_to(ROOT)} ({len(rendered):,} bytes)")


if __name__ == "__main__":
    main()
