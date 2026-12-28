"""Additional hardening regression tests: admin email removal & CSP hash readiness."""

from __future__ import annotations

import base64
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
DIST_ASSETS = ROOT / "dist" / "assets"
LEGACY_ADMIN_EMAIL = "thirumalaikumarc.9489@gmail.com"


def test_no_hardcoded_admin_email_in_frontend_src():
    for path in sorted(SRC_DIR.rglob("*")):
        if path.suffix in {".js", ".jsx", ".ts", ".tsx"} and path.name != "bank.js":
            text = path.read_text(encoding="utf-8", errors="ignore").lower()
            assert LEGACY_ADMIN_EMAIL not in text, (
                f"Hardcoded admin email found in {path.relative_to(ROOT)}"
            )


def test_no_hardcoded_admin_email_in_dist_bundle():
    js_files = sorted(DIST_ASSETS.glob("*.js"))
    assert js_files, "dist/assets/*.js must be built"
    for js in js_files:
        text = js.read_text(encoding="utf-8", errors="ignore").lower()
        assert LEGACY_ADMIN_EMAIL not in text, (
            f"Hardcoded admin email found in built bundle {js.name}"
        )


def test_csp_plan_matches_index_html_inline_script_hash():
    index_html = (ROOT / "index.html").read_text(encoding="utf-8")
    scripts = re.findall(r"<script>([\s\S]*?)</script>", index_html)
    assert len(scripts) == 1, f"Expected 1 inline script in index.html, found {len(scripts)}"
    digest = base64.b64encode(hashlib.sha256(scripts[0].encode("utf-8")).digest()).decode()
    plan = (ROOT.parent / "CSP_ENFORCEMENT_PLAN.md").read_text(encoding="utf-8")
    assert f"sha256-{digest}" in plan, f"CSP plan missing expected hash sha256-{digest}"
