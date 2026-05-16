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
machine_presence network-info --config examples/current_pc_mobile.toml --port 8765
machine_presence serve --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

Bind лучше делать на конкретный приватный адрес, например Tailscale/LAN IP, а
не на все интерфейсы:

```bash
machine_presence serve --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

`0.0.0.0` разрешен только как fallback и требует явного acknowledgement:

```bash
machine_presence serve --config examples/current_pc_mobile.toml --host 0.0.0.0 --port 8765 --token-file .machine_presence/control-token.txt --allow-public-bind
```

`--token` все еще поддерживается для быстрых тестов, но для постоянного запуска
лучше `--token-file`, чтобы token не попадал в shell history и autostart scripts.

## UI session token

Web UI не использует raw control token для каждого API-запроса. После ввода
control token браузер вызывает:

```text
POST /api/auth/session
```

Server возвращает short-lived session token на 30 минут. UI держит этот session
token только в memory текущей вкладки. После обновления страницы, истечения
session token или перезапуска server control token нужно ввести снова.

Прямые API-клиенты все еще могут передавать control token как bearer token, но
для browser UI нормальный путь - обмен control token на session token.

## Ротация token

Если token мог утечь, замените его через отдельную команду ротации:

```bash
machine_presence token rotate --token-file .machine_presence/control-token.txt
```

Команда требует уже существующий token file, создает новый token в этом же файле
и сохраняет предыдущий token в `.machine_presence/control-token.txt.bak`.
Raw token не печатается в терминал.

После ротации перезапустите `machine_presence serve`: сервер читает token только
при старте. Уже открытые вкладки web UI и телефонные браузеры нужно обновить
новым значением из token file. До перезапуска старый server process продолжит
принимать старый token.

Если backup file уже существует, команда остановится, чтобы не потерять
предыдущий секрет. Явное перезаписывание backup доступно только через:

```bash
machine_presence token rotate --token-file .machine_presence/control-token.txt --force-backup
```

Для нестандартного backup пути используйте:

```bash
machine_presence token rotate --token-file .machine_presence/control-token.txt --backup-file .machine_presence/control-token.previous.txt
```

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
- При подозрении на утечку выполните `machine_presence token rotate` и
  перезапустите server.

Machine Presence server хранит в памяти только hash token. Браузеру телефона
raw token нужен только для получения short-lived UI session token.
