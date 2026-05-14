from __future__ import annotations

from dataclasses import dataclass

from machine_presence.core import MachineAction, ResultStatus


@dataclass(frozen=True, slots=True)
class ConfirmationPolicy:
    def apply(self, action: MachineAction, *, confirmed: bool) -> MachineAction | None:
        if not action.requires_confirmation:
            return None
        if confirmed:
            return None
        return action.with_result(
            ResultStatus.PENDING_CONFIRMATION,
            result=action.result,
            summary=action.summary or "Action requires explicit confirmation.",
        )
