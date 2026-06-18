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


def test_event_log_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("CODELY_HOME", str(tmp_path))
    store.log_event("s1", "user", {"text": "hi"})
    store.log_event("s1", "tool_start", {"tool": "read_file", "input": {"path": "x"}}, parent="t1")
    store.log_event("s2", "user", {"text": "other session"})

    s1 = store.get_events("s1")
    assert len(s1) == 2
    assert s1[0]["kind"] == "user" and s1[0]["payload"]["text"] == "hi"
    assert s1[1]["parent"] == "t1"
    # session isolation
    assert len(store.get_events("s2")) == 1


def test_search_full_text(tmp_path, monkeypatch):
    monkeypatch.setenv("CODELY_HOME", str(tmp_path))
    s = Session(id="s1", cwd=".", model="m", title="Refactor pipeline")
    s.add_user_text("hi")
    store.save(s)
    store.log_event("s1", "user", {"text": "refactor the websocket handler"})
    store.log_event("s1", "tool_end", {"tool": "read_file", "output": "blue elephant"})
    store.log_event("s1", "user", {"text": "unrelated note"})

    hits = store.search("elephant")
    assert len(hits) == 1
    assert hits[0]["session_id"] == "s1"
    assert hits[0]["session_title"] == "Refactor pipeline"

    multi = store.search("websocket OR elephant")
    assert len(multi) == 2

    assert store.search("") == []


def test_delete_removes_events(tmp_path, monkeypatch):
    monkeypatch.setenv("CODELY_HOME", str(tmp_path))
    s = Session(id="ev", cwd=".", model="m", title="t")
    s.add_user_text("hi")
    store.save(s)
    store.log_event("ev", "x", {"k": 1})
    assert store.get_events("ev")
    store.delete("ev")
    assert store.get_events("ev") == []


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
