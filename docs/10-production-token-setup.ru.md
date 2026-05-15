# Production token setup

`dev-token` подходит только для локального теста. Для реального доступа с
телефона используйте длинный случайный control token и храните его в локальном
файле вне `machine_presence.toml`.

## Создать token

Показать token в терминале:

```bash
machine_presence token generate
```

Записать token в локальный файл:

```bash
machine_presence token generate --output .machine_presence/control-token.txt
```

Команда с `--output` не печатает сам token. Чтобы ввести его в web UI на
телефоне, откройте файл локально на своем ПК и скопируйте значение вручную.

Если файл уже существует, команда не перезапишет его без явного разрешения:

```bash
machine_presence token generate --output .machine_presence/control-token.txt --force
```

## Запустить server с token file

```bash
machine_presence serve --config examples/current_pc_mobile.toml --host 0.0.0.0 --port 8765 --token-file .machine_presence/control-token.txt
```

Если возможно, bind лучше делать на конкретный приватный адрес, например
Tailscale IP, а не на все интерфейсы:

```bash
machine_presence serve --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

`--token` все еще поддерживается для быстрых тестов, но для постоянного запуска
лучше `--token-file`, чтобы token не попадал в shell history и autostart scripts.

## Autostart

Autostart helper может включить token file в сгенерированный script/unit:

```bash
machine_presence autostart install-windows --config examples/current_pc_mobile.toml --port 8765 --token-file .machine_presence/control-token.txt
machine_presence autostart install-systemd --config examples/current_pc_mobile.toml --port 8765 --token-file .machine_presence/control-token.txt
```

Без `--confirm` эти команды работают в dry-run режиме и только печатают
script/commands. Реальная установка автозапуска требует явного `--confirm`.

## Security checklist

- Не храните control token в `machine_presence.toml`.
- Не коммитьте `.machine_presence/control-token.txt`.
- Не используйте `dev-token` для реального доступа.
- Не открывайте порт Machine Presence напрямую в интернет.
- Используйте LAN, Tailscale, ZeroTier, WireGuard или другой приватный канал.
- Держите token только на доверенных устройствах.
- При подозрении на утечку сгенерируйте новый token через `--force` и
  перезапустите server.

Machine Presence server хранит в памяти только hash token, но raw token все
равно нужен браузеру телефона для bearer-auth запросов.
