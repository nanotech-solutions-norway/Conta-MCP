"""Linux synthetic cutover model. No provider, production files or service control.

Only processes launched by this harness cooperate. The checkpoint store is
separate from recovery copies but shares a host and user. A trusted supervisor
retains the latest commit receipt outside both stores for the life of the test.
"""
from contextlib import closing, contextmanager
import fcntl
import hashlib
from pathlib import Path
import select
import sqlite3
import subprocess
import sys
import tempfile
import unittest


@contextmanager
def exclusive(path):
    with path.open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def advance(store, previous, data):
    # Compare-and-swap a trusted supervisor receipt, never an imported manifest.
    receipt = (previous[0] + 1, hashlib.sha256(data).digest())
    with closing(sqlite3.connect(store, timeout=1)) as db, db:
        updated = db.execute("UPDATE checkpoint SET generation=?, digest=? "
                             "WHERE generation=? AND digest=?", receipt + previous)
        if updated.rowcount != 1:
            raise ValueError("checkpoint conflict")
    return receipt


def admit(store, receipt, snapshot):
    if not receipt or not snapshot:
        raise ValueError("missing evidence")
    with closing(sqlite3.connect(store.as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("SELECT generation, digest FROM checkpoint").fetchall()
    if rows != [receipt] or receipt[1] != hashlib.sha256(snapshot).digest():
        raise ValueError("checkpoint mismatch")
    return snapshot


@contextmanager
def cutover(child, lock):
    # A free advisory lock by itself cannot establish legacy process retirement.
    if child.poll() != 0:
        raise RuntimeError("writer exit unconfirmed or abnormal")
    with exclusive(lock):
        yield


class Cutover(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = self.root / "checkpoint.db"
        self.lock = self.root / "writer.lock"
        self.old = b"synthetic-reservation-1"
        self.latest = self.old + b"\nsynthetic-reservation-2"
        self.initial = (1, hashlib.sha256(self.old).digest())
        with closing(sqlite3.connect(self.store)) as db, db:
            db.execute("CREATE TABLE checkpoint (generation INTEGER PRIMARY KEY, digest BLOB)")
            db.execute("INSERT INTO checkpoint VALUES (?, ?)", self.initial)
        self.prior_db = self.store.read_bytes()
        self.current = advance(self.store, self.initial, self.latest)

    def test_checkpoint(self):
        self.assertEqual(admit(self.store, self.current, self.latest), self.latest)
        for data in (self.old, self.latest[:-1], b"", self.latest + b"x"):
            with self.assertRaises(ValueError):
                admit(self.store, self.current, data)
        with self.assertRaises(ValueError):
            admit(self.store, None, self.latest)
        with self.assertRaises(ValueError):
            advance(self.store, self.initial, self.old)
        with self.assertRaises(ValueError):
            admit(self.store, self.initial, self.old)
        # Restoring both stores to the same stale generation still fails.
        self.store.write_bytes(self.prior_db)
        with self.assertRaises(ValueError):
            admit(self.store, self.current, self.old)
        self.store.unlink()
        with self.assertRaises(sqlite3.Error):
            admit(self.store, self.current, self.latest)
        self.assertFalse(self.store.exists())

    def test_abnormal_exit(self):
        with subprocess.Popen([sys.executable, "-I", "-c", "raise SystemExit(7)"]) as child:
            self.assertEqual(child.wait(timeout=5), 7)
            with self.assertRaises(RuntimeError):
                with cutover(child, self.lock):
                    self.fail("failed writer admitted cutover")

    def test_drain(self):
        ledger = self.root / "ledger"
        ledger.write_bytes(self.latest)
        with subprocess.Popen([sys.executable, "-I", __file__, "holder", str(self.root)],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
            try:
                self.assertTrue(select.select([child.stdout], [], [], 5)[0])
                self.assertEqual(child.stdout.readline(), b"ready\n")
                with self.assertRaises(BlockingIOError):
                    with exclusive(self.lock):
                        self.fail("live writer admitted cutover")
                with self.assertRaises(RuntimeError):
                    with cutover(child, self.lock):
                        self.fail("writer has not exited")
                child.stdin.close()
                self.assertEqual(child.wait(timeout=5), 0)
                with cutover(child, self.lock):
                    with self.assertRaises(BlockingIOError):
                        with exclusive(self.lock):
                            self.fail("replacement admitted during cutover")
                    verified = admit(self.store, self.current, ledger.read_bytes())
                    # Consume the validated bytes without reopening the source path.
                    with (self.root / "isolated-copy").open("xb") as output:
                        output.write(verified)
                    self.assertEqual((self.root / "isolated-copy").read_bytes(), self.latest)
            finally:
                if child.poll() is None:
                    child.kill()


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "holder":
        root = Path(sys.argv[2])
        with exclusive(root / "writer.lock"), (root / "ledger").open("r+b"):
            print("ready", flush=True)
            sys.stdin.buffer.read(1)
    else:
        unittest.main()
