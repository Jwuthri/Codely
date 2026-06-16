import codely_core


def test_estimate_tokens():
    assert codely_core.estimate_tokens("") == 0
    assert codely_core.estimate_tokens("hello world") >= 1


def test_diff_stats():
    added, removed = codely_core.diff_stats("a\nb\n", "a\nc\n")
    assert added == 1 and removed == 1


def test_unified_diff():
    d = codely_core.unified_diff("a\n", "b\n", "f.txt", 3)
    assert "f.txt" in d and "-a" in d and "+b" in d


def test_walk_repo():
    files = codely_core.walk_repo(".", 10)
    assert isinstance(files, list)


def test_grep_files(tmp_path):
    (tmp_path / "a.py").write_text("import os\nx = 1\nimport sys\n")
    (tmp_path / "b.txt").write_text("nothing here\n")
    hits = codely_core.grep_files(str(tmp_path), r"^import ", 50)
    assert len(hits) == 2
    assert all(h.startswith("a.py:") for h in hits)


def test_grep_bad_regex(tmp_path):
    import pytest

    with pytest.raises(ValueError):
        codely_core.grep_files(str(tmp_path), "(", 10)


def test_glob_files(tmp_path):
    (tmp_path / "a.py").write_text("")
    (tmp_path / "b.py").write_text("")
    (tmp_path / "c.txt").write_text("")
    py = codely_core.glob_files(str(tmp_path), "*.py", 50)
    assert py == ["a.py", "b.py"]
