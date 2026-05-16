# MVP release checklist

Этот checklist фиксирует, что Machine Presence SDK `0.1.0` готов как локальный
software-MVP. Он не означает production-grade cloud security и не обещает
hardware-level управление без подходящего оборудования.

## Цель релиза 0.1.0

`0.1.0` должен дать новому пользователю рабочий путь:

```bash
python -m pip install -e ".[dev]"
machine_presence init current-pc
machine_presence doctor --config .machine_presence/current_pc.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
machine_presence serve --config .machine_presence/current_pc.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

После этого пользователь открывает web UI с телефона через приватный адрес и
видит current PC, local health, unified presence, heartbeat, remote session
profiles и audit log.

## Pre-release checks

Перед tag/release:

```bash
ruff check .
pytest
python -m pip wheel . --no-deps -w dist-smoke
```

Wheel smoke test должен собрать файл вида:

```text
machine_presence-0.1.0-py3-none-any.whl
```

`dist-smoke/` не должен попадать в git.

## CLI smoke

```bash
machine_presence --version
python -m machine_presence --version
machine_presence init current-pc --output .machine_presence/smoke-current_pc.toml --token-file .machine_presence/smoke-control-token.txt --force
machine_presence doctor --config .machine_presence/smoke-current_pc.toml --host 127.0.0.1 --port 8765 --token-file .machine_presence/smoke-control-token.txt
machine_presence --config examples/machine_presence.toml presence mock_server
machine_presence serve --config .machine_presence/smoke-current_pc.toml --host 127.0.0.1 --port 8765 --token-file .machine_presence/smoke-control-token.txt
```

Для телефонного сценария вместо `127.0.0.1` используйте конкретный приватный IP:
Tailscale, ZeroTier, WireGuard или LAN. `0.0.0.0` оставьте только как fallback с
control token и `--allow-public-bind`.

## Документация

Проверьте, что README ведет пользователя к:

- `machine_presence init current-pc`;
- `docs/README.ru.md`;
- `docs/12-zero-to-phone-control.ru.md`;
- `docs/13-current-pc-init-wizard.ru.md`;
- `docs/11-network-diagnostics.ru.md`;
- security model и production token setup.

Changelog должен иметь секцию `0.1.0 - MVP` с честными ограничениями.

## Security gate

Перед релизом должно оставаться верным:

- CLI alias `mp` не добавлен;
- open/non-local bind без token запрещен;
- `serve --host 0.0.0.0` без `--allow-public-bind` запрещен;
- raw token не пишется в generated config;
- control token можно ротировать через `machine_presence token rotate` с backup
  старого token;
- web UI не использует `localStorage` для token;
- web UI обменивает raw control token на short-lived session token и не
  использует raw token для каждого API-запроса;
- dangerous actions идут через pending confirmation;
- real shutdown/reboot/power actions не включены по умолчанию;
- docs не советуют пробрасывать port напрямую в интернет.

## MVP boundary

Работает:

- mock machines;
- current-PC local software health;
- unified presence status;
- heartbeat;
- phone web UI;
- remote session profiles;
- audit log;
- network diagnostics;
- setup wizard;
- optional WoL/HTTP power/network probe adapters.

Не работает без дополнительного железа или out-of-band канала:

- гарантированное включение полностью выключенного ПК;
- BIOS/UEFI view;
- keyboard/mouse до старта ОС;
- HDMI/KVM capture;
- восстановление доступа, если ОС или remote desktop client не загрузились.

## CI

GitHub Actions выполняет release gate на Linux и Windows для Python 3.11 и 3.12:

- install `.[dev]`;
- `ruff check .`;
- `pytest`;
- `python -m pip wheel . --no-deps -w dist-smoke`.

## После 0.1.0

Следующие релизы лучше планировать вокруг реальной пользы:

- better token refresh/revoke UX;
- polished phone UX;
- real hardware flow: Wake-on-LAN, smart plug, JetKVM, PiKVM или HTTP relay;
- installer/tray app, если ручной запуск станет главным препятствием.
