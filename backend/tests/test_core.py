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
