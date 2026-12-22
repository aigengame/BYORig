from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
RELEASE_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "release-please.yml"
BYORIG_PORTAL_URL_RE = re.compile(r'https?://aigengame\.xyz(?:/[A-Za-z-]+)?/byorig[^\s)"\'>]*')
JOB_HEADER_RE = re.compile(r"^  (?P<name>[A-Za-z0-9_-]+):\s*$", re.MULTILINE)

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


def _workflow_job(workflow: str, job_name: str) -> str:
    _, found_jobs, jobs = workflow.partition("\njobs:\n")
    assert found_jobs, "workflow has no jobs section"
    matches = list(JOB_HEADER_RE.finditer(jobs))
    for index, match in enumerate(matches):
        if match.group("name") != job_name:
            continue
        end = matches[index + 1].start() if index + 1 < len(matches) else len(jobs)
        return jobs[match.start() : end]
    raise AssertionError(f"workflow job not found: {job_name}")


def _extract_step_run(job_yaml: str, step_name: str) -> str:
    step_header = f"      - name: {step_name}\n"
    _, found_step, after_header = job_yaml.partition(step_header)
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
        if not raw_line.startswith("          "):
            break
        lines.append(raw_line[10:])
    while lines and not lines[-1]:
        lines.pop()
    assert lines, f"empty run block in {step_name}"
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


@pytest.mark.parametrize(
    ("readme_name", "expected_url", "expected_nav_line"),
    [
        (
            "README.md",
            "https://aigengame.xyz/byorig/",
            "**English** | [简体中文](README_zh-CN.md) | **[Website & Showcase](https://aigengame.xyz/byorig/)**",
        ),
        (
            "README_zh-CN.md",
            "https://aigengame.xyz/zh/byorig/",
            "[English](README.md) | **简体中文** | **[官网与 3D 展示](https://aigengame.xyz/zh/byorig/)**",
        ),
    ],
)
def test_readmes_link_hero_and_top_nav_to_localized_byorig_pages(
    readme_name: str,
    expected_url: str,
    expected_nav_line: str,
) -> None:
    text = (REPO_ROOT / readme_name).read_text(encoding="utf-8")
    hero_re = re.compile(
        rf'<a\s+href="{re.escape(expected_url)}"\s*>\s*<img\s+src="assets/byorig-hero\.svg"',
    )
    assert hero_re.search(text), f"{readme_name} hero banner does not link to {expected_url}"
    assert expected_nav_line in text
    byorig_urls = BYORIG_PORTAL_URL_RE.findall(text)
    assert len(byorig_urls) >= 2
    assert set(byorig_urls) == {expected_url}


def test_release_please_workflow_appends_portal_link_idempotently(tmp_path: Path) -> None:
    workflow = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    release_job = _workflow_job(workflow, "release-please")
    append_job = _workflow_job(workflow, "append-release-portal-link")

    assert "release_created: ${{ steps.release.outputs.release_created }}" in release_job
    assert "tag_name: ${{ steps.release.outputs.tag_name }}" in release_job
    assert "needs: release-please" in append_job
    assert "if: needs.release-please.outputs.release_created == 'true'" in append_job
    assert "RELEASE_TAG: ${{ needs.release-please.outputs.tag_name }}" in append_job

    script = _extract_step_run(append_job, "Append portal link to published GitHub Release")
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

    # 1. Trailing-newline body with fenced block, double-backticks, and changelog bullet link
    #    still appends the standalone footer with a single blank-line separator.
    core_notes = (
        "## [0.5.1](https://github.com/aigengame/BYORig/compare/v0.5.0...v0.5.1)\n\n"
        "### Documentation\n\n"
        "* docs: link [Website](https://aigengame.xyz/byorig/) and ``[Website](https://aigengame.xyz/byorig/)``\n\n"
        "```markdown\n"
        "[Website](https://aigengame.xyz/byorig/)\n"
        "```"
    )
    body_file.write_text(core_notes + "\n\n", encoding="utf-8", newline="\n")
    first_calls = run_step()
    expected_stamped = core_notes + "\n\n[BYORig Website & 3D Showcase](https://aigengame.xyz/byorig/)\n"
    assert body_file.read_text(encoding="utf-8") == expected_stamped
    assert len(first_calls) == 2
    assert first_calls[1].startswith("release edit v0.5.1 --repo aigengame/BYORig --notes-file ")

    # 2. Re-running (even with CRLF line endings) performs no `gh release edit`.
    crlf_bytes = expected_stamped.replace("\n", "\r\n").encode("utf-8")
    body_file.write_bytes(crlf_bytes)
    second_calls = run_step()
    assert body_file.read_bytes() == crlf_bytes
    assert len(second_calls) == 1
    assert second_calls[0].startswith("release view v0.5.1 ")

    # 3. Empty or whitespace-only release body omits leading blank lines.
    body_file.write_text("  \n", encoding="utf-8", newline="\n")
    empty_calls = run_step()
    assert body_file.read_text(encoding="utf-8") == "[BYORig Website & 3D Showcase](https://aigengame.xyz/byorig/)\n"
    assert len(empty_calls) == 2
