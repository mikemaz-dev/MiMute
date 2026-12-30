"""High-level verified firmware operations: backup, inspect, extract, build (TTS + CONFIG), dry-run, flash+verify."""
import hashlib
import math
import os
import shutil
import struct
import subprocess
import time
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from core.audio_preview import stop_preview
from core.config_ops import (
    SpeakerConfig, can_patch_bt_name_vram_bypass, parse_speaker_config,
    patch_common_drv_bt_name, patch_config_bin,
)
from core.paths import backups_dir, builds_dir, cache_dir, presets_dir
from core.sdk_bootstrap import EXPECTED_SHA256, loader_path
from core.usb_transport import (
    AdfuClient, FWSC_INIT, LOADER_ADDR, MD25D80_CTL_DUAL_SPI, MD25D80_JEDEC,
    MD25D80_SPICLK, USB_CHUNK, XIP_STUB, XIP_VIRT,
    build_xip_init_stub, ck2, ck4, read_xip_range, run_hwsc, start_adfus,
)
from core.voice_slots import (
    SILENCE_SLOT, SOFT_GENERIC_PRESET, SOFT_GENERIC_WAV,
    VOICE_BY_SLOT, VOICE_SLOTS, get_voice_audio, get_voice_mode,
)

MBREC_END = 0x0400
BREC_OFF = 0x0FC0
TTS_NAME = b"TTS_RC  LIB"
CFG_NAME = b"CONFIG  BIN"
COMMON_NAME = b"COMMON  DRV"
FRAME_SIZE = 72
AUDIO_START = 0x400

# Xiaomi MDZ-36-DB L1 (odd) TTS slots: slot = 2 * pid + 1
SLOT_BT_CONNECTED = 5     # PID 2
SLOT_BATT_LOW = 35        # PID 17
SLOT_POWER_ON = 39        # PID 19
SLOT_POWER_OFF = 41       # PID 20
SLOTS_DIGITS = set(range(45, 64, 2))  # PIDs 22..31 ("0".."9")
SLOTS_PURE_BEEPS = {87, 89, 95}       # PIDs 43, 44, 47
SILENCE_SLOT = 97                     # PID 48 (stock silent clip)

BREC_OFF_SITES = (0xBFC2F534, 0xBFC2F556, 0xBFC2F5D6)
SEED_SEL_SITE = 0xBFC2C308
CSW_TIMEOUT_MS = 120000

PID_LABELS = {
    1: "bt_pairing", 2: "bt_connected", 17: "battery_low", 19: "power_on",
    20: "power_off", 22: "digit_0", 23: "digit_1", 24: "digit_2", 25: "digit_3",
    26: "digit_4", 27: "digit_5", 28: "digit_6", 29: "digit_7", 30: "digit_8",
    31: "digit_9", 38: "searching", 41: "tws_left", 42: "tws_right",
    43: "beep_a", 44: "beep_b", 45: "eq_normal", 46: "eq_deep_bass",
    47: "chime_melody", 48: "stock_silence", 49: "battery_is",
    50: "10pct", 51: "20pct", 52: "30pct", 53: "40pct", 54: "50pct",
    55: "60pct", 56: "70pct", 57: "80pct", 58: "90pct", 59: "100pct",
    60: "temp_high", 61: "temp_low",
}


@dataclass
class BackupInfo:
    path: Path
    sha256: str
    size: int
    fw_version: str
    sdk_version: str
    lfi_base: int
    file_count: int
    is_patched: bool = False


@dataclass
class LfiFileEntry:
    name: str
    offset: int
    length: int
    ok: bool


@dataclass
class FirmwareReport:
    info: BackupInfo
    config: Optional[SpeakerConfig]
    files: List[LfiFileEntry]
    tts_active_slots: int
    is_already_patched: bool
    bt_name_patch_supported: bool = False


@dataclass
class SoundOptions:
    poweron_preset: str = "soft_jbl"     # soft_jbl | warm_drop | silent | soft | quieter | stock | custom
    poweron_db: int = -21                # -30 .. -12 dBFS
    custom_audio: Optional[Path] = None
    poweroff_mode: str = "silent"        # silent | quieter | soft | stock | custom
    poweroff_audio: Optional[Path] = None
    bt_conn_mode: str = "silent"         # silent | quieter | soft | stock | custom
    bt_conn_audio: Optional[Path] = None
    batt_low_mode: str = "silent"        # silent | quieter | soft | stock | custom
    batt_low_audio: Optional[Path] = None
    keep_digits: bool = False
    keep_beeps: bool = False
    voice_modes: Dict[int, str] = field(default_factory=dict)
    voice_audio: Dict[int, Path] = field(default_factory=dict)
    active_theme_id: Optional[str] = None


@dataclass
class DryRunResult:
    chip_name: str
    jedec_hex: str
    flash_kb: int
    fwsc_status: int
    capacity_kb: int


@dataclass
class FlashResult:
    passed: bool
    elapsed_sec: float
    mbrec_ok: bool
    lfi_ok: bool
    brec_ok: bool
    brec_diffs: int


def _find_lfi_file(img: bytes, lfi_base: int, target_83: bytes) -> Optional[Tuple[int, int, bytes]]:
    i = 0
    while True:
        e = img[lfi_base + 512 + 32 * i : lfi_base + 512 + 32 * (i + 1)]
        if len(e) < 32 or e[:11] == b"\x00" * 11:
            return None
        if e[:11] == target_83:
            off, ln = struct.unpack_from("<II", e, 16)
            return off, ln, img[lfi_base + off : lfi_base + off + ln]
        i += 1


def _is_tts_patched(tts: bytes) -> bool:
    """Return True if TTS_RC.LIB shows MiMute's 4-frame silence table signature."""
    if len(tts) < AUDIO_START:
        return False
    _, w1_sil = struct.unpack_from("<II", tts, 16 + SILENCE_SLOT * 8)
    return (w1_sil & 0xFFFFF) == 4 * FRAME_SIZE


def inspect_logical_image(path: Path) -> BackupInfo:
    img = path.read_bytes()
    lfi_base = img.find(b"\x55\xaa\xf0\x0f")
    if lfi_base < 0:
        raise ValueError("Not a valid ATS2819 logical image (LFI magic missing).")
    mbrec = img[:MBREC_END]
    if len(mbrec) != 0x400 or mbrec[2] != 0x5A:
        raise ValueError("Invalid MBREC header.")
    if struct.unpack_from("<H", mbrec, 0)[0] != (ck2(mbrec[2:]) + 0x1234) & 0xFFFF:
        raise ValueError("MBREC checksum mismatch.")

    brec = img[BREC_OFF:lfi_base]
    all_size = struct.unpack_from("<I", brec, 8)[0]
    if all_size != len(brec):
        raise ValueError(f"BREC size mismatch: 0x{all_size:x} vs 0x{len(brec):x}")
    if struct.unpack_from("<H", brec, 2)[0] != ck2(brec[4:0x80]):
        raise ValueError("BREC header checksum mismatch.")
    if struct.unpack_from("<H", brec, 0)[0] != (ck2(brec[2:all_size]) + 0x1234) & 0xFFFF:
        raise ValueError("BREC overall checksum mismatch.")

    head = img[lfi_base:lfi_base + 512]
    if struct.unpack_from("<H", head, 510)[0] != ck2(head[:510]):
        raise ValueError("LFI header checksum mismatch.")

    sdk_ver = head[4:8].decode("latin1", "replace").strip("\x00")
    fw_ver = head[8:12].decode("latin1", "replace").strip("\x00")

    dir_ck = 0
    i = 0
    while True:
        e = img[lfi_base + 512 + 32 * i : lfi_base + 512 + 32 * (i + 1)]
        if len(e) < 32 or e[:11] == b"\x00" * 11:
            break
        off, ln, _, stored = struct.unpack_from("<IIII", e, 16)
        blob = img[lfi_base + off : lfi_base + off + ln]
        if ck4(blob) != stored:
            raise ValueError(f"LFI file checksum mismatch at entry {i}")
        dir_ck = (dir_ck + ck4(e)) & 0xFFFFFFFF
        i += 1

    if dir_ck != struct.unpack_from("<I", head, 16)[0]:
        raise ValueError("LFI directory checksum mismatch.")

    tts_found = _find_lfi_file(img, lfi_base, TTS_NAME)
    is_patched = _is_tts_patched(tts_found[2]) if tts_found else False

    return BackupInfo(
        path=path,
        sha256=hashlib.sha256(img).hexdigest(),
        size=len(img),
        fw_version=fw_ver,
        sdk_version=sdk_ver,
        lfi_base=lfi_base,
        file_count=i,
        is_patched=is_patched,
    )


def inspect_firmware_details(path: Path) -> FirmwareReport:
    """Full passport: BackupInfo + SpeakerConfig + 43 LFI file entries + TTS status."""
    info = inspect_logical_image(path)
    img = path.read_bytes()
    lfi_base = info.lfi_base

    files = []
    i = 0
    while True:
        e = img[lfi_base + 512 + 32 * i : lfi_base + 512 + 32 * (i + 1)]
        if len(e) < 32 or e[:11] == b"\x00" * 11:
            break
        stem = e[:8].decode("latin1").strip()
        ext = e[8:11].decode("latin1").strip()
        fname = f"{stem}.{ext}" if ext else stem
        off, ln, _, stored = struct.unpack_from("<IIII", e, 16)
        ok = ck4(img[lfi_base + off : lfi_base + off + ln]) == stored
        files.append(LfiFileEntry(fname, off, ln, ok))
        i += 1

    cfg_found = _find_lfi_file(img, lfi_base, CFG_NAME)
    cfg = parse_speaker_config(cfg_found[2]) if cfg_found else None

    tts_found = _find_lfi_file(img, lfi_base, TTS_NAME)
    active_slots = 0
    already_patched = info.is_patched
    if tts_found:
        tts = tts_found[2]
        for slot in range(0, (AUDIO_START - 16) // 8):
            _, w1 = struct.unpack_from("<II", tts, 16 + slot * 8)
            if (w1 & 0xFFFFF) > 0:
                active_slots += 1
        already_patched = _is_tts_patched(tts)

    common_found = _find_lfi_file(img, lfi_base, COMMON_NAME)
    bt_bypass_ok = can_patch_bt_name_vram_bypass(common_found[2]) if common_found else False

    return FirmwareReport(info, cfg, files, active_slots, already_patched, bt_bypass_ok)


def decompress_tts_slot_mp3(tts: bytes, slot: int) -> Optional[bytes]:
    """Decompress one Actions v2 TTS_RC.LIB slot back into standard 72-byte MP3 frames."""
    if slot < 0 or 16 + (slot + 1) * 8 > AUDIO_START or len(tts) < AUDIO_START:
        return None
    off, w1 = struct.unpack_from("<II", tts, 16 + slot * 8)
    ln, tz = w1 & 0xFFFFF, w1 >> 20
    if ln == 0 or off + ln > len(tts):
        return None
    blob = tts[off : off + ln]
    split = ln - tz
    out = bytearray(blob[:split])
    pos = split
    while pos < ln:
        if pos + 6 > ln:
            break
        hdr4 = blob[pos : pos + 4]
        nz, zc = blob[pos + 4], blob[pos + 5]
        out += hdr4 + blob[pos + 6 : pos + 2 + nz] + bytes(zc)
        pos += 2 + nz
    return bytes(out)


def extract_all_tts_clips(backup_path: Path, out_dir: Path) -> int:
    """Decompress all Actions v2 TTS_RC.LIB audio clips to MP3 and 16 kHz WAV (cross-platform)."""
    info = inspect_logical_image(backup_path)
    img = backup_path.read_bytes()
    found = _find_lfi_file(img, info.lfi_base, TTS_NAME)
    if not found:
        raise RuntimeError("TTS_RC.LIB not found in image.")
    tts = found[2]
    mp3_dir = out_dir / "mp3"
    wav_dir = out_dir / "wav"
    mp3_dir.mkdir(parents=True, exist_ok=True)
    wav_dir.mkdir(parents=True, exist_ok=True)

    count = 0
    for slot in range(0, (AUDIO_START - 16) // 8):
        out = decompress_tts_slot_mp3(tts, slot)
        if not out:
            continue
        pid, _ = divmod(slot, 2)
        lbl = PID_LABELS.get(pid, f"id_{pid}")
        stem = f"{pid:02d}_{lbl}"
        mp3_p = mp3_dir / f"{stem}.mp3"
        mp3_p.write_bytes(out)
        try:
            samples = _decode_audio_to_16k_mono(mp3_p)
            _write_16k_wav(wav_dir / f"{stem}.wav", samples)
        except Exception:
            pass
        count += 1
    return count


def list_verified_backups() -> List[BackupInfo]:
    """Return all valid backups sorted newest-first, prioritizing clean stock dumps."""
    d = backups_dir()
    stock: List[BackupInfo] = []
    patched: List[BackupInfo] = []
    for p in sorted(d.glob("*.bin"), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            info = inspect_logical_image(p)
        except Exception:
            continue
        if info.is_patched:
            patched.append(info)
        else:
            stock.append(info)
    return stock + patched


def find_existing_backup(prefer_stock: bool = True) -> Optional[BackupInfo]:
    items = list_verified_backups()
    if not items:
        return None
    if prefer_stock:
        return items[0]
    return max(items, key=lambda b: b.path.stat().st_mtime)


def dump_stock_backup(
    wait_sec: float = 180.0,
    on_progress: Optional[Callable[[int, str], None]] = None,
    on_log: Optional[Callable[[str], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
    label: str = "",
) -> BackupInfo:
    log = on_log or (lambda _: None)
    prog = on_progress or (lambda *_: None)

    prog(2, "Waiting for speaker in ADFU mode…")
    with AdfuClient.open_with_wait(wait_sec, cancel_check=cancel_check, on_log=log) as adfu:
        prog(8, "Starting ADFUS service agent…")
        start_adfus(adfu, on_log=log)

        prog(14, "Identifying SPI NOR flash chip…")
        chip = run_hwsc(adfu)
        flash_size = 1 << chip[2]
        crc_end = ((flash_size - 0x10000) // 66) * 64
        log(f"Detected NOR flash JEDEC ID: {chip.hex(' ')} ({flash_size // 1024} KiB, CRC end 0x{crc_end:x})")

        prog(18, "Initializing SPI hardware cache…")
        _init_xip_cache(adfu, crc_end, log)

        passes = []
        for idx in (1, 2):
            base_p = 20 if idx == 1 else 58
            log(f"Reading full logical flash (Pass {idx}/2)…")
            data = read_xip_range(
                adfu,
                crc_end,
                on_progress=lambda cur, tot, bp=base_p, ix=idx: prog(
                    int(bp + (cur / tot) * 36), f"Pass {ix}/2 — {cur // 1024} / {tot // 1024} KiB"
                ),
            )
            sha = hashlib.sha256(data).hexdigest()
            log(f"  Pass {idx}/2 SHA-256: {sha}")
            passes.append((data, sha))

        if passes[0][0] != passes[1][0]:
            raise RuntimeError("Pass 1 and Pass 2 mismatch! Backup aborted.")

        prog(96, "Validating all firmware checksums…")
        ts = time.strftime("%Y%m%d_%H%M%S")
        safe_lbl = "".join(c if c.isalnum() or c in "-_" else "_" for c in label.strip()).strip("_")[:24]
        raw_img = passes[0][0]
        lfi_off = raw_img.find(b"\x55\xaa\xf0\x0f")
        tts_chk = _find_lfi_file(raw_img, lfi_off, TTS_NAME) if lfi_off >= 0 else None
        dump_is_patched = _is_tts_patched(tts_chk[2]) if tts_chk else False
        kind = "patched_backup" if dump_is_patched else "backup"
        fname = f"mdz36db_{safe_lbl}_{kind}_{ts}.bin" if safe_lbl else f"mdz36db_{kind}_{ts}.bin"
        out_path = backups_dir() / fname
        out_path.write_bytes(raw_img)
        info = inspect_logical_image(out_path)
        os.chmod(out_path, 0o444)
        sha_path = out_path.with_suffix(".bin.sha256")
        sha_path.write_text(f"{info.sha256}  {out_path.name}\n")
        os.chmod(sha_path, 0o444)

        if info.is_patched:
            log(f"WARNING: Speaker already contains a patched TTS bank! Saved separately as: {out_path}")
        else:
            log(f"Verified stock backup saved (FW v{info.fw_version}, {info.file_count} files): {out_path}")
        prog(100, f"Backup verified (FW v{info.fw_version})")
        return info


def _check_mp3_frames(data: bytes, label: str):
    if not data or len(data) % FRAME_SIZE != 0:
        raise ValueError(f"{label}: {len(data)} B is not a multiple of {FRAME_SIZE}-byte frames")
    for off in range(0, len(data), FRAME_SIZE):
        h = data[off:off + 4]
        if h[0] != 0xFF or (h[1] & 0xFE) != 0xF2 or (h[3] >> 6) != 3:
            raise ValueError(f"{label}: invalid MP3 frame header {h.hex()} at {off}")


def _strip_mp3_tags(data: bytes) -> bytes:
    if data[:3] == b"ID3":
        size = ((data[6] & 0x7F) << 21) | ((data[7] & 0x7F) << 14) | ((data[8] & 0x7F) << 7) | (data[9] & 0x7F)
        data = data[10 + size:]
    if len(data) >= 128 and data[-128:-125] == b"TAG":
        data = data[:-128]
    return data


def _find_lame() -> Optional[Path]:
    p = shutil.which("lame") or "/opt/homebrew/bin/lame"
    return Path(p) if Path(p).is_file() else None


def _has_mp3_encoder() -> bool:
    try:
        import lameenc  # noqa: F401
        return True
    except Exception:
        return _find_lame() is not None


def _write_16k_wav(dst_wav: Path, samples: List[int]):
    raw = struct.pack(f"<{len(samples)}h", *samples)
    for attempt in range(3):
        try:
            with wave.open(str(dst_wav), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(16000)
                wf.writeframes(raw)
            return
        except PermissionError:
            stop_preview()
            if attempt == 2:
                raise
            time.sleep(0.05)


def _decode_audio_to_16k_mono(src: Path) -> List[int]:
    """Decode WAV/MP3/FLAC/OGG natively via bundled miniaudio (plus afconvert/ffmpeg for M4A/AIFF)."""
    # 1. Built-in cross-platform decoder (works out-of-the-box on Windows & macOS, zero external tools)
    try:
        import miniaudio  # type: ignore
        dec = miniaudio.decode_file(
            str(src),
            output_format=miniaudio.SampleFormat.SIGNED16,
            nchannels=1,
            sample_rate=16000,
        )
        raw = dec.samples.tobytes()
        if raw:
            return list(struct.unpack(f"<{len(raw) // 2}h", raw))
    except Exception:
        pass

    # 2. Fallback for M4A / AAC / AIFF via macOS afconvert or system ffmpeg
    tmp = cache_dir() / "_tmp_conv.wav"
    try:
        if shutil.which("afconvert"):
            subprocess.run(
                ["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(src), str(tmp)],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        elif shutil.which("ffmpeg"):
            subprocess.run(
                ["ffmpeg", "-y", "-i", str(src), "-ac", "1", "-ar", "16000", "-sample_fmt", "s16", str(tmp)],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        else:
            raise RuntimeError(
                f"Format '{src.suffix}' is not supported without ffmpeg. "
                "Please use WAV, MP3, FLAC, or OGG."
            )
        with wave.open(str(tmp), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
        return list(struct.unpack(f"<{len(raw) // 2}h", raw))
    finally:
        tmp.unlink(missing_ok=True)


def _convert_any_audio_to_16k_wav(src: Path, dst_wav: Path, peak_db: Optional[float] = None):
    """Convert WAV/MP3/FLAC/OGG/M4A to mono 16 kHz PCM WAV (trimming silence & normalizing to peak_db)."""
    sr = 16000
    samples = _decode_audio_to_16k_mono(src)
    if not samples:
        raise ValueError(f"Audio file '{src.name}' contains no audio samples.")

    # Gentle silence trim at edges (threshold ~ -52 dBFS)
    thresh = 80
    i0 = next((i for i, x in enumerate(samples) if abs(x) > thresh), 0)
    i1 = len(samples) - next((i for i, x in enumerate(reversed(samples)) if abs(x) > thresh), 0)
    if i1 <= i0:
        i0, i1 = 0, len(samples)
    pad = int(0.03 * sr)
    samples = [0] * pad + samples[max(0, i0 - pad) : min(len(samples), i1 + pad)] + [0] * pad
    # Cap custom clips to 4 seconds max so TTS_RC.LIB stays compact
    max_samples = sr * 4
    if len(samples) > max_samples:
        samples = samples[:max_samples]

    if peak_db is not None and samples:
        mx = max(abs(x) for x in samples) or 1
        target = (10.0 ** (peak_db / 20.0)) * 32767.0
        sc = target / mx
        samples = [max(-32768, min(32767, int(round(x * sc)))) for x in samples]

    _write_16k_wav(dst_wav, samples)


def render_preview_wav(preset: str, peak_db: int, custom_audio: Optional[Path] = None) -> Optional[Path]:
    """Produce a WAV scaled to exact `peak_db` for instant live preview."""
    if preset == "silent":
        return None
    stop_preview()
    out = cache_dir() / "_live_preview.wav"
    if preset == "custom":
        if not custom_audio or not custom_audio.is_file():
            return None
        _convert_any_audio_to_16k_wav(custom_audio, out, peak_db=float(peak_db))
        return out

    base_name = "warm_drop_21db.wav" if preset == "warm_drop" else "soft_jbl_21db.wav"
    src = presets_dir() / base_name
    if not src.is_file():
        return None
    with wave.open(str(src), "rb") as wf:
        samples = struct.unpack(f"<{wf.getnframes()}h", wf.readframes(wf.getnframes()))
    mx = max(abs(x) for x in samples) or 1
    target = (10.0 ** (peak_db / 20.0)) * 32767.0
    sc = target / mx
    scaled = [max(-32768, min(32767, int(round(x * sc)))) for x in samples]
    _write_16k_wav(out, scaled)
    return out


def render_event_preview_wav(
    event_key: str,
    mode: str,
    custom_audio: Optional[Path] = None,
    peak_db: int = -21,
    backup_path: Optional[Path] = None,
) -> Optional[Path]:
    """Produce a preview WAV for Power Off / BT Connected / Battery Low."""
    slot_map = {"poweroff": SLOT_POWER_OFF, "bt_conn": SLOT_BT_CONNECTED, "batt_low": SLOT_BATT_LOW}
    if event_key in slot_map and mode in ("stock", "quieter"):
        return render_slot_preview_wav(
            slot_map[event_key], mode, peak_db=peak_db, custom_audio=custom_audio, backup_path=backup_path
        )
    if mode == "silent":
        return None
    stop_preview()
    if mode == "custom":
        if not custom_audio or not custom_audio.is_file():
            return None
        out = cache_dir() / f"_preview_{event_key}.wav"
        _convert_any_audio_to_16k_wav(custom_audio, out, peak_db=float(peak_db))
        return out
    preset_map = {
        "poweroff": "poweroff_soft.wav",
        "bt_conn": "bt_tap_soft.wav",
        "batt_low": "batt_low_soft.wav",
    }
    p = presets_dir() / preset_map[event_key]
    if not p.is_file():
        return None
    if peak_db == -21:
        return p
    with wave.open(str(p), "rb") as wf:
        samples = struct.unpack(f"<{wf.getnframes()}h", wf.readframes(wf.getnframes()))
    gain = 10.0 ** ((float(peak_db) - (-21.0)) / 20.0)
    scaled = [max(-32768, min(32767, int(round(x * gain)))) for x in samples]
    out = cache_dir() / f"_preview_{event_key}.wav"
    _write_16k_wav(out, scaled)
    return out


def render_slot_preview_wav(
    slot: int,
    mode: str,
    peak_db: int = -21,
    custom_audio: Optional[Path] = None,
    backup_path: Optional[Path] = None,
) -> Optional[Path]:
    """Produce a preview WAV for any of the 36 audible TTS_RC.LIB slots."""
    if mode == "silent":
        return None
    stop_preview()
    if slot == SLOT_POWER_ON and mode in ("soft_jbl", "warm_drop"):
        return render_preview_wav(mode, peak_db, custom_audio)
    if mode == "custom":
        if not custom_audio or not custom_audio.is_file():
            return None
        out = cache_dir() / f"_preview_slot_{slot}.wav"
        _convert_any_audio_to_16k_wav(custom_audio, out, peak_db=float(peak_db))
        return out
    if mode == "soft":
        ev_map = {SLOT_POWER_OFF: "poweroff", SLOT_BT_CONNECTED: "bt_conn", SLOT_BATT_LOW: "batt_low"}
        if slot == SLOT_POWER_ON:
            return render_preview_wav("soft_jbl", peak_db)
        if slot in ev_map:
            return render_event_preview_wav(ev_map[slot], "soft", peak_db=peak_db)
        p = presets_dir() / SOFT_GENERIC_WAV
        if not p.is_file():
            return None
        if peak_db == -21:
            return p
        with wave.open(str(p), "rb") as wf:
            samples = struct.unpack(f"<{wf.getnframes()}h", wf.readframes(wf.getnframes()))
        gain = 10.0 ** ((float(peak_db) - (-21.0)) / 20.0)
        scaled = [max(-32768, min(32767, int(round(x * gain)))) for x in samples]
        out = cache_dir() / f"_preview_slot_{slot}.wav"
        _write_16k_wav(out, scaled)
        return out
    if mode in ("stock", "quieter"):
        if not backup_path or not backup_path.is_file():
            return None
        info = inspect_logical_image(backup_path)
        img = backup_path.read_bytes()
        found = _find_lfi_file(img, info.lfi_base, TTS_NAME)
        if not found:
            return None
        raw_mp3 = decompress_tts_slot_mp3(found[2], slot)
        if not raw_mp3:
            return None
        tmp_mp3 = cache_dir() / f"_stock_slot_{slot}.mp3"
        tmp_mp3.write_bytes(raw_mp3)
        out = cache_dir() / f"_preview_slot_{slot}_{mode}.wav"
        if mode == "quieter":
            _convert_any_audio_to_16k_wav(tmp_mp3, out, peak_db=float(peak_db))
        else:
            samples = _decode_audio_to_16k_mono(tmp_mp3)
            _write_16k_wav(out, samples)
        return out
    return None


def _encode_wav_to_mp3(wav_path: Path) -> bytes:
    """Encode a 16 kHz mono 16-bit WAV into exact 72-byte MPEG-2 Layer 3 CBR frames."""
    # 1. Built-in native LAME via lameenc (zero external tools on Windows & macOS!)
    try:
        import lameenc  # type: ignore
        with wave.open(str(wav_path), "rb") as wf:
            pcm_bytes = wf.readframes(wf.getnframes())
        enc = lameenc.Encoder()
        enc.set_bit_rate(16)
        enc.set_in_sample_rate(16000)
        enc.set_out_sample_rate(16000)
        enc.set_channels(1)
        enc.set_quality(2)
        enc.set_vbr(0)
        enc.silence()
        raw = _strip_mp3_tags(bytes(enc.encode(pcm_bytes) + enc.flush()))
        if len(raw) >= FRAME_SIZE and (b"Xing" in raw[:FRAME_SIZE] or b"Info" in raw[:FRAME_SIZE]):
            raw = raw[FRAME_SIZE:]
        _check_mp3_frames(raw, wav_path.name)
        return raw
    except ImportError:
        pass

    # 2. Fallback to external lame binary
    lame = _find_lame()
    if not lame:
        raise RuntimeError("MP3 encoding requires bundled 'lameenc' or installed 'lame'.")
    out_mp3 = cache_dir() / "_enc_tmp.mp3"
    subprocess.run(
        [str(lame), "--silent", "-m", "m", "--cbr", "-b", "16", "--resample", "16",
         "-t", "--noreplaygain", str(wav_path), str(out_mp3)],
        check=True,
    )
    raw = _strip_mp3_tags(out_mp3.read_bytes())
    _check_mp3_frames(raw, wav_path.name)
    return raw


def _encode_custom_event_mp3(src: Path, tag: str, peak_db: int, log: Callable[[str], None]) -> bytes:
    if not src or not src.is_file():
        raise ValueError(f"Select an audio file for custom {tag}.")
    wav_p = cache_dir() / f"_custom_{tag}_16k.wav"
    _convert_any_audio_to_16k_wav(src, wav_p, peak_db=float(peak_db))
    mp3 = _encode_wav_to_mp3(wav_p)
    log(f"Encoded custom {tag} ({src.name} @ {peak_db} dB): {len(mp3)} B")
    return mp3


def _encode_quieter_stock_mp3(stock_tts: bytes, slot: int, peak_db: int, log: Callable[[str], None]) -> Optional[bytes]:
    raw_mp3 = decompress_tts_slot_mp3(stock_tts, slot)
    if not raw_mp3:
        return None
    tmp_mp3 = cache_dir() / f"_stock_slot_{slot}.mp3"
    tmp_mp3.write_bytes(raw_mp3)
    wav_p = cache_dir() / f"_quieter_slot_{slot}_16k.wav"
    _convert_any_audio_to_16k_wav(tmp_mp3, wav_p, peak_db=float(peak_db))
    mp3 = _encode_wav_to_mp3(wav_p)
    log(f"Re-encoded stock slot {slot} quieter @ {peak_db} dB ({len(mp3)} B)")
    return mp3


def _encode_soft_slot_mp3(slot: int, peak_db: int, log: Callable[[str], None]) -> bytes:
    preset_map = {
        SLOT_POWER_OFF: ("poweroff_soft.mp3", "poweroff"),
        SLOT_BT_CONNECTED: ("bt_tap_soft.mp3", "bt_conn"),
        SLOT_BATT_LOW: ("batt_low_soft.mp3", "batt_low"),
    }
    if slot == SLOT_POWER_ON:
        return _resolve_poweron_mp3(SoundOptions(poweron_preset="soft_jbl", poweron_db=peak_db), log) or b""
    if slot in preset_map:
        preset_mp3, tag = preset_map[slot]
        if peak_db == -21 or not _has_mp3_encoder():
            b = (presets_dir() / preset_mp3).read_bytes()
            _check_mp3_frames(b, preset_mp3)
            return b
        wav_p = render_event_preview_wav(tag, "soft", peak_db=peak_db)
        assert wav_p is not None
        return _encode_wav_to_mp3(wav_p)
    if peak_db == -21 or not _has_mp3_encoder():
        b = (presets_dir() / SOFT_GENERIC_PRESET).read_bytes()
        _check_mp3_frames(b, SOFT_GENERIC_PRESET)
        return b
    wav_p = render_slot_preview_wav(slot, "soft", peak_db=peak_db)
    assert wav_p is not None
    return _encode_wav_to_mp3(wav_p)


def _resolve_poweron_mp3(opts: SoundOptions, log: Callable[[str], None]) -> Optional[bytes]:
    if opts.poweron_preset == "silent":
        return None
    if opts.poweron_preset == "custom":
        if not opts.custom_audio or not opts.custom_audio.is_file():
            raise ValueError("Select or drop an audio file for Custom Power On.")
        return _encode_custom_event_mp3(opts.custom_audio, "poweron", opts.poweron_db, log)

    exact_map = {-25: "25db", -21: "21db", -17: "17db"}
    if opts.poweron_db in exact_map or not _has_mp3_encoder():
        nearest = min(exact_map.keys(), key=lambda d: abs(d - opts.poweron_db))
        fname = f"{opts.poweron_preset}_{exact_map[nearest]}.mp3"
        mp3 = (presets_dir() / fname).read_bytes()
        _check_mp3_frames(mp3, fname)
        log(f"Loaded preset {fname} ({len(mp3)} B)")
        return mp3

    wav_p = render_preview_wav(opts.poweron_preset, opts.poweron_db)
    assert wav_p is not None
    mp3 = _encode_wav_to_mp3(wav_p)
    log(f"Encoded {opts.poweron_preset} @ {opts.poweron_db} dB ({len(mp3)} B)")
    return mp3


def build_patched_image(
    backup_path: Path,
    sound: SoundOptions,
    speaker_cfg: Optional[SpeakerConfig] = None,
    on_log: Optional[Callable[[str], None]] = None,
) -> Tuple[BackupInfo, List[str]]:
    """Build exact-size zero-shift patched firmware (TTS_RC.LIB + optional CONFIG.BIN)."""
    log = on_log or (lambda _: None)
    stock_info = inspect_logical_image(backup_path)
    stock_img = backup_path.read_bytes()
    lfi_base = stock_info.lfi_base
    summary: List[str] = []

    tts_found = _find_lfi_file(stock_img, lfi_base, TTS_NAME)
    if not tts_found:
        raise RuntimeError("TTS_RC.LIB not found in backup.")
    stock_tts = tts_found[2]

    # Borrow 4 genuine silent 72-byte frames from ID 48 (works on both stock & already-patched images!)
    s_off, s_w1 = struct.unpack_from("<II", stock_tts, 16 + SILENCE_SLOT * 8)
    s_ln, s_tz = s_w1 & 0xFFFFF, s_w1 >> 20
    uncomp = s_ln - s_tz
    if uncomp >= 6 * FRAME_SIZE:
        silence_mp3 = stock_tts[s_off + 2 * FRAME_SIZE : s_off + 6 * FRAME_SIZE]
    elif uncomp >= 4 * FRAME_SIZE:
        silence_mp3 = stock_tts[s_off : s_off + 4 * FRAME_SIZE]
    else:
        raise RuntimeError("Silent reference slot (ID 48) missing or too short.")
    _check_mp3_frames(silence_mp3, "stock_silence")

    # Resolve all 36 audible slots cleanly (SILENCE_SLOT=97 always stays silence donor)
    event_blobs: Dict[int, bytes] = {}
    keep_slots: set = set()
    custom_cache: Dict[Tuple[str, int], bytes] = {}
    soft_generic_blob: Optional[bytes] = None
    quieter_count = 0
    custom_extra_count = 0
    soft_extra_count = 0
    stock_extra_count = 0

    for spec in VOICE_SLOTS:
        slot = spec.slot
        mode = get_voice_mode(sound, slot)
        if mode == "silent":
            continue
        if mode == "stock":
            keep_slots.add(slot)
            if slot not in (SLOT_POWER_ON, SLOT_POWER_OFF, SLOT_BT_CONNECTED, SLOT_BATT_LOW):
                stock_extra_count += 1
            continue
        if mode == "quieter":
            b = _encode_quieter_stock_mp3(stock_tts, slot, sound.poweron_db, log)
            if b:
                event_blobs[slot] = b
                quieter_count += 1
            continue
        if slot == SLOT_POWER_ON and mode in ("soft_jbl", "warm_drop", "soft"):
            tmp_opts = SoundOptions(
                poweron_preset="soft_jbl" if mode == "soft" else mode,
                poweron_db=sound.poweron_db,
            )
            b = _resolve_poweron_mp3(tmp_opts, log)
            if b:
                event_blobs[slot] = b
            continue
        if mode == "soft":
            if slot in (SLOT_POWER_OFF, SLOT_BT_CONNECTED, SLOT_BATT_LOW):
                event_blobs[slot] = _encode_soft_slot_mp3(slot, sound.poweron_db, log)
            else:
                if soft_generic_blob is None:
                    soft_generic_blob = _encode_soft_slot_mp3(slot, sound.poweron_db, log)
                event_blobs[slot] = soft_generic_blob
                soft_extra_count += 1
            continue
        if mode == "custom":
            aud = get_voice_audio(sound, slot)
            if not aud or not Path(aud).is_file():
                raise ValueError(f"Select an audio file for custom {spec.log_label}.")
            key = (str(Path(aud).resolve()), sound.poweron_db)
            if key not in custom_cache:
                custom_cache[key] = _encode_custom_event_mp3(Path(aud), spec.key, sound.poweron_db, log)
            event_blobs[slot] = custom_cache[key]
            if slot not in (SLOT_POWER_ON, SLOT_POWER_OFF, SLOT_BT_CONNECTED, SLOT_BATT_LOW):
                custom_extra_count += 1

    # Concise human-readable build summary
    pwr_mode = get_voice_mode(sound, SLOT_POWER_ON)
    if pwr_mode == "custom" and sound.custom_audio:
        summary.append(f"Power On: {sound.custom_audio.name} ({sound.poweron_db} dB)")
    elif pwr_mode == "quieter":
        summary.append(f"Power On: stock quieter ({sound.poweron_db} dB)")
    elif pwr_mode == "stock":
        summary.append("Power On: stock")
    elif pwr_mode == "silent":
        summary.append("Power On: silent")
    else:
        summary.append(f"Power On: {pwr_mode} ({sound.poweron_db} dB)")

    for slot, lbl in ((SLOT_POWER_OFF, "Power Off"), (SLOT_BT_CONNECTED, "BT Connected"), (SLOT_BATT_LOW, "Battery Low")):
        m = get_voice_mode(sound, slot)
        if m != "silent":
            aud = get_voice_audio(sound, slot)
            if m == "custom" and aud:
                summary.append(f"{lbl}: {Path(aud).name} ({sound.poweron_db} dB)")
            elif m == "quieter":
                summary.append(f"{lbl}: stock quieter ({sound.poweron_db} dB)")
            elif m == "stock":
                summary.append(f"{lbl}: stock")
            else:
                summary.append(f"{lbl}: soft ({sound.poweron_db} dB)")

    if quieter_count:
        summary.append(f"Quieter stock prompts: {quieter_count} slots ({sound.poweron_db} dB)")
    if custom_extra_count:
        summary.append(f"Voice theme / custom slots: +{custom_extra_count} slots ({sound.poweron_db} dB)")
    if soft_extra_count:
        summary.append(f"Soft tap slots: +{soft_extra_count} slots ({sound.poweron_db} dB)")
    if stock_extra_count:
        summary.append(f"Stock kept slots: +{stock_extra_count} slots")

    # Rebuild TTS_RC.LIB at exact stock size (deduplicating identical blobs)
    active = []
    for slot in range(0, (AUDIO_START - 16) // 8):
        off, w1 = struct.unpack_from("<II", stock_tts, 16 + slot * 8)
        ln, tz = w1 & 0xFFFFF, w1 >> 20
        if ln > 0:
            active.append((slot, off, ln, tz))

    table = bytearray(AUDIO_START - 16)
    audio = bytearray()
    sil_off = AUDIO_START
    audio += silence_mp3
    blob_offsets: Dict[bytes, int] = {}

    for slot, orig_off, orig_ln, orig_tz in active:
        if slot == SILENCE_SLOT:
            struct.pack_into("<II", table, slot * 8, sil_off, len(silence_mp3))
        elif slot in event_blobs:
            blob = event_blobs[slot]
            if blob in blob_offsets:
                cur = blob_offsets[blob]
            else:
                cur = AUDIO_START + len(audio)
                audio += blob
                blob_offsets[blob] = cur
            struct.pack_into("<II", table, slot * 8, cur, len(blob))
        elif slot in keep_slots:
            cur = AUDIO_START + len(audio)
            audio += stock_tts[orig_off:orig_off + orig_ln]
            struct.pack_into("<II", table, slot * 8, cur, (orig_tz << 20) | orig_ln)
        else:
            struct.pack_into("<II", table, slot * 8, sil_off, len(silence_mp3))

    body = stock_tts[:16] + bytes(table) + bytes(audio)
    if len(body) > len(stock_tts):
        raise ValueError(
            f"Rebuilt TTS_RC.LIB ({len(body):,} B) exceeds factory limit ({len(stock_tts):,} B). "
            "Silence or shorten a few custom clips."
        )
    new_tts = body + bytes(len(stock_tts) - len(body))

    # Optional in-place CONFIG.BIN patch (+ verified COMMON.DRV VRAM-bypass when BT name changed)
    new_cfg = None
    new_common = None
    if speaker_cfg is not None:
        cfg_found = _find_lfi_file(stock_img, lfi_base, CFG_NAME)
        if cfg_found:
            patched_cfg, cfg_changes = patch_config_bin(cfg_found[2], speaker_cfg)
            if cfg_changes:
                new_cfg = patched_cfg
                bt_renamed = any(ch.startswith("BT Name:") for ch in cfg_changes)
                for ch in cfg_changes:
                    log(f"  CONFIG.BIN: {ch}")
                    summary.append(ch)
                if bt_renamed:
                    common_found = _find_lfi_file(stock_img, lfi_base, COMMON_NAME)
                    if common_found:
                        patched_common, applied = patch_common_drv_bt_name(common_found[2])
                        if applied:
                            if patched_common != common_found[2]:
                                new_common = patched_common
                            log("  COMMON.DRV: VRAM BT-name cache bypass applied (factory MAC untouched, zero VRAM writes)")
                            summary.append("BT Name VRAM bypass: enabled (MAC preserved)")
                        else:
                            log("  COMMON.DRV: signature differs on this FW revision — BT name bypass skipped")

    # Write modified files in place and recompute LFI directory & header checksums
    img = bytearray(stock_img)
    head = bytearray(img[lfi_base:lfi_base + 512])
    dir_ck = 0
    idx = 0
    while True:
        e_off = lfi_base + 512 + 32 * idx
        e = bytearray(img[e_off:e_off + 32])
        if e[:11] == b"\x00" * 11:
            break
        off, ln = struct.unpack_from("<II", e, 16)
        if bytes(e[:11]) == TTS_NAME:
            img[lfi_base + off : lfi_base + off + ln] = new_tts
            struct.pack_into("<I", e, 28, ck4(new_tts))
            img[e_off:e_off + 32] = e
        elif new_cfg is not None and bytes(e[:11]) == CFG_NAME:
            img[lfi_base + off : lfi_base + off + ln] = new_cfg
            struct.pack_into("<I", e, 28, ck4(new_cfg))
            img[e_off:e_off + 32] = e
        elif new_common is not None and bytes(e[:11]) == COMMON_NAME:
            img[lfi_base + off : lfi_base + off + ln] = new_common
            struct.pack_into("<I", e, 28, ck4(new_common))
            img[e_off:e_off + 32] = e
        dir_ck = (dir_ck + ck4(bytes(e))) & 0xFFFFFFFF
        idx += 1

    struct.pack_into("<I", head, 16, dir_ck)
    struct.pack_into("<H", head, 510, ck2(bytes(head[:510])))
    img[lfi_base:lfi_base + 512] = head

    out_path = builds_dir() / "mdz36db_custom_patched.bin"
    out_path.write_bytes(bytes(img))
    info = inspect_logical_image(out_path)
    out_path.with_suffix(".bin.sha256").write_text(f"{info.sha256}  {out_path.name}\n")
    log(f"Built & verified custom firmware ({info.file_count}/{info.file_count} files OK): SHA-256 {info.sha256[:16]}…")
    return info, summary


def _init_xip_cache(adfu: AdfuClient, crc_end: int, log: Callable[[str], None]) -> str:
    """Initialize SPI hardware cache with auto-probing (Dual-SPI first, then Quad-SPI / 1-wire)."""
    modes = [
        ("Dual-SPI", MD25D80_CTL_DUAL_SPI, MD25D80_SPICLK),
        ("Quad-SPI", 0x00361838, 0x40),
        ("1-wire ROM", 0x0018120A, 0xC0),
    ]
    for label, ctl, clk in modes:
        stub = build_xip_init_stub(0, crc_end, final_ctl=ctl, spiclk=clk)
        adfu.write_ram(XIP_STUB, stub)
        adfu.call(XIP_STUB)
        probe = adfu.read_ram(XIP_VIRT, 0x5000)
        mbrec_ok = struct.unpack_from("<H", probe, 0)[0] == (ck2(probe[2:0x400]) + 0x1234) & 0xFFFF
        lfi_off = probe.find(b"\x55\xaa\xf0\x0f")
        log(f"  Probe {label}: mbrec_ok={mbrec_ok}, lfi={hex(lfi_off) if lfi_off >= 0 else 'none'}")
        if mbrec_ok and lfi_off >= 0:
            return label
    raise RuntimeError("Could not decode MBREC + LFI through hardware cache.")


def _nor_record(chip_id: bytes) -> bytes:
    tbl = loader_path("nor_id.bin").read_bytes()
    want = chip_id.ljust(4, b"\x00")
    for off in range(0, len(tbl) - 127, 128):
        sid = tbl[off:off + 4]
        if all(s in (0xFF, w) for s, w in zip(sid, want)):
            return tbl[off:off + 128]
    raise RuntimeError(f"Flash ID {chip_id.hex(' ')} not found in nor_id.bin. Refusing to proceed.")


def _nor_chip_name(rec: bytes, chip_id: bytes) -> str:
    raw = rec[112:128].split(b"\x00", 1)[0].decode("ascii", "ignore").strip()
    return raw or f"NOR-{chip_id.hex().upper()}"


def _validate_flash_chip(chip: bytes, info: BackupInfo) -> Tuple[str, int, int]:
    """Validate detected NOR flash against nor_id.bin and backup capacity before any write."""
    rec = _nor_record(chip)
    chip_name = _nor_chip_name(rec, chip)
    if len(chip) < 3 or not (0x13 <= chip[2] <= 0x17):
        raise RuntimeError(f"Unsupported flash JEDEC ID: {chip.hex(' ')}. Refusing to proceed.")
    flash_size = 1 << chip[2]
    crc_end = ((flash_size - 0x10000) // 66) * 64
    if info.size != crc_end:
        raise RuntimeError(
            f"Flash capacity mismatch: detected {chip_name} ({chip.hex(' ')}, {flash_size // 1024} KiB, "
            f"logical {crc_end} B) vs image ({info.size} B). Refusing to proceed."
        )
    return chip_name, flash_size, crc_end


def _patch_norfwsc(lfi_cap: int, spi_cap: int, brec: bytes, chip_id: bytes) -> bytes:
    raw = loader_path("NorFwsc.bin").read_bytes()
    if hashlib.sha256(raw).hexdigest() != EXPECTED_SHA256["NorFwsc.bin"]:
        raise RuntimeError("NorFwsc.bin SHA-256 mismatch!")

    b = bytearray(raw)
    b[2] = 0
    struct.pack_into("<I", b, 8, lfi_cap)
    struct.pack_into("<I", b, 12, spi_cap)
    b[16] = 0
    struct.pack_into("<I", b, 20, 0)
    struct.pack_into("<I", b, 24, 0)
    b[28] = 1
    b[29:33] = brec[192:196]
    b[48:64] = b"\xff" * 16
    b[112:240] = _nor_record(chip_id)
    b[240:304] = b"\x00" * 64
    b[384:448] = brec[128:192]

    for va in BREC_OFF_SITES:
        o = va - LOADER_ADDR
        if not (b[o:o + 2] == b"\x00\xf4" and b[o + 3] in (0x48, 0x49)):
            raise RuntimeError(f"Unexpected code at BREC patch site {va:#x}!")
        b[o:o + 2] = (0xF7C1).to_bytes(2, "little")

    o = SEED_SEL_SITE - LOADER_ADDR
    if struct.unpack_from("<I", b, o)[0] != 0x34794000:
        raise RuntimeError(f"Unexpected code at eFuse seed site {SEED_SEL_SITE:#x}!")
    struct.pack_into("<I", b, o, 0x34790000)
    return bytes(b)


def dry_run_flash(
    image_path: Path,
    wait_sec: float = 180.0,
    on_progress: Optional[Callable[[int, str], None]] = None,
    on_log: Optional[Callable[[str], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> DryRunResult:
    log = on_log or (lambda _: None)
    prog = on_progress or (lambda *_: None)

    info = inspect_logical_image(image_path)
    img = image_path.read_bytes()
    brec = img[BREC_OFF:info.lfi_base]
    lfi_cap = struct.unpack_from("<I", brec, 20)[0]
    spi_cap = struct.unpack_from("<I", brec, 24)[0]

    prog(10, "Waiting for speaker in ADFU mode…")
    with AdfuClient.open_with_wait(wait_sec, cancel_check=cancel_check, on_log=log) as adfu:
        prog(35, "Uploading ADFUS service agent…")
        start_adfus(adfu, on_log=log)

        prog(60, "Scanning SPI NOR flash (HWSC)…")
        chip = run_hwsc(adfu)
        chip_name, flash_size, _ = _validate_flash_chip(chip, info)
        log(f"HWSC flash: {chip_name} (JEDEC {chip.hex(' ')}, {flash_size // 1024} KiB)")

        prog(82, "Running read-only FWSC init…")
        fwsc = _patch_norfwsc(lfi_cap, spi_cap, brec, chip)
        adfu.write_ram(LOADER_ADDR, fwsc)
        if adfu.read_ram(LOADER_ADDR, len(fwsc)) != fwsc:
            raise RuntimeError("FWSC RAM read-back mismatch.")
        adfu.call(FWSC_INIT)
        st = adfu.status(36)
        status_word, = struct.unpack_from("<H", st, 24)
        cap_sectors, = struct.unpack_from("<I", st, 20)
        log(f"FWSC init status: {status_word} (0=OK), capacity={cap_sectors * 512 // 1024} KiB")
        if status_word != 0:
            raise RuntimeError(f"FWSC init failed with status {status_word}!")

        prog(100, "Dry-run passed (zero bytes written)")
        return DryRunResult(chip_name, chip.hex(" "), flash_size // 1024, status_word, cap_sectors * 512 // 1024)


def _flash_section(adfu: AdfuClient, mode: int, data: bytes, on_chunk: Callable[[int, int], None]):
    adfu.write(adfu.cbw(0x10, len(data), mode << 24, False), timeout_ms=CSW_TIMEOUT_MS)
    for off in range(0, len(data), USB_CHUNK):
        part = data[off:off + USB_CHUNK]
        adfu.write(part, timeout_ms=CSW_TIMEOUT_MS)
        on_chunk(off + len(part), len(data))
    adfu.csw(timeout_ms=CSW_TIMEOUT_MS)


def flash_and_verify(
    image_path: Path,
    wait_sec: float = 180.0,
    on_progress: Optional[Callable[[int, str], None]] = None,
    on_log: Optional[Callable[[str], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> FlashResult:
    log = on_log or (lambda _: None)
    prog = on_progress or (lambda *_: None)

    info = inspect_logical_image(image_path)
    img = image_path.read_bytes()
    mbrec = img[:MBREC_END]
    brec = img[BREC_OFF:info.lfi_base]
    lfi_cap = struct.unpack_from("<I", brec, 20)[0]
    spi_cap = struct.unpack_from("<I", brec, 24)[0]
    lfi = img[info.lfi_base : info.lfi_base + lfi_cap]

    prog(4, "Waiting for speaker in ADFU mode…")
    with AdfuClient.open_with_wait(wait_sec, cancel_check=cancel_check, on_log=log) as adfu:
        prog(10, "Starting ADFUS service agent…")
        start_adfus(adfu, on_log=log)

        prog(15, "Verifying SPI NOR flash chip…")
        chip = run_hwsc(adfu)
        chip_name, flash_size, crc_end = _validate_flash_chip(chip, info)
        log(f"Verified flash: {chip_name} (JEDEC {chip.hex(' ')}, {flash_size // 1024} KiB)")
        if info.lfi_base + lfi_cap > crc_end:
            raise RuntimeError("LFI exceeds logical CRC capacity. Aborted before erase.")

        prog(20, "Initializing patched NorFwsc (BREC 0x0FC0 + eFuse seed)…")
        fwsc = _patch_norfwsc(lfi_cap, spi_cap, brec, chip)
        adfu.write_ram(LOADER_ADDR, fwsc)
        if adfu.read_ram(LOADER_ADDR, len(fwsc)) != fwsc:
            raise RuntimeError("FWSC RAM read-back mismatch. Aborted before erase.")
        adfu.call(FWSC_INIT)
        st = adfu.status(36)
        status_word, = struct.unpack_from("<H", st, 24)
        if status_word != 0:
            raise RuntimeError(f"FWSC init failed (status={status_word}). Aborted before erase.")
        log("NorFwsc patched & initialized OK — starting flash write (DO NOT UNPLUG)…")

        t0 = time.time()
        prog(24, "Writing BREC (@0x0FC0)…")
        _flash_section(adfu, 0x46, brec, lambda c, t: prog(24 + int(6 * c / t), "Writing BREC…"))
        log("  BREC written OK.")

        prog(30, "Writing LFI firmware archive…")
        _flash_section(adfu, 0xC0, lfi, lambda c, t: prog(30 + int(36 * c / t), f"Writing LFI ({c // 1024} / {t // 1024} KiB)…"))
        log("  LFI written OK.")

        prog(67, "Writing MBREC (@0x0000)…")
        _flash_section(adfu, 0x40, mbrec, lambda c, t: prog(67 + int(3 * c / t), "Writing MBREC…"))
        log("  MBREC written OK.")

        adfu.write(adfu.cbw(0x10, 0x200, 0xFF000000, False), timeout_ms=CSW_TIMEOUT_MS)
        adfu.write(bytes(0x200), timeout_ms=CSW_TIMEOUT_MS)
        adfu.csw(timeout_ms=CSW_TIMEOUT_MS)
        elapsed = time.time() - t0
        log(f"Flash write completed in {elapsed:.1f}s. Running full hardware-cache acceptance check…")

        prog(72, "Verifying via hardware cache + eFuse seed…")
        _init_xip_cache(adfu, crc_end, log)

        check_len = info.lfi_base + len(lfi)
        got = read_xip_range(
            adfu,
            check_len,
            on_progress=lambda cur, tot: prog(72 + int(27 * cur / tot), f"Verifying ({cur // 1024} / {tot // 1024} KiB)…"),
        )

        mbrec_ok = got[:MBREC_END] == img[:MBREC_END]
        lfi_ok = got[info.lfi_base : check_len] == img[info.lfi_base : check_len]
        brec_got = got[BREC_OFF : info.lfi_base]
        brec_diffs = sum(a != b for a, b in zip(brec_got, brec))
        all_size = struct.unpack_from("<I", brec_got, 8)[0]
        brec_ok = (
            all_size == len(brec_got)
            and struct.unpack_from("<H", brec_got, 2)[0] == ck2(brec_got[4:0x80])
            and struct.unpack_from("<H", brec_got, 0)[0] == (ck2(brec_got[2:all_size]) + 0x1234) & 0xFFFF
        )
        passed = mbrec_ok and lfi_ok and brec_ok
        log(f"Acceptance check: MBREC={'OK' if mbrec_ok else 'FAIL'}, "
            f"BREC={'OK' if brec_ok else 'FAIL'} ({brec_diffs} B updated by NorFwsc), "
            f"LFI={'OK' if lfi_ok else 'FAIL'}")
        prog(100, "VERDICT: PASS!" if passed else "VERDICT: FAIL!")
        return FlashResult(passed, elapsed, mbrec_ok, lfi_ok, brec_ok, brec_diffs)
