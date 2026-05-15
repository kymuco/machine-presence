# Wake-on-LAN adapter

Wake-on-LAN adapter добавляет первый реальный, но узко ограниченный power-flow:
отправку UDP magic packet для включения машины, у которой WoL заранее включен.

Adapter не выключает и не перезагружает ПК. Для `power_off` и `reboot` он
возвращает `unsupported`. Статус питания через WoL получить нельзя, поэтому
для проверки доступности нужно использовать `health_probe`.

## Пример конфигурации

```toml
[machines.home_pc]
name = "Home PC"
capabilities = ["power_control", "health_probe", "audit_log"]

[machines.home_pc.adapters.power]
kind = "wake_on_lan"
mac = "AA:BB:CC:DD:EE:FF"
broadcast = "255.255.255.255"
port = 9

[machines.home_pc.adapters.health]
kind = "mock"
reachable = false
```

Готовый пример находится в `examples/wake_on_lan.toml`.

## CLI flow

Без явного подтверждения `power-on` создает pending action request и не
отправляет пакет:

```powershell
machine_presence --config examples/wake_on_lan.toml power-on wol_pc
machine_presence --config examples/wake_on_lan.toml confirm <request_id>
```

Если подтверждение уже принято пользователем, можно выполнить действие одной
командой:

```powershell
machine_presence --config examples/wake_on_lan.toml power-on wol_pc --confirm
```

Эта команда отправляет реальный UDP magic packet в указанную сеть. Используйте
ее только с MAC-адресом и broadcast-адресом своей машины/сети.

## Ограничения

- Wake-on-LAN должен быть включен в BIOS/UEFI, настройках сетевой карты и,
  иногда, в настройках ОС.
- WoL срабатывает не всегда: питание, режим сна, драйвер, роутер, Wi-Fi/Ethernet
  и энергосбережение могут блокировать wake packet.
- Через другой город или страну WoL обычно требует VPN, router relay, Tailscale
  subnet/router-сценарий или отдельное устройство внутри LAN. Сам SDK в MVP не
  настраивает такие relay-схемы.
- WoL не заменяет KVM. Он не показывает BIOS, не дает HDMI capture и не умеет
  нажимать клавиши до загрузки ОС.
- Adapter не проверяет, включилась ли машина. После `power-on` используйте
  `status`/`probe`, Tailscale status или remote session profile, если они
  настроены отдельно.
