from __future__ import annotations

from dataclasses import dataclass, field

from machine_presence.core import (
    ActionType,
    MachineAction,
    MachineEndpoint,
    MachineState,
    ResultStatus,
)


@dataclass(slots=True)
class MockPowerController:
    initial_state: MachineState | str = MachineState.POWER_OFF
    _state: MachineState = field(init=False)

    def __post_init__(self) -> None:
        self._state = _coerce_machine_state(self.initial_state)

    def status(self, machine: MachineEndpoint) -> MachineAction:
        return _action(
            machine,
            ActionType.STATUS,
            ResultStatus.SUCCESS,
            result={"state": self._state.value},
            summary=f"{machine.name} mock power state is {self._state.value}.",
        )

    def power_on(self, machine: MachineEndpoint) -> MachineAction:
        self._state = MachineState.BOOTING
        return _action(
            machine,
            ActionType.POWER_ON,
            ResultStatus.SUCCESS,
            result={"state": self._state.value},
            summary=f"{machine.name} mock power-on accepted; state is booting.",
        )

    def power_off(self, machine: MachineEndpoint, *, confirmed: bool = False) -> MachineAction:
        if confirmed:
            self._state = MachineState.POWER_OFF
            return _action(
                machine,
                ActionType.POWER_OFF,
                ResultStatus.SUCCESS,
                result={"state": self._state.value},
                summary=f"{machine.name} mock power-off completed; state is power_off.",
            )

        return _confirmation_required_action(
            machine,
            ActionType.POWER_OFF,
            result={"state": self._state.value},
            summary=f"{machine.name} mock power-off requires confirmation; no power action ran.",
        )

    def reboot(self, machine: MachineEndpoint, *, confirmed: bool = False) -> MachineAction:
        if confirmed:
            self._state = MachineState.BOOTING
            return _action(
                machine,
                ActionType.REBOOT,
                ResultStatus.SUCCESS,
                result={"state": self._state.value},
                summary=f"{machine.name} mock reboot completed; state is booting.",
            )

        return _confirmation_required_action(
            machine,
            ActionType.REBOOT,
            result={"state": self._state.value},
            summary=f"{machine.name} mock reboot requires confirmation; no reboot ran.",
        )


@dataclass(frozen=True, slots=True)
class MockHealthProbe:
    reachable: bool = True

    def probe(self, machine: MachineEndpoint) -> MachineAction:
        status = ResultStatus.SUCCESS if self.reachable else ResultStatus.FAILED
        state = MachineState.OS_ONLINE if self.reachable else MachineState.OFFLINE
        summary = (
            f"{machine.name} responded to the mock health probe."
            if self.reachable
            else f"{machine.name} did not respond to the mock health probe."
        )
        return _action(
            machine,
            ActionType.PROBE,
            status,
            result={"reachable": self.reachable, "state": state.value},
            summary=summary,
        )


@dataclass(frozen=True, slots=True)
class MockRemoteSessionProvider:
    url: str

    def open_session(self, machine: MachineEndpoint) -> MachineAction:
        return _action(
            machine,
            ActionType.OPEN_REMOTE_SESSION,
            ResultStatus.SUCCESS,
            result={"url": self.url},
            summary=f"Mock remote session for {machine.name} is available at {self.url}.",
        )


@dataclass(frozen=True, slots=True)
class MockKVMController:
    screen_text: str = "mock-screen"

    def capture_screen(self, machine: MachineEndpoint) -> MachineAction:
        return _action(
            machine,
            ActionType.CAPTURE_SCREEN,
            ResultStatus.SUCCESS,
            result={
                "format": "text/plain",
                "content": f"{self.screen_text}:{machine.id}",
            },
            summary=f"Captured deterministic mock screen for {machine.name}.",
        )

    def send_key(
        self,
        machine: MachineEndpoint,
        key: str,
        *,
        confirmed: bool = False,
    ) -> MachineAction:
        if confirmed:
            return _action(
                machine,
                ActionType.SEND_KEY,
                ResultStatus.SUCCESS,
                result={"key": key, "sent": False},
                summary=f"Mock key '{key}' for {machine.name} accepted; no real input was sent.",
            )

        summary = f"Mock key '{key}' for {machine.name} requires confirmation; no input was sent."
        return _confirmation_required_action(
            machine,
            ActionType.SEND_KEY,
            result={"key": key, "sent": False},
            summary=summary,
        )

    def send_macro(
        self,
        machine: MachineEndpoint,
        keys: list[str],
        *,
        confirmed: bool = False,
    ) -> MachineAction:
        if confirmed:
            return _action(
                machine,
                ActionType.SEND_MACRO,
                ResultStatus.SUCCESS,
                result={"keys": list(keys), "sent": False},
                summary=f"Mock macro for {machine.name} accepted; no real input was sent.",
            )

        return _confirmation_required_action(
            machine,
            ActionType.SEND_MACRO,
            result={"keys": list(keys), "sent": False},
            summary=f"Mock macro for {machine.name} requires confirmation; no input was sent.",
        )


def _action(
    machine: MachineEndpoint,
    action_type: ActionType,
    status: ResultStatus,
    *,
    result: dict[str, object],
    summary: str,
) -> MachineAction:
    action = MachineAction(machine_id=machine.id, action_type=action_type)
    return action.with_result(status, result=result, summary=summary)


def _confirmation_required_action(
    machine: MachineEndpoint,
    action_type: ActionType,
    *,
    result: dict[str, object],
    summary: str,
) -> MachineAction:
    action = MachineAction(machine_id=machine.id, action_type=action_type)
    if action.requires_confirmation:
        return action.with_result(ResultStatus.PENDING_CONFIRMATION, result=result, summary=summary)
    return action.with_result(ResultStatus.SUCCESS, result=result, summary=summary)


def _coerce_machine_state(value: MachineState | str) -> MachineState:
    if isinstance(value, MachineState):
        return value
    return MachineState(value)
