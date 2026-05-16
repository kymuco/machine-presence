# Network access troubleshooting

Для первичной диагностики используйте встроенные команды:

```bash
machine_presence network-info --config examples/current_pc_mobile.toml --port 8765
machine_presence doctor --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

Если `network-info` показывает Tailscale IP, лучше запускать server на этом
конкретном адресе, а не на `0.0.0.0`. `0.0.0.0` остается fallback-вариантом,
когда конкретный приватный интерфейс неизвестен, и требует `--allow-public-bind`.

Machine Presence SDK не привязан к одному сетевому транспорту. Web UI и HTTP API
работают через любой путь, по которому телефон может открыть адрес ПК:

- локальная Wi-Fi/LAN сеть;
- Tailscale;
- ZeroTier;
- WireGuard или другой VPN;
- SSH/VPS tunnel;
- Chrome Remote Desktop/RustDesk/RDP как отдельный remote desktop канал.

Главное правило: **не пробрасывайте Machine Presence Web UI напрямую в интернет**.
Для доступа из другого города используйте приватный overlay/VPN или remote
desktop relay.

## Базовая проверка

На ПК запустите:

```bash
machine_presence network-info --config examples/current_pc_mobile.toml --port 8765
machine_presence serve --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token dev-token
```

С телефона откройте:

```text
http://<PC_PRIVATE_IP_OR_NAME>:8765
```

Где `<PC_PRIVATE_IP_OR_NAME>` может быть:

- LAN IP, например `192.168.1.9`;
- Tailscale IP, например `192.0.2.10`;
- Tailscale MagicDNS name;
- ZeroTier managed IP;
- адрес из другого приватного VPN.

Если UI открылся, введите token:

```text
dev-token
```

Если конкретный приватный IP временно неизвестен, `0.0.0.0` можно использовать
только как fallback:

```bash
machine_presence serve --config examples/current_pc_mobile.toml --host 0.0.0.0 --port 8765 --token-file .machine_presence/control-token.txt --allow-public-bind
```

`--allow-public-bind` нужен намеренно: `0.0.0.0` заставляет server слушать все
интерфейсы, а не только Tailscale/LAN.

## Tailscale GUI не логинится

Иногда GUI-клиент Tailscale может не открыть login-flow или кнопки входа могут
не срабатывать. Если CLI установлен, можно обойти GUI через auth key.

Создайте auth key в Tailscale admin console и выполните на ПК:

```bash
tailscale up --auth-key=tskey-auth-REPLACE_ME --hostname=home-pc --timeout=60s
```

После успешного подключения проверьте:

```bash
tailscale status
tailscale ip -4
```

`tskey-auth-REPLACE_ME` — секрет. Не храните его в `machine_presence.toml`, не
коммитьте в git, не отправляйте в issue/chat/log. Лучше использовать
одноразовый, pre-approved или short-lived auth key. После подключения ключ в
Machine Presence SDK не нужен.

Machine Presence Tailscale adapter остается read-only: он читает
`tailscale status --json`, но не запускает `tailscale up`, не логинится и не
меняет настройки сети.

## Если Tailscale не подходит

### ZeroTier

ZeroTier можно использовать как альтернативный overlay network. Идея та же:
телефон и ПК попадают в одну приватную виртуальную сеть, после чего Web UI
открывается по ZeroTier IP:

```text
http://<ZEROTIER_PC_IP>:8765
```

Для Machine Presence это просто другой приватный адрес. Отдельный ZeroTier
status adapter можно добавить позже, но базовый web/API доступ уже не требует
изменений в SDK.

### Chrome Remote Desktop

Если нужен именно экран и управление мышью/клавиатурой, Chrome Remote Desktop
может быть проще VPN. В этом сценарии Machine Presence остается панелью
статуса/audit/profiles, а реальный экран открывается в Chrome Remote Desktop app.

Профиль в config лучше оставить как instruction:

```toml
[machines.current_pc.remote_profiles.chrome_remote_desktop]
type = "instruction"
label = "Chrome Remote Desktop"
instruction = "Open Chrome Remote Desktop app on your phone and connect to this PC."
```

### RustDesk

RustDesk также можно использовать как remote desktop канал. Для простого профиля:

```toml
[machines.current_pc.remote_profiles.rustdesk]
type = "rustdesk"
label = "RustDesk"
target = "123456789"
```

Machine Presence не обязан запускать RustDesk сам. Он показывает профиль,
инструкцию/deep-link и пишет audit event.

### VPS или SSH tunnel

Если есть свой VPS, можно строить отдельный tunnel/relay. В MVP это лучше
держать вне SDK и подключать к Machine Presence через URL/instruction profile.
Не делайте публичный, незащищенный HTTP endpoint для управления ПК.

## Что это значит для проекта

Machine Presence SDK должен оставаться transport-neutral:

- Tailscale — удобный вариант, но не обязательная зависимость;
- Tailscale status adapter — read-only integration, не network manager;
- remote session profiles должны описывать разные способы доступа;
- docs должны давать fallback-пути, если конкретный клиент/GUI сломался;
- secrets не должны попадать в config, audit, README или примеры.

Если один транспорт не работает, проект не ломается: меняется только путь, по
которому телефон достигает Web UI или remote desktop клиента.
