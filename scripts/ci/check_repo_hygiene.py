#!/usr/bin/env python3
"""Zero-dependency repository hygiene, static integrity, and sanitization gate for BYORig.

Runs identically in local dev (`uv run --no-sync python scripts/ci/check_repo_hygiene.py`)
and in GitHub Actions CI (<3s, zero GPU, zero Blender, zero model downloads, zero disk writes):
  1. In-memory Python syntax compilation (`compile`) across all repository `.py` files
  2. JSON syntax validation across workflows, configs, and release manifests
  3. SVG XML well-formedness across `assets/*.svg`
  4. Relative Markdown link & `<img src>` resolution across all `*.md` (ignoring fenced code blocks)
  5. PNG chunk hygiene & bounds validation across `showcase/**/*.png` (forbids embedded prompts/EXIF/PII)
  6. Data sanitization & project-specific IP leak guard
  7. Version SSOT check across `pyproject.toml`, `uv.lock`, and `.release-please-manifest.json` (when released)
"""
from __future__ import annotations

import json
import os
import re
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

FORBIDDEN_PNG_CHUNKS = {"tEXt", "zTXt", "iTXt", "eXIf", "tIME"}
EXCLUDED_DIRS = {
    ".git",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "ComfyUI",
    "outputs",
    "models",
    "venv",
    "tmp",
}

SANITIZATION_PATTERNS: list[tuple[str, str]] = [
    (r"/Users/[A-Za-z0-9_.-]+/", "macOS personal home path"),
    (r"/home/[A-Za-z0-9_.-]+/", "Linux personal home path"),
    (r"C:\\Users\\[A-Za-z0-9_.-]+\\", "Windows personal home path"),
    (r"hf_[A-Za-z0-9]{16,}", "HuggingFace API token"),
    (r"ghp_[A-Za-z0-9]{20,}", "GitHub classic PAT"),
    (r"gho_[A-Za-z0-9]{20,}", "GitHub OAuth token"),
    (r"github_pat_[A-Za-z0-9_]{20,}", "GitHub fine-grained PAT"),
    (r"AIza[0-9A-Za-z_-]{25,}", "Google API key"),
    (r"ya29\.[0-9A-Za-z_-]{20,}", "Google OAuth access token"),
    (r"AKIA[0-9A-Z]{16}", "AWS access key ID"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "PEM private key"),
]


def _is_excluded(rel_parts: tuple[str, ...]) -> bool:
    return any(part in EXCLUDED_DIRS or part.startswith(".venv") for part in rel_parts)


def iter_repo_files(pattern: str) -> list[Path]:
    out: list[Path] = []
    for p in sorted(REPO_ROOT.rglob(pattern)):
        if _is_excluded(p.relative_to(REPO_ROOT).parts):
            continue
        if p.is_file():
            out.append(p)
    return out


def check_py_syntax() -> list[str]:
    errors: list[str] = []
    py_files = iter_repo_files("*.py")
    for p in py_files:
        try:
            compile(p.read_text(encoding="utf-8"), str(p), "exec")
        except SyntaxError as exc:
            errors.append(f"syntax error in {p.relative_to(REPO_ROOT).as_posix()}: {exc}")
    print(f"[hygiene] py syntax: {len(py_files)} files checked")
    return errors


def check_json_and_svg() -> list[str]:
    errors: list[str] = []
    json_files = iter_repo_files("*.json")
    for p in json_files:
        try:
            json.loads(p.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"invalid JSON in {p.relative_to(REPO_ROOT).as_posix()}: {exc}")

    svg_files = iter_repo_files("*.svg")
    for p in svg_files:
        try:
            ET.fromstring(p.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(f"invalid SVG XML in {p.relative_to(REPO_ROOT).as_posix()}: {exc}")

    print(f"[hygiene] JSON/SVG: {len(json_files)} JSON, {len(svg_files)} SVG checked")
    return errors


def _strip_fenced_code(text: str) -> str:
    return re.sub(r"```[\s\S]*?```", "", text)


def check_markdown_links() -> list[str]:
    errors: list[str] = []
    badge_re = re.compile(r"\[!\[[^\]]*\]\([^)]*\)\]\(([^)#\s]+)")
    link_re = re.compile(r"!?\[[^\]]*\]\(([^)#\s]+)")
    img_src_re = re.compile(r'<img\b[^>]*\bsrc=["\']([^"\'#\s]+)["\']')
    md_files = iter_repo_files("*.md")
    for md in md_files:
        text = _strip_fenced_code(md.read_text(encoding="utf-8"))
        targets = [m.group(1).strip() for m in badge_re.finditer(text)]
        targets.extend(m.group(1).strip() for m in link_re.finditer(text))
        targets.extend(m.group(1).strip() for m in img_src_re.finditer(text))
        for target in targets:
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            resolved = (md.parent / target).resolve()
            if not resolved.exists():
                errors.append(f"broken relative link in {md.relative_to(REPO_ROOT).as_posix()}: {target}")
    print(f"[hygiene] Markdown links & <img>: {len(md_files)} files checked")
    return errors


def check_png_chunks() -> list[str]:
    errors: list[str] = []
    png_files = [p for p in iter_repo_files("*.png") if p.relative_to(REPO_ROOT).parts[0] == "showcase"]
    for png in png_files:
        data = png.read_bytes()
        if data[:8] != b"\x89PNG\r\n\x1a\n":
            errors.append(f"invalid PNG header: {png.relative_to(REPO_ROOT).as_posix()}")
            continue
        pos = 8
        found_bad: set[str] = set()
        saw_iend = False
        truncated = False
        while pos < len(data):
            if pos + 12 > len(data):
                truncated = True
                break
            length = struct.unpack(">I", data[pos : pos + 4])[0]
            if pos + 12 + length > len(data):
                truncated = True
                break
            ctype = data[pos + 4 : pos + 8].decode("ascii", errors="replace")
            if ctype == "IEND":
                saw_iend = True
            if ctype in FORBIDDEN_PNG_CHUNKS:
                found_bad.add(ctype)
            pos += 12 + length
        if truncated or not saw_iend:
            errors.append(f"truncated/corrupt PNG chunk (missing IEND) in {png.relative_to(REPO_ROOT).as_posix()}")
        if found_bad:
            errors.append(f"forbidden PNG metadata chunks {sorted(found_bad)} in {png.relative_to(REPO_ROOT).as_posix()}")
    print(f"[hygiene] Showcase PNG chunks: {len(png_files)} PNGs checked")
    return errors


def check_sanitization() -> list[str]:
    errors: list[str] = []
    self_path = Path(__file__).resolve()
    patterns = list(SANITIZATION_PATTERNS)
    extra_regex = os.environ.get("BYORIG_EXTRA_DENYLIST_REGEX", "").strip()
    if extra_regex:
        patterns.append((extra_regex, "custom denylist pattern"))
    text_globs = ("*.py", "*.md", "*.json", "*.yaml", "*.yml", "*.toml", "*.svg")
    scanned = 0
    for glob in text_globs:
        for p in iter_repo_files(glob):
            if p.resolve() == self_path:
                continue
            scanned += 1
            txt = p.read_text(encoding="utf-8", errors="ignore")
            for pat, reason in patterns:
                if re.search(pat, txt):
                    errors.append(f"sanitization violation ({reason}) in {p.relative_to(REPO_ROOT).as_posix()}")
    print(f"[hygiene] Sanitization scan: {scanned} text files checked")
    return errors


def _read_toml(path: Path) -> dict | None:
    try:
        import tomllib  # Python 3.11+ stdlib

        return tomllib.loads(path.read_text(encoding="utf-8"))
    except ImportError:
        return None


def _extract_project_version_fallback(toml_text: str) -> str:
    in_project = False
    for line in toml_text.splitlines():
        s = line.strip()
        if s.startswith("["):
            in_project = s == "[project]"
            continue
        if in_project:
            m = re.match(r'^version\s*=\s*"([^"]+)"', s)
            if m:
                return m.group(1)
    return ""


def _extract_uv_lock_pkg_version(lock_text: str, pkg_name: str) -> str | None:
    try:
        import tomllib  # Python 3.11+ stdlib

        parsed = tomllib.loads(lock_text)
        for pkg in parsed.get("package", []):
            if pkg.get("name") == pkg_name:
                return str(pkg.get("version", ""))
        return None
    except ImportError:
        pass
    m = re.search(
        rf'\[\[package\]\]\s+name\s*=\s*"{re.escape(pkg_name)}"\s+version\s*=\s*"([^"]+)"',
        lock_text,
    )
    return m.group(1) if m else None


def check_version_parity() -> list[str]:
    errors: list[str] = []
    pyproject_path = REPO_ROOT / "pyproject.toml"
    parsed_py = _read_toml(pyproject_path)
    if parsed_py is not None:
        v_pyproject = str(parsed_py.get("project", {}).get("version", ""))
    else:
        v_pyproject = _extract_project_version_fallback(pyproject_path.read_text(encoding="utf-8"))

    if not v_pyproject:
        return ["missing [project].version in pyproject.toml"]

    v_lock: str | None = None
    lock_path = REPO_ROOT / "uv.lock"
    if lock_path.exists():
        v_lock = _extract_uv_lock_pkg_version(lock_path.read_text(encoding="utf-8"), "byorig")
        if v_lock != v_pyproject:
            errors.append(f"version mismatch: pyproject.toml={v_pyproject!r} vs uv.lock(byorig)={v_lock!r}")

    manifest_path = REPO_ROOT / ".release-please-manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if "." in manifest and manifest["."] != v_pyproject:
            errors.append(
                f"version mismatch: pyproject.toml={v_pyproject!r} vs .release-please-manifest.json={manifest['.']!r}"
            )

    print(f"[hygiene] Version SSOT: {v_pyproject} (uv.lock={v_lock})")
    return errors


def main() -> int:
    errors: list[str] = []
    errors.extend(check_py_syntax())
    errors.extend(check_json_and_svg())
    errors.extend(check_markdown_links())
    errors.extend(check_png_chunks())
    errors.extend(check_sanitization())
    errors.extend(check_version_parity())

    if errors:
        print("\n[hygiene] FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print("[hygiene] ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
