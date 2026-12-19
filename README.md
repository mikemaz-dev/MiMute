# MiMute

**Quiet firmware & tuning studio for Xiaomi Mi Portable Bluetooth Speaker 16W (`MDZ-36-DB`) over USB-C — no disassembly required.**

> Tested on live hardware: **Xiaomi MDZ-36-DB** (Actions Semiconductor **ATS2819 / US281B**, `MD25D80` 1 MiB Dual-SPI NOR, FW `v0.34`, SDK `2.30`).

---

## Features

- **100% Read-Only 2-Pass Stock Backup** — dumps your unit's full logical firmware (`MBREC`, `BREC`, `LFI`) twice through hardware cache, verifies identical `SHA-256`, and saves it read-only (`0444`). Flashing stays locked until a verified backup exists.
- **Per-Event Sound Matrix & Real-Time Loudness** — replace loud factory speech prompts (*"Power On"*, *"Power Off"*, *"Bluetooth Connected"*, *"Battery Low"*) with a warm soft JBL-style chord, minimal chime, complete silence, or your own Drag & Drop audio (`WAV / MP3 / M4A / AIFF`) with live `-30 dB .. -12 dB` preview.
- **Speaker Settings (`CONFIG.BIN` in-place)** — customize without shifting a single firmware offset:
  - Custom **Bluetooth device name** (up to 26 ASCII characters)
  - **Auto power-off timers** (`1..120 min`, stock is `9 min`) for both idle pause & Bluetooth wait-pair
  - **Startup volume & safety caps** (`0..31`, optional reset-on-boot)
- **Firmware Inspector & 1-Click Audio Extractor** — inspect FW/SDK versions, all 43 LFI file checksums, and decompress all 37 original clips from `TTS_RC.LIB` to MP3 + WAV.
- **Safe Dry-Run + Hardware-Cache Acceptance Verification** — validates `MD25D80` JEDEC ID (`51 40 14`) and `NorFwsc` status `0` before writing, patches `BREC @ 0x0FC0` + eFuse seed (`RAND_SEL=0`), and verifies every written byte through the hardware cache.
- **Zero-Brick Recovery** — the 32 KiB Boot ROM is mask-ROM in silicon; restore your stock backup anytime via ADFU (`10d6:10d6`).
- **Bilingual UI (RU / EN)** — native macOS IOKit USB bridge (zero `sudo`, zero `libusb`) + Windows x64 portable `.exe` (`libusb` bundled).

---

## Download

Grab the latest pre-built release from **[Releases](../../releases)**:

- **macOS (Apple Silicon):** `MiMute-macOS-arm64.dmg` — open DMG and drag **MiMute** to `Applications`.
  > On first launch of an ad-hoc signed open-source app on macOS: right-click `MiMute.app` → **Open**, or run `xattr -cr /Applications/MiMute.app`.
- **Windows (x64):** `MiMute-Windows-x64.exe` — portable single executable (install the WinUSB driver for `10d6:10d6` once using [Zadig](https://zadig.akeo.ie/)).

---

## How to Enter ADFU Mode (`10d6:10d6`)

1. Unplug USB-C and ensure the speaker is **powered OFF**.
2. Hold **Volume Down (`−`)** and plug a **USB-C data cable** directly into your computer.
3. Hold for 3–5 seconds and release. On macOS, click **Allow** when prompted for USB accessory access.
4. MiMute's bottom status dot will turn emerald green (`ADFU Connected`).

> **Tip after flashing:** Unplug USB-C. If the speaker doesn't wake right away, hold **Power for 12 seconds** (PMU hard reset), then turn on normally. If Bluetooth doesn't auto-reconnect (especially after renaming), choose *Forget This Device* on your host and hold the speaker's Bluetooth button for 3 seconds.

---

## Build from Source

### macOS
```bash
make
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt pyinstaller
.venv/bin/python mimute.py

# Optional: build standalone MiMute.app
.venv/bin/pyinstaller --noconfirm MiMute.spec
```

### Windows
```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt pyinstaller libusb-package
.venv\Scripts\python mimute.py

# Optional: build portable MiMute.exe
.venv\Scripts\pyinstaller --noconfirm MiMute.spec
```

---

## Clean-Room & Safety

- Proprietary Actions SDK loaders (`ADFUS.BIN`, `NorHwsc.bin`, `NorFwsc.bin`, `nor_id.bin`) are **never committed** to this repository — MiMute downloads them on demand from the public Actions ATS2819 SDK repository and verifies every file against pinned `SHA-256` digests.
- All built-in startup/event chimes are 100% original MIT-licensed synthesized audio.
- Built on top of community research from [easmith/ats2819-notes](https://github.com/easmith/ats2819-notes) and [mikemaz-dev/xiaomi-mdz36db-firmware](https://github.com/mikemaz-dev/xiaomi-mdz36db-firmware).

## License

MIT License — see [LICENSE](LICENSE).
