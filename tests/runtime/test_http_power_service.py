from __future__ import annotations

from collections.abc import Mapping

from machine_presence.adapters import (
    AdapterBundle,
    AdapterRegistry,
    HttpPowerController,
    HttpPowerResponse,
    HttpPowerRoutes,
)
from machine_presence.audit import InMemoryAuditSink
from machine_presence.core import Capabilities, MachineEndpoint, MachineRegistry, ResultStatus
from machine_presence.runtime import MachinePresenceService


class FakeHttpPowerTransport:
    def __init__(self, response: HttpPowerResponse | None = None) -> None:
        self.response = response or HttpPowerResponse(status_code=200, body=b'{"state":"booting"}')
        self.calls: list[dict[str, object]] = []

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str],
        timeout_seconds: float,
    ) -> HttpPowerResponse:
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": dict(headers),
                "timeout_seconds": timeout_seconds,
            }
        )
        return self.response


def test_http_power_on_requires_confirmation_before_http_request() -> None:
    transport = FakeHttpPowerTransport()
    audit_sink = InMemoryAuditSink()
    service = _service(transport=transport, audit_sink=audit_sink)

    pending = service.power_on("home_pc")
    request_id = pending.result["request_id"]
    executed = service.confirm_action(request_id)

    assert pending.status is ResultStatus.PENDING_CONFIRMATION
    assert transport.calls == [
        {
            "method": "POST",
            "url": "http://relay.local/power/on",
            "headers": {
                "Accept": "application/json",
                "Authorization": "Bearer secret-token",
                "User-Agent": "machine-presence-sdk",
            },
            "timeout_seconds": 2.0,
        }
    ]
    assert executed.status is ResultStatus.SUCCESS
    assert executed.result["request_id"] == request_id
    assert audit_sink.events[0].result_status is ResultStatus.PENDING_CONFIRMATION
    assert audit_sink.events[1].result_status is ResultStatus.SUCCESS


def test_http_power_audit_never_contains_token() -> None:
    token = "secret-token"
    transport = FakeHttpPowerTransport(
        response=HttpPowerResponse(
            status_code=200,
            body=b'{"state":"booting","token":"secret-token","status":"accepted"}',
        )
    )
    audit_sink = InMemoryAuditSink()
    service = _service(transport=transport, audit_sink=audit_sink, token=token)

    action = service.power_on("home_pc", confirmed=True)
    audit_payload = [event.to_dict() for event in audit_sink.events]

    assert action.status is ResultStatus.SUCCESS
    assert token not in str(action.to_dict())
    assert token not in str(audit_payload)


def test_http_power_off_confirmation_executes_http_request() -> None:
    transport = FakeHttpPowerTransport(response=HttpPowerResponse(status_code=202))
    service = _service(transport=transport)

    pending = service.power_off("home_pc")
    executed = service.confirm_action(pending.result["request_id"])

    assert pending.status is ResultStatus.PENDING_CONFIRMATION
    assert executed.status is ResultStatus.SUCCESS
    assert transport.calls[0]["method"] == "POST"
    assert transport.calls[0]["url"] == "http://relay.local/power/off"


def _service(
    *,
    transport: FakeHttpPowerTransport,
    audit_sink: InMemoryAuditSink | None = None,
    token: str = "secret-token",
) -> MachinePresenceService:
    machine = MachineEndpoint(
        id="home_pc",
        name="Home PC",
        capabilities=Capabilities(power_control=True),
    )
    return MachinePresenceService(
        MachineRegistry([machine]),
        AdapterRegistry(
            {
                "home_pc": AdapterBundle(
                    power=HttpPowerController(
                        base_url="http://relay.local",
                        routes=HttpPowerRoutes(
                            power_on="/power/on",
                            power_off="/power/off",
                            reboot="/power/reboot",
                            status="/power/status",
                        ),
                        token_env="HOME_PC_POWER_TOKEN",
                        timeout_seconds=2.0,
                        transport=transport,
                        env={"HOME_PC_POWER_TOKEN": token},
                    ),
                    power_kind="http_power",
                )
            }
        ),
        audit_sink=audit_sink or InMemoryAuditSink(),
    )
