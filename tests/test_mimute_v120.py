"""Comprehensive regression test suite for MiMute v1.2.0."""
import copy
import datetime
import io
import json
import os
import re
import struct
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path
from unittest import mock

from core.config_ops import (
    EQ_GAIN_RECOMMENDED_MAX_TENTHS, EQ_GROUP_DEEP_BASS, EQ_GROUP_NORMAL,
    VOL_CEILING_CHOICES, apply_eq_preset, count_eq_changes,
    parse_speaker_config, patch_config_bin,
)
from core.firmware_ops import (
    CFG_NAME, SILENCE_SLOT, SoundOptions, _find_lfi_file, build_patched_image,
    find_existing_backup, inspect_firmware_details, inspect_logical_image,
    render_slot_preview_wav,
)
from core.profiles import apply_state_dict, serialize_state
from core.ui_prefs import UiPrefs, is_winter_season
from core.updater import (
    APP_VERSION, _clean_spawn_env, extract_localized_notes, format_release_notes_html,
)
from core.voice_slots import (
    SLOTS_BATTERY_PCT, SLOTS_EQ_NAMES, SLOTS_TWS, VOICE_BY_SLOT, VOICE_SLOTS,
    get_voice_mode, is_battery_pct_quieter, set_battery_pct_quieter,
    set_digit_beep_flags, set_tws_and_eq_mode, set_voice_mode,
)
from core.voice_themes import (
    BUILTIN_THEME_IDS, apply_voice_theme, delete_user_theme,
    import_voice_theme_zip, list_voice_themes,
)
from ui.i18n import STRINGS

ROOT = Path(__file__).resolve().parent.parent


def _resolve_stock_backup() -> Path:
    env_p = os.environ.get("MIMUTE_TEST_BACKUP", "").strip()
    if env_p:
        return Path(env_p)
    found = find_existing_backup()
    return found.path if found else Path("__no_stock_backup__")


STOCK_BACKUP = _resolve_stock_backup()


def _tiny_wav_bytes() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(struct.pack("<1600h", *([0, 4000, -4000, 0] * 400)))
    return buf.getvalue()


class TestVoiceSlotsAndThemes(unittest.TestCase):
    def test_36_slots_and_silence_donor_protected(self):
        self.assertEqual(len(VOICE_SLOTS), 36)
        self.assertNotIn(SILENCE_SLOT, VOICE_BY_SLOT)
        so = SoundOptions()
        set_battery_pct_quieter(so, True)
        self.assertTrue(is_battery_pct_quieter(so))
        for s in SLOTS_BATTERY_PCT:
            self.assertEqual(get_voice_mode(so, s), "quieter")
        set_tws_and_eq_mode(so, "soft")
        for s in SLOTS_TWS + SLOTS_EQ_NAMES:
            self.assertEqual(get_voice_mode(so, s), "soft")
        set_digit_beep_flags(so, keep_digits=True, keep_beeps=None)
        self.assertTrue(so.keep_digits)
        self.assertFalse(so.keep_beeps)

    def test_builtin_themes_loaded(self):
        themes = [t for t in list_voice_themes() if t.builtin]
        self.assertEqual({t.id for t in themes}, set(BUILTIN_THEME_IDS))
        for t in themes:
            self.assertEqual(len(t.clips), 36, f"Theme {t.id} expected 36 clips")

    def test_zip_import_security_and_lifecycle(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            # 1. Path traversal must be rejected
            bad_zip = td_p / "bad_traversal.zip"
            with zipfile.ZipFile(bad_zip, "w") as zf:
                zf.writestr("theme.json", json.dumps({
                    "schema": 1, "name": "Bad", "clips": {"power_on": "../evil.wav"}
                }))
                zf.writestr("evil.wav", _tiny_wav_bytes())
            with self.assertRaises(ValueError):
                import_voice_theme_zip(bad_zip)

            # 2. Unknown slot key must be rejected
            bad_key = td_p / "bad_key.zip"
            with zipfile.ZipFile(bad_key, "w") as zf:
                zf.writestr("theme.json", json.dumps({
                    "schema": 1, "name": "BadKey", "clips": {"nonexistent_slot": "a.wav"}
                }))
                zf.writestr("a.wav", _tiny_wav_bytes())
            with self.assertRaises(ValueError):
                import_voice_theme_zip(bad_key)

            # 3. Valid ZIP imports & deletes cleanly inside isolated user_themes_dir
            good_zip = td_p / "good.zip"
            with zipfile.ZipFile(good_zip, "w") as zf:
                zf.writestr("my_pack/theme.json", json.dumps({
                    "schema": 1, "id": "test_pack", "name": "Test Pack",
                    "clips": {"power_on": "clips/on.wav"},
                }))
                zf.writestr("my_pack/clips/on.wav", _tiny_wav_bytes())

            iso_themes = td_p / "installed_themes"
            iso_themes.mkdir()
            with mock.patch("core.voice_themes.user_themes_dir", return_value=iso_themes):
                th = import_voice_theme_zip(good_zip)
                self.assertTrue(th.id.startswith("user_"))
                self.assertEqual(len(th.clips), 1)
                self.assertTrue(delete_user_theme(th.id))
                self.assertFalse(delete_user_theme("super_platformer"))


@unittest.skipUnless(STOCK_BACKUP.is_file(), "Reference stock backup not present")
class TestConfigEqLimiterAndBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rep = inspect_firmware_details(STOCK_BACKUP)
        cls.stock_img = STOCK_BACKUP.read_bytes()
        cls.raw_cfg = _find_lfi_file(cls.stock_img, cls.rep.info.lfi_base, CFG_NAME)[2]

    def test_unchanged_config_is_byte_identical(self):
        cfg = copy.deepcopy(self.rep.config)
        patched, changes = patch_config_bin(self.raw_cfg, cfg)
        self.assertEqual(patched, self.raw_cfg)
        self.assertEqual(changes, [])

    def test_eq_presets_and_roundtrip(self):
        cfg = copy.deepcopy(self.rep.config)
        self.assertEqual(len(cfg.eq_bands[EQ_GROUP_NORMAL]), 7)
        self.assertEqual(len(cfg.eq_bands[EQ_GROUP_DEEP_BASS]), 9)
        for preset in ("deeper_bass", "warm", "clear_vocals"):
            apply_eq_preset(self.rep.config, cfg, EQ_GROUP_DEEP_BASS, preset)
            for b in cfg.eq_bands[EQ_GROUP_DEEP_BASS].values():
                self.assertLessEqual(b.gain_tenths, EQ_GAIN_RECOMMENDED_MAX_TENTHS)
        apply_eq_preset(self.rep.config, cfg, EQ_GROUP_DEEP_BASS, "deeper_bass")
        patched, changes = patch_config_bin(self.raw_cfg, cfg)
        self.assertEqual(len(patched), len(self.raw_cfg))
        self.assertTrue(any("DSP EQ (Deep Bass)" in c for c in changes))
        reparsed = parse_speaker_config(patched)
        self.assertEqual(count_eq_changes(self.rep.config, reparsed), count_eq_changes(self.rep.config, cfg))

    def test_volume_ceiling_limiter_roundtrip(self):
        for pct in VOL_CEILING_CHOICES:
            cfg = copy.deepcopy(self.rep.config)
            cfg.max_volume_ceiling_pct = pct
            patched, changes = patch_config_bin(self.raw_cfg, cfg)
            reparsed = parse_speaker_config(patched)
            self.assertEqual(reparsed.max_volume_ceiling_pct, pct)
            if pct == 100:
                self.assertEqual(changes, [])
            else:
                self.assertTrue(any("Max Volume Limiter" in c for c in changes))

    def test_build_quieter_prompts_and_preview_uses_cache_dir(self):
        so = SoundOptions(poweron_preset="soft_jbl", poweron_db=-22)
        set_battery_pct_quieter(so, True)
        set_tws_and_eq_mode(so, "quieter")
        cfg = copy.deepcopy(self.rep.config)
        cfg.max_volume_ceiling_pct = 85
        apply_eq_preset(self.rep.config, cfg, EQ_GROUP_NORMAL, "warm")

        info, summary = build_patched_image(STOCK_BACKUP, so, cfg)
        self.assertTrue(info.is_patched)
        self.assertEqual(info.size, self.rep.info.size)
        self.assertTrue(any("Quieter stock prompts" in s for s in summary))

        pv = render_slot_preview_wav(101, "quieter", -24, backup_path=STOCK_BACKUP)
        self.assertIsNotNone(pv)
        self.assertEqual(pv.parent.name, "cache")

    def test_profile_schema_v2_and_v1_compat(self):
        so = SoundOptions(poweron_preset="soft_jbl", poweron_db=-19)
        set_voice_mode(so, 83, "quieter")
        cfg = copy.deepcopy(self.rep.config)
        cfg.max_volume_ceiling_pct = 80
        apply_eq_preset(self.rep.config, cfg, EQ_GROUP_DEEP_BASS, "deeper_bass")
        data = serialize_state(so, cfg)
        self.assertEqual(data["schema"], 2)
        so2, cfg2 = apply_state_dict(data, copy.deepcopy(self.rep.config))
        self.assertEqual(get_voice_mode(so2, 83), "quieter")
        self.assertEqual(cfg2.max_volume_ceiling_pct, 80)
        self.assertEqual(count_eq_changes(self.rep.config, cfg2), count_eq_changes(self.rep.config, cfg))

        # v1.1.x schema 1 profile still loads cleanly
        v1_data = {
            "schema": 1,
            "sound": {"poweron_preset": "warm_drop", "poweron_db": -25, "keep_beeps": True},
            "config": {"idle_poweroff_min": 45},
        }
        so_v1, cfg_v1 = apply_state_dict(v1_data, copy.deepcopy(self.rep.config))
        self.assertEqual(so_v1.poweron_preset, "warm_drop")
        self.assertEqual(cfg_v1.idle_poweroff_min, 45)
        self.assertEqual(cfg_v1.max_volume_ceiling_pct, 100)


class TestUiPrefsUpdaterAndI18n(unittest.TestCase):
    def test_winter_season_window(self):
        self.assertFalse(is_winter_season(datetime.date(2026, 12, 19)))
        self.assertTrue(is_winter_season(datetime.date(2026, 12, 20)))
        self.assertTrue(is_winter_season(datetime.date(2026, 12, 31)))
        self.assertTrue(is_winter_season(datetime.date(2027, 1, 14)))
        self.assertFalse(is_winter_season(datetime.date(2027, 1, 15)))
        self.assertFalse(UiPrefs(winter_fx=False).effective_winter_fx())
        self.assertTrue(UiPrefs(winter_fx=True).effective_winter_fx())

    def test_version_sync_and_bilingual_release_notes(self):
        self.assertEqual(APP_VERSION, "1.2.0")
        spec_txt = (ROOT / "MiMute.spec").read_text(encoding="utf-8")
        self.assertIn(f'version="{APP_VERSION}"', spec_txt)
        self.assertIn(f'"CFBundleShortVersionString": "{APP_VERSION}"', spec_txt)

        notes = (ROOT / ".github" / "release_notes.md").read_text(encoding="utf-8")
        ru = extract_localized_notes(notes, "ru")
        en = extract_localized_notes(notes, "en")
        self.assertIn("alexhr", ru)
        self.assertIn("alexhr", en)
        self.assertNotIn("What's New", ru)
        self.assertNotIn("Новое", en)
        html_en = format_release_notes_html(notes, "empty", lang="en")
        self.assertIn("DSP", html_en)

        env = _clean_spawn_env()
        self.assertNotIn("_MEIPASS", env)

    def test_i18n_parity_and_placeholders(self):
        ru_k, en_k = set(STRINGS["ru"]), set(STRINGS["en"])
        self.assertEqual(ru_k, en_k)
        ph_re = re.compile(r"\{([a-zA-Z0-9_]+)(?::[^}]+)?\}")
        for k in ru_k:
            self.assertEqual(
                set(ph_re.findall(STRINGS["ru"][k])),
                set(ph_re.findall(STRINGS["en"][k])),
                f"Placeholder mismatch in i18n key {k!r}",
            )


if __name__ == "__main__":
    unittest.main()
