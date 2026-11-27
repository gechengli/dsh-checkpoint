"""Local Git checkpoint store. Requires Python 3.10+ and Git."""
import argparse
import os
import sqlite3
import subprocess
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path


def git(*args, env=None, data=None):
    p = subprocess.run(["git", *args], input=data, capture_output=True, env=env)
    if p.returncode:
        raise ValueError(p.stderr.decode(errors="replace").strip() or "Git command failed")
    return p.stdout


def rev(*args, **kw):
    return git(*args, **kw).decode().strip()


def files(*args):
    return set(git(*args).rstrip(b"\0").split(b"\0")) - {b""}


def identity():
    env = os.environ.copy()
    for key in ("AUTHOR", "COMMITTER"):
        env.setdefault(f"GIT_{key}_NAME", "DSH Checkpoint")
        env.setdefault(f"GIT_{key}_EMAIL", "checkpoint@localhost")
    return env


def base_commit(db):
    head = subprocess.run(["git", "rev-parse", "--verify", "-q", "HEAD"], capture_output=True)
    if head.returncode == 0:
        return head.stdout.decode().strip()
    previous = db.execute("select value from state where key='unborn'").fetchone()
    if previous and subprocess.run(["git", "cat-file", "-e", previous[0]], capture_output=True).returncode == 0:
        return previous[0]
    empty = git("mktree", data=b"").decode().strip()
    base = rev("commit-tree", empty, "-m", "checkpoint base before first commit", env=identity())
    db.execute("insert or replace into state values('unborn',?)", (base,))
    return base


def tree_pair():
    if files("ls-files", "-u", "-z"):
        raise ValueError("Resolve index conflicts before checkpointing")
    index = rev("write-tree")
    with tempfile.TemporaryDirectory() as temp:
        env = {**identity(), "GIT_INDEX_FILE": str(Path(temp) / "index")}
        git("read-tree", index, env=env)
        git("add", "-A", "--", ".", ":(exclude).dsh-checkpoint", env=env)
        work = rev("write-tree", env=env)
    for tree in {index, work}:
        if any(entry.startswith(b"160000 ") for entry in git("ls-tree", "-rz", tree).split(b"\0")):
            raise ValueError("Nested repositories and submodules require independent backups")
    return index, work


def save(db, session, turn, summary, head, index, work):
    base = rev("rev-parse", head + "^{tree}")
    if index == work == base:
        return None
    ident = identity()
    unborn = db.execute("select value from state where key='unborn'").fetchone()
    oid = "" if unborn and unborn[0] == head else rev("stash", "create", "dsh-checkpoint", env=ident)
    if not oid or rev("rev-parse", oid + "^{tree}") != work:
        staged = rev("commit-tree", index, "-p", head, "-m", "checkpoint index", env=ident)
        oid = rev("commit-tree", work, "-p", head, "-p", staged, "-m", "checkpoint worktree", env=ident)
    count = len(files("diff", "--name-only", "--no-renames", "-z", head, work) |
                files("diff", "--name-only", "--no-renames", "-z", head, index))
    ref = "refs/dsh-checkpoint/" + uuid.uuid4().hex
    git("update-ref", ref, oid)
    cur = db.execute("insert into snapshots(session,turn,summary,time,oid,ref,count) values(?,?,?,?,?,?,?)",
                     (session, turn, summary[:100], datetime.now(timezone.utc).isoformat(timespec="seconds"), oid, ref, count))
    return cur.lastrowid


def row_for(db, checkpoint):
    row = db.execute("select * from snapshots where id=?", (checkpoint,)).fetchone()
    if row is None:
        raise ValueError("Unknown checkpoint ID")
    return row


def capture(db, session, turn, summary):
    db.execute("insert or replace into state values('session',?)", (session,))
    head = base_commit(db)
    return save(db, session, turn, summary, head, *tree_pair())


def restore(db, row, hard, confirm=input):
    if hard and confirm(f"Type RESTORE {row['id']} to overwrite: ") != f"RESTORE {row['id']}":
        raise ValueError("Restore cancelled")
    oid = row["oid"]
    head = base_commit(db)
    if head != rev("rev-parse", oid + "^1"):
        raise ValueError("HEAD differs from checkpoint base; restore on the original base")
    index, current = tree_pair()
    target_files = files("ls-tree", "-rz", "--name-only", oid)
    ignored = files("ls-files", "--others", "--ignored", "--exclude-standard", "-z")
    ancestors = lambda p: {b"/".join(p.split(b"/")[:i]) for i in range(1, p.count(b"/") + 1)}
    ignored_parents = {a for p in ignored for a in ancestors(p)}
    if any(p in ignored or p in ignored_parents or ancestors(p) & ignored for p in target_files):
        raise ValueError("Target conflicts with ignored files")
    if not hard:
        saved = save(db, row["session"], None, f"Before restore #{row['id']}", head, index, current)
        db.commit()
        db.execute("begin immediate")
        if saved:
            print("Safety checkpoint:", saved)
        if (index, current) != tree_pair() or head != base_commit(db):
            raise ValueError("Worktree changed during restore preparation")
    with tempfile.TemporaryDirectory() as temp:
        env = {**identity(), "GIT_INDEX_FILE": str(Path(temp) / "index")}
        git("read-tree", current, env=env)
        git("read-tree", "--reset", "-u", oid, env=env)
    git("read-tree", oid + "^2")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="dsh-checkpoint")
    commands = parser.add_subparsers(dest="cmd", required=True)
    cap = commands.add_parser("capture")
    cap.add_argument("--session", required=True)
    cap.add_argument("--turn", type=int, required=True)
    cap.add_argument("--summary", default="")
    commands.add_parser("list").add_argument("--session")
    commands.add_parser("diff").add_argument("id", type=int)
    rest = commands.add_parser("restore")
    rest.add_argument("id", type=int)
    rest.add_argument("--hard", action="store_true")
    commands.add_parser("prune").add_argument("--keep-last", type=int, default=50)
    args = parser.parse_args(argv)
    probe = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True)
    if probe.returncode:
        if args.cmd == "capture":
            return
        raise ValueError("Not a Git working tree")
    os.chdir(os.fsdecode(probe.stdout.rstrip(b"\r\n")))
    folder = Path(".dsh-checkpoint")
    if folder.is_symlink() or files("ls-files", "-z", "--", ".dsh-checkpoint"):
        raise ValueError("Checkpoint directory must be private to this worktree and untracked")
    folder.mkdir(exist_ok=True)
    if any(item.is_symlink() for item in folder.iterdir()):
        raise ValueError("Unexpected link inside checkpoint storage")
    ignore = folder / ".gitignore"
    if not ignore.exists():
        with ignore.open("x") as f:
            f.write("*\n")
    db = sqlite3.connect(folder / "checkpoints.db", timeout=30)
    db.row_factory = sqlite3.Row
    try:
        db.executescript("""
        create table if not exists snapshots(id integer primary key autoincrement, session text, turn integer,
            summary text, time text, oid text, ref text, count integer);
        create table if not exists state(key text primary key,value text);
        """)
        db.execute("begin immediate")
        if args.cmd == "capture":
            capture(db, args.session, args.turn, args.summary)
        elif args.cmd == "list":
            current = db.execute("select value from state where key='session'").fetchone()
            session = args.session or os.getenv("DSH_SESSION_ID") or (current[0] if current else "")
            print("ID\tTURN\tUTC TIME\tFILES\tSESSION\tINPUT")
            for row in db.execute("select * from snapshots where session=? order by id desc", (session,)):
                print(row["id"], row["turn"] or "-", row["time"], row["count"], row["session"],
                      " ".join(row["summary"].split()), sep="\t")
        elif args.cmd == "diff":
            row = row_for(db, args.id)
            prev = db.execute("select oid from snapshots where session=? and id<? order by id desc limit 1",
                              (row["session"], args.id)).fetchone()
            sys.stdout.buffer.write(git("diff", "--no-ext-diff", prev[0] if prev else row["oid"]+"^1", row["oid"]))
        elif args.cmd == "restore":
            restore(db, row_for(db, args.id), args.hard)
        else:
            if args.keep_last < 0:
                raise ValueError("keep-last must be nonnegative")
            old = db.execute("select * from snapshots order by id desc limit -1 offset ?", (args.keep_last,)).fetchall()
            for row in old:
                db.execute("delete from snapshots where id=?", (row["id"],))
            db.commit()
            for row in old:
                git("update-ref", "-d", row["ref"], row["oid"])
            print("Pruned:", len(old))
        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, EOFError, sqlite3.Error) as exc:
        sys.exit(str(exc))
