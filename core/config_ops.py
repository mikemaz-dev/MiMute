"""Safe, fingerprint-verified reader/patcher for Xiaomi MDZ-36-DB CONFIG.BIN ("cfgUTF8").

All modifications are STRICTLY IN-PLACE (CONFIG.BIN stays the exact same 8,896-byte length),
so zero other firmware files or boot records move.
DSP PEQ model (gain-only editing of active factory stages) adapted with credit to alexhr (4PDA).
"""
import hashlib
import struct
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# Actions ATS2819 DAE parametric EQ banks.
# Each entry is 12 bytes: <HHhhhh = (enabled, total, cutoff_hz, q_x10, gain_x10_db, filter_type)
# filter_type: 1=peaking, 2=high-pass, 3=low-pass, 4=low-shelf, 5=high-shelf.
# Only gains of active peaking/shelving bands are editable; frequencies, Q, HPF stay stock.
EQ_GROUP_NORMAL = "normal"
EQ_GROUP_DEEP_BASS = "deep_bass"
EQ_GROUP_LABELS = {EQ_GROUP_NORMAL: "Normal", EQ_GROUP_DEEP_BASS: "Deep Bass"}
EQ_BANK_IDS = {
    EQ_GROUP_NORMAL: tuple(range(305, 319)),
    EQ_GROUP_DEEP_BASS: tuple(range(605, 619)),
}
EQ_RECORD_LEN = 12
EQ_FILTER_PEAK = 1
EQ_FILTER_HIGHPASS = 2
EQ_FILTER_LOWPASS = 3
EQ_FILTER_LOWSHELF = 4
EQ_FILTER_HIGHSHELF = 5
EQ_GAIN_TYPES = frozenset({EQ_FILTER_PEAK, EQ_FILTER_LOWSHELF, EQ_FILTER_HIGHSHELF})
EQ_GAIN_MIN_TENTHS = -240
EQ_GAIN_RECOMMENDED_MAX_TENTHS = 120
EQ_GAIN_MAX_TENTHS = 180
EQ_GAIN_STEP_TENTHS = 5

# DAE_DRC_VOL_GRADE_00..31: ID 380 = grade 31 (max) .. ID 411 = grade 0 (mute).
# Each entry is 8 bytes: <4h = (0, 2, drc_gain_x10_db, pa_gain_x10_db).
VOL_GRADE_ID_MAX = 380
VOL_GRADE_COUNT = 32
VOL_CEILING_TO_GRADE = {
    100: 31,   # Stock 0.0 / 0.0 dB
    90: 28,    # -1.8 / -1.2 dB
    85: 26,    # -3.0 / -2.0 dB
    80: 24,    # -4.5 / -3.0 dB
    75: 22,    # -6.0 / -4.0 dB
}
VOL_CEILING_CHOICES = (100, 90, 85, 80, 75)

# Exact clean-room fingerprint of init_btengine_vram_info() (284 B) in MDZ-36-DB v0.34 COMMON.DRV.
_BT_INIT_ANCHOR = bytes.fromhex("f6644db3016d409b05d54a6e006d40ea")
_BT_INIT_LEN = 284
_BT_INIT_STOCK_SHA256 = "950167f6dc56dae133422a507d6596f098ad6c3cc17b9f72558929773118ddd2"
_BT_INIT_PATCHED_SHA256 = "6a046b216b9bd540817ff6745308834432ecff4ab3146274684364a781dd5415"
_BT_SITE1_REL = 0x22
_BT_SITE1_ORIG = bytes.fromhex("7960")
_BT_SITE1_NEW = bytes.fromhex("2160")
_BT_SITE2_REL = 0xF2
_BT_SITE2_ORIG = bytes.fromhex("14b7b167409f090c40ea084d")
_BT_SITE2_NEW = bytes.fromhex("0592102a0065006500650065")


@dataclass
class EqBand:
    """One editable gain stage of a factory PEQ curve (DSP units: tenths of dB / Q*10)."""
    config_id: int
    cutoff_hz: int
    q_tenths: int
    gain_tenths: int
    filter_type: int

    def copy(self) -> "EqBand":
        return EqBand(self.config_id, self.cutoff_hz, self.q_tenths, self.gain_tenths, self.filter_type)


@dataclass
class SpeakerConfig:
    bt_name: str
    bt_name_max_len: int
    idle_poweroff_min: int        # 1..120 min (stock: 9)
    bt_waitpair_min: int          # 1..120 min (stock: 9)
    default_volume: int           # 0..31 (stock: 16)
    reset_volume_on_boot: bool    # 0=remember, 1=reset to default (stock: False)
    min_volume_poweron: int       # 0..31 (stock: 0)
    max_volume_poweron: int       # 0..31 (stock: 31)
    max_volume_ceiling_pct: int = 100   # 100 | 90 | 85 | 80 | 75 (via DAE_DRC_VOL_GRADE)
    # Verified entry IDs discovered in this specific CONFIG.BIN
    id_bt_name: Optional[int] = None
    id_idle_timer: Optional[int] = None
    id_waitpair_timer: Optional[int] = None
    id_def_vol: Optional[int] = None
    id_reset_vol: Optional[int] = None
    id_min_vol: Optional[int] = None
    id_max_vol: Optional[int] = None
    has_vol_grades: bool = False
    eq_bands: Dict[str, Dict[int, EqBand]] = field(default_factory=dict)


def _parse_table(cfg_bin: bytes) -> Dict[int, Tuple[int, int]]:
    if cfg_bin[:7] != b"cfgUTF8":
        raise ValueError("Invalid CONFIG.BIN magic (expected 'cfgUTF8').")
    first = struct.unpack_from("<I", cfg_bin, 0x10)[0]
    count = (first - 0x10) // 8
    out = {}
    for i in range(count):
        off, ln = struct.unpack_from("<II", cfg_bin, 0x10 + 8 * i)
        if ln and off + ln <= len(cfg_bin):
            out[i] = (off, ln)
    return out


def _read_i16_quad(cfg_bin: bytes, table: Dict[int, Tuple[int, int]], idx: int) -> Optional[Tuple[int, int, int, int]]:
    if idx not in table:
        return None
    off, ln = table[idx]
    if ln != 8:
        return None
    return struct.unpack_from("<4h", cfg_bin, off)


def _parse_eq_banks(cfg_bin: bytes, table: Dict[int, Tuple[int, int]]) -> Dict[str, Dict[int, EqBand]]:
    groups: Dict[str, Dict[int, EqBand]] = {}
    for group, ids in EQ_BANK_IDS.items():
        bands: Dict[int, EqBand] = {}
        for cid in ids:
            if cid not in table:
                continue
            off, ln = table[cid]
            if ln != EQ_RECORD_LEN:
                continue
            enabled, total, cutoff, q_x10, gain_x10, ftype = struct.unpack_from("<HHhhhh", cfg_bin, off)
            if enabled != 1 or total != 4:
                continue
            if ftype not in EQ_GAIN_TYPES:
                continue
            if not (10 <= cutoff <= 22000 and 3 <= q_x10 <= 300 and -240 <= gain_x10 <= 240):
                continue
            bands[cid] = EqBand(cid, cutoff, q_x10, gain_x10, ftype)
        if bands:
            groups[group] = bands
    return groups


def _parse_vol_grades(cfg_bin: bytes, table: Dict[int, Tuple[int, int]]) -> Optional[List[Tuple[int, int]]]:
    """Return 32 (drc_x10, pa_x10) pairs ordered from grade 0 (mute) .. grade 31 (max), or None."""
    pairs_rev: List[Tuple[int, int]] = []
    for i in range(VOL_GRADE_COUNT):
        q = _read_i16_quad(cfg_bin, table, VOL_GRADE_ID_MAX + i)
        if q is None or q[0] != 0 or q[1] != 2:
            return None
        if not (-200 <= q[2] <= 60 and -1000 <= q[3] <= 60):
            return None
        pairs_rev.append((q[2], q[3]))
    # pairs_rev[0] is grade 31 (max), pairs_rev[31] is grade 0 (mute)
    # Check monotonic non-increasing PA gain from max down to mute
    for a, b in zip(pairs_rev, pairs_rev[1:]):
        if a[1] < b[1]:
            return None
    return list(reversed(pairs_rev))  # index == grade (0..31)


def _detect_ceiling_pct(grades: List[Tuple[int, int]]) -> int:
    top_drc, top_pa = grades[31]
    if top_drc == 0 and top_pa == 0:
        return 100
    # Match closest known stock ceiling pair
    ref = {100: (0, 0), 90: (-18, -12), 85: (-30, -20), 80: (-45, -30), 75: (-60, -40)}
    return min(ref.keys(), key=lambda pct: abs(ref[pct][0] - top_drc) + abs(ref[pct][1] - top_pa))


def _remap_vol_grades(stock_grades: List[Tuple[int, int]], ceiling_pct: int) -> List[Tuple[int, int]]:
    """Smoothly remap volume grades 0..31 onto stock_grades[0..top_grade]."""
    if ceiling_pct not in VOL_CEILING_TO_GRADE:
        raise ValueError(f"Unsupported max volume ceiling: {ceiling_pct}%")
    top_g = VOL_CEILING_TO_GRADE[ceiling_pct]
    if top_g >= 31:
        return list(stock_grades)
    remapped: List[Tuple[int, int]] = []
    for g in range(32):
        if g == 0:
            remapped.append(stock_grades[0])
            continue
        pos = (g * top_g) / 31.0
        lo = int(pos)
        hi = min(top_g, lo + 1)
        frac = pos - lo
        drc = int(round(stock_grades[lo][0] * (1.0 - frac) + stock_grades[hi][0] * frac))
        pa = int(round(stock_grades[lo][1] * (1.0 - frac) + stock_grades[hi][1] * frac))
        remapped.append((drc, pa))
    return remapped


EQ_PRESET_KEYS = ("stock", "deeper_bass", "warm", "clear_vocals")


def _eq_preset_delta(preset_key: str, freq: int) -> int:
    if preset_key == "stock":
        return 0
    if preset_key == "deeper_bass":
        if freq <= 100:
            return 25    # +2.5 dB punchy sub/bass
        if freq <= 250:
            return -10   # -1.0 dB reduce upper-bass mud
        if 5000 <= freq <= 9000:
            return 5     # +0.5 dB crisp balance
        return 0
    if preset_key == "warm":
        if freq <= 100:
            return 15    # +1.5 dB warmth
        if 400 <= freq <= 900:
            return 5     # +0.5 dB body
        if freq >= 5000:
            return -15   # -1.5 dB softer treble
        return 0
    if preset_key == "clear_vocals":
        if 140 <= freq <= 250:
            return -10   # -1.0 dB clean low-mids
        if 500 <= freq <= 2200:
            return 15    # +1.5 dB vocal clarity
        if 5000 <= freq <= 9000:
            return 10    # +1.0 dB presence
        return 0
    raise ValueError(f"Unknown EQ preset: {preset_key!r}")


def apply_eq_preset(stock_cfg: SpeakerConfig, edit_cfg: SpeakerConfig, group: str, preset_key: str) -> None:
    """Apply a musical delta preset (in tenths of dB) relative to stock_cfg for one EQ bank."""
    stock_bands = stock_cfg.eq_bands.get(group)
    edit_bands = edit_cfg.eq_bands.get(group)
    if not stock_bands or not edit_bands:
        return

    for cid, sb in stock_bands.items():
        if cid in edit_bands:
            val = sb.gain_tenths + _eq_preset_delta(preset_key, sb.cutoff_hz)
            # Keep preset gains strictly within safe recommended DSP ceiling (+12.0 dB)
            val = max(EQ_GAIN_MIN_TENTHS, min(EQ_GAIN_RECOMMENDED_MAX_TENTHS, val))
            edit_bands[cid].gain_tenths = val


def detect_eq_preset(
    stock_cfg: Optional[SpeakerConfig],
    edit_cfg: Optional[SpeakerConfig],
    group: str,
) -> Optional[str]:
    """Return matching EQ preset key ('stock', 'deeper_bass', 'warm', 'clear_vocals') or None if custom."""
    if not stock_cfg or not edit_cfg:
        return None
    stock_bands = stock_cfg.eq_bands.get(group)
    edit_bands = edit_cfg.eq_bands.get(group)
    if not stock_bands or not edit_bands:
        return None
    for pkey in EQ_PRESET_KEYS:
        ok = True
        for cid, sb in stock_bands.items():
            eb = edit_bands.get(cid)
            if eb is None:
                continue
            exp = max(
                EQ_GAIN_MIN_TENTHS,
                min(EQ_GAIN_RECOMMENDED_MAX_TENTHS, sb.gain_tenths + _eq_preset_delta(pkey, sb.cutoff_hz)),
            )
            if eb.gain_tenths != exp:
                ok = False
                break
        if ok:
            return pkey
    return None


def count_eq_changes(stock_cfg: Optional[SpeakerConfig], edit_cfg: Optional[SpeakerConfig]) -> int:
    if not stock_cfg or not edit_cfg:
        return 0
    changed = 0
    for group, sbands in stock_cfg.eq_bands.items():
        ebands = edit_cfg.eq_bands.get(group, {})
        for cid, sb in sbands.items():
            eb = ebands.get(cid)
            if eb is not None and eb.gain_tenths != sb.gain_tenths:
                changed += 1
    return changed


def parse_speaker_config(cfg_bin: bytes) -> SpeakerConfig:
    """Discover and read speaker parameters using strict range-tuple fingerprints."""
    table = _parse_table(cfg_bin)

    # 1. BTSTACK_DEVICE_NAME (ID 145)
    id_bt = None
    bt_name = "Mi Portable BT Speaker 16W"
    bt_max = 26
    if 145 in table:
        off, ln = table[145]
        raw = cfg_bin[off:off + ln]
        if ln >= 10 and all(32 <= b < 127 or b == 0 for b in raw) and raw[0] >= 32:
            id_bt = 145
            bt_name = raw.rstrip(b"\x00").decode("ascii")
            bt_max = ln - 1

    # 2. Idle & BT waitpair timers: consecutive pair with (val, 1, 120, 1) fingerprint around 38..48
    id_idle = id_wait = None
    idle_min = wait_min = 9
    for idx in range(38, 48):
        q1 = _read_i16_quad(cfg_bin, table, idx)
        q2 = _read_i16_quad(cfg_bin, table, idx + 1)
        if q1 and q2 and q1[1:] == (1, 120, 1) and q2[1:] == (1, 120, 1):
            id_idle, id_wait = idx, idx + 1
            idle_min, wait_min = q1[0], q2[0]
            break

    # 3. Volume block around 62..74
    id_def = id_rst = id_min = id_max = None
    def_vol, rst_vol, min_vol, max_vol = 16, False, 0, 31
    for k in range(62, 74):
        q0 = _read_i16_quad(cfg_bin, table, k)
        q1 = _read_i16_quad(cfg_bin, table, k + 1)
        q2 = _read_i16_quad(cfg_bin, table, k + 2)
        q3 = _read_i16_quad(cfg_bin, table, k + 3)
        q4 = _read_i16_quad(cfg_bin, table, k + 4)
        if (q0 and q1 and q2 and q3 and q4
                and q0[1:] == (0, 31, 1)
                and q1[1:] == (0, 15, 1)
                and q2[1:] == (2, 0, 1)
                and q3[1:] == (0, 31, 1)
                and q4[1:] == (0, 31, 1)):
            id_def, id_rst, id_min, id_max = k, k + 2, k + 3, k + 4
            def_vol = q0[0]
            rst_vol = bool(q2[0])
            min_vol = q3[0]
            max_vol = q4[0]
            break

    # 4. Volume grades table (IDs 380..411)
    grades = _parse_vol_grades(cfg_bin, table)
    has_vol_grades = grades is not None
    ceiling_pct = _detect_ceiling_pct(grades) if grades is not None else 100

    # 5. DSP Parametric EQ banks (Normal 305..318 & Deep Bass 605..618)
    eq_bands = _parse_eq_banks(cfg_bin, table)

    return SpeakerConfig(
        bt_name=bt_name,
        bt_name_max_len=bt_max,
        idle_poweroff_min=idle_min,
        bt_waitpair_min=wait_min,
        default_volume=def_vol,
        reset_volume_on_boot=rst_vol,
        min_volume_poweron=min_vol,
        max_volume_poweron=max_vol,
        max_volume_ceiling_pct=ceiling_pct,
        id_bt_name=id_bt,
        id_idle_timer=id_idle,
        id_waitpair_timer=id_wait,
        id_def_vol=id_def,
        id_reset_vol=id_rst,
        id_min_vol=id_min,
        id_max_vol=id_max,
        has_vol_grades=has_vol_grades,
        eq_bands=eq_bands,
    )


def patch_config_bin(cfg_bin: bytes, desired: SpeakerConfig) -> Tuple[bytes, list]:
    """Patch CONFIG.BIN strictly in-place. Returns (new_cfg_bin, list_of_change_descriptions)."""
    table = _parse_table(cfg_bin)
    orig = parse_speaker_config(cfg_bin)
    buf = bytearray(cfg_bin)
    changes = []

    # 1. BT Name
    if orig.id_bt_name is not None:
        clean_name = desired.bt_name.strip()
        if not clean_name:
            raise ValueError("Bluetooth name cannot be empty.")
        try:
            raw_ascii = clean_name.encode("ascii")
        except UnicodeEncodeError as exc:
            raise ValueError("Bluetooth name must use ASCII characters (A-Z, 0-9, spaces, - _ .).") from exc
        off, ln = table[orig.id_bt_name]
        if len(raw_ascii) > ln - 1:
            raise ValueError(f"Bluetooth name too long (max {ln - 1} ASCII chars).")
        if clean_name != orig.bt_name:
            buf[off : off + ln] = raw_ascii + b"\x00" * (ln - len(raw_ascii))
            changes.append(f"BT Name: '{orig.bt_name}' -> '{clean_name}'")

    def _set_i16(idx: Optional[int], old_val: int, new_val: int, lo: int, hi: int, label: str):
        if idx is None or new_val == old_val:
            return
        if not (lo <= new_val <= hi):
            raise ValueError(f"{label} out of range ({lo}..{hi}): {new_val}")
        off, _ = table[idx]
        struct.pack_into("<h", buf, off, int(new_val))
        changes.append(f"{label}: {old_val} -> {new_val}")

    _set_i16(orig.id_idle_timer, orig.idle_poweroff_min, desired.idle_poweroff_min, 1, 120, "Idle Auto-Off (min)")
    _set_i16(orig.id_waitpair_timer, orig.bt_waitpair_min, desired.bt_waitpair_min, 1, 120, "Wait-Pair Auto-Off (min)")
    _set_i16(orig.id_def_vol, orig.default_volume, desired.default_volume, 0, 31, "Default Volume")
    _set_i16(orig.id_reset_vol, int(orig.reset_volume_on_boot), int(desired.reset_volume_on_boot), 0, 1, "Reset Vol on Boot")
    _set_i16(orig.id_min_vol, orig.min_volume_poweron, desired.min_volume_poweron, 0, 31, "Min Boot Volume")
    _set_i16(orig.id_max_vol, orig.max_volume_poweron, desired.max_volume_poweron, 0, 31, "Max Boot Volume")

    # 2. Max-Volume Ceiling Limiter (DAE_DRC_VOL_GRADE_00..31)
    if orig.has_vol_grades and desired.max_volume_ceiling_pct != orig.max_volume_ceiling_pct:
        stock_grades = _parse_vol_grades(cfg_bin, table)
        assert stock_grades is not None
        new_grades = _remap_vol_grades(stock_grades, desired.max_volume_ceiling_pct)
        for grade in range(VOL_GRADE_COUNT):
            cid = VOL_GRADE_ID_MAX + (31 - grade)
            off, _ = table[cid]
            drc, pa = new_grades[grade]
            struct.pack_into("<hh", buf, off + 4, drc, pa)
        top_drc, top_pa = new_grades[31]
        changes.append(
            f"Max Volume Limiter: {orig.max_volume_ceiling_pct}% -> {desired.max_volume_ceiling_pct}% "
            f"(top {top_drc / 10:.1f}/{top_pa / 10:.1f} dB)"
        )

    # 3. DSP Parametric EQ (gain-only updates of verified active peaking/shelving bands)
    for group, orig_bands in orig.eq_bands.items():
        want_bands = desired.eq_bands.get(group, {})
        group_diffs = []
        for cid, ob in sorted(orig_bands.items(), key=lambda kv: kv[1].cutoff_hz):
            wb = want_bands.get(cid)
            if wb is None:
                continue
            new_gain = int(wb.gain_tenths)
            if new_gain == ob.gain_tenths:
                continue
            if not (EQ_GAIN_MIN_TENTHS <= new_gain <= EQ_GAIN_MAX_TENTHS):
                raise ValueError(
                    f"EQ band {cid} ({ob.cutoff_hz} Hz) gain out of range "
                    f"({EQ_GAIN_MIN_TENTHS / 10:.1f}..{EQ_GAIN_MAX_TENTHS / 10:.1f} dB)."
                )
            off, ln = table[cid]
            if ln != EQ_RECORD_LEN:
                raise ValueError(f"EQ band {cid} record size mismatch.")
            # Verify immutable topology fields match stock before touching gain at off+8
            en, tot, cut, qx10, _, ftype = struct.unpack_from("<HHhhhh", cfg_bin, off)
            if (en, tot, cut, qx10, ftype) != (1, 4, ob.cutoff_hz, ob.q_tenths, ob.filter_type):
                raise ValueError(f"EQ band {cid} fingerprint mismatch.")
            struct.pack_into("<h", buf, off + 8, new_gain)
            hz_lbl = f"{ob.cutoff_hz / 1000:.1f}k" if ob.cutoff_hz >= 1000 else f"{ob.cutoff_hz}"
            group_diffs.append(f"{hz_lbl}Hz {new_gain / 10:+.1f}dB")
        if group_diffs:
            changes.append(f"DSP EQ ({EQ_GROUP_LABELS[group]}): " + ", ".join(group_diffs))

    assert len(buf) == len(cfg_bin)
    return bytes(buf), changes


def _find_bt_init_offset(common_drv: bytes) -> Optional[Tuple[int, str]]:
    """Return (offset, 'stock'|'patched') if COMMON.DRV matches exact verified SHA-256."""
    start = 0
    while True:
        pos = common_drv.find(_BT_INIT_ANCHOR, start)
        if pos < 0 or pos + _BT_INIT_LEN > len(common_drv):
            return None
        digest = hashlib.sha256(common_drv[pos : pos + _BT_INIT_LEN]).hexdigest()
        if digest == _BT_INIT_STOCK_SHA256:
            return pos, "stock"
        if digest == _BT_INIT_PATCHED_SHA256:
            return pos, "patched"
        start = pos + 2


def can_patch_bt_name_vram_bypass(common_drv: bytes) -> bool:
    return _find_bt_init_offset(common_drv) is not None


def patch_common_drv_bt_name(common_drv: bytes) -> Tuple[bytes, bool]:
    """Patch verified COMMON.DRV in-place so BT name is always loaded from CONFIG.BIN without touching VRAM MAC."""
    found = _find_bt_init_offset(common_drv)
    if found is None:
        return common_drv, False
    pos, state = found
    if state == "patched":
        return common_drv, True
    buf = bytearray(common_drv)
    assert buf[pos + _BT_SITE1_REL : pos + _BT_SITE1_REL + 2] == _BT_SITE1_ORIG
    assert buf[pos + _BT_SITE2_REL : pos + _BT_SITE2_REL + 12] == _BT_SITE2_ORIG
    buf[pos + _BT_SITE1_REL : pos + _BT_SITE1_REL + 2] = _BT_SITE1_NEW
    buf[pos + _BT_SITE2_REL : pos + _BT_SITE2_REL + 12] = _BT_SITE2_NEW
    assert hashlib.sha256(buf[pos : pos + _BT_INIT_LEN]).hexdigest() == _BT_INIT_PATCHED_SHA256
    assert len(buf) == len(common_drv)
    return bytes(buf), True
