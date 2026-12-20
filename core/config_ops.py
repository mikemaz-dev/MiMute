"""Safe, fingerprint-verified reader/patcher for Xiaomi MDZ-36-DB CONFIG.BIN ("cfgUTF8").

All modifications are STRICTLY IN-PLACE (CONFIG.BIN stays the exact same 8,896-byte length),
so zero other firmware files or boot records move.
"""
import hashlib
import struct
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

# Exact clean-room fingerprint of init_btengine_vram_info() (284 B) in MDZ-36-DB v0.34 COMMON.DRV.
# Patch makes boot load BTSTACK_DEVICE_NAME (ID 145) from CONFIG.BIN into RAM while preserving
# the factory MAC in VRAM and skipping sys_vm_write when VRAM is already valid (zero VRAM writes,
# 100% reversible on stock restore).
_BT_INIT_ANCHOR = bytes.fromhex("f6644db3016d409b05d54a6e006d40ea")
_BT_INIT_LEN = 284
_BT_INIT_STOCK_SHA256 = "950167f6dc56dae133422a507d6596f098ad6c3cc17b9f72558929773118ddd2"
_BT_INIT_PATCHED_SHA256 = "6a046b216b9bd540817ff6745308834432ecff4ab3146274684364a781dd5415"
_BT_SITE1_REL = 0x22   # bteqz +0x79 (return) -> bteqz +0x21 (load names from CONFIG.BIN)
_BT_SITE1_ORIG = bytes.fromhex("7960")
_BT_SITE1_NEW = bytes.fromhex("2160")
_BT_SITE2_REL = 0xF2   # debug printf -> lw $v0, 0x14($sp); bnez $v0, return; 4x nop
_BT_SITE2_ORIG = bytes.fromhex("14b7b167409f090c40ea084d")
_BT_SITE2_NEW = bytes.fromhex("0592102a0065006500650065")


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
    # Verified entry IDs discovered in this specific CONFIG.BIN
    id_bt_name: Optional[int] = None
    id_idle_timer: Optional[int] = None
    id_waitpair_timer: Optional[int] = None
    id_def_vol: Optional[int] = None
    id_reset_vol: Optional[int] = None
    id_min_vol: Optional[int] = None
    id_max_vol: Optional[int] = None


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


def parse_speaker_config(cfg_bin: bytes) -> SpeakerConfig:
    """Discover and read speaker parameters using strict range-tuple fingerprints."""
    table = _parse_table(cfg_bin)

    # 1. BTSTACK_DEVICE_NAME (ID 145 on ATS2819, or search for 'Mi Portable' / string @ 145)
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

    # 2. Idle & BT waitpair timers: consecutive pair with exact (val, 1, 120, 1) fingerprint around 40..46
    id_idle = id_wait = None
    idle_min = wait_min = 9
    for idx in range(38, 48):
        q1 = _read_i16_quad(cfg_bin, table, idx)
        q2 = _read_i16_quad(cfg_bin, table, idx + 1)
        if q1 and q2 and q1[1:] == (1, 120, 1) and q2[1:] == (1, 120, 1):
            id_idle, id_wait = idx, idx + 1
            idle_min, wait_min = q1[0], q2[0]
            break

    # 3. Volume block around 64..74:
    #    [k]   = (val, 0, 31, 1)  DEFAULT_MAIN_VOLUME
    #    [k+1] = (val, 0, 15, 1)  DEFAULT_CALL_VOLUME
    #    [k+2] = (val, 2,  0, 1)  VOLUME_RESET_POWERON
    #    [k+3] = (val, 0, 31, 1)  MIN_VOLUME_POWERON
    #    [k+4] = (val, 0, 31, 1)  MAX_VOLUME_POWERON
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

    return SpeakerConfig(
        bt_name=bt_name,
        bt_name_max_len=bt_max,
        idle_poweroff_min=idle_min,
        bt_waitpair_min=wait_min,
        default_volume=def_vol,
        reset_volume_on_boot=rst_vol,
        min_volume_poweron=min_vol,
        max_volume_poweron=max_vol,
        id_bt_name=id_bt,
        id_idle_timer=id_idle,
        id_waitpair_timer=id_wait,
        id_def_vol=id_def,
        id_reset_vol=id_rst,
        id_min_vol=id_min,
        id_max_vol=id_max,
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

    # Helper for i16 default value at entry[0]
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
    """Patch verified COMMON.DRV in-place so BT name is always loaded from CONFIG.BIN without touching VRAM MAC.

    Returns (new_common_drv_bytes, applied_or_already_present).
    """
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
