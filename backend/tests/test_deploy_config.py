"""Guards for the Vercel build, so fixed deploy problems cannot come back unnoticed."""

import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _json(*path):
    with open(os.path.join(ROOT, *path), encoding="utf-8") as fh:
        return json.load(fh)


def test_vercel_serves_the_web_app_not_a_fastapi_app():
    v = _json("vercel.json")
    # without this, Vercel auto-detects FastAPI and sends every page to Python (FUNCTION_INVOCATION_FAILED)
    assert "framework" in v and v["framework"] in (None, "vite")
    assert v["outputDirectory"] == "frontend/dist"
    assert "memory" not in v["functions"]["api/index.py"]  # ignored by Vercel; only produced a warning


def test_vercel_commands_clear_the_unknown_npm_cache_dir_setting():
    v = _json("vercel.json")
    # Vercel sets npm's "cache-dir"; npm warns it "will error in a future major version"
    for key in ("installCommand", "buildCommand"):
        assert "unset npm_config_cache_dir NPM_CONFIG_CACHE_DIR" in v[key], key


def test_every_package_with_an_install_script_is_approved():
    allowed = _json("frontend", "package.json").get("allowScripts", {})
    lock = _json("frontend", "package-lock.json")
    # Vercel builds on Linux; packages limited to other systems (e.g. fsevents, macOS) are never installed there
    needing = sorted({path.split("node_modules/")[-1] for path, meta in lock.get("packages", {}).items()
                      if path and meta.get("hasInstallScript") and "linux" in meta.get("os", ["linux"])})
    missing = [p for p in needing if p not in allowed and not any(k.startswith(p + "@") for k in allowed)]
    assert not missing, f"add to frontend/package.json allowScripts (after reviewing the script): {missing}"


def test_python_version_is_pinned_for_vercel():
    with open(os.path.join(ROOT, ".python-version"), encoding="utf-8") as fh:
        assert fh.read().strip() == "3.12"
