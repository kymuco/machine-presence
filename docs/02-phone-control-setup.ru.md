# Управление с телефона

Этот сценарий позволяет запустить Machine Presence SDK на ПК и открыть web UI
с телефона в локальной сети или через Tailscale. В MVP управление работает на
mock machines и software-local статусе, без реального выключения или
перезагрузки компьютера.

## 1. Установить зависимости

Из корня репозитория:

```powershell
python -m pip install -e ".[dev]"
```

## 2. Запустить сервер для локального теста

По умолчанию сервер слушает только `127.0.0.1`:

```powershell
machine_presence serve --config examples/machine_presence.toml
```

Откройте на этом же ПК:

```text
http://127.0.0.1:8765/
```

## 3. Запустить сервер для телефона в LAN

Для телефона нужно явно открыть bind на сетевой интерфейс и обязательно задать
control token:

```powershell
machine_presence serve --config examples/machine_presence.toml --host 0.0.0.0 --port 8765 --token dev-token
```

Р”Р»СЏ Р±С‹СЃС‚СЂРѕРіРѕ С‚РµСЃС‚Р° `dev-token` РЅРѕСЂРјР°Р»РµРЅ. Р”Р»СЏ СЂРµР°Р»СЊРЅРѕРіРѕ РґРѕСЃС‚СѓРїР° СЃ
С‚РµР»РµС„РѕРЅР° Р»СѓС‡С€Рµ СЃРѕР·РґР°С‚СЊ token file:

```bash
machine_presence token generate --output .machine_presence/control-token.txt
machine_presence serve --config examples/machine_presence.toml --host 0.0.0.0 --port 8765 --token-file .machine_presence/control-token.txt
```

С телефона откройте:

```text
http://<PC_LOCAL_IP>:8765/
```

В поле Control Token введите:

```text
dev-token
```

После этого можно проверить:

- список машин;
- Refresh status;
- Probe;
- Power on;
- Power off и Reboot через browser confirmation;
- Open remote session;
- Screenshot mock data;
- последние audit events.

## 4. Как узнать локальный IP

На Windows:

```powershell
ipconfig
```

Ищите IPv4 address активного Wi-Fi/Ethernet adapter.

На Linux:

```bash
ip addr
```

## 5. Tailscale позже

Machine Presence SDK в MVP не настраивает Tailscale самостоятельно. Если
Tailscale уже установлен и работает, можно открыть адрес вида:

```text
http://<tailscale-ip-or-hostname>:8765/
```

Запуск SDK такой же:

```powershell
machine_presence serve --config examples/machine_presence.toml --host 0.0.0.0 --port 8765 --token dev-token
```

Не пробрасывайте этот порт в публичный интернет. Для удаленного доступа лучше
использовать приватную сеть вроде Tailscale и bearer token.

## 6. Важное ограничение

Кнопки power в mock UI не управляют настоящим питанием. Они меняют только
in-memory состояние mock adapter внутри запущенного процесса SDK.
