# Current PC mobile demo

`examples/current_pc_mobile.toml` — production-like стартовый профиль для ПК
`home-pc`, на котором запущен Machine Presence SDK.

Конфиг отражает рабочий software-level сценарий:

```text
Телефон -> Tailscale/private network -> Machine Presence Web UI -> Chrome Remote Desktop
```

По умолчанию включены только безопасные software-функции:

- local health probe;
- remote session profiles;
- read-only Tailscale status;
- audit log.

Реальные power, shutdown, reboot, KVM и HID adapters не включены.

## Что уже настроено в config

Машина:

```toml
[machines.current_pc]
name = "Home PC"
tags = ["home-pc", "local", "mobile-demo", "software"]
capabilities = ["health_probe", "remote_session", "audit_log"]

[machines.current_pc.metadata]
hostname = "home-pc"
```

Chrome Remote Desktop profile:

```toml
[machines.current_pc.remote_profiles.chrome_remote_desktop]
type = "instruction"
label = "Chrome Remote Desktop"
instruction = "Open Chrome Remote Desktop on your phone and connect to home-pc. Machine Presence does not launch or authenticate Chrome Remote Desktop for you."
```

Tailscale status:

```toml
[machines.current_pc.adapters.tailscale]
kind = "tailscale_status"
tailscale_name = "home-pc"
```

Если ваш ПК в Tailscale называется иначе, замените `home-pc` на имя из
`tailscale status`.

## Быстрая проверка

```bash
python -m pip install -e ".[dev]"
machine_presence --config examples/current_pc_mobile.toml machines
machine_presence --config examples/current_pc_mobile.toml status current_pc
machine_presence --config examples/current_pc_mobile.toml sessions current_pc
machine_presence --config examples/current_pc_mobile.toml tailscale-status current_pc
```

`tailscale-status` не логинится и не меняет настройки Tailscale. Он только читает
локальный `tailscale status --json`.

## Запуск web UI с token file

Создайте control token:

```bash
machine_presence token generate --output .machine_presence/control-token.txt
```

Посмотрите, какой bind host лучше использовать:

```bash
machine_presence network-info --config examples/current_pc_mobile.toml --port 8765
```

Для доступа через Tailscale предпочтительно bind на конкретный Tailscale IP:

```bash
machine_presence doctor --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
machine_presence serve --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

Если конкретный приватный адрес неизвестен, можно использовать fallback
`0.0.0.0`, но только с token, только в приватной сети и только с явным
`--allow-public-bind`:

```bash
machine_presence serve --config examples/current_pc_mobile.toml --host 0.0.0.0 --port 8765 --token-file .machine_presence/control-token.txt --allow-public-bind
```

Не пробрасывайте этот порт напрямую в интернет.

## На телефоне

1. Подключите телефон к той же приватной сети: Tailscale, ZeroTier, WireGuard
   или LAN.
2. Откройте:

```text
http://192.0.2.10:8765
```

3. Введите control token из `.machine_presence/control-token.txt`.
4. Проверьте `current_pc`, status/probe, sessions, Tailscale status и audit log.
5. Откройте Chrome Remote Desktop app и подключитесь к `home-pc`.

Web UI автоматически обновляет heartbeat, статусы, pending actions и audit log
примерно каждые 15 секунд. Auto refresh можно выключить переключателем вверху.
Кнопка `Copy URL` копирует текущий адрес панели, а `Refresh Audit` теперь
показывает время последнего обновления и количество выведенных событий.
Панель `Phone Connection` показывает live API status, лучший путь подключения
для телефона, copyable phone URL и QR-code. QR генерируется локально внутри
Machine Presence SDK и не обращается к внешним сервисам.

Machine Presence не заменяет Chrome Remote Desktop. Он показывает состояние,
audit, profiles и локальный control-plane. Экран, мышь и клавиатура идут через
Chrome Remote Desktop.

## Autostart

После ручной проверки можно подготовить автозапуск:

```bash
machine_presence autostart status --platform windows --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
machine_presence autostart install-windows --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

Без `--confirm` команда только покажет dry-run script. Реальная установка:

```bash
machine_presence autostart install-windows --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt --confirm
```

Linux systemd user service работает аналогично через `install-systemd`.

## Что не работает без железа

Без WoL/smart plug/Xiaomi power board/KVM нельзя:

- включить полностью выключенный ПК, если Wake-on-LAN не настроен;
- видеть BIOS/UEFI;
- отправлять клавиши до загрузки ОС;
- восстановить ПК, если ОС или remote desktop не стартуют.
