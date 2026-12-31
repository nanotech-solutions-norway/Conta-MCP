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
