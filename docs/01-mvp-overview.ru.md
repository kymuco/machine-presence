# Machine Presence SDK: обзор MVP

Machine Presence SDK в текущем MVP - это безопасное mock-first ядро для
описания машин, проверки их состояния, вызова adapter actions, HTTP/API
управления, мобильной web-панели и audit log.

## Что уже работает

- Mock machines из `examples/machine_presence.toml`.
- Загрузка TOML-конфига `machine_presence.toml`.
- Registry машин с проверкой duplicate ids и capabilities.
- CLI `machine_presence`.
- Runtime service, который объединяет config, registry, adapters, actions и
  confirmation policy.
- FastAPI HTTP API.
- Mobile-friendly web UI на `/`.
- Append-only audit log в JSONL.
- Local software health adapter для текущего ПК через
  `examples/current_pc.toml`.

## Быстрый запуск

```powershell
python -m pip install -e ".[dev]"
machine_presence --config examples/machine_presence.toml machines
machine_presence --config examples/machine_presence.toml status home_pc
machine_presence --config examples/machine_presence.toml power-on home_pc
```

Запуск web/API локально:

```powershell
machine_presence serve --config examples/machine_presence.toml
```

После запуска откройте:

```text
http://127.0.0.1:8765/
```

## Что не работает без железа

MVP не создает ложного out-of-band управления. Без подходящего оборудования или
сетевого механизма нельзя:

- включить полностью выключенный ПК;
- увидеть BIOS/UEFI;
- нажимать клавиши до загрузки ОС;
- сделать настоящий HDMI/KVM capture;
- выполнить реальный `shutdown`, `reboot` или power-cycle.

Для таких сценариев позже нужны отдельные adapter integrations: Wake-on-LAN,
управляемое питание, smart plug, BMC/IPMI, JetKVM, PiKVM, Luckfox PicoKVM или
аналогичный out-of-band канал.

## Local software adapter

`examples/current_pc.toml` описывает текущий ПК как software-local endpoint:

```powershell
machine_presence --config examples/current_pc.toml status current_pc
machine_presence --config examples/current_pc.toml probe current_pc
machine_presence --config examples/current_pc.toml open current_pc
```

Этот adapter показывает hostname, platform, Python version, basic
`reachable=true` и best-effort uptime. Это не power control: `power-off` и
`reboot` для `current_pc` остаются unsupported.

## Проверка качества

```powershell
pytest
ruff check .
```
