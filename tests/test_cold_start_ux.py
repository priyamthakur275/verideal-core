"""Tests for the cold-start 'Waking up, about 1 minute' UX in verideal/static/index.html."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "verideal" / "static" / "index.html"


def test_cold_start_waking_banner_and_cleanup():
    html = INDEX.read_text(encoding="utf-8")
    assert "Waking up, about 1 minute" in html
    assert "Loading review workspace…" in html
    assert "Please wait without reloading — this page connects automatically." in html
    assert 'role="status"' in html or 'role:"status"' in html
    assert 'aria-live="polite"' in html or '"aria-live":"polite"' in html
    assert "e.status >= 502" in html
    assert "clearInterval" in html
    assert "clearTimeout" in html
    assert "setTimeout(showWaking, 2500)" in html
    assert "Date.now() - t0 > 105000" in html


def test_static_ui_has_no_external_urls_or_proofgraph():
    html = INDEX.read_text(encoding="utf-8")
    # Strip comments before checking user-facing strings
    no_comments = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    no_comments = re.sub(r"/\*.*?\*/", "", no_comments, flags=re.S)
    assert "proofgraph" not in no_comments.lower()
    # Ensure no external <script src>, <link href>, or @import references
    assert not re.search(r'<(?:script|link|img)[^>]+(?:src|href)=["\']https?://', html, flags=re.I)
    assert not re.search(r'@import\s+url\(["\']?https?://', html, flags=re.I)
