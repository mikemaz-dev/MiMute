<div align="center">
  <img src="docs/images/logo.png" alt="MiMute Logo" width="112" height="112" />

  <h1>MiMute</h1>

  <p>
    <strong>Cross-platform firmware &amp; acoustic tuning studio for the Xiaomi Mi Portable Bluetooth Speaker 16W (<code>MDZ-36-DB</code>) over USB-C - zero disassembly, zero soldering, zero brick risk.</strong>
  </p>

  <p>
    <a href="https://github.com/mikemaz-dev/MiMute/releases/latest">
      <img src="https://img.shields.io/github/v/release/mikemaz-dev/MiMute?style=flat-square&color=a855f7&label=release" alt="Latest Release" />
    </a>
    <a href="https://github.com/mikemaz-dev/MiMute/actions/workflows/build.yml">
      <img src="https://img.shields.io/github/actions/workflow/status/mikemaz-dev/MiMute/build.yml?style=flat-square&label=CI%20macOS%20%2B%20Windows" alt="CI Status" />
    </a>
    <img src="https://img.shields.io/badge/macOS-Apple%20Silicon%20(Native%20IOKit)-18181f?style=flat-square&logo=apple" alt="macOS Apple Silicon" />
    <img src="https://img.shields.io/badge/Windows-x64%20Portable-18181f?style=flat-square&logo=windows" alt="Windows x64" />
    <img src="https://img.shields.io/badge/Python-3.12%2B%20%2F%20PySide6%20%2F%20C-6366f1?style=flat-square" alt="Tech Stack" />
    <a href="LICENSE">
      <img src="https://img.shields.io/badge/License-MIT-34d399?style=flat-square" alt="MIT License" />
    </a>
  </p>

  <p>
    <a href="https://mikemaz-dev.github.io/MiMute/"><strong>Website</strong></a> •
    <a href="#screenshots">Screenshots</a> •
    <a href="#features">Features</a> •
    <a href="#engineering--architecture">Architecture</a> •
    <a href="#safety-model">Safety Model</a> •
    <a href="#download--quick-start">Download</a> •
    <a href="#faq">FAQ</a> •
    <a href="#build-from-source">Build</a>
  </p>

  <br />

  <img src="docs/images/overview.png" alt="MiMute v1.2.0 Overview" width="860" />
</div>

---

## Why MiMute Exists

The **Xiaomi Mi Portable Bluetooth Speaker 16W (`MDZ-36-DB`)** has great sound for its price, but ships with notoriously loud, unmutable factory voice prompts (*"POWER ON!"*, *"BLUETOOTH CONNECTED!"*, *"POWER OFF!"*, *"BATTERY LOW!"*) and an aggressive **9-minute auto power-off timer** - with no companion app or official setting to change them.

**MiMute** turns low-level **Actions Semiconductor ATS2819 / US281B** USB ADFU reverse-engineering, MIPS32 SPI-NOR hardware-cache stubs, Actions `v2` TTS audio repacking, and in-place `CONFIG.BIN` binary patching into a clean, safe, bilingual (**RU / EN**) desktop studio for **macOS** and **Windows**.

> **Verified on real hardware:** Xiaomi `MDZ-36-DB`, SoC `ATS2819 / US281B` (`UCOS @Actions`), Flash `MD25D80` (`51 40 14`) & `BY25D80` (`68 40 14`, 1 MiB SPI NOR), Firmware `v0.28`, `v0.34`, `v0.36`, Actions SDK `v2.30`.

---

## Screenshots

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/images/sound.png" alt="36-Slot Sound Studio & Themes" />
      <br />
      <strong>36-Slot Sound Studio, 8 Themes &amp; Live dB Preview</strong>
      <br />
      <sub>Soft JBL chord, minimal drop, quieter stock battery %, 8 built-in voice/sound themes, ZIP pack import, or drag-and-drop WAV/MP3/M4A.</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/images/settings.png" alt="DSP Equalizer, Limiter & Speaker Settings" />
      <br />
      <strong>DSP Equalizer, Volume Limiter &amp; <code>CONFIG.BIN</code></strong>
      <br />
      <sub>Parametric Normal &amp; Deep Bass EQ with live curve preview, smooth max-volume limiter, custom Bluetooth name, and 1-120 min auto-off timers.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/images/flash.png" alt="Dry-Run & Hardware-Cache Flash" />
      <br />
      <strong>Change Diff, Read-Only Dry-Run &amp; Flash Verify</strong>
      <br />
      <sub>Reviews every audio &amp; config change, verifies JEDEC ID &amp; FWSC status before writing, then validates through hardware cache.</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/images/inspector.png" alt="Firmware Inspector & Audio Extractor" />
      <br />
      <strong>Firmware Passport &amp; 37-Clip Audio Extractor</strong>
      <br />
      <sub>Inspects all 43 LFI file checksums and decompresses every factory audio prompt to MP3 &amp; WAV in one click.</sub>
    </td>
  </tr>
</table>

---

## Features

### 1. Verified 2-Pass Stock Backup & Zero-Brick Recovery
- Reads your speaker's complete logical flash (`MBREC`, `BREC`, `LFI` - `953,216` bytes) **twice** in pure read-only mode through the processor's Dual-SPI hardware cache.
- Compares both passes via **SHA-256**, validates all 43 internal LFI file checksums, and saves the backup read-only (`0444`).
- Flashing stays **hard-locked** until a verified backup of your own unit exists.
- Because the 32 KiB Boot ROM is mask-ROM in silicon, your speaker can always enter ADFU (`10d6:10d6`) to restore the original factory image.

### 2. Full 36-Slot Sound Studio, Voice Themes & Quieter Stock Prompts
- **Startup Sound (`Power On`)**: choose between MIT-licensed synthetic presets (*Soft JBL Chime*, *Minimal Drop*), *Complete Silence*, or **Drag & Drop** any custom `.wav`, `.mp3`, `.flac`, `.ogg`, `.m4a`, or `.aiff` file (built-in cross-platform codec via `miniaudio` + `lameenc`, zero external `ffmpeg` needed).
- **All 36 `TTS_RC.LIB` Slots**: customize *Power Off*, *Bluetooth Connected*, *Battery Low*, *TWS Left/Right* (`PID 41-42`), *EQ Normal / Deep Bass* (`PID 45-46`), battery percentage announcements (`PID 49-59`), digits, and system beeps individually (`SILENCE_SLOT=97` is always protected).
- **Quieter Stock Prompts**: re-encode your own speaker's factory clips (like *"Battery power is 10%..100%"* or TWS prompts) quietly down to your target dBFS (`-30..-12 dB`) instead of muting them completely.
- **8 Built-In Voice & Sound Themes + Safe ZIP Import**: 4 synthesized non-voice sound palettes and 4 Russian voice packs included out of the box, plus a hardened `.zip` theme importer with size and path-traversal validation.

### 3. In-Place Speaker Tuning, DSP Equalizer & Max-Volume Limiter (`CONFIG.BIN`)
Modifies `CONFIG.BIN` (`"cfgUTF8"`, 632-entry binary table) **strictly in place** (`8,896` bytes unchanged - zero firmware files move):
- **Parametric DSP Equalizer (`Normal` & `Deep Bass`)**: one-click presets (*Stock*, *Deeper Bass*, *Warm*, *Clear Vocals*) with active preset highlighting and safe gain-only sliders for all active peaking/shelving bands (7 bands in `Normal`, 9 bands in `Deep Bass`) plus a live frequency-response curve preview. Frequencies, `Q`, and protection high-pass filters stay stock.
- **Max-Volume Ceiling Limiter (`100% / 90% / 85% / 80% / 75%`)**: smoothly rescales `DAE_DRC_VOL_GRADE_00..31` across all 31 steps while keeping factory DRC balance intact.
- **Custom Bluetooth Name** - up to 26 ASCII characters (`BTSTACK_DEVICE_NAME`) with verified `COMMON.DRV` VRAM-cache bypass on `FW v0.34` (factory MAC preserved, zero VRAM writes).
- **Auto Power-Off Timers (`1..120 min`)** - override the factory `9 min` idle and wait-pair shutdown timers (`9 / 30 / 60 / 120 min` quick presets + slider).
- **Startup Volume & Safety Limits (`0..31`)** - default power-on volume, optional reset-on-boot toggle, and min/max boot volume caps.
- **Preset Profiles & In-App OTA Auto-Updates** - save/switch named tuning profiles and install future releases right inside MiMute with strict `SHA256SUMS.txt` verification and automatic relaunch.

### 4. Firmware Inspector & 1-Click Audio Extractor
- Full firmware passport: FW/SDK versions, Bluetooth name, timers, volume limits, and `TTS_RC.LIB` patch status.
- Scrollable table of all **43 LFI archive entries** with hex offsets, sizes, and live checksum verification.
- **1-Click Audio Extraction**: decompresses all 37 Actions `v2` bit-packed MP3 prompts from `TTS_RC.LIB` to standard `.mp3` + `.wav` files.

### 5. Monolithic Native Desktop Experience
- **In-Window Modal Sheets**: interactive 60 FPS first-run onboarding (featuring the real `MDZ-36-DB` speaker visual and live chime preview), OTA updater, status notices, and profile dialogs render smoothly inside the main window with zero separate popup windows.
- **macOS Native Experience**: proper `MiMute` top menu bar (`MiMute / File / View / Window / Help`), Retina `.icns` squircle app icon, keyboard shortcuts (`⌘1-⌘7`, `⌘L`, `Space`, `1-4`), and an in-process C IOKit USB bridge requiring **zero `sudo` and zero Homebrew `libusb`**.
- **Windows Portable `.exe`**: bundles `libusb-1.0.dll` and `certifi` CA roots directly inside a single executable.
- **Instant RU / EN Language Switch** & optional seasonal winter overlay (auto Dec 20 - Jan 14, 1-click toggle).

---

## Engineering & Architecture

```mermaid
flowchart LR
    UI["PySide6 Desktop UI<br/>(Monolithic Sheets · 60 FPS Onboarding · RU-EN)"]
    OPS["Firmware Engine<br/>(36-Slot TTS v2 · DSP EQ · CONFIG.BIN · OTA)"]
    SDK["Clean-Room SDK Bootstrapper<br/>(HTTPS + certifi + SHA-256 Pinning)"]
    USB["Cross-Platform ADFU/ADFUS Transport"]
    MAC["macOS Native C Bridge<br/>(libadfu_iokit.dylib · IOKit)"]
    WIN["Windows / Linux<br/>(pyusb + bundled libusb-1.0)"]
    SOC["Xiaomi MDZ-36-DB (ATS2819)<br/>Boot ROM · ADFUS · MIPS32 XIP · SPI NOR"]

    UI --> OPS
    UI --> SDK
    OPS --> USB
    SDK --> OPS
    USB --> MAC
    USB --> WIN
    MAC --> SOC
    WIN --> SOC
```

### Low-Level Technical Highlights

| Subsystem | Engineering Detail |
| :--- | :--- |
| **macOS USB Transport** | Custom C shared library ([`native/adfu_iokit.c`](native/adfu_iokit.c)) binding directly to `IOUSBInterfaceInterface300` (`IOKit` / `CoreFoundation`) via `ctypes` - eliminates root permissions, `libusb` installation, and Apple Silicon XHCI pipe timeouts. |
| **Dual-SPI Hardware-Cache Dump** | Dynamically assembles a **MIPS32 machine-code XIP stub** in Python ([`core/usb_transport.py`](core/usb_transport.py)), uploads it to RAM (`0xBFC34800`), configures Dual-SPI (`SPI0_CTL = 0x08171838`, `CMU_SPICLK = 0xC0`), and reads flash through MMU window `0x02000000` with live CRC & eFuse descrambling. |
| **Runtime `NorFwsc` Binary Patching** | Verifies exact instruction bytes before patching the vendor write loader in memory: relocates `BREC` offset `0x0400 -> 0x0FC0` at three VA sites (`0xBFC2F534`, `0xBFC2F556`, `0xBFC2F5D6`) and forces hardware eFuse scrambling (`RAND_SEL = 0` at `0xBFC2C308`). Refuses to proceed on any byte mismatch. |
| **Actions `v2` TTS Audio Codec** | Implements exact bit-packed `tts_section_v2_t` parsing (`offset: u32`, `length: 20 bits`, `tail_zero: 12 bits`) for 16 kHz mono 72-byte MPEG-2 Layer 3 frames, zero-padding the rebuilt `TTS_RC.LIB` to exact factory size (`90,624` B) so zero neighboring files move. |
| **Fingerprint-Verified `CONFIG.BIN`** | Discovers config IDs dynamically using exact `(min, max, step)` `int16` range-tuple fingerprints (`(1, 120, 1)` timers, `(0, 31, 1)` volume blocks, PEQ bands `305..318` / `605..618`) instead of fragile hardcoded byte offsets, keeping `CONFIG.BIN` strictly in place (`8,896` B). |
| **Packaging & CI/CD** | Custom [`MiMute.spec`](MiMute.spec) strips unused Qt modules (`QtWebEngine`, `QtQuick`, `Qt3D`, `QtMultimedia`, etc.) to produce a compact ad-hoc signed macOS `.dmg` / `.zip` (`codesign --deep --strict` verified) and a single portable **Windows x64 `.exe`** via GitHub Actions. |

---

## Safety Model

MiMute enforces four independent guardrails before touching flash memory:

1. **Read-Only Backup Gate** - flashing is disabled until a 2-pass SHA-256 verified backup of your unit is saved (`0444` read-only).
2. **Pinned Loader Integrity** - proprietary Actions SDK loaders are downloaded at runtime from the public SDK repository and rejected if any file deviates from its pinned `SHA-256` digest.
3. **Zero-Write Dry-Run Preflight** - verifies flash JEDEC ID (`MD25D80`, `BY25D80`, and other 1 MiB SPI NOR chips in `nor_id.bin`), confirms `NorFwsc` RAM readback, and checks `FWSC_INIT` status `0` before erasing a single sector.
4. **Hardware-Cache Acceptance Check** - after writing `BREC`, `LFI`, and `MBREC`, re-initializes the hardware cache with eFuse descrambling and verifies `MBREC` byte-for-byte, `LFI` byte-for-byte, and `BREC` header/overall checksums.

---

## Download & Quick Start

Grab the latest pre-built release from **[Releases](https://github.com/mikemaz-dev/MiMute/releases/latest)**:

- **macOS (Apple Silicon):** `MiMute-macOS-arm64.dmg` - open the disk image and drag **MiMute** to `Applications`.
  > Because open-source builds are ad-hoc signed without a paid Apple Developer certificate, on first launch right-click `MiMute.app` -> **Open**, or run:
  > ```bash
  > xattr -cr /Applications/MiMute.app
  > ```
- **Windows (x64):** `MiMute-Windows-x64.exe` - portable single executable. On first use, install the **WinUSB** driver for `10d6:10d6` using [Zadig](https://zadig.akeo.ie/).

### Entering ADFU Mode (`10d6:10d6`)

1. Unplug USB-C and make sure the speaker is **powered OFF**.
2. Hold **Volume Down (`−`)** and plug a **USB-C data cable** directly into your computer.
3. Keep holding for 3-5 seconds and release. On macOS, click **Allow** if prompted for USB accessory access.
4. The status indicator in MiMute turns emerald green: **`ADFU Connected`**.

> **After flashing:** unplug USB-C. If the speaker stays asleep in its RAM session, hold **Power for 12 seconds** (PMU hard reset), then turn it on normally. If your Mac or phone doesn't auto-reconnect over Bluetooth (especially after renaming), click *Forget This Device* and hold the speaker's Bluetooth button for 3 seconds to pair cleanly.

---

## Project Structure

```text
MiMute/
├── mimute.py                   # Entry point & macOS bundle/app identity setup
├── MiMute.spec                 # Optimized PyInstaller spec (macOS .app + Windows .exe)
├── Makefile                    # Compiles native macOS IOKit C bridge
├── native/
│   └── adfu_iokit.c            # Native macOS IOKit USB bulk transport (zero sudo)
├── core/
│   ├── usb_transport.py        # ADFU/ADFUS protocol + MIPS32 XIP stub assembler
│   ├── firmware_ops.py         # Backup, 36-slot TTS v2 codec, LFI builder, dry-run, flash+verify
│   ├── config_ops.py           # Fingerprint-verified CONFIG.BIN, DSP EQ & volume limiter patcher
│   ├── voice_slots.py          # 36-slot TTS_RC.LIB map & SILENCE_SLOT protection
│   ├── voice_themes.py         # 8 built-in themes + hardened custom ZIP pack importer
│   ├── profiles.py             # Schema v2/v1 preset profiles & state persistence
│   ├── updater.py              # In-app SHA-256 verified OTA updater (macOS + Windows)
│   ├── ui_prefs.py             # Persistent language, onboarding & seasonal winter FX prefs
│   ├── sdk_bootstrap.py        # Pure-Python HTTPS SDK downloader + XOR-0x38 FAT32 decoder
│   ├── audio_preview.py        # Non-blocking WAV preview (afplay / winsound / paplay)
│   └── paths.py                # Frozen-bundle & OS-native app data / cache path resolver
├── ui/
│   ├── main_window.py          # 7-view studio window, OTA sheet & native macOS menu bar
│   ├── widgets.py              # In-window modal host, 60 FPS onboarding, DSP EQ canvas & controls
│   ├── theme.py                # Obsidian monochrome QSS design system
│   └── i18n.py                 # Live RU / EN localization dictionary
├── assets/
│   ├── MiMute.icns / .ico      # Retina macOS squircle & Windows multi-size app icons
│   ├── speaker_mdz36db.png     # Real MDZ-36-DB speaker visual for onboarding
│   ├── icons.py                # 2x Retina vector SVG icon renderer
│   ├── presets/                # Original MIT-licensed synthesized startup/event chimes
│   └── voice_themes/           # 8 compact built-in sound & Russian voice theme packs
├── tests/
│   └── test_mimute_v120.py     # Automated regression suite (slots, themes, EQ, limiter, i18n)
├── docs/                       # GitHub Pages landing site, RU/EN screenshots & llms.txt
└── .github/workflows/
    └── build.yml               # Automated macOS (.dmg/.zip) + Windows (.exe) releases
```

---

## Build from Source

### macOS (Apple Silicon)
```bash
git clone https://github.com/mikemaz-dev/MiMute.git
cd MiMute
make
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt pyinstaller
.venv/bin/python mimute.py

# Run regression tests
.venv/bin/python -m unittest tests/test_mimute_v120.py -v

# Build standalone signed MiMute.app
.venv/bin/pyinstaller --noconfirm MiMute.spec
codesign --force --deep --sign - dist/MiMute.app
```

### Windows (x64)
```powershell
git clone https://github.com/mikemaz-dev/MiMute.git
cd MiMute
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt pyinstaller libusb-package
.venv\Scripts\python mimute.py

# Build portable single-file MiMute.exe
.venv\Scripts\pyinstaller --noconfirm MiMute.spec
```

---

## FAQ

### How do I disable or mute "Power On", "Power Off", and "Bluetooth Connected" voice prompts on Xiaomi Mi Portable Bluetooth Speaker 16W (`MDZ-36-DB` / `QBH4195GL`)?
Download **MiMute** for macOS or Windows from [Releases](https://github.com/mikemaz-dev/MiMute/releases/latest), connect your powered-off speaker over USB-C while holding **Volume Down (`−`)** to enter ADFU mode, take a 2-pass stock backup, pick **Complete Silence**, **Soft JBL Chime**, or one of the 8 built-in themes on the *Sound* tab, and click **Flash & Verify**. No disassembly or soldering is required.

### How can I extend or disable the 9-minute auto power-off timer on Xiaomi `MDZ-36-DB`?
Open the **Settings (`⌘4`)** tab in MiMute after taking a backup. MiMute patches `CONFIG.BIN` in place so you can increase both the idle auto-off timer and Bluetooth wait-pair timer from the factory **9 minutes** up to **120 minutes**.

### Can I customize the DSP equalizer, max volume, or Bluetooth name of the Xiaomi 16W speaker?
Yes. In MiMute's **Settings** tab, you can tune both `Normal` and `Deep Bass` parametric DSP EQ bands with live curve previews, cap maximum volume smoothly (`100%` down to `75%`), set a custom ASCII Bluetooth device name (up to 26 characters), and configure default startup volume (`0-31`). After renaming, choose *Forget This Device* on your Mac/phone and re-pair by holding the speaker's Bluetooth button for 3 seconds.

### Can this brick my speaker, and can I restore factory firmware?
The Actions `ATS2819` 32 KiB Boot ROM is mask-ROM stored in silicon and cannot be overwritten. MiMute locks flashing until a SHA-256 verified 2-pass backup of your exact unit is saved, runs a read-only dry-run preflight, and verifies every written byte through hardware cache. You can restore your factory backup at any time from the **Recovery (`⌘7`)** tab.

### Есть ли русский интерфейс? (Russian / 4PDA)
Да - в MiMute встроен мгновенный переключатель **RU / EN**. Программа позволяет без разборки по USB-C убрать или сделать тише любые из 36 голосовых и звуковых оповещений на колонке **Xiaomi Mi Portable Bluetooth Speaker 16W (`MDZ-36-DB`)**, применить одну из 8 встроенных тем или свой `.zip`-пак, настроить DSP-эквалайзер (`Normal` / `Deep Bass`) и потолок максимальной громкости, увеличить таймер автовыключения с 9 до 120 минут, изменить имя Bluetooth, получать обновления прямо внутри приложения и в любой момент откатиться на оригинальный бэкап.

---

## Clean-Room Policy & Acknowledgements

- **Zero proprietary binaries in git:** Actions SDK loaders (`ADFUS.BIN`, `NorHwsc.bin`, `NorFwsc.bin`, `nor_id.bin`) are never redistributed in this repository - MiMute fetches them on demand and verifies every file by SHA-256.
- **100% original audio assets:** all bundled chime presets and sound themes are original/synthesized under open terms without copyrighted vendor recordings.
- Special thanks to **alexhr (4PDA)** for contributing the 36-slot `TTS_RC.LIB` architecture, voice/sound theme packs, and gain-only DSP PEQ model.
- Standing on the shoulders of community reverse-engineering work in [easmith/ats2819-notes](https://github.com/easmith/ats2819-notes) and our companion CLI research repo [mikemaz-dev/xiaomi-mdz36db-firmware](https://github.com/mikemaz-dev/xiaomi-mdz36db-firmware).

## License

Released under the [MIT License](LICENSE).
