from pathlib import Path

from codely_backend import store
from codely_backend.session import Session


def test_save_load_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("CODELY_HOME", str(tmp_path))
    s = Session(id="abc", cwd=".", model="m", title="hi")
    s.add_user_text("hello")
    store.save(s)

    listed = store.list_sessions()
    assert any(i["id"] == "abc" for i in listed)

    loaded = store.load("abc")
    assert loaded is not None
    assert loaded.messages[0]["content"][0]["text"] == "hello"
    assert loaded.title == "hi"


def test_empty_session_not_persisted(tmp_path, monkeypatch):
    monkeypatch.setenv("CODELY_HOME", str(tmp_path))
    store.save(Session(id="empty", cwd=".", model="m"))
    assert store.load("empty") is None


def test_rewind_restores_file_and_truncates(tmp_path, monkeypatch):
    monkeypatch.setenv("CODELY_HOME", str(tmp_path / "home"))
    f = tmp_path / "x.txt"
    f.write_text("v1")
    s = Session(id="s1", cwd=str(tmp_path), model="m")

    cp = s.begin_checkpoint("edit x")
    s.add_user_text("change x")
    s.backup_file(str(f.resolve()), "v1")
    f.write_text("v2")
    s.add_assistant([{"type": "text", "text": "done"}])
    assert len(s.messages) == 2

    assert s.rewind_to(cp.id)
    assert f.read_text() == "v1"
    assert len(s.messages) == 0
    assert s.checkpoints == []


def test_rewind_deletes_new_file(tmp_path):
    f = tmp_path / "new.txt"
    s = Session(id="s2", cwd=str(tmp_path), model="m")
    cp = s.begin_checkpoint("create")
    s.add_user_text("make new")
    s.backup_file(str(f.resolve()), None)  # didn't exist before
    f.write_text("created")
    assert f.exists()
    assert s.rewind_to(cp.id)
    assert not f.exists()
