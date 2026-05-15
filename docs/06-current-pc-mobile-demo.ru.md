# Current PC mobile demo

`examples/current_pc_mobile.toml` — production-like стартовый профиль для
запуска Machine Presence SDK на текущем ПК и открытия web-панели с телефона.
Конфиг безопасен по умолчанию: он не включает реальные power, shutdown, reboot,
KVM или HID adapters.

В этом репозитории CLI называется `machine_presence`; короткий alias не используется.

## Запуск

Установите проект в editable-режиме:

```powershell
python -m pip install -e ".[dev]"
```

Запустите сервер:

```bash
machine_presence serve --config examples/current_pc_mobile.toml --host 0.0.0.0 --port 8765 --token dev-token
```

`dev-token` подходит только для быстрого теста. Для регулярного доступа с
телефона создайте отдельный token file:

```bash
machine_presence token generate --output .machine_presence/control-token.txt
machine_presence serve --config examples/current_pc_mobile.toml --host 0.0.0.0 --port 8765 --token-file .machine_presence/control-token.txt
```

Подробнее: `docs/10-production-token-setup.ru.md`.

Откройте с телефона:

```text
http://<PC_LOCAL_OR_TAILSCALE_IP>:8765
```

В поле token введите:

```text
dev-token
```

Не пробрасывайте этот порт напрямую в интернет. Для доступа из другого города
используйте Tailscale/VPN или другой приватный канал.

Если Tailscale GUI не логинится или конкретный overlay-клиент не работает,
смотрите `docs/09-network-access-troubleshooting.ru.md`. Machine Presence не
зависит от одного транспорта: можно использовать LAN, Tailscale, ZeroTier,
WireGuard, Chrome Remote Desktop, RustDesk или приватный tunnel.

## Что видно в web UI

- Машина `current_pc`.
- Local health: hostname, platform, Python version, basic reachability и
  best-effort uptime.
- Remote session profiles из конфига.
- Audit log для действий web UI/API.
- Security status banner, если сервер запущен на `0.0.0.0`.
- Tailscale status button. Он полезен после включения read-only Tailscale
  adapter в конфиге.

## Что заменить под себя

В `examples/current_pc_mobile.toml` замените:

- `replace-with-pc-local-or-tailscale-ip` на LAN IP, Tailscale IP или Tailscale
  hostname текущего ПК.
- `remote_desktop_note` на реальный профиль RustDesk/RDP/VNC/SSH, если он нужен.
- `tailscale_name` в commented Tailscale section на имя машины из Tailscale.

Пример RustDesk profile:

```toml
[machines.current_pc.remote_profiles.rustdesk]
type = "rustdesk"
label = "RustDesk"
target = "123456789"
```

Пример RDP через Tailscale:

```toml
[machines.current_pc.remote_profiles.rdp_tailscale]
type = "rdp"
label = "RDP via Tailscale"
host = "current-pc.tailnet-name.ts.net"
port = 3389
```

## Tailscale status

Tailscale adapter отключен в demo config и оставлен как commented example.
Чтобы включить read-only status, раскомментируйте:

```toml
[machines.current_pc.adapters.tailscale]
kind = "tailscale_status"
tailscale_name = "replace-with-current-pc-tailscale-name"
```

Adapter только читает локальный `tailscale status --json`. Он не логинится, не
запускает `tailscale up` и не меняет настройки.

После этого можно нажать `Tailscale status` в web UI или проверить через CLI:

```powershell
machine_presence --config examples/current_pc_mobile.toml tailscale-status current_pc
```

## Power adapters

В demo config power adapters выключены. Это намеренно: без железа нельзя
надежно включить полностью выключенный ПК, увидеть BIOS или нажимать клавиши до
загрузки ОС.

Для безопасной проверки UI можно включить только mock power adapter:

```toml
capabilities = ["health_probe", "remote_session", "audit_log", "power_control"]

[machines.current_pc.adapters.power]
kind = "mock"
initial_state = "os_online"
```

Для реальных сценариев используйте commented examples как шаблон:

- `wake_on_lan`: требует включенного WoL в BIOS/UEFI и сетевой карте.
- `http_power`: требует приватного HTTP relay; token хранится только в env.

Не выставляйте HTTP power relay в интернет. WoL и HTTP power не заменяют KVM.

## Быстрые проверки

```powershell
machine_presence --config examples/current_pc_mobile.toml machines
machine_presence --config examples/current_pc_mobile.toml status current_pc
machine_presence --config examples/current_pc_mobile.toml sessions current_pc
machine_presence --config examples/current_pc_mobile.toml audit --limit 5
```

Эти команды не требуют железа и не выполняют опасных действий.
