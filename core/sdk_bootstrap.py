"""Pure-Python SDK loader bootstrapper (zero git dependency).

Downloads ONLY the two needed files directly from the public Actions ATS2819 SDK
(github.com/Pachouli/2819p), decodes the XOR-0x38 FAT32 AFI.bin volume, and
strictly verifies SHA-256 digests of every loader before trusting them.
"""
import hashlib
import re
import ssl
import struct
import urllib.request
from pathlib import Path
from typing import Callable, Optional

from core.paths import loaders_dir

AFI_URL = "https://raw.githubusercontent.com/Pachouli/2819p/master/psp_rel/bin/AFI.bin"
NOR_ID_URL = "https://raw.githubusercontent.com/Pachouli/2819p/master/case/fwpkg/drv/nor_id.bin"

EXPECTED_SHA256 = {
    "ADFUS.BIN": "bda702141d929d22a1e2a3f410976e029f612be1723e4825305f78599e8fdd3e",
    "NorFwsc.bin": "3f19af521e787dec798715ade45eb7dea7ae318f29776b9242acb47f9a669e0b",
    "NorHwsc.bin": "d0cee52906a7eacd6144be2a01e1c0517c6dcec39f79aa2f7ccc96cd0447763b",
    "nor_id.bin": "622e173bb01a3bb657090a606f734e30588b3c135da037153370149d1e9be21e",
}

XOR_KEY = 0x38
FAT_BASE = 0x10
FAT_TABLE = FAT_BASE + 0x4000
FAT_DATA = FAT_BASE + 0x203000
TRAILING_REV = re.compile(r"~\d+$")
WANTED_FROM_AFI = {"ADFUS.BIN", "NorHwsc.bin", "NorFwsc.bin"}


def _ssl_context():
    try:
        import certifi  # type: ignore
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def loaders_ready() -> bool:
    """Return True if all 4 required SDK files exist locally and match expected SHA-256."""
    d = loaders_dir()
    for name, expected in EXPECTED_SHA256.items():
        p = d / name
        if not p.is_file():
            return False
        if hashlib.sha256(p.read_bytes()).hexdigest() != expected:
            return False
    return True


def loader_path(name: str) -> Path:
    p = loaders_dir() / name
    if not p.is_file():
        raise FileNotFoundError(f"Loader {name} is missing. Run SDK setup first.")
    expected = EXPECTED_SHA256.get(name)
    if expected and hashlib.sha256(p.read_bytes()).hexdigest() != expected:
        raise RuntimeError(f"Loader {name} failed SHA-256 integrity verification!")
    return p


def _download(url: str, label: str, on_progress: Optional[Callable[[int, str], None]], p0: int, p1: int) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "MiMute/1.0"})
    ctx = _ssl_context()
    try:
        with urllib.request.urlopen(req, timeout=45, context=ctx) as resp:
            total = int(resp.headers.get("Content-Length", "0") or 0)
            chunks = bytearray()
            while True:
                part = resp.read(32768)
                if not part:
                    break
                chunks += part
                if on_progress and total > 0:
                    frac = min(1.0, len(chunks) / total)
                    on_progress(int(p0 + frac * (p1 - p0)), f"{label} ({len(chunks) // 1024} / {total // 1024} KB)")
        return bytes(chunks)
    except Exception:
        # Fallback to native OS curl (uses macOS SecureTransport / Windows Schannel roots)
        import shutil, subprocess
        curl = shutil.which("curl")
        if not curl:
            raise
        if on_progress:
            on_progress(p0 + 5, f"{label}…")
        res = subprocess.run([curl, "-fSL", "--max-time", "60", url], capture_output=True, check=True)
        if on_progress:
            on_progress(p1, f"{label} ({len(res.stdout) // 1024} KB)")
        return res.stdout


def _decode_afi_loaders(afi_blob: bytes, out_dir: Path, sectors_per_cluster: int = 8) -> dict:
    cs = sectors_per_cluster * 512

    def chain(c):
        while 2 <= c < 0x0FFFFFF8:
            yield c
            c = struct.unpack_from("<I", afi_blob, FAT_TABLE + 4 * c)[0] & 0x0FFFFFFF

    def read_chain(c, size):
        data = b"".join(afi_blob[FAT_DATA + (x - 2) * cs : FAT_DATA + (x - 1) * cs] for x in chain(c))
        return data[:size] if size is not None else data

    def iter_entries(raw):
        lfn = []
        for i in range(0, len(raw), 32):
            e = raw[i:i + 32]
            if not e or e[0] == 0:
                break
            if e[0] == 0xE5:
                lfn = []
                continue
            if e[11] == 0x0F:
                part = e[1:11] + e[14:26] + e[28:32]
                lfn.insert(0, part.decode("utf-16le", "ignore").split("\0")[0].replace("\ufffd", ""))
                continue
            name = "".join(lfn) or (
                e[0:8].decode("latin1").strip()
                + ("." + e[8:11].decode("latin1").strip() if e[8:11].strip() else "")
            )
            lfn = []
            if e[11] & 0x08:
                continue
            clus = (struct.unpack_from("<H", e, 20)[0] << 16) | struct.unpack_from("<H", e, 26)[0]
            size = struct.unpack_from("<I", e, 28)[0]
            yield name, e[11], clus, size

    extracted = {}

    def walk(cluster):
        for name, attr, clus, size in iter_entries(read_chain(cluster, None)):
            if name in (".", ".."):
                continue
            if attr & 0x10:
                walk(clus)
            else:
                clean = TRAILING_REV.sub("", name)
                if clean in WANTED_FROM_AFI:
                    raw = read_chain(clus, size)
                    decoded = bytes(b ^ XOR_KEY for b in raw)
                    (out_dir / clean).write_bytes(decoded)
                    extracted[clean] = decoded

    walk(2)
    return extracted


def download_and_verify_loaders(
    on_progress: Optional[Callable[[int, str], None]] = None,
    on_log: Optional[Callable[[str], None]] = None,
) -> Path:
    """Download AFI.bin & nor_id.bin, extract loaders, and verify all 4 SHA-256 digests."""
    d = loaders_dir()
    log = on_log or (lambda _: None)

    if loaders_ready():
        log("All SDK loaders are already present and SHA-256 verified.")
        if on_progress:
            on_progress(100, "SDK loaders verified")
        return d

    log("Downloading nor_id.bin from Actions ATS2819 public SDK...")
    nor_id = _download(NOR_ID_URL, "nor_id.bin", on_progress, 5, 15)
    (d / "nor_id.bin").write_bytes(nor_id)

    log("Downloading AFI.bin loader package from Actions ATS2819 public SDK...")
    afi = _download(AFI_URL, "AFI.bin", on_progress, 15, 85)

    if on_progress:
        on_progress(90, "Decoding loaders (XOR 0x38)...")
    log("Decoding ADFUS.BIN, NorHwsc.bin, NorFwsc.bin from AFI.bin...")
    _decode_afi_loaders(afi, d)

    if on_progress:
        on_progress(96, "Verifying SHA-256 checksums...")
    for name, expected in EXPECTED_SHA256.items():
        p = d / name
        if not p.is_file():
            raise RuntimeError(f"Extraction failed: {name} missing")
        got = hashlib.sha256(p.read_bytes()).hexdigest()
        if got != expected:
            raise RuntimeError(f"SHA-256 mismatch for {name}: got {got[:16]}…, expected {expected[:16]}…")
        log(f"  OK {name} ({len(p.read_bytes())} B, SHA-256 verified)")

    if on_progress:
        on_progress(100, "SDK loaders verified")
    return d
