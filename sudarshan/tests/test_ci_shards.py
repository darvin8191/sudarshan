"""The CI shards (sudarshan/tests/ci_shards.py) cover every test file exactly once."""

from __future__ import annotations

import re

import pytest

from sudarshan.tests.ci_shards import ROOT, all_test_files, files_for, shard_of

COUNT = 4  # the matrix in .github/workflows/sudarshan-ci.yml

#: What the production installer adds to ``uv sync``, and how a test file shows that it needs it. CI
#: installs both and the release build neither, so only a file that skips passes in the two of them.
SERVER_PACKAGES = {
    "eventlet": r"^\s*(?:import|from) eventlet\b",
    "gunicorn": r'^\s*(?:import|from) gunicorn\b|"-m",\s+"gunicorn"',
}


def test_every_test_file_lands_in_exactly_one_shard():
    files = all_test_files()
    assert len(files) > 100
    shards = [files_for(shard, COUNT) for shard in range(1, COUNT + 1)]
    assert all(shards)  # no shard is empty
    assert sorted(name for shard in shards for name in shard) == files
    assert all(1 <= shard_of(name, COUNT) <= COUNT for name in files)


def test_the_workflow_runs_the_same_shards():
    workflow = (ROOT / ".github" / "workflows" / "sudarshan-ci.yml").read_text(encoding="utf-8")
    assert f"shard: [{', '.join(str(i) for i in range(1, COUNT + 1))}]" in workflow
    assert f"python -m sudarshan.tests.ci_shards ${{{{ matrix.shard }}}} {COUNT}" in workflow


@pytest.mark.parametrize("package", sorted(SERVER_PACKAGES))
def test_a_test_that_needs_the_production_server_skips_without_it(package):
    """One that did not stopped a release build after 45 minutes, on code that CI had passed."""
    needs = re.compile(SERVER_PACKAGES[package], re.MULTILINE)
    # the skip itself, or the helper of test_books_exit_guard_gunicorn.py that holds both
    skips = re.compile(rf'importorskip\(\s*"{package}"|^\s*_needs\(', re.MULTILINE)
    texts = {name: (ROOT / name).read_text(encoding="utf-8") for name in all_test_files()}
    needing = [name for name, text in texts.items() if needs.search(text)]
    assert len(needing) > 5
    assert [name for name in needing if not skips.search(texts[name])] == []


def test_there_is_no_conftest_at_the_package_root():
    """sudarshan/ has no __init__.py: a conftest.py there puts the folder on the import path."""
    assert not (ROOT / "sudarshan" / "conftest.py").exists()
