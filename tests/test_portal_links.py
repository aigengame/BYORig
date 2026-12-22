from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
README_EN = REPO_ROOT / "README.md"
README_ZH = REPO_ROOT / "README_zh-CN.md"
RELEASE_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "release-please.yml"
PORTAL_URL_RE = re.compile(r'https?://aigengame\.xyz[^\s)"\'>]*')

FAKE_GH_SCRIPT = """#!/usr/bin/env bash
set -euo pipefail
printf '%s\\n' "$*" >> "$FAKE_GH_STATE/calls.log"
cmd="$1"
sub="$2"
shift 2
if [[ "$cmd" != "release" ]]; then
  echo "unexpected gh command: $cmd" >&2
  exit 2
fi
case "$sub" in
  view)
    cat "$FAKE_GH_STATE/body.md"
    ;;
  edit)
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --notes-file)
          cp "$2" "$FAKE_GH_STATE/body.md"
          shift 2
          ;;
        *)
          shift
          ;;
      esac
    done
    ;;
  *)
    echo "unexpected gh release subcommand: $sub" >&2
    exit 2
    ;;
esac
"""


def _extract_step_run(workflow: str, step_name: str) -> str:
    step_header = f"      - name: {step_name}\n"
    _, found_step, after_header = workflow.partition(step_header)
    assert found_step, f"step not found: {step_name}"
    next_step = re.search(r"\n      - ", after_header)
    step_body = after_header[: next_step.start()] if next_step else after_header
    _, found_run, after_run = step_body.partition("        run: |\n")
    assert found_run, f"step has no literal run block: {step_name}"
    lines: list[str] = []
    for raw_line in after_run.splitlines():
        if not raw_line.strip():
            lines.append("")
            continue
        assert raw_line.startswith("          "), f"unexpected indentation in {step_name}: {raw_line!r}"
        lines.append(raw_line[10:])
    return "\n".join(lines) + "\n"


def _posix_bash() -> str | None:
    candidates: list[str] = []
    if sys.platform == "win32":
        git_path = shutil.which("git")
        if git_path:
            git_root = Path(git_path).resolve().parents[1]
            for rel in ("bin/bash.exe", "usr/bin/bash.exe"):
                candidate = git_root / rel
                if candidate.is_file():
                    candidates.append(str(candidate))
    which_bash = shutil.which("bash")
    if which_bash and "system32" not in which_bash.lower():
        candidates.append(which_bash)
    for candidate in candidates:
        try:
            probe = subprocess.run(
                [candidate, "-c", "printf ok"],
                capture_output=True,
                text=True,
                timeout=5,
            )
        except OSError:
            continue
        if probe.returncode == 0 and probe.stdout == "ok":
            return candidate
    return None


def test_readmes_link_hero_and_top_nav_to_localized_byorig_pages() -> None:
    en_text = README_EN.read_text(encoding="utf-8")
    zh_text = README_ZH.read_text(encoding="utf-8")

    assert '<a href="https://aigengame.xyz/byorig/">\n    <img src="assets/byorig-hero.svg"' in en_text
    assert "**English** | [简体中文](README_zh-CN.md) | **[Website & Showcase](https://aigengame.xyz/byorig/)**" in en_text
    assert PORTAL_URL_RE.findall(en_text) == [
        "https://aigengame.xyz/byorig/",
        "https://aigengame.xyz/byorig/",
    ]

    assert '<a href="https://aigengame.xyz/zh/byorig/">\n    <img src="assets/byorig-hero.svg"' in zh_text
    assert "[English](README.md) | **简体中文** | **[官网与 3D 展示](https://aigengame.xyz/zh/byorig/)**" in zh_text
    assert PORTAL_URL_RE.findall(zh_text) == [
        "https://aigengame.xyz/zh/byorig/",
        "https://aigengame.xyz/zh/byorig/",
    ]


def test_release_please_workflow_appends_portal_link_idempotently(tmp_path: Path) -> None:
    workflow = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    assert "id: release\n        uses: googleapis/release-please-action@v4" in workflow
    assert "if: steps.release.outputs.release_created == 'true'" in workflow
    assert "RELEASE_TAG: ${{ steps.release.outputs.tag_name }}" in workflow

    script = _extract_step_run(workflow, "Append portal link to published GitHub Release")
    bash = _posix_bash()
    if bash is None:
        if sys.platform.startswith("linux"):
            pytest.fail("POSIX bash is required on Linux CI")
        pytest.skip("requires POSIX bash to execute workflow step")

    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    gh_stub = fake_bin / "gh"
    gh_stub.write_text(FAKE_GH_SCRIPT, encoding="utf-8", newline="\n")
    gh_stub.chmod(0o755)

    state_dir = tmp_path / "gh-state"
    state_dir.mkdir()
    body_file = state_dir / "body.md"
    calls_log = state_dir / "calls.log"

    bash_dir = str(Path(bash).parent)
    base_path = os.environ.get("PATH", "")
    env = {
        **os.environ,
        "PATH": os.pathsep.join(["./fake-bin", bash_dir, base_path]),
        "FAKE_GH_STATE": "./gh-state",
        "RELEASE_TAG": "v0.5.1",
        "GITHUB_REPOSITORY": "aigengame/BYORig",
    }

    def run_step() -> list[str]:
        calls_log.unlink(missing_ok=True)
        subprocess.run(
            [bash, "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
            cwd=tmp_path,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )
        return calls_log.read_text(encoding="utf-8").splitlines()

    # 1. Existing changelog body (even with an inline-code mention) appends the live link once.
    initial_body = (
        "## [0.5.1](https://github.com/aigengame/BYORig/compare/v0.5.0...v0.5.1)\n\n"
        "### Documentation\n\n"
        "* document `[Website](https://aigengame.xyz/byorig/)` link"
    )
    body_file.write_text(initial_body, encoding="utf-8", newline="\n")
    first_calls = run_step()
    expected_stamped = initial_body + "\n\n[BYORig Website & 3D Showcase](https://aigengame.xyz/byorig/)\n"
    assert body_file.read_text(encoding="utf-8") == expected_stamped
    assert len(first_calls) == 2
    assert first_calls[1].startswith("release edit v0.5.1 --repo aigengame/BYORig --notes-file ")

    # 2. Re-running when the portal link is already present performs no `gh release edit`.
    second_calls = run_step()
    assert body_file.read_text(encoding="utf-8") == expected_stamped
    assert len(second_calls) == 1
    assert second_calls[0].startswith("release view v0.5.1 ")

    # 3. Empty release body omits leading blank lines.
    body_file.write_text("", encoding="utf-8", newline="\n")
    empty_calls = run_step()
    assert body_file.read_text(encoding="utf-8") == "[BYORig Website & 3D Showcase](https://aigengame.xyz/byorig/)\n"
    assert len(empty_calls) == 2
