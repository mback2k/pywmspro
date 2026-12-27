import asyncio
import logging
from collections.abc import Mapping
from types import MappingProxyType

from .action import Action
from .const import (
    WMS_WebControl_pro_API_actionDescription,
    WMS_WebControl_pro_API_actionType,
    WMS_WebControl_pro_API_animationType,
    WMS_WebControl_pro_API_drivingCause,
)
from .room import Room

_LOGGER = logging.getLogger(__name__)


class Destination:
    def __init__(
        self, control, id: int, names: list, actions: list, animationType: int
    ) -> None:
        self._control = control
        self._id = id
        self._names = names
        self._persist = (control._persist / str(id)) if control._persist else None
        self._actions = {action["id"]: Action(self, **action) for action in actions}
        self._animationType = WMS_WebControl_pro_API_animationType(animationType)
        self._drivingCause = WMS_WebControl_pro_API_drivingCause.Unknown
        self._unknownProducts = {}
        self._heartbeatError = None
        self._blocking = None
        self._available = False
        self._status = {}

    def __str__(self) -> str:
        return self.name

    def __repr__(self) -> str:
        return f"<Destination {self.id}: {self}>"

    def __eq__(self, other) -> bool:
        return self.id == other.id

    def __hash__(self) -> int:
        return hash(self.id)

    # --- Properties ---

    @property
    def host(self) -> str:
        return self._control.host

    @property
    def id(self) -> int:
        return self._id

    @property
    def name(self) -> str:
        return self._names[0]

    @property
    def actions(self) -> dict:
        return self._actions

    @property
    def animationType(self) -> WMS_WebControl_pro_API_animationType:
        return self._animationType

    @property
    def drivingCause(self) -> WMS_WebControl_pro_API_drivingCause:
        return self._drivingCause

    @property
    def room(self) -> Room | None:
        for room in self._control.rooms.values():
            if self._id in room._destination_ids:
                return room
        return None

    @property
    def available(self) -> bool:
        return self._available and not (self._heartbeatError or self._blocking)

    @property
    def status(self) -> Mapping:
        return MappingProxyType(self._status)

    # --- Public methods ---

    async def refresh(
        self,
        retries: int = 3,
        retry_interval: float = 1,
        retry_errors: tuple[int, ...] = (0x50005,),
    ) -> bool:
        if retries < 1:
            raise ValueError("retries must be at least 1")

        # Keep the last known availability until the refresh outcome is known.
        refresh_succeeded = False
        try:
            for action in self._actions.values():
                await action.sync()

            for attempt in range(retries):
                status = await self._control._getStatus(self._id)
                if not status:
                    _LOGGER.warning(
                        "Failed to get status for %s (%s)", self, self._id
                    )
                    return False

                errors = status.get("errors", []) or []
                only_retryable_errors = bool(errors) and all(
                    err in retry_errors for err in errors
                )
                if only_retryable_errors and attempt + 1 < retries:
                    _LOGGER.warning(
                        "Retryable errors for %s (%s): %s", self, self._id, errors
                    )
                    await asyncio.sleep(retry_interval)
                    continue

                # Update the internal status with the latest retrieved status,
                # including any errors and details retrieved from the status.
                self._status = status

                if errors:
                    if only_retryable_errors:
                        _LOGGER.warning(
                            "Retryable errors remain for %s (%s): %s",
                            self,
                            self._id,
                            errors,
                        )
                    else:
                        _LOGGER.error(
                            "Non-retryable errors for %s (%s): %s",
                            self,
                            self._id,
                            errors,
                        )
                    return False

                details = status.get("details")
                if not isinstance(details, list):
                    _LOGGER.warning(
                        "No details in status for %s (%s)", self, self._id
                    )
                    return False

                break
            else:
                _LOGGER.warning(
                    "Failed to get status for %s (%s) after %s retries",
                    self,
                    self._id,
                    retries,
                )
                return False

            for detail in self._status.get("details", []):
                if not isinstance(detail, dict):
                    _LOGGER.warning(
                        "Invalid detail in status for %s (%s): %s",
                        self,
                        self._id,
                        detail,
                    )
                    continue

                if detail.get("destinationId") != self._id or "data" not in detail:
                    continue

                data = detail["data"]
                if not isinstance(data, dict):
                    _LOGGER.warning(
                        "Invalid data in status for %s (%s): %s",
                        self,
                        self._id,
                        data,
                    )
                    continue

                # Mark the destination as available since we have valid data.
                refresh_succeeded = True

                if "drivingCause" in data:
                    try:
                        self._drivingCause = WMS_WebControl_pro_API_drivingCause(
                            data["drivingCause"]
                        )
                    except (TypeError, ValueError):
                        self._drivingCause = (
                            WMS_WebControl_pro_API_drivingCause.Unknown
                        )

                if "heartbeatError" in data:
                    self._heartbeatError = data["heartbeatError"]

                if "blocking" in data:
                    self._blocking = data["blocking"]

                productData = data.get("productData", [])
                if not isinstance(productData, list):
                    _LOGGER.warning(
                        "Invalid productData in status for %s (%s): %s",
                        self,
                        self._id,
                        productData,
                    )
                    continue

                for product in productData:
                    if not isinstance(product, dict):
                        _LOGGER.warning(
                            "Invalid productData in status for %s (%s): %s",
                            self,
                            self._id,
                            product,
                        )
                        continue

                    actionId = product.get("actionId")
                    value = product.get("value")
                    if actionId in self._actions and isinstance(value, dict):
                        self._actions[actionId]._update_params(value)
                        continue

                    _LOGGER.warning(
                        "Unknown actionId %s in productData for %s (%s)",
                        actionId,
                        self,
                        self._id,
                    )
                    self._unknownProducts[actionId] = product

            return refresh_succeeded
        finally:
            self._available = refresh_succeeded

    def hasAction(
        self,
        actionDescription: WMS_WebControl_pro_API_actionDescription,
        actionType: WMS_WebControl_pro_API_actionType | None = None,
    ) -> bool:
        for action in self._actions.values():
            if action.actionDescription == actionDescription and (
                actionType is None or actionType == action.actionType
            ):
                return True
        return False

    def action(
        self,
        actionDescription: WMS_WebControl_pro_API_actionDescription,
        actionType: WMS_WebControl_pro_API_actionType | None = None,
    ) -> Action:
        for action in self._actions.values():
            if action.actionDescription == actionDescription and (
                actionType is None or actionType == action.actionType
            ):
                return action

        raise NotImplementedError(
            "Failed to find action with description {!s} and type {!s} in {!s} ({!s})".format(
                actionDescription.name if actionDescription else "*",
                actionType.name if actionType else "*",
                self,
                self._id,
            )
        )

    def diag(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "room": {self.room.id: self.room.name} if self.room else None,
            "actions": {k: v.diag() for k, v in self._actions.items()},
            "animationType": self.animationType.name,
            "drivingCause": self.drivingCause.name,
            "available": self.available,
            "unknownProducts": self._unknownProducts,
            "heartbeatError": self._heartbeatError,
            "blocking": self._blocking,
            "status": self._status,
        }
