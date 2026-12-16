#!/usr/bin/env python3
"""Publish the world meta dashboard into this GitHub Pages repo.

PowerShell 5.1 chokes on dated week folders (WTNC_w2_2026-11-21) when scripts
use Split-Path -LiteralPath / advanced param binding. This Python entry point
owns path resolution, copy, SEO/analytics guards, and optional git commit/push.

Usage (from night-city-meta root):
  python tools\\publish.py --week w2
  python tools\\publish.py --week-dir C:\\...\\WTNC_w2_2026-11-21
  python tools\\publish.py --dashboard C:\\...\\cumulative\\dashboard.html
  python tools\\publish.py --week w2 --dry-run
  python tools\\publish.py --self-test
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ENSURE_SEO = Path(__file__).resolve().parent / "ensure_seo.py"
SIBLING_NAMES = ("assets", "data", "panels")
# Home Screen app (#12/#13): the publishable package sits beside this repo's
# index.html source. Only these entries go live; concepts/, docs/, tools/,
# INSTALL.md, and the preview PNG sheets stay local.
PWA_DIR_NAME = "night-city-meta-pwa"
PWA_FILES = ("manifest.webmanifest", "sw.js", "pwa-install.js", "favicon.svg")
PWA_TREES = ("icons",)
PWA_PATHS = (*PWA_FILES, *PWA_TREES)
PWA_ID = "/night-city-meta/"
PWA_START_URL = "/night-city-meta/?source=pwa"
PWA_VERSION_RE = re.compile(r"const VERSION = '[^']+';")
LIVE_URL = "https://nikiva-dev.github.io/night-city-meta/"
DEFAULT_TCG_ROOT = Path.home() / "Desktop" / "CyberpunkTCG"


def _tcg_root() -> Path:
    env = os.environ.get("CYBERPUNKTCG_ROOT", "").strip()
    if env:
        return Path(env)
    return DEFAULT_TCG_ROOT


def resolve_week_dir(week: str, tcg_root: Path | None = None) -> Path:
    """Resolve 'w2', '2', or a full WTNC_* folder name under WTNC/."""
    root = tcg_root or _tcg_root()
    wtnc = root / "WTNC"
    raw = week.strip()
    if not raw:
        raise SystemExit("--week is empty")

    candidate = Path(raw)
    if candidate.is_absolute() and candidate.is_dir():
        return candidate.resolve()

    # Bare folder name already under WTNC.
    named = wtnc / raw
    if named.is_dir():
        return named.resolve()

    # w2 / W2 / 2 → WTNC_w2_*
    key = raw.lower()
    if key.startswith("w") and key[1:].isdigit():
        prefix = f"WTNC_w{key[1:]}_"
    elif key.isdigit():
        prefix = f"WTNC_w{key}_"
    else:
        raise SystemExit(
            f"Cannot resolve --week {week!r}. Use w2, 2, or a WTNC folder name."
        )

    matches = sorted(p for p in wtnc.glob(prefix + "*") if p.is_dir())
    if not matches:
        raise SystemExit(f"No week folder matching {prefix}* under {wtnc}")
    if len(matches) > 1:
        names = ", ".join(p.name for p in matches)
        raise SystemExit(f"Ambiguous --week {week!r}: {names}")
    return matches[0].resolve()


def resolve_dashboard(
    *,
    week: str | None,
    week_dir: Path | None,
    dashboard: Path | None,
) -> tuple[Path, Path]:
    """Return (dashboard.html, cumulative_dir)."""
    if dashboard is not None:
        dash = dashboard.resolve()
    elif week_dir is not None:
        dash = (week_dir / "world_meta" / "cumulative" / "dashboard.html").resolve()
    elif week:
        dash = (
            resolve_week_dir(week) / "world_meta" / "cumulative" / "dashboard.html"
        ).resolve()
    else:
        raise SystemExit("Pass --week, --week-dir, or --dashboard.")

    if not dash.is_file():
        raise SystemExit(f"Dashboard not found: {dash}")
    return dash, dash.parent


def stamp_sw_version(sw_path: Path) -> str:
    """Rewrite ``VERSION`` so every publish drops stale shell/runtime caches."""
    stamp = datetime.now(timezone.utc).strftime("ncm-%Y%m%d-%H%M%S")
    text = sw_path.read_text(encoding="utf-8")
    new_text, count = PWA_VERSION_RE.subn(f"const VERSION = '{stamp}';", text, count=1)
    if count != 1:
        raise SystemExit(f"Could not stamp VERSION in {sw_path}")
    sw_path.write_text(new_text, encoding="utf-8")
    return stamp


def mirror_web_app(dest_root: Path, package_dir: Path | None = None) -> list[str]:
    """Copy the Home Screen app beside index.html, keeping ``icons/``."""
    package = (package_dir or (REPO_ROOT / PWA_DIR_NAME)).resolve()
    if not package.is_dir():
        raise SystemExit(f"Home Screen package not found: {package}")
    notes: list[str] = []
    for name in PWA_FILES:
        src = package / name
        if not src.is_file():
            raise SystemExit(f"Home Screen package is missing {name}: {src}")
        shutil.copy2(src, dest_root / name)
        notes.append(f"copied {name}")
    for name in PWA_TREES:
        src = package / name
        dst = dest_root / name
        if not src.is_dir():
            raise SystemExit(f"Home Screen package is missing {name}/: {src}")
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst)
        notes.append(f"copied {name}/")
    version = stamp_sw_version(dest_root / "sw.js")
    notes.append(f"stamped sw.js VERSION={version}")
    return notes


def mirror_site(
    dashboard: Path,
    cum_dir: Path,
    dest_root: Path,
    *,
    web_app_dir: Path | None = None,
) -> list[str]:
    """Copy shell + sibling folders + Home Screen app into dest_root."""
    notes: list[str] = []
    dest_index = dest_root / "index.html"
    shutil.copy2(dashboard, dest_index)
    notes.append(f"copied dashboard -> {dest_index.name}")

    for name in SIBLING_NAMES:
        src = cum_dir / name
        dst = dest_root / name
        if dst.exists():
            shutil.rmtree(dst)
        if src.is_dir():
            shutil.copytree(src, dst)
            notes.append(f"copied {name}/")
        else:
            notes.append(f"skip {name}/ (missing at source)")
    notes.extend(mirror_web_app(dest_root, web_app_dir))
    eor_src = cum_dir / "eor_warsaw_sim"
    if (eor_src / "dashboard.html").is_file():
        eor_dst = dest_root / "eor"
        eor_dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(eor_src / "dashboard.html", eor_dst / "index.html")
        notes.append("copied EOR dashboard -> eor/index.html")
        report = eor_src / "matchup_vs_champ.html"
        if report.is_file():
            shutil.copy2(report, eor_dst / "matchup_vs_champ.html")
            notes.append("copied eor/matchup_vs_champ.html")
    else:
        notes.append("skip eor/ (no eor_warsaw_sim/dashboard.html)")
    return notes


def web_app_problems(root: Path) -> list[str]:
    """Return reasons the staged Home Screen app would not install."""
    problems: list[str] = []
    for name in PWA_PATHS:
        if not (root / name).exists():
            problems.append(f"missing {name}")
    manifest_path = root / "manifest.webmanifest"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except ValueError as exc:
            problems.append(f"manifest is not JSON: {exc}")
            manifest = {}
        if manifest.get("id") != PWA_ID:
            problems.append(f"manifest id is {manifest.get('id')!r}, not {PWA_ID!r}")
        if manifest.get("scope") != PWA_ID:
            problems.append(f"manifest scope is {manifest.get('scope')!r}, not {PWA_ID!r}")
        if manifest.get("start_url") != PWA_START_URL:
            problems.append(
                f"manifest start_url is {manifest.get('start_url')!r}, not {PWA_START_URL!r}"
            )
        for icon in manifest.get("icons") or []:
            src = str(icon.get("src") or "")
            if not src:
                problems.append("manifest icon has no src")
            elif not (root / src).is_file():
                problems.append(f"manifest icon missing: {src}")
    index = root / "index.html"
    if index.is_file():
        text = index.read_text(encoding="utf-8")
        for needle in (
            'rel="manifest" href="manifest.webmanifest"',
            'href="favicon.svg"',
            'href="icons/icon-192.png"',
            'href="icons/apple-touch-icon.png"',
            'name="theme-color"',
            'name="mobile-web-app-capable"',
            "pwa-install.js",
        ):
            if needle not in text:
                problems.append(f"index.html is missing {needle}")
    else:
        problems.append("missing index.html")
    return problems


def served_problems(root: Path) -> list[str]:
    """Fetch every published app URL from a throwaway local server."""
    manifest_path = root / "manifest.webmanifest"
    if not manifest_path.is_file():
        return ["missing manifest.webmanifest"]
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        return [f"manifest is not JSON: {exc}"]
    urls = list(PWA_FILES)
    urls += [
        str(icon.get("src"))
        for icon in manifest.get("icons") or []
        if icon.get("src")
    ]
    urls.append("icons/apple-touch-icon.png")

    class QuietHandler(SimpleHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A003 - stdlib signature
            return

    handler = functools.partial(QuietHandler, directory=str(root))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    problems: list[str] = []
    try:
        for rel in urls:
            url = f"http://{host}:{port}/{rel}"
            try:
                with urllib.request.urlopen(url, timeout=5) as res:
                    if res.status != 200:
                        problems.append(f"{rel}: {res.status}")
            except Exception as exc:  # noqa: BLE001 - report every failed fetch
                problems.append(f"{rel}: {exc}")
    finally:
        server.shutdown()
        server.server_close()
    return problems


def run_ensure_seo() -> None:
    """Full SEO pass on the live repo index (also robots/sitemap)."""
    proc = subprocess.run(
        [sys.executable, str(ENSURE_SEO)],
        cwd=str(REPO_ROOT),
        check=False,
    )
    if proc.returncode != 0:
        raise SystemExit(f"ensure_seo.py failed with exit {proc.returncode}")


def apply_seo_html_only(index_path: Path) -> None:
    """Inject SEO + Cloudflare analytics into one HTML file (no robots/sitemap)."""
    # Import alongside this file (tools/).
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import ensure_seo as seo  # noqa: WPS433

    html = index_path.read_text(encoding="utf-8")
    index_path.write_text(seo.apply_html_guards(html), encoding="utf-8")


def git_publish(*, skip_commit: bool, skip_push: bool) -> None:
    if skip_commit:
        print("Done (copy + SEO/analytics). Skipped commit.")
        return

    paths = ["index.html", "robots.txt", "sitemap.xml", *SIBLING_NAMES, *PWA_PATHS,
             "eor", "netdeck", "staples"]
    subprocess.run(["git", "add", "--", *paths], cwd=str(REPO_ROOT), check=True)
    status = subprocess.run(
        ["git", "status", "--porcelain", "--", *paths],
        cwd=str(REPO_ROOT),
        check=True,
        capture_output=True,
        text=True,
    )
    if not status.stdout.strip():
        print("No file changes to commit.")
        return

    subprocess.run(
        ["git", "commit", "-m", "Update world dashboard (SEO/analytics preserved)"],
        cwd=str(REPO_ROOT),
        check=True,
    )
    if skip_push:
        print("Committed. Skipped push.")
        return

    subprocess.run(["git", "push"], cwd=str(REPO_ROOT), check=True)
    print(f"Pushed. Live: {LIVE_URL}")


def dry_run(dashboard: Path, cum_dir: Path) -> int:
    print(f"dashboard: {dashboard}")
    print(f"cumulative: {cum_dir}")
    for name in SIBLING_NAMES:
        src = cum_dir / name
        state = "ok" if src.is_dir() else "MISSING"
        print(f"  {name}/: {state}")

    with tempfile.TemporaryDirectory(prefix="ncm-publish-dry-") as tmp:
        dest = Path(tmp)
        for line in mirror_site(dashboard, cum_dir, dest):
            print(f"dry: {line}")
        apply_seo_html_only(dest / "index.html")
        index_text = (dest / "index.html").read_text(encoding="utf-8")
        if "Cyberpunk TCG Meta" not in index_text:
            raise SystemExit("dry-run: SEO title missing from staged index.html")
        if "night-city-meta:seo-start" not in index_text:
            raise SystemExit("dry-run: SEO fragment markers missing")
        if "night-city-meta:analytics-start" not in index_text:
            raise SystemExit("dry-run: analytics fragment markers missing")
        if "static.cloudflareinsights.com/beacon.min.js" not in index_text:
            raise SystemExit("dry-run: Cloudflare analytics beacon missing")
        for name in SIBLING_NAMES:
            if (cum_dir / name).is_dir() and not (dest / name).is_dir():
                raise SystemExit(f"dry-run: failed to stage {name}/")
        problems = web_app_problems(dest) + served_problems(dest)
        if problems:
            raise SystemExit("dry-run: Home Screen app: " + " | ".join(problems))
    print("dry-run ok (temp stage + SEO/analytics + Home Screen app)")
    return 0


def self_test() -> int:
    """Prove dated week folder names do not break resolve/copy/SEO/analytics."""
    with tempfile.TemporaryDirectory(prefix="ncm-publish-self-") as tmp:
        root = Path(tmp)
        # Deliberate ISO date segment — the PS 5.1 Split-Path -LiteralPath trap.
        week = root / "WTNC" / "WTNC_w9_2099-12-31"
        cum = week / "world_meta" / "cumulative"
        for name in SIBLING_NAMES:
            (cum / name).mkdir(parents=True)
            (cum / name / "probe.txt").write_text(name, encoding="utf-8")
        dash = cum / "dashboard.html"
        dash.write_text(
            """<!DOCTYPE html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="manifest" href="manifest.webmanifest">
<link rel="icon" href="favicon.svg" type="image/svg+xml">
<link rel="icon" href="icons/icon-192.png" sizes="192x192" type="image/png">
<link rel="apple-touch-icon" href="icons/apple-touch-icon.png">
<meta name="theme-color" content="#101216" media="(prefers-color-scheme: dark)">
<meta name="mobile-web-app-capable" content="yes">
<title>World meta — all weeks</title>
</head><body>
<h1 id="page-title">World meta — all weeks</h1>
<script>
const VIEWS = {"overall": {"title": "World meta — all weeks", "subtitle": "x"}};
</script>
<script src="pwa-install.js" defer></script>
</body></html>
""",
            encoding="utf-8",
        )

        # Fake Home Screen package: the same publishable shape as the real one.
        pwa = root / PWA_DIR_NAME
        (pwa / "icons").mkdir(parents=True)
        (pwa / "manifest.webmanifest").write_text(
            json.dumps(
                {
                    "id": PWA_ID,
                    "scope": PWA_ID,
                    "start_url": PWA_START_URL,
                    "icons": [
                        {"src": "icons/icon-192.png", "sizes": "192x192"},
                        {"src": "icons/icon-512.png", "sizes": "512x512"},
                    ],
                }
            ),
            encoding="utf-8",
        )
        (pwa / "sw.js").write_text(
            "/* test */\nconst VERSION = 'ncm-v0';\n",
            encoding="utf-8",
        )
        for name in ("pwa-install.js", "favicon.svg"):
            (pwa / name).write_text(name, encoding="utf-8")
        for name in ("icon-192.png", "icon-512.png", "apple-touch-icon.png"):
            (pwa / "icons" / name).write_bytes(b"png")

        resolved = resolve_week_dir("w9", tcg_root=root)
        assert resolved == week.resolve(), resolved
        got_dash, got_cum = resolve_dashboard(
            week=None, week_dir=week, dashboard=None
        )
        assert got_dash == dash.resolve()
        assert got_cum == cum.resolve()
        got_dash2, _ = resolve_dashboard(
            week=None, week_dir=None, dashboard=dash
        )
        assert got_dash2 == dash.resolve()

        dest = root / "pages"
        dest.mkdir()
        mirror_site(got_dash, got_cum, dest, web_app_dir=pwa)
        assert (dest / "index.html").is_file()
        for name in SIBLING_NAMES:
            assert (dest / name / "probe.txt").read_text(encoding="utf-8") == name
        for name in PWA_PATHS:
            assert (dest / name).exists(), f"Home Screen {name} not staged"
        stamped = (dest / "sw.js").read_text(encoding="utf-8")
        assert "const VERSION = 'ncm-v0';" not in stamped, stamped
        assert PWA_VERSION_RE.search(stamped), stamped
        problems = web_app_problems(dest)
        assert not problems, problems
        served = served_problems(dest)
        assert not served, served

        apply_seo_html_only(dest / "index.html")
        text = (dest / "index.html").read_text(encoding="utf-8")
        assert "Cyberpunk TCG Meta" in text
        assert "night-city-meta:seo-start" in text
        assert "night-city-meta:analytics-start" in text
        assert "static.cloudflareinsights.com/beacon.min.js" in text
        assert text.count("static.cloudflareinsights.com/beacon.min.js") == 1

        # Pathlib parent of a dated path must work (the old PS failure mode).
        assert Path(
            str(dash)
        ).parent.name == "cumulative", "dated path parent resolution failed"

    # ensure_seo's own self-test
    proc = subprocess.run(
        [sys.executable, str(ENSURE_SEO), "--self-test"],
        cwd=str(REPO_ROOT),
        check=False,
    )
    if proc.returncode != 0:
        raise SystemExit("ensure_seo --self-test failed")

    print("publish self-test ok")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--week", help="Short week id: w2, 2, or WTNC_w2_YYYY-MM-DD")
    p.add_argument("--week-dir", type=Path, help="Full path to WTNC week folder")
    p.add_argument("--dashboard", type=Path, help="Path to cumulative/dashboard.html")
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Stage to temp + SEO/analytics; no writes to repo",
    )
    p.add_argument("--skip-commit", action="store_true")
    p.add_argument("--skip-push", action="store_true")
    p.add_argument("--self-test", action="store_true")
    args = p.parse_args(argv)

    if args.self_test:
        return self_test()

    dashboard, cum_dir = resolve_dashboard(
        week=args.week,
        week_dir=args.week_dir,
        dashboard=args.dashboard,
    )

    if args.dry_run:
        return dry_run(dashboard, cum_dir)

    print(f"Publishing from {dashboard}")
    for line in mirror_site(dashboard, cum_dir, REPO_ROOT):
        print(line)
    print("Ensuring SEO head / H1 / overall title / Cloudflare analytics")
    run_ensure_seo()
    git_publish(skip_commit=args.skip_commit, skip_push=args.skip_push)
    return 0


if __name__ == "__main__":
    sys.exit(main())
