"""Offline code-only reconstruction from the August 16 checkpoint."""
import hashlib
from pathlib import Path
import shutil
import sys
import tempfile

# Domeneshop control a240421d7f9919cf49b37012e51fde0040936491
EXPECTED = {
    "app/ApprovalEnvelopeVerifier.php": "15be802a1fcdf5608d58ac187d0c783f36b70ba7ef764a69f23da8e5e1ebcd51",
    "app/AuditLogger.php": "7be47f4d66b9e0bea5a94a436dbbb343ca9bf394705db17a16750f40da4c12fb",
    "app/Config.php": "01def2a0254d4c1f7e2a83159aa37ad2d49172de5870022d583a51ff13701bea",
    "app/ContaClient.php": "c9b4633749409af2a6b76145593839cd72e9f6ffc6d15feef13e2c503fb1bbe1",
    "app/ContaTools.php": "5626cc5b4374e510cdc989df59b11c4fd3fe04d54fac3735a6e5464619f7cd18",
    "app/HttpClient.php": "e088dcb506d6b670a6103828f3cf2344dcbfb56b2b8f9dbf85e96509cdac0dd9",
    "app/InvoiceDraftPreview.php": "d976b54b1ddc55a5399367ce35b35144d687d462cbf1217a7d5d469572c54fc8",
    "app/InvoiceDraftReadbackVerifier.php": "04aea42187834c5f692e4ef85b337aaf5a8b9af043259971ec4d557aa06e138d",
    "app/McpServer.php": "6b12f5fb849e4055aef8342117f5efdd3a59433c1a9e6541440033ef9e1ca54a",
    "app/ReleaseManifestGuard.php": "35989dd9678769b02c33c235a751c7dfea98139a5befb0568b27c37d5bc3a63f",
    "app/SandboxAuthorizationGate.php": "0c62c37e2fafb0a518be6b6dc4f7682cc9999a601dbad05d3cfbee4dfd469c71",
    "app/Security.php": "f7c3ba277387c01a0a41d15af5136c19eca59cb90cd966dae55c25a7d5b394d0",
    "app/WriteDispatchPermit.php": "1bbf1dee22de280f8902dd65359b218f5e2f7aee4eae8e1d41af7293b90e5fcf",
    "app/WriteExecutionLedger.php": "86639a2eb588b4c4d9402027f2f957da462f665b306408a8fed1b51e6332b008",
    "app/WriteKillSwitch.php": "27df547e9330a8342e41fc665f58caed3b19b53bae2ed2d3635ec5bf291bd373",
    "app/WritePolicy.php": "ba455e6c969541ab9ee96a7318288ce4a5b8addcb1c9f2bcc44849586361e472",
    "app/bootstrap.php": "54d1b4aa442f3529a0b72885aa6f73d6e106c1bae33c01bf43b2b6f04a4297a9",
    "config/tool_policy.php": "1b2d27fb5c8d1098b73810d0036636284fde8f5b1a1388c3bfde8c2088cabe7d"
}
ABSENT = "app/ProductionAuthorizationGate.php"


def verify(root):
    actual = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
              for p in root.rglob("*") if p.is_file()}
    if actual != EXPECTED:
        raise ValueError("checkpoint mismatch")


def main(source):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in EXPECTED:
            target = root / name
            target.parent.mkdir(exist_ok=True)
            shutil.copyfile(source / name, target)
        verify(root)
        for name in (ABSENT, "app/WriteExecutionLedger.php"):
            target = root / name
            target.write_bytes(b"synthetic drift")
            try:
                verify(root)
            except ValueError:
                pass
            else:
                raise RuntimeError("drift undetected")
            target.unlink()
            if name in EXPECTED:
                shutil.copyfile(source / name, target)
        verify(root)
        print("Code reconstruction 18/18, extra and changed files rejected, recheck passed")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
