# Network diagnostics

PR22 добавляет две команды для отладки доступа с телефона:

```bash
machine_presence network-info
machine_presence doctor --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765
```

Цель этих команд — не настраивать сеть автоматически, а честно показать, что SDK
видит на текущем ПК: LAN IP, Tailscale IP, выбранный bind host, token-настройки,
порт, audit log, heartbeat, базовую валидность config и готовность remote
session profiles.

## network-info

Команда показывает hostname, LAN IPv4 и Tailscale IPv4, если локальный
`tailscale` CLI доступен:

```bash
machine_presence network-info --config examples/current_pc_mobile.toml --port 8765
```

Если Tailscale IP найден, команда рекомендует запускать server на конкретном
Tailscale-адресе:

```bash
machine_presence serve --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

Это лучше, чем `--host 0.0.0.0`, потому что server слушает только выбранный
приватный интерфейс, а не все сетевые интерфейсы ПК.

Если Tailscale IP не найден, команда использует LAN IPv4 как fallback. Для
доступа из другого города LAN IP обычно бесполезен без VPN/overlay-сети.

## doctor

Команда `doctor` проверяет предполагаемый запуск server:

```bash
machine_presence doctor --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

Проверки:

- config загружается;
- open/non-local bind защищён control token;
- `0.0.0.0` помечается high-risk предупреждением и требует
  `--allow-public-bind` при реальном `serve`;
- порт выглядит доступным для bind;
- audit directory writable;
- heartbeat свежий, старый или отсутствует;
- Tailscale CLI/IP доступен или нет;
- remote session profiles есть для машин с `remote_session`;
- Chrome Remote Desktop profile есть, если config объявляет такой phone-control
  flow в metadata.

`doctor` возвращает:

- `ok`, если блокирующих проблем и предупреждений нет;
- `warning`, если есть вещи, которые нужно проверить вручную;
- `failed`, если есть блокирующая проблема, например open bind без token.

Начиная с PR28, `doctor` также печатает actionable строки:

```text
fix	security	machine_presence token generate --output .machine_presence/control-token.txt
fix	bind_host	Prefer this serve command when the address is reachable from your phone: machine_presence serve ...
```

Эти строки не выполняются автоматически. Это подсказки, которые можно
скопировать, проверить и выполнить вручную. В JSON-строке в конце отчёта те же
подсказки доступны в поле `recommendations`.

Exit code:

- `0` для `ok` и `warning`;
- `1` для `failed`.

## Практический безопасный запуск

1. Сгенерировать token:

```bash
machine_presence token generate --output .machine_presence/control-token.txt
```

2. Узнать лучший bind host:

```bash
machine_presence network-info --config examples/current_pc_mobile.toml --port 8765
```

3. Проверить запуск:

```bash
machine_presence doctor --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

4. Запустить server:

```bash
machine_presence serve --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

5. Открыть с телефона:

```text
http://192.0.2.10:8765
```

Не пробрасывайте этот порт напрямую в интернет. Для доступа из другого города
используйте Tailscale, ZeroTier, WireGuard или другой приватный канал.
