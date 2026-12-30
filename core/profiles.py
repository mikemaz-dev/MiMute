"""Persistent user settings & named profiles (stored as JSON in app_data_dir).

Profiles store ONLY sound & CONFIG.BIN preferences (never raw firmware images),
so each speaker is always patched on top of its own verified stock backup.
Backwards-compatible with schema 1 (v1.1.x) profiles.
"""
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from core.config_ops import (
    EQ_GAIN_MAX_TENTHS, EQ_GAIN_MIN_TENTHS, SpeakerConfig, VOL_CEILING_CHOICES,
)
from core.firmware_ops import SoundOptions
from core.paths import app_data_dir
from core.voice_slots import NONLEGACY_SLOTS, VOICE_ROW_MODES, sync_legacy_flags
from core.voice_themes import normalize_saved_theme_audio

_SAFE_NAME = re.compile(r"[^a-zA-Z0-9а-яА-ЯёЁ _-]+")


def profiles_dir() -> Path:
    d = app_data_dir() / "profiles"
    d.mkdir(parents=True, exist_ok=True)
    return d


def last_state_path() -> Path:
    return app_data_dir() / "last_state.json"


def _path_str(p: Optional[Path]) -> Optional[str]:
    return str(p) if p else None


def _opt_path(v) -> Optional[Path]:
    if not v:
        return None
    return normalize_saved_theme_audio(Path(v))


def serialize_state(sound: SoundOptions, cfg: Optional[SpeakerConfig]) -> dict:
    voice_modes_out = {str(k): str(v) for k, v in (sound.voice_modes or {}).items() if int(k) in NONLEGACY_SLOTS}
    voice_audio_out = {
        str(k): str(v)
        for k, v in (sound.voice_audio or {}).items()
        if int(k) in NONLEGACY_SLOTS and v is not None
    }
    data: Dict[str, object] = {
        "schema": 2,
        "sound": {
            "poweron_preset": sound.poweron_preset,
            "poweron_db": int(sound.poweron_db),
            "custom_audio": _path_str(sound.custom_audio),
            "poweroff_mode": sound.poweroff_mode,
            "poweroff_audio": _path_str(sound.poweroff_audio),
            "bt_conn_mode": sound.bt_conn_mode,
            "bt_conn_audio": _path_str(sound.bt_conn_audio),
            "batt_low_mode": sound.batt_low_mode,
            "batt_low_audio": _path_str(sound.batt_low_audio),
            "keep_digits": bool(sound.keep_digits),
            "keep_beeps": bool(sound.keep_beeps),
            "voice_modes": voice_modes_out,
            "voice_audio": voice_audio_out,
            "active_theme_id": sound.active_theme_id,
        },
    }
    if cfg is not None:
        eq_gains: Dict[str, Dict[str, int]] = {}
        for group, bands in (cfg.eq_bands or {}).items():
            eq_gains[group] = {str(cid): int(b.gain_tenths) for cid, b in bands.items()}
        data["config"] = {
            "bt_name": cfg.bt_name,
            "idle_poweroff_min": int(cfg.idle_poweroff_min),
            "bt_waitpair_min": int(cfg.bt_waitpair_min),
            "default_volume": int(cfg.default_volume),
            "reset_volume_on_boot": bool(cfg.reset_volume_on_boot),
            "min_volume_poweron": int(cfg.min_volume_poweron),
            "max_volume_poweron": int(cfg.max_volume_poweron),
            "max_volume_ceiling_pct": int(cfg.max_volume_ceiling_pct),
            "eq_gains": eq_gains,
        }
    return data


def apply_state_dict(
    data: dict,
    base_cfg: Optional[SpeakerConfig],
) -> Tuple[SoundOptions, Optional[SpeakerConfig]]:
    sd = data.get("sound") or {}
    voice_modes: Dict[int, str] = {}
    raw_vm = sd.get("voice_modes")
    if isinstance(raw_vm, dict):
        for k, v in raw_vm.items():
            try:
                slot = int(k)
            except (TypeError, ValueError):
                continue
            if slot in NONLEGACY_SLOTS and str(v) in VOICE_ROW_MODES:
                voice_modes[slot] = str(v)

    voice_audio: Dict[int, Path] = {}
    raw_va = sd.get("voice_audio")
    if isinstance(raw_va, dict):
        for k, v in raw_va.items():
            try:
                slot = int(k)
            except (TypeError, ValueError):
                continue
            if slot in NONLEGACY_SLOTS:
                p = _opt_path(v)
                if p is not None:
                    voice_audio[slot] = p

    # Fall back to silent for any custom slot whose audio file is gone
    for slot, mode in list(voice_modes.items()):
        if mode == "custom" and slot not in voice_audio:
            voice_modes[slot] = "silent"

    sound = SoundOptions(
        poweron_preset=str(sd.get("poweron_preset", "soft_jbl")),
        poweron_db=max(-30, min(-12, int(sd.get("poweron_db", -21)))),
        custom_audio=_opt_path(sd.get("custom_audio")),
        poweroff_mode=str(sd.get("poweroff_mode", "silent")),
        poweroff_audio=_opt_path(sd.get("poweroff_audio")),
        bt_conn_mode=str(sd.get("bt_conn_mode", "silent")),
        bt_conn_audio=_opt_path(sd.get("bt_conn_audio")),
        batt_low_mode=str(sd.get("batt_low_mode", "silent")),
        batt_low_audio=_opt_path(sd.get("batt_low_audio")),
        keep_digits=bool(sd.get("keep_digits", False)),
        keep_beeps=bool(sd.get("keep_beeps", False)),
        voice_modes=voice_modes,
        voice_audio=voice_audio,
        active_theme_id=str(sd["active_theme_id"]) if sd.get("active_theme_id") else None,
    )
    if sound.poweron_preset == "custom" and sound.custom_audio is None:
        sound.poweron_preset = "soft_jbl"
    if sound.poweroff_mode == "custom" and sound.poweroff_audio is None:
        sound.poweroff_mode = "silent"
    if sound.bt_conn_mode == "custom" and sound.bt_conn_audio is None:
        sound.bt_conn_mode = "silent"
    if sound.batt_low_mode == "custom" and sound.batt_low_audio is None:
        sound.batt_low_mode = "silent"
    if voice_modes:
        sync_legacy_flags(sound)

    cfg_out = base_cfg
    cd = data.get("config")
    if base_cfg is not None and isinstance(cd, dict):
        if isinstance(cd.get("bt_name"), str) and cd["bt_name"].strip():
            base_cfg.bt_name = cd["bt_name"][: base_cfg.bt_name_max_len]
        if "idle_poweroff_min" in cd:
            base_cfg.idle_poweroff_min = max(1, min(120, int(cd["idle_poweroff_min"])))
        if "bt_waitpair_min" in cd:
            base_cfg.bt_waitpair_min = max(1, min(120, int(cd["bt_waitpair_min"])))
        if "default_volume" in cd:
            base_cfg.default_volume = max(0, min(31, int(cd["default_volume"])))
        if "reset_volume_on_boot" in cd:
            base_cfg.reset_volume_on_boot = bool(cd["reset_volume_on_boot"])
        if "min_volume_poweron" in cd:
            base_cfg.min_volume_poweron = max(0, min(31, int(cd["min_volume_poweron"])))
        if "max_volume_poweron" in cd:
            base_cfg.max_volume_poweron = max(0, min(31, int(cd["max_volume_poweron"])))
        if base_cfg.min_volume_poweron > base_cfg.max_volume_poweron:
            base_cfg.min_volume_poweron = base_cfg.max_volume_poweron
        if "max_volume_ceiling_pct" in cd:
            try:
                pct = int(cd["max_volume_ceiling_pct"])
                if pct in VOL_CEILING_CHOICES:
                    base_cfg.max_volume_ceiling_pct = pct
            except (TypeError, ValueError):
                pass
        raw_eq = cd.get("eq_gains")
        if isinstance(raw_eq, dict):
            for group, gmap in raw_eq.items():
                if group not in base_cfg.eq_bands or not isinstance(gmap, dict):
                    continue
                for cid_s, gval in gmap.items():
                    try:
                        cid = int(cid_s)
                        gv = max(EQ_GAIN_MIN_TENTHS, min(EQ_GAIN_MAX_TENTHS, int(gval)))
                    except (TypeError, ValueError):
                        continue
                    if cid in base_cfg.eq_bands[group]:
                        base_cfg.eq_bands[group][cid].gain_tenths = gv
        cfg_out = base_cfg
    return sound, cfg_out


def save_last_state(sound: SoundOptions, cfg: Optional[SpeakerConfig]):
    try:
        payload = serialize_state(sound, cfg)
        last_state_path().write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def load_last_state_dict() -> Optional[dict]:
    p = last_state_path()
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def list_profiles() -> List[str]:
    return sorted(p.stem for p in profiles_dir().glob("*.json"))


def sanitize_profile_name(name: str) -> str:
    clean = _SAFE_NAME.sub("", name.strip()).strip()
    return clean[:32]


def save_profile(name: str, sound: SoundOptions, cfg: Optional[SpeakerConfig]) -> str:
    clean = sanitize_profile_name(name)
    if not clean:
        raise ValueError("Profile name cannot be empty.")
    payload = serialize_state(sound, cfg)
    (profiles_dir() / f"{clean}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return clean


def load_profile_dict(name: str) -> dict:
    p = profiles_dir() / f"{name}.json"
    if not p.is_file():
        raise FileNotFoundError(f"Profile '{name}' not found.")
    return json.loads(p.read_text(encoding="utf-8"))


def delete_profile(name: str):
    (profiles_dir() / f"{name}.json").unlink(missing_ok=True)
