from pathlib import Path
import sqlite3
import subprocess
import sys
import pytest
from checkpoint import main

SCRIPT = str(Path(__file__).with_name("checkpoint.py"))

def git(*args):
    return subprocess.check_output(["git", *args]).decode().strip()

@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    git("init", "-q")
    git("config", "user.name", "Fixture")
    git("config", "user.email", "fixture@example.invalid")
    Path("a").write_text("original")
    git("add", "a")
    git("-c", "commit.gpgsign=false", "commit", "-qm", "base")
    return tmp_path

def take(n):
    main(["capture", "--turn", str(n), "--session", "s", "--summary", "文字"*60])

def records():
    with sqlite3.connect(".dsh-checkpoint/checkpoints.db") as db:
        return db.execute("select id,summary,count from snapshots order by id").fetchall()

def test_create_list_diff_prune(repo, capsys):
    take(1)
    assert records() == []
    Path("a").write_text("one")
    take(2)
    Path("a").write_text("two")
    take(3)
    main(["list","--session","s"])
    assert "文字"*50 in capsys.readouterr().out
    assert records()[0][1:] == ("文字"*50,1)
    main(["diff","2"])
    diff = capsys.readouterr().out
    assert "-one" in diff and "+two" in diff
    main(["prune","--keep-last","1"])
    assert len(records()) == 1
    assert len(git("for-each-ref","--format=%(refname)","refs/dsh-checkpoint").splitlines()) == 1
    assert git("stash","list") == ""

def test_restore(repo):
    Path("a").write_text("staged")
    git("add","a")
    Path("a").write_text("working")
    Path("untracked").write_text("keep")
    take(1)
    Path("a").unlink()
    Path("later").write_text("saved")
    main(["restore","1"])
    assert Path("a").read_text() == "working"
    assert git("show",":a") == "staged"
    assert Path("untracked").read_text() == "keep"
    assert not Path("later").exists()
    assert len(records()) == 2
    main(["restore","2"])
    assert Path("later").read_text() == "saved"
    assert not Path("a").exists()

def test_hard_confirmation(repo):
    Path("a").write_text("before")
    take(1)
    Path("a").write_text("after")
    cmd = [sys.executable,SCRIPT,"restore","1","--hard"]
    assert subprocess.run(cmd,input=b"no\n").returncode != 0
    assert Path("a").read_text() == "after"
    assert subprocess.run(cmd,input=b"RESTORE 1\n").returncode == 0
    assert Path("a").read_text() == "before"
    assert len(records()) == 1

def test_unborn_untracked(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    git("init", "-q")
    Path("new.txt").write_text("first")
    take(1)
    Path("new.txt").write_text("edited")
    main(["restore","1"])
    assert Path("new.txt").read_text() == "first"
    assert not git("ls-files")
    assert len(records()) == 2
