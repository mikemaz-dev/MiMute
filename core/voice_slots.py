"""Per-slot voice & prompt map for Xiaomi MDZ-36-DB TTS_RC.LIB (36 audible slots + donor slot 97).

Slot mapping follows Actions L1 (odd) indexing: slot = 2 * pid + 1.
Slot 97 (PID 48) is factory silence and is strictly preserved as the silence donor.
Architecture adapted with credit to alexhr (4PDA), extended with 'quieter' stock re-encoding.
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Tuple

SILENCE_SLOT = 97                            # PID 48 (stock silent donor - never exposed)
SLOTS_DIGITS = tuple(range(45, 64, 2))       # PIDs 22..31: spoken digits 0..9
SLOTS_PURE_BEEPS = (87, 89, 95)              # PIDs 43, 44, 47
SLOTS_BATTERY_PCT = (99, 101, 103, 105, 107, 109, 111, 113, 115, 117, 119)  # PIDs 49..59
SLOTS_TWS = (83, 85)                         # PIDs 41..42 (Left / Right)
SLOTS_EQ_NAMES = (91, 93)                    # PIDs 45..46 (Normal / Deep Bass)

LEGACY_SLOTS = {39: "power_on", 41: "poweroff", 5: "bt_conn", 35: "batt_low"}
NONLEGACY_SLOTS = (
    3, 77, 83, 85, 91, 93, 99,
    101, 103, 105, 107, 109, 111, 113, 115, 117, 119, 121, 123,
    45, 47, 49, 51, 53, 55, 57, 59, 61, 63,
    87, 89, 95,
)

# Modes available in per-slot editor rows:
# - silent: replaced with 4-frame silence donor
# - quieter: factory clip from backup decoded & re-encoded quieter at user dB
# - soft: built-in quiet non-voice chime/tap scaled to user dB
# - stock: factory clip copied verbatim
# - custom: user-picked file or voice theme clip encoded at user dB
VOICE_ROW_MODES = ("silent", "quieter", "soft", "stock", "custom")
SOFT_GENERIC_PRESET = "bt_tap_soft.mp3"
SOFT_GENERIC_WAV = "bt_tap_soft.wav"


@dataclass(frozen=True)
class VoiceSlot:
    slot: int
    pid: int
    key: str
    group: str
    log_label: str


VOICE_GROUPS: Tuple[Tuple[str, str, str], ...] = (
    ("events", "Основные события", "Main events"),
    ("bt", "Bluetooth и TWS", "Bluetooth & TWS"),
    ("eq", "Режимы эквалайзера", "Equalizer mode prompts"),
    ("battery", "Батарея и температура", "Battery & temperature"),
    ("digits", "Цифры версии", "Version digits"),
    ("signals", "Системные сигналы", "System signals"),
)

_VOICE_DEFS = (
    # slot, pid, key, group, log label, RU, EN
    (39, 19, "power_on", "events", "Power On", "Power On - включение", "Power On - startup"),
    (41, 20, "power_off", "events", "Power Off", "Power Off - выключение", "Power Off - shutdown"),
    (5, 2, "bt_connected", "events", "BT Connected", "Bluetooth Connected - подключение", "Bluetooth Connected"),
    (35, 17, "battery_low", "events", "Battery Low", "Battery Low - низкий заряд", "Battery Low"),
    (3, 1, "bt_pairing", "bt", "Bluetooth Pairing", "Bluetooth Pairing - поиск пары", "Bluetooth Pairing"),
    (77, 38, "searching", "bt", "Searching", "Searching - поиск подключения", "Searching for connection"),
    (83, 41, "tws_left", "bt", "TWS Left", "TWS Left - левая колонка", "TWS Left - left channel"),
    (85, 42, "tws_right", "bt", "TWS Right", "TWS Right - правая колонка", "TWS Right - right channel"),
    (91, 45, "eq_normal", "eq", "EQ Normal", "EQ Normal - обычный режим", "EQ Normal - regular mode"),
    (93, 46, "eq_deep_bass", "eq", "EQ Deep Bass", "EQ Deep Bass - глубокий бас", "EQ Deep Bass"),
    (99, 49, "battery_is", "battery", "Battery power is", "Battery power is... («заряд...»)", "Battery power is..."),
    (101, 50, "pct10", "battery", "Battery 10%", "Заряд 10%", "Battery 10%"),
    (103, 51, "pct20", "battery", "Battery 20%", "Заряд 20%", "Battery 20%"),
    (105, 52, "pct30", "battery", "Battery 30%", "Заряд 30%", "Battery 30%"),
    (107, 53, "pct40", "battery", "Battery 40%", "Заряд 40%", "Battery 40%"),
    (109, 54, "pct50", "battery", "Battery 50%", "Заряд 50%", "Battery 50%"),
    (111, 55, "pct60", "battery", "Battery 60%", "Заряд 60%", "Battery 60%"),
    (113, 56, "pct70", "battery", "Battery 70%", "Заряд 70%", "Battery 70%"),
    (115, 57, "pct80", "battery", "Battery 80%", "Заряд 80%", "Battery 80%"),
    (117, 58, "pct90", "battery", "Battery 90%", "Заряд 90%", "Battery 90%"),
    (119, 59, "pct100", "battery", "Battery 100%", "Заряд 100%", "Battery 100%"),
    (121, 60, "temp_high", "battery", "Temperature high", "Температура: высокая", "Temperature: high"),
    (123, 61, "temp_low", "battery", "Temperature low", "Температура: низкая", "Temperature: low"),
    (45, 22, "digit_0", "digits", "Digit 0", "Цифра 0", "Digit 0"),
    (47, 23, "digit_1", "digits", "Digit 1", "Цифра 1", "Digit 1"),
    (49, 24, "digit_2", "digits", "Digit 2", "Цифра 2", "Digit 2"),
    (51, 25, "digit_3", "digits", "Digit 3", "Цифра 3", "Digit 3"),
    (53, 26, "digit_4", "digits", "Digit 4", "Цифра 4", "Digit 4"),
    (55, 27, "digit_5", "digits", "Digit 5", "Цифра 5", "Digit 5"),
    (57, 28, "digit_6", "digits", "Digit 6", "Цифра 6", "Digit 6"),
    (59, 29, "digit_7", "digits", "Digit 7", "Цифра 7", "Digit 7"),
    (61, 30, "digit_8", "digits", "Digit 8", "Цифра 8", "Digit 8"),
    (63, 31, "digit_9", "digits", "Digit 9", "Цифра 9", "Digit 9"),
    (87, 43, "beep_a", "signals", "Signal A (PID 43)", "Системный сигнал A (ID 43)", "System signal A (ID 43)"),
    (89, 44, "beep_b", "signals", "Signal B (PID 44)", "Системный сигнал B (ID 44)", "System signal B (ID 44)"),
    (95, 47, "chime_melody", "signals", "System melody (PID 47)", "Системная мелодия (ID 47)", "System melody (ID 47)"),
)

VOICE_SLOTS: Tuple[VoiceSlot, ...] = tuple(VoiceSlot(r[0], r[1], r[2], r[3], r[4]) for r in _VOICE_DEFS)
VOICE_BY_SLOT: Dict[int, VoiceSlot] = {v.slot: v for v in VOICE_SLOTS}
VOICE_BY_KEY: Dict[str, VoiceSlot] = {v.key: v for v in VOICE_SLOTS}
VOICE_LABELS: Dict[str, Dict[str, str]] = {
    "ru": {r[2]: r[5] for r in _VOICE_DEFS},
    "en": {r[2]: r[6] for r in _VOICE_DEFS},
}

assert len(VOICE_SLOTS) == 36
assert set(NONLEGACY_SLOTS) == {v.slot for v in VOICE_SLOTS if v.slot not in LEGACY_SLOTS}


def allowed_modes(slot: int) -> Tuple[str, ...]:
    if slot not in VOICE_BY_SLOT:
        raise KeyError(slot)
    return VOICE_ROW_MODES


def get_voice_mode(sound, slot: int) -> str:
    """Effective mode for any audible slot (honoring legacy SoundOptions fields)."""
    if slot == 39:
        return str(sound.poweron_preset)
    if slot == 41:
        return str(sound.poweroff_mode)
    if slot == 5:
        return str(sound.bt_conn_mode)
    if slot == 35:
        return str(sound.batt_low_mode)
    vm = getattr(sound, "voice_modes", None) or {}
    if slot in vm:
        return str(vm[slot])
    if slot in SLOTS_DIGITS:
        return "stock" if sound.keep_digits else "silent"
    if slot in SLOTS_PURE_BEEPS:
        return "stock" if sound.keep_beeps else "silent"
    return "silent"


def get_voice_audio(sound, slot: int) -> Optional[Path]:
    if slot == 39:
        return sound.custom_audio
    if slot == 41:
        return sound.poweroff_audio
    if slot == 5:
        return sound.bt_conn_audio
    if slot == 35:
        return sound.batt_low_audio
    va = getattr(sound, "voice_audio", None) or {}
    return va.get(slot)


def materialize_voice_modes(sound) -> None:
    if not hasattr(sound, "voice_modes") or sound.voice_modes is None:
        sound.voice_modes = {}
    if not hasattr(sound, "voice_audio") or sound.voice_audio is None:
        sound.voice_audio = {}
    for slot in NONLEGACY_SLOTS:
        if slot not in sound.voice_modes:
            sound.voice_modes[slot] = get_voice_mode(sound, slot)


def sync_legacy_flags(sound) -> None:
    materialize_voice_modes(sound)
    sound.keep_digits = all(sound.voice_modes.get(s) == "stock" for s in SLOTS_DIGITS)
    sound.keep_beeps = all(sound.voice_modes.get(s) == "stock" for s in SLOTS_PURE_BEEPS)


def set_voice_mode(sound, slot: int, mode: str) -> None:
    if slot not in VOICE_BY_SLOT:
        raise KeyError(slot)
    valid = set(VOICE_ROW_MODES) | ({"soft_jbl", "warm_drop"} if slot == 39 else set())
    if mode not in valid:
        raise ValueError(f"Unsupported mode {mode!r} for voice slot {slot}.")
    if slot == 39:
        sound.poweron_preset = mode
        return
    if slot == 41:
        sound.poweroff_mode = mode
        return
    if slot == 5:
        sound.bt_conn_mode = mode
        return
    if slot == 35:
        sound.batt_low_mode = mode
        return
    materialize_voice_modes(sound)
    sound.voice_modes[slot] = mode
    sync_legacy_flags(sound)


def set_voice_audio(sound, slot: int, path: Path) -> None:
    path = Path(path)
    if slot == 39:
        sound.custom_audio = path
    elif slot == 41:
        sound.poweroff_audio = path
    elif slot == 5:
        sound.bt_conn_audio = path
    elif slot == 35:
        sound.batt_low_audio = path
    else:
        materialize_voice_modes(sound)
        sound.voice_audio[slot] = path


def set_digit_beep_flags(sound, keep_digits: Optional[bool], keep_beeps: Optional[bool]) -> None:
    materialize_voice_modes(sound)
    if keep_digits is not None:
        sound.keep_digits = bool(keep_digits)
        for slot in SLOTS_DIGITS:
            sound.voice_modes[slot] = "stock" if sound.keep_digits else "silent"
    if keep_beeps is not None:
        sound.keep_beeps = bool(keep_beeps)
        for slot in SLOTS_PURE_BEEPS:
            sound.voice_modes[slot] = "stock" if sound.keep_beeps else "silent"
    sync_legacy_flags(sound)


def set_battery_pct_quieter(sound, enabled: bool) -> None:
    """Quick helper: set all 'Battery power is 10%..100%' slots to 'quieter' or 'silent'."""
    materialize_voice_modes(sound)
    mode = "quieter" if enabled else "silent"
    for slot in SLOTS_BATTERY_PCT:
        sound.voice_modes[slot] = mode


def is_battery_pct_quieter(sound) -> bool:
    return all(get_voice_mode(sound, s) == "quieter" for s in SLOTS_BATTERY_PCT)


def set_tws_and_eq_mode(sound, mode: str) -> None:
    """Quick helper: set TWS Left/Right and EQ Normal/Deep Bass prompts."""
    materialize_voice_modes(sound)
    for slot in SLOTS_TWS + SLOTS_EQ_NAMES:
        sound.voice_modes[slot] = mode
