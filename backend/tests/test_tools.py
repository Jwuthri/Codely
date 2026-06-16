from codely_backend.session import Session
from codely_backend.tools import fs, shell


async def test_fs_write_read_edit_list(tmp_path):
    s = Session(id="s", cwd=str(tmp_path), model="m")

    out = await fs._write_file({"path": "a.txt", "content": "line1\nline2\n"}, s)
    assert "Wrote" in out
    assert (tmp_path / "a.txt").read_text() == "line1\nline2\n"

    r = await fs._read_file({"path": "a.txt"}, s)
    assert "line1" in r

    e = await fs._edit_file({"path": "a.txt", "old_string": "line1", "new_string": "LINE1"}, s)
    assert "Edited" in e
    assert "LINE1" in (tmp_path / "a.txt").read_text()

    listing = await fs._list_files({}, s)
    assert "a.txt" in listing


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
