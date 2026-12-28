"""Regression tests verifying DOMPurify integration across all frontend HTML/SVG sinks."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
DIST_ASSETS = ROOT / "dist" / "assets"
SANITIZE_JS = SRC_DIR / "utils" / "sanitize.js"


def test_sanitize_module_exists_and_forbids_dangerous_tags_attrs():
    assert SANITIZE_JS.exists(), "src/utils/sanitize.js must exist"
    text = SANITIZE_JS.read_text(encoding="utf-8")
    assert "import DOMPurify from 'dompurify'" in text
    assert "export function sanitizeSvg" in text
    assert "export function sanitizeKatex" in text
    for forbidden in ("'script'", "'iframe'", "'object'", "'embed'", "'onerror'", "'onload'", "'onclick'"):
        assert forbidden in text, f"Missing forbidden entry {forbidden} in sanitize.js"
    assert "'foreignObject'" in text


def test_all_dangerously_set_inner_html_sinks_are_sanitized():
    pattern = re.compile(r"dangerouslySetInnerHTML\s*=\s*\{\{\s*__html\s*:\s*([^}]+)\}\}")
    sinks = []
    for path in sorted(SRC_DIR.rglob("*.jsx")):
        content = path.read_text(encoding="utf-8")
        for m in pattern.finditer(content):
            expr = m.group(1).strip()
            sinks.append((str(path.relative_to(ROOT)), expr))

    assert len(sinks) == 6, f"Expected 6 sinks, found {len(sinks)}: {sinks}"
    for rel_path, expr in sinks:
        assert expr.startswith("sanitizeSvg(") or expr.startswith("sanitizeKatex("), (
            f"Unsanitized dangerouslySetInnerHTML in {rel_path}: {expr}"
        )


def test_dist_bundle_contains_dompurify_and_no_legacy_book_leaks():
    js_files = sorted(DIST_ASSETS.glob("*.js"))
    assert js_files, "dist/assets/*.js must be built"

    needles = (
        "context-36-1-1",
        "Which one of the following is not a prime number",
        "const BOOK=",
        "sourceConflict",
        "native-layout",
    )
    found_dompurify = False
    for js in js_files:
        text = js.read_text(encoding="utf-8", errors="ignore")
        if "DOMPurify" in text or "FORBID_TAGS" in text:
            found_dompurify = True
        for needle in needles:
            assert needle not in text, f"Legacy leak {needle!r} found in {js.name}"

    assert found_dompurify, "DOMPurify code not found in built dist/assets/*.js"


def test_csp_remains_report_only_during_dompurify_task():
    server_py = (ROOT / "server.py").read_text(encoding="utf-8")
    assert "Content-Security-Policy-Report-Only" in server_py
