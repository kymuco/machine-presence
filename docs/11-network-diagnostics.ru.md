# Network diagnostics

Этот документ описывает две диагностические команды для доступа с телефона:

```bash
machine_presence network-info
machine_presence doctor --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

Они не настраивают сеть автоматически. Их задача - показать, что SDK видит на
текущем ПК, и подсказать безопасный следующий шаг: LAN/Tailscale IP, bind host,
token-настройки, port, audit log, heartbeat, config и remote session profiles.

## network-info

`network-info` показывает hostname, LAN IPv4, Tailscale IPv4 и рекомендуемый
bind host:

```bash
machine_presence network-info --config examples/current_pc_mobile.toml --port 8765
```

Если Tailscale IP найден, команда рекомендует запускать server на конкретном
Tailscale-адресе:

```bash
machine_presence serve --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

Это безопаснее, чем `--host 0.0.0.0`: server слушает выбранный приватный
интерфейс, а не все сетевые интерфейсы ПК.

Если Tailscale IP не найден, команда использует LAN IPv4 как fallback. Для
доступа из другого города LAN IP обычно бесполезен без VPN/overlay-сети.

## doctor

`doctor` проверяет предполагаемый запуск server:

```bash
machine_presence doctor --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

Проверки:

- config загружается;
- adapter registry создается без ошибок;
- non-local bind защищен control token;
- token читается из безопасного источника;
- короткие или тестовые token вроде `dev-token` помечаются warning;
- прямой `--token` помечается warning для постоянного доступа;
- `0.0.0.0` помечается high-risk и при реальном `serve` требует
  `--allow-public-bind`;
- port выглядит доступным для bind;
- audit directory writable;
- heartbeat свежий, старый или отсутствует;
- Tailscale CLI/IP доступен или недоступен;
- remote session profiles есть для машин с `remote_session`;
- Chrome Remote Desktop profile есть, если config объявляет такой phone-control
  flow в metadata.

`doctor` возвращает:

- `ok`, если блокирующих проблем и предупреждений нет;
- `warning`, если есть вещи, которые нужно проверить вручную;
- `failed`, если есть блокирующая проблема, например non-local bind без token.

Команда печатает actionable строки `fix`:

```text
fix	security	machine_presence token generate --output .machine_presence/control-token.txt
fix	bind_host	Prefer this serve command when the address is reachable from your phone: machine_presence serve ...
```

Эти строки не выполняются автоматически. Их можно скопировать, проверить и
выполнить вручную. Последняя строка вывода содержит JSON-отчет с теми же
проверками и recommendations.

Exit code:

- `0` для `ok` и `warning`;
- `1` для `failed`.

## Практический безопасный запуск

1. Сгенерировать token file:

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

Не пробрасывайте этот port напрямую в интернет. Для доступа из другого города
используйте Tailscale, ZeroTier, WireGuard или другой приватный канал.
