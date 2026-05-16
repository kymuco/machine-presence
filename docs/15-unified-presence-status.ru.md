# Unified Presence Status

Unified Presence Status отвечает на один главный вопрос: машина сейчас выглядит
доступной, недоступной, частично сломанной или состояние неизвестно.

Команда:

```bash
machine_presence --config examples/current_pc_mobile.toml presence current_pc
```

HTTP endpoint:

```text
GET /api/machines/{machine_id}/presence
```

Web UI использует этот endpoint для карточек машин и показывает:

- итоговый status: `online`, `offline`, `degraded`, `unknown`;
- confidence от `0.0` до `1.0`;
- `last_seen`, если есть свежий положительный сигнал;
- evidence list: из каких источников сделан вывод.

## Источники evidence

MVP агрегирует только read-only источники:

- `power_status`, если power adapter умеет безопасно читать status;
- `health_probe`, если у машины есть health adapter;
- `tailscale_status`, если настроен read-only Tailscale adapter;
- `remote_profiles`, если описаны remote session profiles.

Presence check не подтверждает и не выполняет опасные действия. Он не отправляет
Wake-on-LAN packet, не выключает ПК, не делает reboot и не отправляет HID input.

## Как читать статус

`online` означает, что хотя бы один надежный источник видит машину живой и нет
противоречащих offline/degraded сигналов.

`offline` означает, что read-only источники показывают выключенное или
недоступное состояние, и нет положительных сигналов.

`degraded` означает смешанную или частично сломанную картину. Например:

- power status говорит `power_off`, но health probe отвечает;
- Tailscale machine не найдена, но local health работает;
- probe вернул partial info;
- adapter вернул ошибку вместо нормального ответа.

`unknown` означает, что SDK не имеет достаточно evidence. Remote profiles сами
по себе не доказывают, что машина online: они показывают только наличие
настроенного пути подключения.

## Audit log

Unified Presence Status не пишет audit event при каждом refresh. Это сделано
намеренно, чтобы mobile UI мог обновлять карточки машин без засорения audit log.
Audit остается для явных действий: status/probe/power/open/screenshot/confirm.

## Ограничения

- Presence не заменяет remote desktop и не показывает экран.
- Presence не включает полностью выключенный ПК без WoL/smart plug/KVM-class
  hardware.
- Confidence не является криптографической гарантией. Это эвристика SDK на
  основе доступных адаптеров и их свежих read-only ответов.
