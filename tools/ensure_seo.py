#!/usr/bin/env python3
"""Re-apply Cyberpunk TCG meta SEO + Cloudflare Web Analytics after a dashboard publish.

Idempotent: safe to run on an already-SEO'd file or a fresh dashboard.html copy.
Analytics is injected before </body> so a generator republish cannot drop the beacon.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
FRAGMENT_PATH = REPO_ROOT / "seo" / "head.fragment.html"
ANALYTICS_FRAGMENT_PATH = REPO_ROOT / "seo" / "analytics.fragment.html"
INDEX_PATH = REPO_ROOT / "index.html"
ROBOTS_PATH = REPO_ROOT / "robots.txt"
SITEMAP_PATH = REPO_ROOT / "sitemap.xml"

PAGE_TITLE = "Cyberpunk TCG Meta"
DOC_TITLE = "Cyberpunk TCG Meta — Night City Showdowns Tier List & Matchups"
CANONICAL = "https://nikiva-dev.github.io/night-city-meta/"

SEO_START = "<!-- night-city-meta:seo-start -->"
SEO_END = "<!-- night-city-meta:seo-end -->"
ANALYTICS_START = "<!-- night-city-meta:analytics-start -->"
ANALYTICS_END = "<!-- night-city-meta:analytics-end -->"
BEACON_HOST = "static.cloudflareinsights.com/beacon.min.js"
EOR_CSS_START = "<!-- night-city-meta:eor-announce-css-start -->"
EOR_CSS_END = "<!-- night-city-meta:eor-announce-css-end -->"
EOR_START = "<!-- night-city-meta:eor-announce-start -->"
EOR_END = "<!-- night-city-meta:eor-announce-end -->"
EOR_HREF = "https://nikiva-dev.github.io/night-city-meta/eor/"
EOR_LABEL = "EOR Warsaw SIMULATION is up"
# Generator link is the disk sibling. Pages copies that file to eor/index.html.
_DISK_SIM_HREF = 'href="eor_warsaw_sim/dashboard.html"'
_PAGES_SIM_HREF = 'href="eor/"'

# Titles the generator commonly emits for the overall view / document title.
WIPE_TITLES = (
    "World meta — all weeks",
    "World meta - all weeks",
    "World meta",
)

ROBOTS_TXT = f"""User-agent: *
Allow: /

Sitemap: {CANONICAL}sitemap.xml
"""

SITEMAP_XML = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>{CANONICAL}</loc>
    <changefreq>weekly</changefreq>
    <priority>1.0</priority>
  </url>
  <url>
    <loc>{CANONICAL}eor/</loc>
    <changefreq>weekly</changefreq>
    <priority>0.6</priority>
  </url>
</urlset>
"""


def _load_fragment() -> str:
    text = FRAGMENT_PATH.read_text(encoding="utf-8").strip() + "\n"
    if SEO_START not in text or SEO_END not in text:
        raise SystemExit(f"SEO fragment missing markers: {FRAGMENT_PATH}")
    return text


def _load_analytics_fragment() -> str:
    text = ANALYTICS_FRAGMENT_PATH.read_text(encoding="utf-8").strip() + "\n"
    if ANALYTICS_START not in text or ANALYTICS_END not in text:
        raise SystemExit(f"Analytics fragment missing markers: {ANALYTICS_FRAGMENT_PATH}")
    if BEACON_HOST not in text:
        raise SystemExit(f"Analytics fragment missing Cloudflare beacon: {ANALYTICS_FRAGMENT_PATH}")
    return text


def _strip_existing_seo_tags(head: str) -> str:
    """Remove prior SEO tags so a fresh dashboard copy can be re-tagged cleanly."""
    patterns = [
        r"<title\b[^>]*>[\s\S]*?</title>\s*",
        r'<meta\s+name="description"[^>]*>\s*',
        r'<meta\s+name="robots"[^>]*>\s*',
        r'<link\s+rel="canonical"[^>]*>\s*',
        r'<meta\s+property="og:[^"]+"[^>]*>\s*',
        r'<meta\s+name="twitter:[^"]+"[^>]*>\s*',
        r'<script\s+type="application/ld\+json">[\s\S]*?</script>\s*',
    ]
    for pat in patterns:
        head = re.sub(pat, "", head, flags=re.I)
    # Drop a previous marked block if somehow nested oddly.
    head = re.sub(
        re.escape(SEO_START) + r"[\s\S]*?" + re.escape(SEO_END) + r"\s*",
        "",
        head,
    )
    return head


def inject_head(html: str, fragment: str) -> str:
    if SEO_START in html and SEO_END in html:
        html = re.sub(
            re.escape(SEO_START) + r"[\s\S]*?" + re.escape(SEO_END) + r"\n?",
            fragment,
            html,
            count=1,
        )
        return html

    m = re.search(r"<head\b[^>]*>", html, flags=re.I)
    if not m:
        raise SystemExit("index.html has no <head>")

    head_open_end = m.end()
    head_close = re.search(r"</head>", html[head_open_end:], flags=re.I)
    if not head_close:
        raise SystemExit("index.html has no </head>")

    head_inner_start = head_open_end
    head_inner_end = head_open_end + head_close.start()
    head_inner = html[head_inner_start:head_inner_end]
    cleaned = _strip_existing_seo_tags(head_inner)

    # Prefer inserting after charset + viewport when present.
    insert_at = 0
    for pat in (
        r'<meta\s+charset="[^"]*"\s*/?>\s*',
        r'<meta\s+name="viewport"[^>]*>\s*',
    ):
        mm = re.match(pat, cleaned[insert_at:], flags=re.I)
        if mm:
            insert_at += mm.end()

    new_inner = cleaned[:insert_at] + fragment + cleaned[insert_at:]
    return html[:head_inner_start] + new_inner + html[head_inner_end:]


def _strip_existing_analytics(html: str) -> str:
    """Remove marked analytics blocks and any stray Cloudflare beacon scripts."""
    html = re.sub(
        re.escape(ANALYTICS_START) + r"[\s\S]*?" + re.escape(ANALYTICS_END) + r"\s*",
        "",
        html,
    )
    # Generator copies may leave the stock Cloudflare comment wrapper mid-body.
    html = re.sub(
        r"(?:<!--\s*Cloudflare Web Analytics\s*-->\s*)?"
        r"<script\b[^>]*\bsrc=['\"]https?://static\.cloudflareinsights\.com/beacon\.min\.js[^'\"]*['\"][^>]*>\s*</script>"
        r"(?:\s*<!--\s*End Cloudflare Web Analytics\s*-->)?\s*",
        "",
        html,
        flags=re.I,
    )
    return html


def inject_analytics(html: str, fragment: str) -> str:
    """Ensure exactly one Cloudflare Web Analytics beacon, just before </body>."""
    if ANALYTICS_START in html and ANALYTICS_END in html:
        return re.sub(
            re.escape(ANALYTICS_START) + r"[\s\S]*?" + re.escape(ANALYTICS_END) + r"\n?",
            fragment,
            html,
            count=1,
        )

    cleaned = _strip_existing_analytics(html)
    body_close = re.search(r"</body\s*>", cleaned, flags=re.I)
    if not body_close:
        raise SystemExit("index.html has no </body>")
    insert = fragment if fragment.endswith("\n") else fragment + "\n"
    return cleaned[: body_close.start()] + insert + cleaned[body_close.start() :]


def _eor_css_block() -> str:
    return (
        f"{EOR_CSS_START}\n"
        '<style id="eor-announce-css">\n'
        ".eor-chip{display:inline-flex;align-items:center;grid-column:2;grid-row:3;"
        "justify-self:start;width:max-content;max-width:100%;margin-top:8px;"
        "padding:6px 12px;border:1px solid var(--rule);border-radius:999px;"
        "background:var(--accent-soft);color:var(--accent);font-size:14px;"
        "font-weight:600;line-height:1.2;text-decoration:none;white-space:nowrap}\n"
        ".eor-chip:hover{color:var(--accent)}\n"
        "@media (max-width:900px){.eor-chip{min-height:44px;padding:8px 14px;"
        "white-space:normal}}\n"
        "@media (min-width:901px){.brand-bar .brand{min-width:min-content}}\n"
        "</style>\n"
        f"{EOR_CSS_END}\n"
    )


def _eor_link_block() -> str:
    return (
        f"{EOR_START}"
        f'<a class="eor-chip" href="{EOR_HREF}">{EOR_LABEL}</a>'
        f"{EOR_END}\n"
    )


def inject_eor_announce(html: str) -> str:
    """Chip under the title. Republish keeps it because this runs after the copy."""
    css = _eor_css_block()
    if EOR_CSS_START in html and EOR_CSS_END in html:
        html = re.sub(
            re.escape(EOR_CSS_START) + r"[\s\S]*?" + re.escape(EOR_CSS_END) + r"\n?",
            css,
            html,
            count=1,
        )
    else:
        head_close = re.search(r"</head\s*>", html, flags=re.I)
        if not head_close:
            raise SystemExit("index.html has no </head>")
        html = html[: head_close.start()] + css + html[head_close.start() :]

    link = _eor_link_block()
    if EOR_START in html and EOR_END in html:
        return re.sub(
            re.escape(EOR_START) + r"[\s\S]*?" + re.escape(EOR_END) + r"\n?",
            link,
            html,
            count=1,
        )

    h1 = re.search(
        r'<h1\b[^>]*\bid=["\']page-title["\'][^>]*>.*?</h1>',
        html,
        flags=re.I | re.S,
    )
    if not h1:
        raise SystemExit("index.html has no page-title h1 for the EOR chip")
    return html[: h1.end()] + "\n" + link + html[h1.end() :]


def rewrite_warsaw_sim_href(html: str) -> str:
    """Point the header button at the published sim page.

    The dashboard generator links to ``eor_warsaw_sim/dashboard.html`` because
    that is the sibling folder on disk. ``publish.py`` copies that file to
    ``eor/index.html``, so the same href 404s on GitHub Pages.
    """
    return html.replace(_DISK_SIM_HREF, _PAGES_SIM_HREF)


def fix_page_title_h1(html: str) -> str:
    updated, n = re.subn(
        r'(<h1\b[^>]*\bid=["\']page-title["\'][^>]*>)(.*?)(</h1>)',
        lambda m: f"{m.group(1)}{PAGE_TITLE}{m.group(3)}",
        html,
        count=1,
        flags=re.I | re.S,
    )
    if n:
        return updated

    # Fallback: first h1 only when it still carries a wipe title.
    def h1_repl(m: re.Match[str]) -> str:
        inner = re.sub(r"<[^>]+>", "", m.group(2)).strip()
        if inner in WIPE_TITLES or inner.startswith("World meta"):
            return f"{m.group(1)}{PAGE_TITLE}{m.group(3)}"
        return m.group(0)

    return re.sub(r"(<h1\b[^>]*>)(.*?)(</h1>)", h1_repl, html, count=1, flags=re.I | re.S)


def fix_overall_view_title(html: str) -> str:
    """Keep VIEWS.overall.title on the SEO H1 after generator republish."""
    # "overall": {"title": "World meta — all weeks", ...
    pattern = (
        r'("overall"\s*:\s*\{\s*"title"\s*:\s*")'
        r'(?:World meta(?:\s*[—\-]\s*all weeks)?|Welcome to Night City,?\s*all weeks?)'
        r'(")'
    )
    html, n = re.subn(pattern, rf"\1{PAGE_TITLE}\2", html, count=1)
    if n:
        return html

    # Broader: if overall title is not already PAGE_TITLE, force it when it looks like a wipe.
    def overall_repl(m: re.Match[str]) -> str:
        current = m.group(2)
        if current == PAGE_TITLE:
            return m.group(0)
        if current in WIPE_TITLES or current.startswith("World meta"):
            return f"{m.group(1)}{PAGE_TITLE}{m.group(3)}"
        return m.group(0)

    return re.sub(
        r'("overall"\s*:\s*\{\s*"title"\s*:\s*")([^"]+)(")',
        overall_repl,
        html,
        count=1,
    )


def ensure_robots_and_sitemap() -> list[str]:
    changed: list[str] = []
    if (not ROBOTS_PATH.exists()) or ROBOTS_PATH.read_text(encoding="utf-8") != ROBOTS_TXT:
        ROBOTS_PATH.write_text(ROBOTS_TXT, encoding="utf-8")
        changed.append(str(ROBOTS_PATH.relative_to(REPO_ROOT)))
    if (not SITEMAP_PATH.exists()) or SITEMAP_PATH.read_text(encoding="utf-8") != SITEMAP_XML:
        SITEMAP_PATH.write_text(SITEMAP_XML, encoding="utf-8")
        changed.append(str(SITEMAP_PATH.relative_to(REPO_ROOT)))
    return changed


def apply_html_guards(html: str) -> str:
    """Inject SEO head + analytics beacon and normalize H1 / overall title."""
    html = inject_head(html, _load_fragment())
    html = fix_page_title_h1(html)
    html = fix_overall_view_title(html)
    html = inject_eor_announce(html)
    html = rewrite_warsaw_sim_href(html)
    html = inject_analytics(html, _load_analytics_fragment())
    return html


def ensure_seo(index_path: Path = INDEX_PATH, *, dry_run: bool = False) -> bool:
    if not index_path.exists():
        raise SystemExit(f"missing {index_path}")

    original = index_path.read_text(encoding="utf-8")
    html = apply_html_guards(original)

    changed = html != original
    if changed and not dry_run:
        index_path.write_text(html, encoding="utf-8")

    side = ensure_robots_and_sitemap() if not dry_run else []
    return changed or bool(side)


def _self_test() -> None:
    fragment = _load_fragment()
    analytics = _load_analytics_fragment()
    wiped = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World meta — all weeks</title>
<script>/* plotly */</script>
</head>
<body>
<div class="brand">
  <div class="eyebrow">Cyberpunk TCG</div>
  <h1 id="page-title">World meta — all weeks</h1>
</div>
<script>
const VIEWS = {"overall": {"title": "World meta — all weeks", "subtitle": "x"}, "w1": {"title": "Welcome to Night City, week 1"}};
</script>
<!-- Cloudflare Web Analytics --><script type='module' src='https://static.cloudflareinsights.com/beacon.min.js' data-cf-beacon='{"token": "stale-token"}'></script><!-- End Cloudflare Web Analytics -->
<script id="late">/* after beacon */</script>
</body>
</html>
"""
    out = inject_head(wiped, fragment)
    out = fix_page_title_h1(out)
    out = fix_overall_view_title(out)
    out = inject_eor_announce(out)
    out = inject_analytics(out, analytics)
    assert DOC_TITLE.replace("—", "—") in out.replace("&amp;", "&") or "Tier List" in out
    assert SEO_START in out and SEO_END in out
    assert ANALYTICS_START in out and ANALYTICS_END in out
    assert BEACON_HOST in out
    assert "stale-token" not in out
    assert out.count(BEACON_HOST) == 1
    assert out.index(ANALYTICS_START) < out.lower().index("</body>")
    assert out.index("id=\"late\"") < out.index(ANALYTICS_START)
    assert f'<h1 id="page-title">{PAGE_TITLE}</h1>' in out
    assert f'"overall": {{"title": "{PAGE_TITLE}"' in out
    assert "Welcome to Night City, week 1" in out  # week titles preserved
    # second pass idempotent for head markers / h1 / overall / analytics
    out2 = apply_html_guards(out)
    assert out2.count(SEO_START) == 1
    assert out2.count(ANALYTICS_START) == 1
    assert out2.count(BEACON_HOST) == 1
    assert out2.count(f'<h1 id="page-title">{PAGE_TITLE}</h1>') == 1
    assert out.count(EOR_LABEL) == 1
    assert out.count('class="eor-chip"') == 1
    assert "grid-column:2" in out
    assert "white-space:nowrap" in out
    assert EOR_HREF in out
    assert out.index("</h1>") < out.index(EOR_START) < out.lower().index("</body>")
    assert out2.count(EOR_LABEL) == 1
    assert out2.count('class="eor-chip"') == 1
    assert out2.count(EOR_CSS_START) == 1

    linked = wiped.replace(
        "</h1>",
        '</h1>\n<a class="theme-toggle warsaw-sim" '
        'href="eor_warsaw_sim/dashboard.html" title="EOR Warsaw Monte Carlo">'
        "Warsaw sim</a>",
        1,
    )
    fixed = apply_html_guards(linked)
    assert 'href="eor_warsaw_sim/dashboard.html"' not in fixed
    assert 'class="theme-toggle warsaw-sim" href="eor/"' in fixed
    again = apply_html_guards(fixed)
    assert 'href="eor_warsaw_sim/dashboard.html"' not in again
    assert again.count('class="theme-toggle warsaw-sim" href="eor/"') == 1

    missing = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>World meta</title></head>
<body><h1 id="page-title">World meta</h1></body></html>
"""
    restored = apply_html_guards(missing)
    assert ANALYTICS_START in restored and BEACON_HOST in restored
    assert restored.count(BEACON_HOST) == 1
    assert restored.count(EOR_LABEL) == 1
    assert restored.count('class="eor-chip"') == 1
    print("self-test ok")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--index", type=Path, default=INDEX_PATH)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--self-test", action="store_true")
    args = p.parse_args(argv)

    if args.self_test:
        _self_test()
        return 0

    changed = ensure_seo(args.index, dry_run=args.dry_run)
    if args.dry_run:
        print("SEO/analytics would change" if changed else "SEO/analytics already applied")
        return 0 if not changed else 2
    print("SEO/analytics updated" if changed else "SEO/analytics already applied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
