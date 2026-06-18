from codely_backend.agent import expand_mentions
from codely_backend.session import Session, project_memory


def test_expand_mentions_reads_real_files(tmp_path):
    (tmp_path / "a.py").write_text("print('hi')\n")
    blocks = expand_mentions("look at @a.py and @missing.py", str(tmp_path))
    assert len(blocks) == 1
    assert "print('hi')" in blocks[0]["text"]
    assert "@a.py" in blocks[0]["text"]


def test_expand_mentions_deduplicates(tmp_path):
    (tmp_path / "a.py").write_text("x")
    blocks = expand_mentions("@a.py @a.py", str(tmp_path))
    assert len(blocks) == 1


def test_project_memory_and_system(tmp_path):
    assert project_memory(str(tmp_path)) == ""
    (tmp_path / "CLAUDE.md").write_text("Always use tabs.")
    assert "tabs" in project_memory(str(tmp_path))
    s = Session(id="s", cwd=str(tmp_path), model="m")
    assert "Project memory" in s.effective_system()
    assert "Always use tabs." in s.effective_system()


def test_mention_blocks_hidden_from_transcript(tmp_path):
    (tmp_path / "a.py").write_text("secret")
    s = Session(id="s", cwd=str(tmp_path), model="m")
    s.add_user_text("see @a.py", expand_mentions("see @a.py", str(tmp_path)))
    ui = s.ui_transcript()
    assert ui == [{"kind": "user", "text": "see @a.py"}]  # file dump not shown
