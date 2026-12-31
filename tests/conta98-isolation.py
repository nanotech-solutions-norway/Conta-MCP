"""Synthetic process-level checks. Never loads a provider transport."""
from concurrent.futures import ThreadPoolExecutor
import fcntl
from pathlib import Path
import subprocess
import tempfile
from threading import Barrier

PROBE = Path(__file__).with_name("conta98-probe.php")


def check(ok):
    if not ok:
        raise RuntimeError("unexpected qualification result")


def probe(version, path, mode="reserve"):
    return subprocess.check_output(["php", "-n", str(PROBE), version, str(path), mode],
                                   text=True, timeout=12)


def test(root, version):
    root.mkdir()
    switch = root / "switch"
    check(probe(version, switch, "switch") == "write_kill_switch_file_missing")
    for data, expected in [('{"globalBlocked":true}', "write_kill_switch_global_blocked"),
                           ('{', "write_kill_switch_file_invalid"),
                           ('{"globalBlocked":false,"blockedActions":["synthetic"]}',
                            "write_kill_switch_action_blocked")]:
        switch.write_text(data)
        check(probe(version, switch, "switch") == expected)
    ledger = root / "ledger"
    gate = Barrier(8, timeout=15)

    def worker(_):
        gate.wait()
        return probe(version, ledger)

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(worker, range(8)))
    check(outcomes.count("reserved") == 1)
    check(outcomes.count("idempotency_key_already_used") == 7)
    check(probe(version, ledger) == "idempotency_key_already_used")
    ledger.write_bytes(b"{")
    check(probe(version, ledger) == "write_ledger_corrupt")
    # Model a previously populated file truncated to zero bytes.
    ledger.write_bytes(b"")
    result = probe(version, ledger)
    print(version, "4 switch refusals, 1/8 reservations, restart replay rejected, malformed refused, empty:", result)
    check(result == ("reserved" if version == "inspected" else "write_ledger_corrupt"))


with tempfile.TemporaryDirectory() as temp:
    base = Path(temp)
    for revision in ("inspected", "candidate"):
        test(base / revision, revision)
    # Demonstrate incompatible lock domains without performing any provider operation.
    shared = base / "mixed"
    with Path(str(shared) + ".lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        check(probe("inspected", shared) == "reserved")
    print("Mixed writers unsafe: inspected release does not honor candidate lock")


def reserve(version, path, key, *indexes, mode="reserve"):
    return subprocess.check_output(
        ["php", "-n", str(PROBE), version, str(path), mode, key, *indexes],
        text=True, timeout=12)


def migration(root):
    import hashlib
    import json
    import os

    check(os.geteuid() != 0)
    legacy = root / "legacy"
    legacy.mkdir()
    old = legacy / "ledger"
    for key in ("verified", "failed", "pending"):
        check(reserve("inspected", old, key, mode=key) == "reserved")
    snapshot = old.read_bytes()
    state = json.loads(snapshot)
    check({v["status"] for v in state["entries"].values()} ==
          {"completed_verified", "failed_or_unverified", "reserved"})

    # A negative control on throwaway bytes. Path permissions alone do not drain handles.
    with old.open("r+b") as held:
        old.chmod(0o400)
        legacy.chmod(0o500)
        try:
            check(reserve("inspected", old, "late") == "write_ledger_unavailable")
            held.seek(0, 2)
            held.write(b" ")
            held.flush()
            check(old.read_bytes() != snapshot)
            held.truncate(len(snapshot))
        finally:
            legacy.chmod(0o700)
            old.chmod(0o600)
    check(old.read_bytes() == snapshot)
    print("Legacy reopen denied, previously opened descriptor still writable")

    # Retire the legacy process and path before copying into a distinct test directory.
    current = root / "new"
    current.mkdir()
    live = current / "ledger"
    old.chmod(0o400)
    legacy.chmod(0o500)
    try:
        live.write_bytes(snapshot)
        check(live.read_bytes() == snapshot)
        for key in ("verified", "failed", "pending"):
            check(reserve("candidate", live, key) == "idempotency_key_already_used")
        check(reserve("candidate", live, "new", "pending", "new") == "approval_nonce_already_used")
        check(reserve("candidate", live, "new", "new", "failed") == "sandbox_authorization_already_used")
        check(live.read_bytes() == snapshot)
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda i: reserve("candidate", live, str(i)), range(8)))
        check(results == ["reserved"] * 8)
        expected = live.read_bytes()
        after = json.loads(expected)
        for index in ("entries", "approval_nonces", "authorization_ids"):
            check(len(after[index]) == 11)
            check(all(after[index][k] == v for k, v in state[index].items()))
        check(old.read_bytes() == snapshot)
        print("Migration preserved three states, five replay refusals, eight additional reservations")

        # Compare isolated copies only. Never replace a newer ledger with an older snapshot.
        restored = root / "restored"
        restored.write_bytes(expected)
        check(reserve("candidate", restored, "0") == "idempotency_key_already_used")
        stale = root / "stale"
        stale.write_bytes(snapshot)
        check(reserve("candidate", stale, "0") == "reserved")
        check(live.read_bytes() == expected)
        # Simulated independent current reference. No production witness is provisioned.
        reference = hashlib.sha256(expected).digest()

        def eligible(path, witness):
            return bool(witness) and hashlib.sha256(path.read_bytes()).digest() == witness

        stale.write_bytes(snapshot)
        check(eligible(restored, reference))
        check(not eligible(stale, reference) and not eligible(restored, None))
        restored.write_bytes(expected[:-1])
        check(not eligible(restored, reference))
        print("Synthetic checkpoint admitted exact copy, denied missing witness, stale and truncated copies")
        print("Current copy denied replay, stale copy accepted it: external freshness check required")
    finally:
        legacy.chmod(0o700)
        old.chmod(0o600)


with tempfile.TemporaryDirectory() as temp:
    migration(Path(temp))
