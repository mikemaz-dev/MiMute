<!-- lang:ru -->
### Новое
- **Автообновление внутри приложения (OTA)** — начиная с этой версии, все следующие обновления MiMute скачиваются прямо внутри программы со строгой проверкой `SHA256SUMS.txt` и автоматическим перезапуском (на macOS — замена `.app`, на Windows — замена `.exe`).
- **Индикатор обновлений на бейдже версии** — пульсирующая точка на бейдже в боковой панели и аккуратная всплывающая подсказка справа от него.
- **Красивый список изменений** — окно обновления теперь оформляет заметки к релизу по категориям и подстраивается под язык программы (RU / EN).

### Исправлено
- **Защита заводского бэкапа** — автовыбор всегда отдаёт приоритет чистому заводскому дампу; если снять бэкап уже прошитой колонки, он сохраняется отдельно (`_patched_backup_`), не затирает оригинал в «Откате» и показывает предупреждение.
- **Единая громкость (dB) для всех мягких звуков** — ползунок громкости теперь регулирует и встроенные мягкие звуки для `Power Off`, `Bluetooth` и `Battery Low` (и в превью, и в собираемой прошивке).
- **Превью звука на Windows** — исправлена редкая ошибка блокировки WAV-файла при быстрых повторных кликах.

### Интерфейс
- В Инспекторе прошивки теперь подсвечивается `COMMON.DRV` вместе с `TTS_RC.LIB` и `CONFIG.BIN`.
<!-- /lang:ru -->

---

<!-- lang:en -->
### What's New
- **In-app auto-updates (OTA)** — starting with this release, future MiMute updates download right inside the app with strict `SHA256SUMS.txt` verification and automatic relaunch (in-place `.app` swap on macOS, `.exe` swap on Windows).
- **Update indicator on the version badge** — subtle pulsing dot on the sidebar version pill with a floating popover anchored to the right.
- **Formatted bilingual changelog** — the update modal renders categorized release notes and automatically matches the active app language (EN / RU).

### Bug Fixes
- **Stock backup protection** — auto-selection always prioritizes clean factory dumps; backing up an already-patched speaker saves it separately (`_patched_backup_`), keeps original stock recovery intact, and shows a warning banner.
- **Unified loudness slider (dB)** — now scales built-in soft chimes for `Power Off`, `Bluetooth`, and `Battery Low` in both live preview and firmware builds.
- **Windows audio preview** — fixed a rare WAV file lock (`PermissionError`) when clicking preview rapidly.

### UI Improvements
- Firmware Inspector now highlights `COMMON.DRV` alongside `TTS_RC.LIB` and `CONFIG.BIN`.
<!-- /lang:en -->
