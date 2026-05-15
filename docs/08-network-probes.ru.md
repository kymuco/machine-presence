# Network health probes

Network probes проверяют доступность машины или сервиса без hardware-specific
интеграций. В PR19 добавлены TCP и HTTP probes. Ping пока не включен: безопасный
кроссплатформенный ping без shell-зависимостей и прав на raw sockets лучше
оформить отдельным adapter-ом позже.

## TCP probe

TCP probe открывает TCP connection к `host:port` с обязательным timeout.

```toml
[machines.home_pc.adapters.health]
kind = "tcp"
host = "home-pc.tailnet-name.ts.net"
port = 8765
timeout_seconds = 2.0
```

Успешное соединение возвращает `success` и `state = "remote_access_ready"`.
Connection refused возвращает `failed` и `state = "offline"`. Timeout и другие
сетевые ошибки возвращают `failed` и `state = "degraded"`.

## HTTP probe

HTTP probe выполняет `GET` на указанный URL и сравнивает status code с
`expected_status`.

```toml
[machines.web_panel.adapters.health]
kind = "http"
url = "http://127.0.0.1:8765/api/health"
expected_status = 200
timeout_seconds = 2.0
```

Успешный expected status возвращает `success` и `state =
"remote_access_ready"`. Неожиданный HTTP status возвращает `failed` и `state =
"degraded"`. Connection refused возвращает `offline`, timeout возвращает
`degraded`.

## Проверка

```powershell
machine_presence --config examples/network_probes.toml probe tcp_service
machine_presence --config examples/network_probes.toml probe http_service
```

Network probes не выполняют power actions и не заменяют KVM. Они только
показывают, доступен ли сетевой сервис.
