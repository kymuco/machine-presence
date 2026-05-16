# Документация Machine Presence SDK

Это индекс документации для MVP `0.1.0`. Проект сейчас является software-first
SDK: он помогает описывать машины, проверять их состояние, открывать профили
удаленного доступа, вести audit log и безопасно готовить будущие power/KVM
адаптеры.

## Быстрый путь

1. [From zero to phone control](12-zero-to-phone-control.ru.md)
2. [Current PC init wizard](13-current-pc-init-wizard.ru.md)
3. [Production token setup](10-production-token-setup.ru.md)
4. [Network diagnostics](11-network-diagnostics.ru.md)
5. [MVP release checklist](14-mvp-release-checklist.ru.md)

## Что работает сейчас

- Mock machines без реального железа.
- Config loading из TOML.
- CLI `machine_presence`.
- FastAPI HTTP API.
- Mobile-friendly web UI.
- UI session token и stricter bind warnings.
- Phone connection panel с best URL и QR.
- Audit log.
- Local software health adapter для текущего ПК.
- Read-only Tailscale status adapter.
- Remote session profiles: URL, RustDesk, RDP, VNC, SSH, instruction.
- Local heartbeat marker.
- Safe autostart helpers для Windows Scheduled Tasks и Linux systemd user.
- Network health probes: TCP и HTTP.
- Wake-on-LAN и generic HTTP power adapters как опциональные adapters.
- Unified Presence Status: `online`, `offline`, `degraded`, `unknown`.

## Что требует железа или out-of-band канала

- Гарантированно включить полностью выключенный ПК.
- Видеть BIOS/UEFI.
- Нажимать клавиши до загрузки ОС.
- Делать HDMI/KVM capture.
- Восстанавливать доступ, если ОС или remote desktop client не загрузились.

Для этого позже нужны Wake-on-LAN, smart plug, power board, Xiaomi/Mi Home
устройство, JetKVM, PiKVM, Luckfox PicoKVM, BMC/IPMI или другой out-of-band
канал. Machine Presence SDK готовит интерфейсы для таких adapters, но не
притворяется, что software-only MVP заменяет железо.

## Разделы

- [MVP overview](01-mvp-overview.ru.md)
- [Phone control setup](02-phone-control-setup.ru.md)
- [Security model](03-security-model.ru.md)
- [Adapter roadmap](04-adapter-roadmap.ru.md)
- [Autostart helper](05-autostart.ru.md)
- [Current PC mobile demo](06-current-pc-mobile-demo.ru.md)
- [Wake-on-LAN adapter](06-wake-on-lan.ru.md)
- [Generic HTTP power adapter](07-http-power-adapter.ru.md)
- [Network health probes](08-network-probes.ru.md)
- [Network access troubleshooting](09-network-access-troubleshooting.ru.md)
- [Production token setup](10-production-token-setup.ru.md)
- [Network diagnostics](11-network-diagnostics.ru.md)
- [From zero to phone control](12-zero-to-phone-control.ru.md)
- [Current PC init wizard](13-current-pc-init-wizard.ru.md)
- [MVP release checklist](14-mvp-release-checklist.ru.md)
- [Unified Presence Status](15-unified-presence-status.ru.md)

## Release gate

Перед остановкой или tag/release:

```bash
ruff check .
pytest
python -m pip wheel . --no-deps -w dist-smoke
```

CI выполняет эти же проверки на Linux и Windows для Python 3.11 и 3.12.
