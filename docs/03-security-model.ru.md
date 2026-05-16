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

Для доступа с телефона пользователь явно выбирает конкретный приватный адрес,
например Tailscale/LAN IP:

```powershell
machine_presence network-info --config examples/machine_presence.toml --port 8765
machine_presence serve --config examples/machine_presence.toml --host 192.0.2.10 --port 8765 --token dev-token
```

`dev-token` РїРѕРґС…РѕРґРёС‚ С‚РѕР»СЊРєРѕ РґР»СЏ Р±С‹СЃС‚СЂРѕРіРѕ С‚РµСЃС‚Р°. Р”Р»СЏ СЂРµР°Р»СЊРЅРѕРіРѕ РґРѕСЃС‚СѓРїР°
СЃРіРµРЅРµСЂРёСЂСѓР№С‚Рµ РґР»РёРЅРЅС‹Р№ token Рё С…СЂР°РЅРёС‚Рµ РµРіРѕ РІ Р»РѕРєР°Р»СЊРЅРѕРј С„Р°Р№Р»Рµ:

```bash
machine_presence token generate --output .machine_presence/control-token.txt
machine_presence serve --config examples/machine_presence.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

Если host не `127.0.0.1`, token обязателен. Без token сервер не стартует.
Если host равен `0.0.0.0`, дополнительно нужен `--allow-public-bind`, потому
что это wildcard bind на все сетевые интерфейсы. Используйте его только как
fallback в приватной сети:

```bash
machine_presence serve --config examples/machine_presence.toml --host 0.0.0.0 --port 8765 --token-file .machine_presence/control-token.txt --allow-public-bind
```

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
machine_presence serve --config examples/machine_presence.toml --host 192.0.2.10 --port 8765
```

Для постоянного запуска предпочтительнее `--token-file`, чтобы token не
попадал в history шелла и autostart scripts.

Token можно ротировать локально:

```bash
machine_presence token rotate --token-file .machine_presence/control-token.txt
```

Ротация создает backup старого token в `.machine_presence/control-token.txt.bak`
и не печатает новый token в терминал. После ротации нужно перезапустить
`machine_presence serve`, потому что running server читает token только при
старте. CLI-ротация может выполняться без работающего server и не гарантирует
server-side audit event; сам доступ к control API продолжает попадать в audit log.

`/api/health` остается публичным, чтобы можно было быстро проверить доступность
сервера. Остальные API endpoints требуют token, если token настроен.

## Web UI token handling

Mobile web UI не сохраняет token в `localStorage`. Пользователь вводит raw
control token только в поле входа, после чего UI вызывает:

```text
POST /api/auth/session
```

Server проверяет control token и возвращает short-lived session token. По
умолчанию session token живет 30 минут. После этого web UI использует именно
session token в `Authorization: Bearer ...`, а raw control token не хранится в
JS-состоянии и не используется для каждого API-запроса.

Session token держится только в memory JS runtime текущей вкладки. После
обновления страницы, истечения session token или перезапуска server token нужно
ввести снова. Refresh/revoke endpoint не добавлен в этот PR.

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
role-based access, short-lived UI sessions, network policy и hardening
конкретных hardware adapters.

## Дополнительное усиление mobile UI

В текущем MVP control token используется без OAuth, user accounts, cloud auth и database auth. При этом сервер хранит в памяти только hash token, а не raw token. Проверка bearer token выполняется сравнением hash.

Публичный endpoint без секретов:

```text
GET /api/security/status
GET /api/phone/connection
```

Он возвращает:

- `auth_enabled`;
- `bind_host`;
- `public_bind`;
- `wildcard_bind`;
- `token_required`;
- `session_tokens_enabled`;
- `session_ttl_seconds`;
- `audit_enabled`.

Mobile web UI показывает security status и warning banner, если server запущен
вне `127.0.0.1`. Для `0.0.0.0` banner становится более заметным high-risk
предупреждением. CLI также блокирует `0.0.0.0` без `--allow-public-bind` и
печатает усиленный warning при таком запуске:

```powershell
machine_presence serve --config examples/machine_presence.toml --host 0.0.0.0 --port 8765 --token dev-token --allow-public-bind
```

Failed auth attempts ограничиваются in-memory rate limit. Ответы на auth failures намеренно общие и не раскрывают, отсутствует token или он неверный.

Audit events проходят redaction для распространённых секретов: bearer token, `token=...`, `access_token=...`, `api_key=...`, `secret=...`, `password=...`.

`/api/phone/connection` нужен для phone UX: он показывает лучший phone URL,
connection path и QR-code. Endpoint не возвращает token и не выполняет control
actions, но может раскрывать приватные LAN/Tailscale адреса, если server уже
доступен в этой сети. Не публикуйте Machine Presence port в интернет.
