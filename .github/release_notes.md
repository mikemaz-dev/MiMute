<!-- lang:ru -->
### Новое
- **Редактор всех 36 звуковых слотов `TTS_RC.LIB`** - теперь можно настраивать не только 4 базовых события, но и `TWS Left / Right` (`PID 41-42`), `EQ Normal / Deep Bass` (`PID 45-46`), озвучку процентов заряда (`PID 49-59`), цифры и системные сигналы.
- **Тихие родные подсказки («Тише (родной)»)** - MiMute умеет перекодировать заводские клипы из вашего бэкапа (включая «Battery is 10%..100%» и TWS) тише по выбранному уровню dB, без полного отключения.
- **8 встроенных звуковых/голосовых тем и импорт `.zip`** - 4 оригинальных синтезированных звуковых пака и 4 русских голосовых темы с безопасным импортом пользовательских архивов.
- **Параметрический DSP-эквалайзер (`Normal` и `Deep Bass`)** - пресеты «Больше баса», «Тёплый», «Чистый вокал» с подсветкой активного выбора и ручная настройка усиления активных полос с живым графиком АЧХ.
- **Потолок максимальной громкости (Лимитер)** - плавное ограничение таблицы громкости (`100% / 90% / 85% / 80% / 75%`) в `CONFIG.BIN`.

### Интерфейс
- **Монолитные встроенные экраны** - онбординг, окно OTA-обновлений, диалоги профилей и статуса теперь открываются прямо внутри главного окна с плавным затемнением, без лишних системных окон.
- **Живой онбординг (60 FPS)** при первом запуске с реальным изображением `MDZ-36-DB`, кнопкой прослушки мягкого сигнала и выбором языка RU/EN (можно открыть повторно из меню «Справка»).
- **Новогоднее оформление** - деликатная гирлянда и лёгкий снег (включаются автоматически с 20 декабря по 14 января, отключаются в 1 клик кнопкой ❄).
- **Обновлённые выпадающие списки и слайдеры** - ровное скругление попапов, защита от случайного прокручивания колёсиком мыши и статичный главный экран «Обзор» без прокрутки.

### Исправлено
- **Стабильность USB на macOS Apple Silicon** - устранена редкая ошибка таймаута `kIOUSBTransactionTimeout` (`rc=-1610629201`) при записи многопакетного `NorHwsc.bin`, добавлен автоповтор инициализации HWSC и понятная расшифровка кодов IOKit.
- Временные файлы предпросмотра вынесены в отдельную папку `cache/` (папка `builds/` остаётся чистой).
- Подробное логирование смещения и байтов при ошибке post-SWITCH проверки `ADFUS`.
- Убраны лишние сигналы `IOSToggleSwitch` при программном сбросе настроек.

### Благодарности
- Особая благодарность **alexhr (4PDA)** за вклад в 36-слотовую карту `TTS_RC.LIB`, звуковые темы и модель DSP-эквалайзера.
<!-- /lang:ru -->

---

<!-- lang:en -->
### What's New
- **Full 36-slot `TTS_RC.LIB` sound editor** - customize not only the 4 core events, but also `TWS Left / Right` (`PID 41-42`), `EQ Normal / Deep Bass` (`PID 45-46`), battery percentage prompts (`PID 49-59`), digits, and system beeps.
- **Quieter stock prompts ("Quieter (stock)")** - re-encode factory clips from your own backup (including "Battery is 10%..100%" and TWS) down to your chosen dB level instead of muting them completely.
- **8 built-in voice & sound themes + safe `.zip` import** - 4 synthesized non-voice sound palettes and 4 Russian voice packs, plus a hardened custom ZIP theme importer.
- **Parametric DSP Equalizer (`Normal` & `Deep Bass`)** - one-click presets (*Deeper Bass*, *Warm*, *Clear Vocals*) with active preset highlighting and safe gain-only band sliders with a live frequency-response curve preview.
- **Max-Volume Ceiling Limiter** - smoothly scale the upper volume table (`100% / 90% / 85% / 80% / 75%`) in `CONFIG.BIN` while preserving factory DRC balance.

### UI Improvements
- **Monolithic in-window sheets** - onboarding, OTA updater, status notices, and profile dialogs now appear smoothly inside the main window instead of separate OS popup windows.
- **Interactive 60 FPS Onboarding** on first launch featuring the real `MDZ-36-DB` speaker visual, live chime preview button, and instant RU/EN switcher (replayable anytime from Help -> Welcome Tour).
- **Festive Winter overlay** - subtle obsidian micro-garland and click-through light snow (auto-enabled Dec 20 - Jan 14, 1-click ❄ toggle).
- **Refined dropdowns & sliders** - seamless rounded Obsidian popups, wheel-scroll protection on closed dropdowns and sliders, and a crisp single-screen Overview dashboard.

### Bug Fixes
- **macOS Apple Silicon USB reliability** - fixed `kIOUSBTransactionTimeout` (`rc=-1610629201`) on multi-packet `NorHwsc.bin` transfers by removing an unnecessary post-switch read drain, tightening short-read completion timeouts, decoding IOKit errors clearly, and adding an automatic HWSC retry.
- Temporary audio preview files now live in a dedicated `cache/` folder so `builds/` stays clean.
- Detailed offset & byte diff logging on `ADFUS` post-SWITCH verification mismatch.
- Suppressed spurious `IOSToggleSwitch` signals during programmatic UI resets.

### Credits
- Special thanks to **alexhr (4PDA)** for contributing the 36-slot `TTS_RC.LIB` map, voice & sound themes, and DSP PEQ model.
<!-- /lang:en -->
