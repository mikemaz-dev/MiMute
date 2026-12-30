"""Voice & sound theme library: bundled themes (credit: alexhr / 4PDA) + hardened ZIP import.

Each theme is a folder containing theme.json and audio clips for any subset of the 36
audible slots. Bundled themes include 4 Russian voice packs and 4 synthesized non-voice
sound palettes (zero numpy dependency, compact MP3 storage).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional
from uuid import uuid4

from core.paths import app_data_dir, bundle_root
from core.voice_slots import (
    VOICE_BY_KEY, VOICE_SLOTS, get_voice_audio, get_voice_mode,
    set_voice_audio, set_voice_mode,
)

_ALLOWED_EXT = {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aiff", ".aif"}
_MAX_ZIP_ENTRIES = 200
_MAX_ZIP_TOTAL = 100 * 1024 * 1024
_MAX_CLIP_BYTES = 25 * 1024 * 1024
_MAX_TOTAL_CLIPS = 80 * 1024 * 1024
_MAX_MANIFEST_BYTES = 256 * 1024
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")

BUILTIN_THEME_IDS = (
    "super_platformer",
    "crystal_cavern",
    "retro_cosmos",
    "sector_17",
    "calm_narrator",
    "bright_announcer",
    "dragonfly_female",
    "loud_orator",
)


@dataclass
class VoiceTheme:
    id: str
    name: str
    name_en: str
    description: str
    description_en: str
    voice: str
    loudness_db: Optional[int]
    builtin: bool
    path: Path
    clips: Dict[int, Path]
    order: int = 100

    def display_name(self, lang: str) -> str:
        return self.name_en if lang == "en" and self.name_en else self.name

    def display_description(self, lang: str) -> str:
        return self.description_en if lang == "en" and self.description_en else self.description


def builtin_themes_dir() -> Path:
    return bundle_root() / "assets" / "voice_themes"


def user_themes_dir() -> Path:
    d = app_data_dir() / "themes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def normalize_saved_theme_audio(path: Optional[Path]) -> Optional[Path]:
    """Re-resolve bundled theme paths across PyInstaller _MEIPASS restarts."""
    if not path:
        return None
    p = Path(path)
    if p.is_file():
        return p
    parts = p.parts
    if "voice_themes" in parts:
        i = len(parts) - 1 - parts[::-1].index("voice_themes")
        rel = parts[i + 1 :]
        if rel:
            candidate = builtin_themes_dir().joinpath(*rel)
            if candidate.is_file():
                return candidate
            # Try .mp3 if an older profile referenced .wav
            alt = candidate.with_suffix(".mp3")
            if alt.is_file():
                return alt
    return None


def load_voice_theme(theme_dir: Path, builtin: bool = False) -> Optional[VoiceTheme]:
    try:
        theme_dir = Path(theme_dir).resolve()
        manifest = json.loads((theme_dir / "theme.json").read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            return None
        name = " ".join(str(manifest.get("name", "")).split())[:60]
        if not name:
            return None
        clips_raw = manifest.get("clips")
        if not isinstance(clips_raw, dict):
            return None
        clips: Dict[int, Path] = {}
        for key, rel in clips_raw.items():
            spec = VOICE_BY_KEY.get(str(key))
            if spec is None or not isinstance(rel, str):
                continue
            rel_norm = rel.replace("\\", "/")
            if rel_norm.startswith("/") or ".." in rel_norm.split("/"):
                continue
            p = (theme_dir / rel_norm).resolve()
            if theme_dir not in p.parents or not p.is_file() or p.suffix.lower() not in _ALLOWED_EXT:
                continue
            clips[spec.slot] = p
        if not clips:
            return None
        loud = manifest.get("loudness_db")
        try:
            loudness = None if loud is None else max(-30, min(-12, int(loud)))
        except (TypeError, ValueError):
            loudness = None
        return VoiceTheme(
            id=str(manifest.get("id") or theme_dir.name),
            name=name,
            name_en=" ".join(str(manifest.get("name_en", "")).split())[:60] or name,
            description=" ".join(str(manifest.get("description", "")).split())[:600],
            description_en=" ".join(str(manifest.get("description_en", "")).split())[:600],
            voice=" ".join(str(manifest.get("voice", "")).split())[:120],
            loudness_db=loudness,
            builtin=builtin,
            path=theme_dir,
            clips=clips,
            order=int(manifest.get("order", 1000 if not builtin else 100)),
        )
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None


def list_voice_themes() -> List[VoiceTheme]:
    found: List[VoiceTheme] = []
    b = builtin_themes_dir()
    if b.is_dir():
        for d in b.iterdir():
            if d.is_dir():
                t = load_voice_theme(d, builtin=True)
                if t is not None:
                    found.append(t)
    b_order = {tid: i for i, tid in enumerate(BUILTIN_THEME_IDS)}
    found.sort(key=lambda t: (b_order.get(t.id, 50), t.id))

    try:
        u = user_themes_dir()
        users: List[VoiceTheme] = []
        for d in u.iterdir():
            if d.is_dir() and not d.name.startswith("."):
                t = load_voice_theme(d, builtin=False)
                if t is not None:
                    users.append(t)
        users.sort(key=lambda t: t.name.lower())
        found.extend(users)
    except OSError:
        pass
    return found


def apply_voice_theme(sound, theme: VoiceTheme) -> int:
    for slot, path in theme.clips.items():
        set_voice_audio(sound, slot, path)
        set_voice_mode(sound, slot, "custom")
    if theme.loudness_db is not None:
        sound.poweron_db = max(-30, min(-12, int(theme.loudness_db)))
    sound.active_theme_id = theme.id
    return len(theme.clips)


def detect_active_theme_id(sound, themes: Optional[List[VoiceTheme]] = None) -> Optional[str]:
    if themes is None:
        themes = list_voice_themes()
    for t in themes:
        if all(
            get_voice_mode(sound, slot) == "custom"
            and get_voice_audio(sound, slot) is not None
            and Path(get_voice_audio(sound, slot)).resolve() == path.resolve()
            for slot, path in t.clips.items()
        ):
            return t.id
    return None


def detach_voice_theme(sound, theme: VoiceTheme) -> int:
    changed = 0
    for slot, path in theme.clips.items():
        current = get_voice_audio(sound, slot)
        if current is not None and Path(current).resolve() == path.resolve() and get_voice_mode(sound, slot) == "custom":
            set_voice_mode(sound, slot, "silent")
            if slot not in (39, 41, 5, 35):
                sound.voice_audio.pop(slot, None)
            changed += 1
    if getattr(sound, "active_theme_id", None) == theme.id:
        sound.active_theme_id = None
    return changed


def _clean_text(value, limit: int = 600) -> str:
    if value is None:
        return ""
    return " ".join(str(value).replace("\x00", "").split())[:limit]


def import_voice_theme_zip(zip_path: Path) -> VoiceTheme:
    """Safely validate & import a voice theme ZIP into app_data_dir()/themes."""
    zip_path = Path(zip_path)
    if not zip_path.is_file() or zip_path.stat().st_size > _MAX_ZIP_TOTAL:
        raise ValueError("Theme ZIP is missing or larger than 100 MB.")
    tmp_dir: Optional[Path] = None
    try:
        try:
            zf = zipfile.ZipFile(zip_path, "r")
        except zipfile.BadZipFile as exc:
            raise ValueError("This is not a valid ZIP archive.") from exc
        with zf:
            infos = [i for i in zf.infolist() if not i.is_dir()]
            if not (1 <= len(infos) <= _MAX_ZIP_ENTRIES):
                raise ValueError(f"Theme ZIP must contain 1..{_MAX_ZIP_ENTRIES} files.")
            if sum(max(0, i.file_size) for i in infos) > _MAX_ZIP_TOTAL:
                raise ValueError("Theme ZIP exceeds 100 MB uncompressed limit.")

            by_norm: Dict[str, zipfile.ZipInfo] = {}
            for info in infos:
                norm = info.filename.replace("\\", "/").lstrip("./")
                if norm:
                    by_norm[norm] = info

            candidates = [n for n in by_norm if n == "theme.json" or re.fullmatch(r"[^/]+/theme\.json", n)]
            if not candidates:
                raise ValueError("theme.json was not found at the ZIP root.")
            manifest_name = min(candidates, key=len)
            base = manifest_name[: -len("theme.json")]
            mi = by_norm[manifest_name]
            if mi.file_size > _MAX_MANIFEST_BYTES or mi.flag_bits & 0x1:
                raise ValueError("theme.json is too large or encrypted.")
            try:
                manifest = json.loads(zf.read(mi).decode("utf-8-sig"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("theme.json is not valid UTF-8 JSON.") from exc
            if not isinstance(manifest, dict) or int(manifest.get("schema", 1)) != 1:
                raise ValueError("Unsupported theme manifest (expected schema: 1).")
            name = _clean_text(manifest.get("name"), 60)
            if not name:
                raise ValueError("Theme manifest has no name.")
            raw_clips = manifest.get("clips")
            if not isinstance(raw_clips, dict) or not raw_clips:
                raise ValueError("Theme manifest has no clips.")

            chosen = []
            total = 0
            for key, rel in raw_clips.items():
                if str(key) not in VOICE_BY_KEY or not isinstance(rel, str):
                    raise ValueError(f"Unknown voice element in theme: {key!r}.")
                rel_norm = rel.replace("\\", "/")
                if rel_norm.startswith("/") or ".." in rel_norm.split("/") or not rel_norm:
                    raise ValueError(f"Unsafe clip path for {key!r}.")
                info = by_norm.get(base + rel_norm)
                if info is None or info.flag_bits & 0x1:
                    raise ValueError(f"Clip file is missing or encrypted: {rel_norm}")
                ext = Path(rel_norm).suffix.lower()
                if ext not in _ALLOWED_EXT:
                    raise ValueError(f"Unsupported audio type for {key!r}: {ext or 'no extension'}.")
                if info.file_size > _MAX_CLIP_BYTES:
                    raise ValueError(f"Clip {rel_norm} exceeds 25 MB limit.")
                total += info.file_size
                chosen.append((key, rel_norm, ext, info))
            if total > _MAX_TOTAL_CLIPS:
                raise ValueError("Theme clips exceed 80 MB in total.")

            raw_id = str(manifest.get("id") or zip_path.stem).lower()
            slug = re.sub(r"[^a-z0-9_-]+", "_", raw_id).strip("_-")[:28]
            if not slug:
                slug = hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]
            if not slug.startswith("user_"):
                slug = "user_" + slug
            if not _ID_RE.match(slug):
                slug = "user_" + hashlib.sha1(raw_id.encode("utf-8")).hexdigest()[:10]

            root = user_themes_dir()
            tmp_dir = root / f".import-{uuid4().hex[:10]}"
            (tmp_dir / "clips").mkdir(parents=True)
            installed = {}
            for key, rel_norm, ext, info in chosen:
                slot = VOICE_BY_KEY[key].slot
                out_name = f"{slot:03d}_{key}{ext}"
                written = 0
                with zf.open(info, "r") as src, open(tmp_dir / "clips" / out_name, "wb") as dst:
                    while True:
                        chunk = src.read(65536)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > _MAX_CLIP_BYTES:
                            raise ValueError(f"Clip {rel_norm} expands beyond 25 MB limit.")
                        dst.write(chunk)
                if written == 0:
                    raise ValueError(f"Clip {rel_norm} is empty.")
                installed[key] = f"clips/{out_name}"

            loud = manifest.get("loudness_db")
            try:
                loudness = None if loud is None else max(-30, min(-12, int(loud)))
            except (TypeError, ValueError):
                loudness = None
            saved_manifest = {
                "schema": 1,
                "id": slug,
                "name": name,
                "name_en": _clean_text(manifest.get("name_en"), 60) or name,
                "description": _clean_text(manifest.get("description")),
                "description_en": _clean_text(manifest.get("description_en")),
                "voice": _clean_text(manifest.get("voice"), 120),
                "loudness_db": loudness,
                "clips": installed,
            }
            (tmp_dir / "theme.json").write_text(
                json.dumps(saved_manifest, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            target = root / slug
            if target.exists():
                shutil.rmtree(target)
            os.replace(tmp_dir, target)
            tmp_dir = None

        theme = load_voice_theme(root / slug, builtin=False)
        if theme is None:
            raise ValueError("Imported theme failed validation.")
        return theme
    finally:
        if tmp_dir is not None and tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)


def delete_user_theme(theme_id: str) -> bool:
    if not theme_id.startswith("user_") or not _ID_RE.match(theme_id):
        return False
    root = user_themes_dir().resolve()
    target = (root / theme_id).resolve()
    if target.parent != root or not target.is_dir():
        return False
    shutil.rmtree(target)
    return True
