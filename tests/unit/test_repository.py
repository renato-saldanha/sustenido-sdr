"""Repository-level checks: git ignore rules, .env.example, pyproject tooling."""

from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

# Oracle written by hand from the F01 spec (section 6), not derived from the code.
EXPECTED_DEFAULTS = {
    "LLM_MODE": "gemini",
    "GEMINI_CHAT_MODEL": "gemini-3.5-flash-lite",
    "GEMINI_EMBEDDING_MODEL": "gemini-embedding-001",
    "DATA_DIR": "data",
    "HISTORY_DIR": ".history",
    "API_HOST": "127.0.0.1",
    "API_PORT": "8000",
    "MESSAGE_MAX_CHARS": "1000",
    "RATE_LIMIT_SESSION_PER_MINUTE": "20",
    "RATE_LIMIT_IP_PER_MINUTE": "60",
    "LOG_LEVEL": "INFO",
    "CHAT_LOG_FILE": ".logs/chat.log",
    "POLICY_MIN_SIMILARITY": "0.69",
    "LANGFUSE_BASE_URL": "https://cloud.langfuse.com",
}


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    if shutil.which("git") is None:
        pytest.skip("git is not installed, cannot inspect ignore rules")
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)


def _pyproject() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_env_is_gitignored() -> None:
    assert _git("check-ignore", "-q", ".env").returncode == 0
    assert _git("check-ignore", "-q", ".history/x").returncode == 0


def test_history_files_are_gitignored() -> None:
    """SVC/REPO-HISTORY-FILES-01: sessions, state, quarantine and the counter stay out of git."""
    for path in (
        ".history/sessions/k3f9a2x7qm.json",
        ".history/sessions/k3f9a2x7qm.state.json",
        ".history/sessions/k3f9a2x7qm.json.broken-20261031T100000",
        ".history/order_attempts.json",
    ):
        assert _git("check-ignore", "-q", path).returncode == 0, path
    tracked = _git("ls-files", ".history")
    assert tracked.returncode == 0, tracked.stderr
    assert tracked.stdout.strip() == ""


def test_env_example_is_not_ignored() -> None:
    assert _git("check-ignore", "-q", ".env.example").returncode == 1


def test_env_example_and_lockfile_are_tracked() -> None:
    tracked = _git("ls-files", "--error-unmatch", ".env.example", "uv.lock")
    assert tracked.returncode == 0, tracked.stderr


def test_eval_reports_is_gitignored() -> None:
    assert _git("check-ignore", "-q", "eval/reports/x").returncode == 0


def test_chat_log_is_gitignored() -> None:
    assert _git("check-ignore", "-q", ".logs/chat.log").returncode == 0


def test_env_example_has_empty_key_and_commented_defaults() -> None:
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    assert "GOOGLE_API_KEY=" in lines
    for name, value in EXPECTED_DEFAULTS.items():
        assert f"# {name}={value}" in lines, name
    assert "# REFERENCE_DATE=" in lines
    uncommented = [ln for ln in lines if ln and not ln.startswith("#")]
    assert uncommented == ["GOOGLE_API_KEY=", "LANGFUSE_PUBLIC_KEY=", "LANGFUSE_SECRET_KEY="]


def test_env_example_contains_no_key_value() -> None:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert not re.search(r"AIza[0-9A-Za-z_-]{20,}", text)


def test_pytest_markers_registered_and_live_excluded_by_default() -> None:
    options = _pyproject()["tool"]["pytest"]["ini_options"]
    names = {m.split(":", 1)[0].strip() for m in options["markers"]}
    assert {"live", "golden", "adversarial"} <= names
    assert "not live" in options["addopts"]


def _pytest_with_project_config(tmp_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run pytest on files under tmp_path using the project's pyproject.toml settings.

    The child runs in UTF-8 mode: on Windows its output would otherwise be in the ANSI code page,
    and one accented character (a localized OS error message) would break the UTF-8 read. Its
    confcutdir is tmp_path, so the collection starts there and never walks the temp folder."""
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-c",
            str(ROOT / "pyproject.toml"),
            "--rootdir",
            str(tmp_path),
            "--confcutdir",
            str(tmp_path),
            "-p",
            "no:cacheprovider",
            *args,
        ],
        cwd=tmp_path,
        env={**os.environ, "PYTHONUTF8": "1"},
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def test_markers_have_descriptions(tmp_path: Path) -> None:
    result = _pytest_with_project_config(tmp_path, "--markers")
    assert result.returncode == 0, result.stderr
    for name in ("live", "golden", "adversarial"):
        line = next(
            (ln for ln in result.stdout.splitlines() if ln.startswith(f"@pytest.mark.{name}:")),
            None,
        )
        assert line is not None, name
        assert line.split(":", 1)[1].strip(), name


def test_live_test_is_deselected_by_default_and_selected_with_marker(tmp_path: Path) -> None:
    (tmp_path / "test_tmp_live.py").write_text(
        "import pytest\n\n\n@pytest.mark.live\ndef test_needs_gemini():\n    pass\n",
        encoding="utf-8",
    )
    default = _pytest_with_project_config(tmp_path, "--collect-only", "-q", "test_tmp_live.py")
    assert "test_needs_gemini" not in default.stdout
    assert "1 deselected" in default.stdout

    live = _pytest_with_project_config(
        tmp_path, "--collect-only", "-q", "-m", "live", "test_tmp_live.py"
    )
    assert live.returncode == 0, live.stdout + live.stderr
    assert "test_needs_gemini" in live.stdout


def test_pytest_subprocess_collects_nothing_above_tmp_path(tmp_path: Path) -> None:
    """The project's confcutdir did not bound the child: with tmp_path on another drive, the child
    collected down from the drive root and compared every entry of the temp folder, so a folder
    that another process removed in between failed the collection at random (WinError 2)."""
    (tmp_path / "test_tmp_tree.py").write_text("def test_tree():\n    pass\n", encoding="utf-8")
    result = _pytest_with_project_config(tmp_path, "--collect-only", "test_tmp_tree.py")
    assert result.returncode == 0, result.stdout + result.stderr
    dirs = [ln.strip() for ln in result.stdout.splitlines() if ln.strip().startswith("<Dir ")]
    assert dirs == [f"<Dir {tmp_path.name}>"]


def test_pytest_subprocess_output_is_read_even_with_non_ascii_text(tmp_path: Path) -> None:
    """On Windows a child writes to a pipe in the ANSI code page unless told otherwise. One
    non-ASCII character (a localized OS error message, say) broke the UTF-8 read in the reader
    thread and left stdout as None, which failed the marker test above at random."""
    (tmp_path / "test_tmp_accent.py").write_text("def test_ação():\n    pass\n", encoding="utf-8")
    result = _pytest_with_project_config(tmp_path, "--collect-only", "-q", "test_tmp_accent.py")
    assert result.stdout is not None, "the child's output could not be decoded"
    assert "test_ação" in result.stdout


def test_tzdata_declared() -> None:
    deps = _pyproject()["project"]["dependencies"]
    assert any(re.match(r"tzdata\b", dep) for dep in deps)


def test_every_runtime_dependency_declares_a_minimum_version() -> None:
    """`providers` relies on the 4.x `ChatGoogleGenerativeAI.client`; an unpinned install
    outside `uv.lock` could pick a version without it and report a network failure."""
    unpinned = [
        dep for dep in _pyproject()["project"]["dependencies"] if not re.search(r">=\s*\d", dep)
    ]
    assert unpinned == []


def test_requires_python_and_script() -> None:
    project = _pyproject()["project"]
    assert project["requires-python"].startswith(">=3.11")
    assert project["scripts"]["sustenido-sdr"] == "sustenido_sdr.cli:main"


def test_lockfile_exists() -> None:
    assert (ROOT / "uv.lock").is_file()


# Import names whose distribution has another name; `pydantic_core` ships inside `pydantic`.
IMPORT_TO_DISTRIBUTION = {
    "pydantic_core": "pydantic",
    "pydantic_settings": "pydantic-settings",
    "langchain_core": "langchain-core",
    "langchain_google_genai": "langchain-google-genai",
    "opentelemetry": "opentelemetry-sdk",
}


def _distribution_name(requirement: str) -> str:
    return re.sub(r"[-_.]+", "-", re.split(r"[<>=!~\[ ;]", requirement, maxsplit=1)[0]).lower()


def _third_party_imports() -> set[str]:
    imported: set[str] = set()
    for path in (ROOT / "src" / "sustenido_sdr").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                imported.add(node.module.split(".")[0])
    return {name for name in imported if name not in sys.stdlib_module_names} - {"sustenido_sdr"}


def test_every_third_party_import_is_a_declared_dependency() -> None:
    """Relying on a transitive install breaks the day the library that brought it changes."""
    declared = {_distribution_name(dep) for dep in _pyproject()["project"]["dependencies"]}
    missing = {
        name
        for name in _third_party_imports()
        if _distribution_name(IMPORT_TO_DISTRIBUTION.get(name, name)) not in declared
    }
    assert missing == set()
