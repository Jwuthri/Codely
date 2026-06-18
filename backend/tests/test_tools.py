from codely_backend.session import Session
from codely_backend.tools import fs, shell


async def test_fs_write_read_edit_list(tmp_path):
    s = Session(id="s", cwd=str(tmp_path), model="m")

    out = await fs._write_file({"path": "a.txt", "content": "line1\nline2\n"}, s)
    assert "Wrote" in out
    assert (tmp_path / "a.txt").read_text() == "line1\nline2\n"

    r = await fs._read_file({"path": "a.txt"}, s)
    assert "1\tline1" in r and "2\tline2" in r  # cat -n style line numbers

    e = await fs._edit_file({"path": "a.txt", "old_string": "line1", "new_string": "LINE1"}, s)
    assert "Edited" in e
    assert "LINE1" in (tmp_path / "a.txt").read_text()

    listing = await fs._list_files({}, s)
    assert "a.txt" in listing


async def test_read_file_offset_limit(tmp_path):
    s = Session(id="s", cwd=str(tmp_path), model="m")
    (tmp_path / "f.txt").write_text("\n".join(f"line{i}" for i in range(1, 11)))
    r = await fs._read_file({"path": "f.txt", "offset": 3, "limit": 2}, s)
    assert "3\tline3" in r and "4\tline4" in r
    assert "line1" not in r and "line5" not in r
    assert "more lines" in r


async def test_list_files_nonrecursive_default(tmp_path):
    s = Session(id="s", cwd=str(tmp_path), model="m")
    (tmp_path / "a.txt").write_text("")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "deep.txt").write_text("")
    out = await fs._list_files({}, s)
    assert "a.txt" in out and "sub/" in out
    assert "deep.txt" not in out  # non-recursive by default
    rec = await fs._list_files({"recursive": True}, s)
    assert "sub/deep.txt" in rec


async def test_grep_case_insensitive_and_context(tmp_path):
    s = Session(id="s", cwd=str(tmp_path), model="m")
    (tmp_path / "x.py").write_text("alpha\nBETA\ngamma\nDELTA\n")
    hits = (await fs._grep({"pattern": "beta"}, s)).splitlines()
    assert hits == ["(no matches)"]
    ci = (await fs._grep({"pattern": "beta", "case_insensitive": True}, s)).splitlines()
    assert any("BETA" in h for h in ci)
    # 1 line of context above/below
    ctx = (await fs._grep({"pattern": "BETA", "context": 1}, s)).splitlines()
    assert any("alpha" in h for h in ctx) and any("gamma" in h for h in ctx)


async def test_grep_glob_filter_and_files_mode(tmp_path):
    s = Session(id="s", cwd=str(tmp_path), model="m")
    (tmp_path / "a.py").write_text("hit")
    (tmp_path / "b.md").write_text("hit")
    py_only = await fs._grep({"pattern": "hit", "glob": "*.py"}, s)
    assert "a.py" in py_only and "b.md" not in py_only
    files_only = await fs._grep({"pattern": "hit", "output_mode": "files_with_matches"}, s)
    lines = files_only.splitlines()
    assert "a.py" in lines and "b.md" in lines
    assert not any(":" in l for l in lines)  # no line numbers in this mode


async def test_edit_requires_unique_match(tmp_path):
    s = Session(id="s", cwd=str(tmp_path), model="m")
    (tmp_path / "b.txt").write_text("x x")
    out = await fs._edit_file({"path": "b.txt", "old_string": "x", "new_string": "y"}, s)
    assert "not unique" in out


async def test_write_preview_is_diff(tmp_path):
    s = Session(id="s", cwd=str(tmp_path), model="m")
    (tmp_path / "a.txt").write_text("old\n")
    pv = await fs._preview_write({"path": "a.txt", "content": "new\n"}, s)
    assert pv["kind"] == "diff" and "a.txt" in pv["diff"]


async def test_run_bash(tmp_path):
    s = Session(id="s", cwd=str(tmp_path), model="m")
    out = await shell._run_bash({"command": "echo hello"}, s)
    assert "hello" in out and "exit 0" in out


async def test_grep_tool(tmp_path):
    s = Session(id="s", cwd=str(tmp_path), model="m")
    (tmp_path / "x.py").write_text("def foo():\n    return 42\n")
    out = await fs._grep({"pattern": "def foo"}, s)
    assert "x.py:1:" in out
    miss = await fs._grep({"pattern": "zzz_nomatch"}, s)
    assert miss == "(no matches)"


async def test_glob_tool(tmp_path):
    s = Session(id="s", cwd=str(tmp_path), model="m")
    (tmp_path / "a.py").write_text("")
    (tmp_path / "b.md").write_text("")
    out = await fs._glob({"pattern": "*.py"}, s)
    assert "a.py" in out and "b.md" not in out
