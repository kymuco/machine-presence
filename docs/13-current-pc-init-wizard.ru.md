# Current PC init wizard

`machine_presence init current-pc` генерирует безопасный стартовый профиль для
управления текущим ПК с телефона.

Команда не запускает server, не ставит автозапуск, не включает Wake-on-LAN, не
управляет питанием и не меняет настройки ОС. Она только создаёт локальные файлы
и печатает следующие команды.

## Быстрый старт

Из корня проекта:

```bash
machine_presence init current-pc
```

По умолчанию будут созданы:

- `.machine_presence/current_pc.toml`;
- `.machine_presence/control-token.txt`.

Raw token не печатается в терминал. Его нужно открыть локально только для ввода
в web UI на телефоне.

Команда также напечатает:

- рекомендуемый `machine_presence serve ...`;
- рекомендуемый `machine_presence doctor ...`;
- URL для телефона, например `http://192.0.2.10:8765`.

## Что попадает в config

Generated config содержит:

- machine `current_pc`;
- `local` health adapter;
- `local_configured` remote adapter;
- read-only `tailscale_status` adapter, если не передан `--no-tailscale`;
- remote profile `web_ui`;
- remote profile `chrome_remote_desktop`;
- audit log path `.machine_presence/current_pc-audit.jsonl`.

Опасные hardware actions не включаются. В generated profile нет power adapter,
KVM adapter или HID adapter.

## Рекомендуемый flow

```bash
machine_presence init current-pc
machine_presence doctor --config .machine_presence/current_pc.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
machine_presence serve --config .machine_presence/current_pc.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

На телефоне откройте URL, который напечатал wizard, и введите token из
`.machine_presence/control-token.txt`.

## Полезные options

Свой путь config:

```bash
machine_presence init current-pc --output machine_presence.toml
```

Свой host:

```bash
machine_presence init current-pc --host 192.0.2.10
```

Без Tailscale adapter:

```bash
machine_presence init current-pc --no-tailscale
```

Перезаписать generated files:

```bash
machine_presence init current-pc --force
```

`--force` перезаписывает и config, и token file. Не используйте его, если старый
token уже прописан в автозапуске или сохранён на телефоне.

## Ограничения

Wizard не проверяет, что Chrome Remote Desktop установлен и залогинен. Он только
создаёт Machine Presence profile с инструкцией.

Wizard не исправляет сеть автоматически. Если телефон не видит web UI, дальше
используйте:

```bash
machine_presence network-info --config .machine_presence/current_pc.toml --port 8765
machine_presence doctor --config .machine_presence/current_pc.toml --host 192.0.2.10 --port 8765 --token-file .machine_presence/control-token.txt
```

Без Wake-on-LAN, smart plug, power board или KVM этот profile остаётся
software-level управлением: статус, heartbeat, remote session instruction,
audit log и web UI.
