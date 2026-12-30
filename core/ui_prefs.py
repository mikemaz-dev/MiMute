"""Lightweight persistent UI preferences (language, onboarding completion, winter FX toggle)."""
import datetime
import json
from dataclasses import dataclass
from typing import Optional

from core.paths import ui_prefs_path


def is_winter_season(today: Optional[datetime.date] = None) -> bool:
    """Return True during the New Year festive window (Dec 20 - Jan 14)."""
    d = today or datetime.date.today()
    return (d.month == 12 and d.day >= 20) or (d.month == 1 and d.day <= 14)


@dataclass
class UiPrefs:
    lang: str = "ru"
    onboarding_done: bool = False
    winter_fx: Optional[bool] = None   # None = automatic during Dec 20..Jan 14

    def effective_winter_fx(self) -> bool:
        if self.winter_fx is not None:
            return bool(self.winter_fx)
        return is_winter_season()


def load_ui_prefs() -> UiPrefs:
    p = ui_prefs_path()
    if not p.is_file():
        return UiPrefs()
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return UiPrefs()
        lang = raw.get("lang", "ru")
        if lang not in ("ru", "en"):
            lang = "ru"
        ob = bool(raw.get("onboarding_done", False))
        wfx = raw.get("winter_fx", None)
        if wfx is not None:
            wfx = bool(wfx)
        return UiPrefs(lang=lang, onboarding_done=ob, winter_fx=wfx)
    except Exception:
        return UiPrefs()


def save_ui_prefs(prefs: UiPrefs) -> None:
    try:
        payload = {
            "lang": prefs.lang,
            "onboarding_done": bool(prefs.onboarding_done),
            "winter_fx": prefs.winter_fx,
        }
        ui_prefs_path().write_text(json.dumps(payload, indent=2), encoding="utf-8")
    except Exception:
        pass
