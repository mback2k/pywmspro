import unittest
from collections.abc import MutableMapping
from types import MappingProxyType
from typing import cast
from unittest.mock import AsyncMock, patch

from wmspro.const import (
    WMS_WebControl_pro_API_actionDescription,
    WMS_WebControl_pro_API_drivingCause,
)
from wmspro.destination import Destination


class FakeControl:
    def __init__(self, status=None, persist=None):
        self._persist = persist
        self._getStatus = AsyncMock(return_value=status)
        self.rooms = {}
        self.host = "webcontrol"


def make_destination(status=None, actions=None, persist=None):
    control = FakeControl(status=status, persist=persist)
    destination = Destination(
        control,
        1,
        ["Test"],
        actions or [],
        0,
    )
    return control, destination


class DestinationTests(unittest.TestCase):
    def test_properties_and_equality(self):
        _, destination = make_destination()

        self.assertEqual(destination.id, 1)
        self.assertEqual(destination.name, "Test")
        self.assertEqual(str(destination), "Test")
        self.assertIn("Destination 1", repr(destination))
        self.assertEqual(destination, Destination(FakeControl(), 1, ["Other"], [], 0))
        self.assertEqual(hash(destination), hash(1))
        self.assertFalse(destination.available)
        self.assertIsNone(destination.room)
        self.assertEqual(destination.animationType, 0)

    def test_status_is_read_only(self):
        _, destination = make_destination()
        destination._status = {"details": []}

        self.assertIsInstance(destination.status, MappingProxyType)
        mutable_status = cast(MutableMapping[str, object], destination.status)
        with self.assertRaises(TypeError):
            mutable_status["details"] = None

    def test_action_lookup(self):
        actions = [
            {
                "id": 0,
                "actionType": 0,
                "actionDescription": 2,
            }
        ]
        _, destination = make_destination(actions=actions)

        action = destination.action(
            destination.actions[0].actionDescription,
            destination.actions[0].actionType,
        )
        self.assertIs(action, destination.actions[0])
        self.assertTrue(destination.hasAction(action.actionDescription))

        with self.assertRaises(NotImplementedError):
            destination.action(WMS_WebControl_pro_API_actionDescription.Unknown)


class DestinationRefreshTests(unittest.IsolatedAsyncioTestCase):
    async def test_keeps_availability_while_status_request_is_in_progress(self):
        control = FakeControl()
        destination = Destination(control, 1, ["Test"], [], 0)
        destination._available = True

        async def get_status(_):
            self.assertTrue(destination.available)
            return {
                "details": [
                    {
                        "destinationId": 1,
                        "data": {
                            "heartbeatError": False,
                            "blocking": False,
                            "productData": [],
                        },
                    }
                ]
            }

        control._getStatus = get_status

        self.assertTrue(await destination.refresh())
        self.assertTrue(destination.available)

    async def test_retryable_errors_do_not_sleep_after_last_attempt(self):
        control = FakeControl(status={"errors": [0x50005]})
        destination = Destination(control, 1, ["Test"], [], 0)

        with patch("wmspro.destination.asyncio.sleep", new_callable=AsyncMock) as sleep:
            self.assertFalse(await destination.refresh(retries=2, retry_interval=0))

        self.assertEqual(control._getStatus.await_count, 2)
        sleep.assert_awaited_once_with(0)

    async def test_retries_then_accepts_valid_status(self):
        control = FakeControl()
        control._getStatus.side_effect = [
            {"errors": [0x50005]},
            {
                "details": [
                    {
                        "destinationId": 1,
                        "data": {
                            "drivingCause": 10,
                            "heartbeatError": False,
                            "blocking": False,
                            "productData": [],
                        },
                    }
                ]
            },
        ]
        destination = Destination(control, 1, ["Test"], [], 0)

        with patch("wmspro.destination.asyncio.sleep", new_callable=AsyncMock):
            self.assertTrue(await destination.refresh(retries=2, retry_interval=0))

        self.assertEqual(control._getStatus.await_count, 2)
        self.assertEqual(
            destination.drivingCause,
            WMS_WebControl_pro_API_drivingCause.Manual,
        )

    async def test_malformed_details_returns_false(self):
        control = FakeControl(status={"details": None})
        destination = Destination(control, 1, ["Test"], [], 0)

        self.assertFalse(await destination.refresh())

    async def test_invalid_data_returns_false_and_marks_unavailable(self):
        control = FakeControl(status={"details": [{"destinationId": 1, "data": None}]})
        destination = Destination(control, 1, ["Test"], [], 0)

        self.assertFalse(await destination.refresh())
        self.assertFalse(destination.available)

    async def test_empty_status_returns_false(self):
        control = FakeControl(status=None)
        destination = Destination(control, 1, ["Test"], [], 0)

        self.assertFalse(await destination.refresh())

    async def test_non_retryable_error_returns_false(self):
        control = FakeControl(status={"errors": [123]})
        destination = Destination(control, 1, ["Test"], [], 0)

        self.assertFalse(await destination.refresh())
        self.assertEqual(destination.status["errors"], [123])

    async def test_mixed_retryable_and_non_retryable_errors_do_not_retry(self):
        control = FakeControl(status={"errors": [0x50005, 123]})
        control._getStatus.side_effect = [
            {"errors": [0x50005, 123]},
            {
                "details": [
                    {
                        "destinationId": 1,
                        "data": {"productData": []},
                    }
                ]
            },
        ]
        destination = Destination(control, 1, ["Test"], [], 0)

        with patch("wmspro.destination.asyncio.sleep", new_callable=AsyncMock) as sleep:
            self.assertFalse(await destination.refresh(retries=2, retry_interval=0))

        self.assertEqual(control._getStatus.await_count, 1)
        sleep.assert_not_awaited()
        self.assertEqual(destination.status["errors"], [0x50005, 123])

    async def test_unknown_driving_cause_maps_to_unknown(self):
        status = {
            "details": [
                {
                    "destinationId": 1,
                    "data": {"drivingCause": 12345},
                }
            ]
        }
        control = FakeControl(status=status)
        destination = Destination(control, 1, ["Test"], [], 0)

        self.assertTrue(await destination.refresh())
        self.assertEqual(
            destination.drivingCause,
            WMS_WebControl_pro_API_drivingCause.Unknown,
        )

    async def test_updates_actions_and_tracks_unknown_products(self):
        status = {
            "details": [
                {
                    "destinationId": 1,
                    "data": {
                        "heartbeatError": True,
                        "blocking": True,
                        "productData": [
                            {"actionId": 0, "value": {"percentage": 50}},
                            {"actionId": 99, "value": {"percentage": 25}},
                            {"actionId": 0, "value": "invalid"},
                        ],
                    },
                }
            ]
        }
        control = FakeControl(status=status)
        destination = Destination(
            control,
            1,
            ["Test"],
            [{"id": 0, "actionType": 0, "actionDescription": 2}],
            0,
        )

        self.assertTrue(await destination.refresh())
        self.assertEqual(destination.actions[0]["percentage"], 50)
        self.assertFalse(destination.available)

    async def test_failed_refresh_marks_destination_unavailable(self):
        control = FakeControl(status={"details": None})
        destination = Destination(control, 1, ["Test"], [], 0)

        self.assertFalse(destination.available)
        self.assertFalse(await destination.refresh())
        self.assertFalse(destination.available)

    async def test_network_exception_marks_destination_unavailable(self):
        control = FakeControl()
        control._getStatus.side_effect = RuntimeError("WebControl unavailable")
        destination = Destination(control, 1, ["Test"], [], 0)
        destination._available = True

        with self.assertRaisesRegex(RuntimeError, "WebControl unavailable"):
            await destination.refresh()

        self.assertFalse(destination.available)

    async def test_successful_refresh_restores_availability(self):
        control = FakeControl(status={"details": None})
        destination = Destination(control, 1, ["Test"], [], 0)

        self.assertFalse(await destination.refresh())
        self.assertFalse(destination.available)

        control._getStatus.side_effect = None
        control._getStatus.return_value = {
            "details": [
                {
                    "destinationId": 1,
                    "data": {
                        "heartbeatError": False,
                        "blocking": False,
                        "productData": [],
                    },
                }
            ]
        }

        self.assertTrue(await destination.refresh())
        self.assertTrue(destination.available)

    async def test_returns_false_when_detail_is_for_another_destination(self):
        status = {"details": [{"destinationId": 2, "data": {"heartbeatError": False}}]}
        control = FakeControl(status=status)
        destination = Destination(control, 1, ["Test"], [], 0)

        self.assertFalse(await destination.refresh())

    async def test_invalid_retry_count_is_rejected(self):
        control = FakeControl(status={"details": []})
        destination = Destination(control, 1, ["Test"], [], 0)

        with self.assertRaises(ValueError):
            await destination.refresh(retries=0)


if __name__ == "__main__":
    unittest.main()
