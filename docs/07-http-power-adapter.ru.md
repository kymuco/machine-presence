# Generic HTTP power adapter

Generic HTTP power adapter нужен для простых локальных relay/API, которые уже
умеют выполнять power-команды через HTTP. SDK вызывает только явно настроенные
routes и не хранит секреты в `machine_presence.toml`.

## Пример конфигурации

```toml
[machines.home_pc.adapters.power]
kind = "http_power"
base_url = "http://192.168.1.50"
token_env = "HOME_PC_POWER_TOKEN"
timeout_seconds = 5.0

[machines.home_pc.adapters.power.routes]
power_on = "/power/on"
power_off = "/power/off"
reboot = "/power/reboot"
status = "/power/status"
```

Token хранится только в переменной окружения:

```powershell
$env:HOME_PC_POWER_TOKEN = "dev-token"
machine_presence --config examples/http_power.toml power-on http_power_pc
machine_presence --config examples/http_power.toml confirm <request_id>
```

`power-on`, `power-off` и `reboot` в runtime проходят через confirmation
workflow. `status` выполняет `GET`, остальные routes выполняются как `POST`.

## Поведение ошибок

- Если token-env задан, но переменная окружения не установлена, HTTP-запрос не
  отправляется, а action возвращает `failed`.
- HTTP `4xx/5xx` возвращается как `failed`, без traceback.
- Timeout и connection errors возвращаются как `failed`; для `status` result
  дополнительно содержит `state = "degraded"`.
- Adapter не пишет raw token в summary/result/audit. Ответ relay фильтруется:
  сохраняются только безопасные поля вроде `state`, `power_state`, `reachable`,
  `status`, `ok`.

## Security

Не выставляйте HTTP relay напрямую в интернет. Для доступа из другого города
используйте VPN/Tailscale или другой защищенный канал, а сам relay держите в
локальной сети. Token в этом adapter не является полноценной cloud-auth
моделью; это минимальная защита MVP для уже доверенного канала.

Не кладите token, password или API key в `base_url`, routes или metadata.
Используйте только `token_env`.
