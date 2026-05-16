# From zero to phone control

Этот сценарий поднимает рабочий software-MVP без KVM и без железок для питания:

```text
Телефон -> Tailscale/private network -> Machine Presence Web UI -> Chrome Remote Desktop
```

## Быстрый путь

Если нужен рабочий private profile для текущего ПК, начните с wizard:

```bash
machine_presence init current-pc
```

Он создаст `.machine_presence/current_pc.toml`, создаст или переиспользует
`.machine_presence/control-token.txt`, выберет рекомендуемый bind host и
напечатает команды `doctor` и `serve`.

## 1. Подготовить ПК

Установите:

- Python 3.11+;
- Machine Presence SDK;
- Tailscale или другой приватный сетевой канал;
- Chrome Remote Desktop.

Из корня репозитория:

```bash
python -m pip install -e ".[dev]"
machine_presence --version
```

## 2. Подготовить телефон

Установите:

- Tailscale app или клиент выбранной приватной сети;
- Chrome Remote Desktop app;
- обычный браузер.

Телефон и ПК должны видеть друг друга через приватный адрес. Для Tailscale это
обычно адрес вида `192.0.2.10` или MagicDNS name.

## 3. Проверить config

```bash
machine_presence --config examples/current_pc_mobile.toml machines
machine_presence --config examples/current_pc_mobile.toml sessions current_pc
```

В sessions должны быть:

- `web_ui`;
- `chrome_remote_desktop`.

## 4. Создать token

```bash
machine_presence token generate --output .machine_presence/control-token.txt
```

Token не хранится в `machine_presence.toml` и не должен попадать в git.

## 5. Найти правильный адрес

```bash
machine_presence network-info --config examples/current_pc_mobile.toml --port 8765
```

Если команда показывает Tailscale IPv4, используйте его как `--host`. Это лучше,
чем `0.0.0.0`, потому что server слушает конкретный приватный интерфейс.

## 6. Проверить запуск

```bash
machine_presence doctor --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

Warnings по старому heartbeat допустимы, если server сейчас не запущен. Blocking
problem — это, например, open bind без token или невалидный config.

Doctor также проверяет, что в config есть remote session profiles и profile
`chrome_remote_desktop` для Chrome Remote Desktop flow.

Если doctor видит проблему, смотрите строки `fix`. Они дают конкретные
следующие действия: создать token file, выбрать более безопасный bind host,
освободить port, добавить remote profile или запустить `serve`.

## 7. Запустить Machine Presence Web UI

```bash
machine_presence serve --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

Откройте на телефоне:

```text
http://192.0.2.10:8765
```

Введите token из `.machine_presence/control-token.txt`.

UI держит token только в памяти текущей вкладки. Панель автоматически обновляет
heartbeat, machine status, pending actions и audit log примерно каждые 15
секунд. Если нужно остановить периодические запросы, выключите `Auto refresh`.
`Refresh Audit` показывает время последнего обновления, чтобы было понятно,
что кнопка действительно сработала.

Если UI открыт на самом ПК, панель `Phone Connection` показывает live API
status, лучший путь подключения, copyable phone URL и QR-code. QR можно
отсканировать телефоном вместо ручного ввода адреса. QR создается локально,
без CDN и сторонних QR-сервисов.

## 8. Открыть remote desktop

В Machine Presence UI откройте profile `Chrome Remote Desktop`. Он покажет
инструкцию. Затем переключитесь в Chrome Remote Desktop app и подключитесь к
`home-pc`.

Machine Presence не запускает Chrome Remote Desktop и не управляет Google auth.
Защита remote desktop остаётся на стороне Chrome Remote Desktop и вашего Google
аккаунта.

## 9. Включить автозапуск

Сначала dry-run:

```bash
machine_presence autostart install-windows --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

Если script выглядит правильно:

```bash
machine_presence autostart install-windows --config examples/current_pc_mobile.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt --confirm
```

Для Linux используйте `install-systemd`.

## Граница MVP

Можно:

- видеть local health;
- видеть heartbeat;
- открывать web UI с телефона;
- видеть Chrome Remote Desktop instruction;
- читать Tailscale status;
- смотреть audit log;
- подготовить автозапуск.

Нельзя без железа:

- включить полностью выключенный ПК, если Wake-on-LAN/smart plug не настроены;
- увидеть BIOS/UEFI;
- нажимать клавиши до старта ОС;
- восстановить доступ, если ОС или Chrome Remote Desktop не поднялись.
