# Usage

## Discover and read status

Supply the WebControl host name or IP address and an `aiohttp` session. Replace
`webcontrol.local` with your device's address. The library uses HTTP, so use it
on a trusted network:

```python
import asyncio

from aiohttp import ClientSession

from wmspro.webcontrol import WebControlPro


async def main():
    async with ClientSession() as session:
        control = WebControlPro("webcontrol.local", session)
        if not await control.ping():
            raise RuntimeError("WebControl ping failed")

        await control.refresh()
        for destination in control.dests.values():
            if not await destination.refresh():
                print(f"Status refresh failed: {destination.name}")
                continue
            print(destination.name, destination.available, destination.drivingCause)
            for action in destination.actions.values():
                print(action.actionDescription.name, action.diag()["params"])


asyncio.run(main())
```

`control.refresh()` loads configuration; `destination.refresh()` separately
loads status and returns whether a matching detail record was found. As in the
[Home Assistant integration](https://github.com/home-assistant/core/tree/dev/homeassistant/components/wmspro),
load configuration and refresh each destination at setup, then refresh
destinations again when polling for updates. Action values depend on the device
and action: read fields such as `action["percentage"]`, `action["rotation"]`
or `action["onOffState"]`. A missing value returns `None`.

These are raw WMS values, not Home Assistant entity values. For example, Home
Assistant inverts `percentage` for roller shutters and slat covers, but uses it
directly for awnings.

The control exposes `dests`, `rooms` and `scenes` mappings keyed by ID.
`control.dest(name)` looks up a destination by name. A destination's `room`
may be `None`. Refreshing the control rebuilds its destination, room and scene
objects, so retrieve them again afterwards.

`destination.available` reflects the last reported heartbeat and blocking
flags; it is not a connection check. A failed refresh can leave earlier values
in place. By default, refresh makes up to three status attempts for error
`0x50005`, one second apart; `retries`, `retry_interval` and `retry_errors` can
be supplied to change this. Network and persistence errors can raise
exceptions.

## Send an action or activate a scene

**These examples send commands to real devices.** They are snippets, not
standalone programs. Run them inside the `async with ClientSession()` block
above, after `control.refresh()`, and use names from your configuration:

```python
from wmspro.const import (
    WMS_WebControl_pro_API_actionDescription as ActionDescription,
    WMS_WebControl_pro_API_actionType as ActionType,
    WMS_WebControl_pro_API_responseType as ResponseType,
)

destination = control.dest("Living room light")
if destination.hasAction(ActionDescription.LightDimming, ActionType.Percentage):
    action = destination.action(ActionDescription.LightDimming, ActionType.Percentage)
    response = await action(percentage=50, responseType=ResponseType.Detailed)
    print(response)
```

Names, available actions and parameters depend on the configuration. Action
calls return the API response; call `await destination.refresh()` again to
update the locally stored status. To activate a configured scene:

```python
scene = control.scenes[scene_id]  # Use an ID from control.scenes.
response = await scene()
```

For a blind with both slat drive and rotation actions, prepare and send them
together as Home Assistant does:

```python
destination = control.dest("Living room blind")
if destination.hasAction(ActionDescription.SlatDrive) and destination.hasAction(
    ActionDescription.SlatRotate
):
    drive = destination.action(ActionDescription.SlatDrive)
    tilt = destination.action(ActionDescription.SlatRotate)
    action_list = drive.prep(percentage=0)
    action_list += tilt.prep(rotation=tilt.minValue)
    response = await action_list()
```

Use prepared actions for the same destination. `responseType` defaults to
`ResponseType.Instant` for individual and grouped actions.

## Persistence and diagnostics

Pass `persist="/path/to/directory"` to `WebControlPro` to persist action
attribute overrides locally. For example, Home Assistant uses overrides for
slat rotation limits. After the initial destination refresh, select its
`SlatRotate` action and, if it has a `minValue` attribute, set
`action["minValue"] = -75`. The override is saved on the next
`destination.refresh()` or `action.sync()`. The original limit remains
accessible as `action.wms__minValue`. These overrides do not change the
WebControl configuration.

`control.diag()` returns configuration and status data for troubleshooting.
Review it for sensitive information before sharing.
