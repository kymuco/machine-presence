# Автозапуск Machine Presence SDK

Machine Presence SDK умеет подготовить автозапуск локального HTTP server после
входа пользователя в систему. Это нужно для сценария, где ПК перезагрузился, а
доступ с телефона всё равно должен восстановиться без ручного запуска terminal.

Важно: команды `install-*` и `uninstall-*` по умолчанию работают в dry-run
режиме. Они только печатают script/commands и не меняют систему. Реальное
изменение происходит только с явным `--confirm`.

Перед автозапуском сначала проверьте обычный ручной запуск:

```bash
machine_presence token generate --output .machine_presence/control-token.txt
machine_presence network-info --config examples/current_pc_mobile.toml --port 8765
machine_presence doctor --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
machine_presence serve --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

Если ручной запуск не работает, автозапуск только закрепит неправильную
конфигурацию.

## Проверить статус

Автоматический выбор backend:

```bash
machine_presence autostart status
```

Проверка с ожидаемой командой server:

```bash
machine_presence autostart status --platform windows --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

Явно для Windows:

```bash
machine_presence autostart status --platform windows
```

Явно для Linux systemd user service:

```bash
machine_presence autostart status --platform systemd
```

## Windows Scheduled Task

Dry-run install:

```bash
machine_presence autostart install-windows --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

Команда напечатает PowerShell script и не создаст Scheduled Task.

Реальная установка:

```bash
machine_presence autostart install-windows --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt --confirm
```

Удаление тоже dry-run по умолчанию:

```bash
machine_presence autostart uninstall-windows
```

Реальное удаление:

```bash
machine_presence autostart uninstall-windows --confirm
```

Удаляется только task с именем `Machine Presence SDK`, если вы не указали другое
имя через `--task-name`.

## Linux systemd user service

Dry-run install:

```bash
machine_presence autostart install-systemd --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

Команда напечатает unit file и команды `systemctl --user`, но не запишет файл и
не вызовет `systemctl`.

Реальная установка:

```bash
machine_presence autostart install-systemd --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt --confirm
```

Реальное удаление:

```bash
machine_presence autostart uninstall-systemd --confirm
```

Используется user service `machine-presence.service`. Он не требует root, если
пользовательский systemd доступен.

## Render-only команды

Render-only команды остаются доступны, если нужно вручную сохранить script/unit:

```bash
machine_presence autostart render-windows --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
machine_presence autostart render-systemd --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

## Безопасность

- Не используйте `dev-token` для постоянного автозапуска.
- Не храните raw token в `machine_presence.toml`.
- Предпочитайте `--token-file .machine_presence/control-token.txt`.
- Для доступа с телефона через Tailscale лучше bind на конкретный Tailscale IP,
  а не `0.0.0.0`.
- Не пробрасывайте порт Machine Presence напрямую в интернет.
- Autostart helper не настраивает firewall, Tailscale, Chrome Remote Desktop,
  RustDesk и реальные power/shutdown/reboot действия.
