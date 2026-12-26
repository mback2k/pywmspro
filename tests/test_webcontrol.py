import json
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType
from typing import cast
from unittest.mock import patch

from aiohttp import ClientSession, ClientTimeout

from wmspro.const import (
    WMS_WebControl_pro_API_actionDescription,
    WMS_WebControl_pro_API_command_action,
    WMS_WebControl_pro_API_command_getConfiguration,
    WMS_WebControl_pro_API_command_getStatus,
    WMS_WebControl_pro_API_command_ping,
    WMS_WebControl_pro_API_command_sceneActions,
    WMS_WebControl_pro_API_responseType,
    WMS_WebControl_pro_API_sceneActionType,
)
from wmspro.webcontrol import WebControlPro


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status = status_code

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        del exc_type, exc, tb
        return False

    async def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status >= 400:
            raise RuntimeError(f"HTTP {self.status}")


class FakeSession:
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status_code = status_code
        self.calls = []

    def post(self, **kwargs):
        self.calls.append(kwargs)
        return FakeResponse(self.payload, self.status_code)


class WebControlTests(unittest.TestCase):
    def test_initial_properties_and_persist_path(self):
        with TemporaryDirectory() as temp_dir:
            control = WebControlPro(
                "webcontrol",
                cast(ClientSession, FakeSession({})),
                persist=temp_dir,
            )

            self.assertEqual(control.host, "webcontrol")
            self.assertEqual(control._control, "http://webcontrol/commonCommand")
            self.assertEqual(control._persist, Path(temp_dir))
            self.assertEqual(control.config, {})
            self.assertIsInstance(control.config, MappingProxyType)


class WebControlAsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_realistic_configuration_and_status_fixture_flow(self):
        fixture_dir = Path(__file__).parent / "fixtures"
        with (fixture_dir / "config_example.json").open(encoding="utf-8") as fixture:
            config = json.load(fixture)
        with (fixture_dir / "status_example.json").open(encoding="utf-8") as fixture:
            status = json.load(fixture)

        session = FakeSession(config)
        control = WebControlPro("webcontrol", cast(ClientSession, session))
        await control.refresh()

        cover = control.dest("Lamellen")
        light = control.dest("Licht Traverse")

        async def get_status(_):
            return status

        cover._control._getStatus = get_status
        self.assertTrue(await cover.refresh())
        self.assertEqual(cover.actions[0]["percentage"], 100)
        self.assertEqual(cover.actions[6]["rotation"], 0)
        self.assertTrue(cover.available)
        self.assertIs(cover.room, control.rooms[47875])
        self.assertTrue(
            light.hasAction(WMS_WebControl_pro_API_actionDescription.LightDimming)
        )

    async def test_common_command_builds_request(self):
        session = FakeSession({"status": 0})
        control = WebControlPro("webcontrol", cast(ClientSession, session))

        response = await control._commonCommand("ping", extra=True)

        self.assertEqual(response, {"status": 0})
        self.assertEqual(session.calls[0]["url"], "http://webcontrol/commonCommand")
        self.assertEqual(
            session.calls[0]["json"],
            {
                "protocolVersion": "1.0",
                "command": "ping",
                "source": 2,
                "extra": True,
            },
        )
        timeout = session.calls[0]["timeout"]
        self.assertIsInstance(timeout, ClientTimeout)
        self.assertEqual(timeout.total, 5)

    async def test_ping_success_and_failure(self):
        control = WebControlPro(
            "webcontrol",
            cast(ClientSession, FakeSession({"status": 0})),
        )
        self.assertTrue(await control.ping())

        control = WebControlPro(
            "webcontrol",
            cast(ClientSession, FakeSession({"status": 1})),
        )
        self.assertFalse(await control.ping())

    async def test_ping_rejects_malformed_payloads(self):
        for payload in (
            None,
            [],
            {},
            {"status": None},
            {"status": "0"},
            {"status": True},
        ):
            with self.subTest(payload=payload):
                control = WebControlPro(
                    "webcontrol",
                    cast(ClientSession, FakeSession(payload)),
                )
                self.assertFalse(await control.ping())

    async def test_ping_rejects_http_error_response(self):
        control = WebControlPro(
            "webcontrol",
            cast(
                ClientSession,
                FakeSession({"status": 0}, status_code=503),
            ),
        )

        with self.assertRaisesRegex(RuntimeError, "HTTP 503"):
            await control.ping()

    async def test_private_commands_use_expected_command_names(self):
        session = FakeSession({"ok": True})
        control = WebControlPro("webcontrol", cast(ClientSession, session))

        await control._ping()
        await control._getConfiguration()
        await control._getStatus(7)
        await control._action(
            [],
            responseType=WMS_WebControl_pro_API_responseType.Detailed,
        )
        await control._sceneActions(
            2,
            sceneActionType=WMS_WebControl_pro_API_sceneActionType.Execute,
            responseType=WMS_WebControl_pro_API_responseType.Detailed,
        )

        commands = [call["json"]["command"] for call in session.calls]
        self.assertEqual(
            commands,
            [
                WMS_WebControl_pro_API_command_ping,
                WMS_WebControl_pro_API_command_getConfiguration,
                WMS_WebControl_pro_API_command_getStatus,
                WMS_WebControl_pro_API_command_action,
                WMS_WebControl_pro_API_command_sceneActions,
            ],
        )
        self.assertEqual(session.calls[2]["json"]["destinations"], [7])
        self.assertEqual(session.calls[3]["json"]["actions"], [])
        self.assertEqual(session.calls[4]["json"]["sceneId"], 2)

    async def test_status_wait_is_applied(self):
        session = FakeSession({"details": []})
        control = WebControlPro("webcontrol", cast(ClientSession, session))
        control._status_last = time.monotonic()

        with patch("wmspro.webcontrol.asyncio.sleep") as sleep:
            await control._getStatus(7)

        sleep.assert_awaited_once()

    async def test_refresh_builds_destinations_rooms_and_scenes(self):
        config = {
            "destinations": [
                {
                    "id": 1,
                    "names": ["Light"],
                    "actions": [
                        {
                            "id": 0,
                            "actionType": 0,
                            "actionDescription": 8,
                        }
                    ],
                    "animationType": 6,
                }
            ],
            "rooms": [
                {
                    "id": 10,
                    "name": "Living",
                    "destinations": [1],
                    "scenes": [2],
                }
            ],
            "scenes": [
                {
                    "id": 2,
                    "names": ["Evening"],
                }
            ],
        }
        control = WebControlPro(
            "webcontrol",
            cast(ClientSession, FakeSession(config)),
        )

        await control.refresh()

        self.assertEqual(control.dest("Light").id, 1)
        self.assertEqual(control.dests[1].name, "Light")
        self.assertEqual(control.rooms[10].name, "Living")
        self.assertEqual(control.scenes[2].name, "Evening")
        self.assertIs(control.dest("Light").room, control.rooms[10])
        self.assertIs(control.scenes[2].room, control.rooms[10])

        with self.assertRaises(KeyError):
            control.dest("Missing")

    async def test_diag_contains_all_collections(self):
        control = WebControlPro(
            "webcontrol",
            cast(ClientSession, FakeSession({"status": 0})),
        )

        diag = control.diag()

        self.assertEqual(diag["host"], "webcontrol")
        self.assertEqual(diag["dests"], {})
        self.assertEqual(diag["rooms"], {})
        self.assertEqual(diag["scenes"], {})


if __name__ == "__main__":
    unittest.main()
