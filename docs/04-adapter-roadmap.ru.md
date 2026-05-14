# Adapter roadmap

MVP уже содержит mock adapters и local software adapter. Дальше SDK можно
расширять через новые adapter implementations, не меняя доменное ядро.

## Уже есть

- `mock` power adapter: deterministic in-memory state.
- `mock` health probe.
- `mock` remote session provider.
- `mock` KVM controller.
- `local` health adapter для текущего ПК.
- `local_configured` remote session provider, который возвращает настроенную
  ссылку или инструкцию.

## Планируемые adapters

### Wake-on-LAN adapter

Отправка magic packet для машин, у которых WoL включен в BIOS/UEFI и сетевой
карте. Не решает BIOS/KVM capture и не работает, если сеть/питание не позволяют
WoL.

### Xiaomi/Mi Home power adapter

Интеграция с управляемым питанием через Xiaomi/Mi Home устройства, если у
пользователя есть совместимое железо и безопасная авторизация.

### Smart plug adapter

Управление питанием через умные розетки. Требует осторожной политики, потому
что hard power cut может повредить данные или файловую систему.

### JetKVM adapter

Out-of-band KVM для просмотра экрана и ввода клавиш независимо от состояния ОС,
если JetKVM подключен к целевой машине.

### Luckfox PicoKVM adapter

KVM adapter для Luckfox PicoKVM сценариев: screen capture, HID input и power
control только там, где это реально поддержано железом.

### PiKVM adapter

Интеграция с PiKVM API для HDMI capture, HID input и возможного power control
через ATX/power wiring.

### RustDesk deep-link/helper adapter

Без автоматического управления RustDesk в MVP. Будущий adapter может возвращать
deep-link, инструкцию или безопасно запускать helper только после явного
разрешения пользователя.

### Tailscale status adapter

Проверка Tailscale reachability/status для машины или сети. SDK не должен сам
настраивать Tailscale в MVP; adapter может только читать статус или помогать
отображать доступные адреса.

## Общие правила для будущих adapters

- Опасные действия безопасны по умолчанию.
- Реальный shutdown/reboot/power требует явной confirmation policy.
- Hardware-specific code не должен попадать в `core`.
- Все действия должны писать audit events.
- Ошибки adapter должны возвращаться как понятный `ActionResult`, а не
  traceback для пользователя.
