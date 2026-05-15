# Автозапуск Machine Presence SDK

Machine Presence SDK умеет генерировать файлы для ручной настройки автозапуска.
Команды из этого раздела только печатают готовый PowerShell script или systemd
unit file. Они не создают Scheduled Task, не вызывают `systemctl`, не включают
сервис и не меняют систему автоматически.

## Windows Scheduled Task

Сгенерируйте PowerShell script:

```powershell
machine_presence autostart render-windows --config examples/current_pc.toml --port 8765 > install-machine-presence-task.ps1
```

Скрипт будет запускать:

```powershell
machine_presence serve --config <absolute-config-path> --host 127.0.0.1 --port 8765
```

Проверьте содержимое файла `install-machine-presence-task.ps1`. Если всё верно,
запустите его вручную в PowerShell:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\install-machine-presence-task.ps1
```

Проверить задачу можно в Task Scheduler. Удалить её можно вручную через UI или
командой:

```powershell
Unregister-ScheduledTask -TaskName "Machine Presence SDK" -Confirm:$false
```

## Linux systemd user service

Сгенерируйте user service:

```bash
machine_presence autostart render-systemd --config examples/current_pc.toml --port 8765 > machine-presence.service
```

Установите его вручную:

```bash
mkdir -p ~/.config/systemd/user
cp machine-presence.service ~/.config/systemd/user/machine-presence.service
systemctl --user daemon-reload
systemctl --user enable --now machine-presence.service
```

Проверить статус:

```bash
systemctl --user status machine-presence.service
machine_presence agent-status
```

Остановить и отключить:

```bash
systemctl --user disable --now machine-presence.service
```

## Host и token

По умолчанию автозапуск генерируется для `127.0.0.1:8765`. Это безопасный режим
для локальной машины.

Если нужен доступ с телефона через LAN или Tailscale, можно явно указать host:

```powershell
machine_presence autostart render-windows --config examples/current_pc.toml --host 0.0.0.0 --port 8765
```

```bash
machine_presence autostart render-systemd --config examples/current_pc.toml --host 0.0.0.0 --port 8765
```

Для host `0.0.0.0` runtime server требует control token. В MVP helper не
встраивает token в сгенерированный файл автоматически. Настройте
`MACHINE_PRESENCE_CONTROL_TOKEN` отдельно в окружении пользователя или добавьте
его в service/task после ручной проверки файла.

Не пробрасывайте порт Machine Presence SDK напрямую в интернет. Для удалённого
доступа позже предпочтительнее Tailscale или другой приватный защищённый канал.

## Что helper не делает

- Не устанавливает автозапуск сам.
- Не запрашивает права администратора.
- Не меняет firewall.
- Не настраивает Tailscale.
- Не запускает реальные power/shutdown/reboot действия.
