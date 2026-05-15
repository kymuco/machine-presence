# Модель безопасности MVP

Machine Presence SDK должен быть безопасным по умолчанию. MVP рассчитан на
локальную разработку и controlled LAN/Tailscale сценарии, а не на публичную
панель управления в интернете.

## Bind policy

По умолчанию:

```powershell
machine_presence serve --config examples/machine_presence.toml
```

сервер bind-ится на:

```text
127.0.0.1:8765
```

Для доступа с телефона пользователь явно выбирает:

```powershell
machine_presence serve --config examples/machine_presence.toml --host 0.0.0.0 --port 8765 --token dev-token
```

`dev-token` РїРѕРґС…РѕРґРёС‚ С‚РѕР»СЊРєРѕ РґР»СЏ Р±С‹СЃС‚СЂРѕРіРѕ С‚РµСЃС‚Р°. Р”Р»СЏ СЂРµР°Р»СЊРЅРѕРіРѕ РґРѕСЃС‚СѓРїР°
СЃРіРµРЅРµСЂРёСЂСѓР№С‚Рµ РґР»РёРЅРЅС‹Р№ token Рё С…СЂР°РЅРёС‚Рµ РµРіРѕ РІ Р»РѕРєР°Р»СЊРЅРѕРј С„Р°Р№Р»Рµ:

```bash
machine_presence token generate --output .machine_presence/control-token.txt
machine_presence serve --config examples/machine_presence.toml --host 0.0.0.0 --port 8765 --token-file .machine_presence/control-token.txt
```

Если host не `127.0.0.1`, token обязателен. Без token сервер не стартует.

## Token auth

Protected API endpoints требуют:

```text
Authorization: Bearer <token>
```

Token можно передать:

```powershell
machine_presence serve --config examples/machine_presence.toml --token dev-token
```

или через environment variable:

```powershell
$env:MACHINE_PRESENCE_CONTROL_TOKEN = "dev-token"
machine_presence serve --config examples/machine_presence.toml --host 0.0.0.0 --port 8765
```

Р”Р»СЏ РїРѕСЃС‚РѕСЏРЅРЅРѕРіРѕ Р·Р°РїСѓСЃРєР° РїСЂРµРґРїРѕС‡С‚РёС‚РµР»СЊРЅРµРµ `--token-file`, С‡С‚РѕР±С‹ token РЅРµ
РїРѕРїР°РґР°Р» РІ history С€РµР»Р»Р° Рё autostart scripts.

`/api/health` остается публичным, чтобы можно было быстро проверить доступность
сервера. Остальные API endpoints требуют token, если token настроен.

## Web UI token handling

Mobile web UI не сохраняет token в `localStorage`. Token держится только в
memory JS runtime текущей вкладки. После обновления страницы token нужно ввести
снова.

## Confirmation policy

Опасные действия требуют confirmation:

- `power_off`;
- `reboot`;
- `send_key`;
- `send_macro`.

В web UI это реализовано через browser `confirm()`. В HTTP API такие действия
можно подтвердить JSON body:

```json
{"confirmed": true}
```

Без confirmation runtime возвращает `pending_confirmation`.

## Audit log

Каждое runtime action пишет audit event. По умолчанию:

```text
.machine_presence/audit.jsonl
```

Audit log append-only на уровне SDK: новые события дописываются в конец JSONL.
Если запись audit log падает, action возвращает понятную ошибку и `failed`
status вместо тихого игнорирования.

## Чего MVP не делает

- Не открывает порт в интернет.
- Не настраивает Tailscale.
- Не хранит пользователей, роли и долгоживущие sessions.
- Не выполняет реальный shutdown/reboot.
- Не отправляет данные во внешние сервисы.

Для production-grade удаленного управления позже нужны TLS, user management,
role-based access, token rotation, network policy и hardening конкретных
hardware adapters.

## Дополнительное усиление mobile UI

В текущем MVP control token используется без OAuth, user accounts, cloud auth и database auth. При этом сервер хранит в памяти только hash token, а не raw token. Проверка bearer token выполняется сравнением hash.

Публичный endpoint без секретов:

```text
GET /api/security/status
```

Он возвращает:

- `auth_enabled`;
- `bind_host`;
- `public_bind`;
- `token_required`;
- `audit_enabled`.

Mobile web UI показывает security status и warning banner, если server запущен вне `127.0.0.1`, например на `0.0.0.0`. CLI также печатает warning при таком запуске:

```powershell
machine_presence serve --config examples/machine_presence.toml --host 0.0.0.0 --port 8765 --token dev-token
```

Failed auth attempts ограничиваются in-memory rate limit. Ответы на auth failures намеренно общие и не раскрывают, отсутствует token или он неверный.

Audit events проходят redaction для распространённых секретов: bearer token, `token=...`, `access_token=...`, `api_key=...`, `secret=...`, `password=...`.
