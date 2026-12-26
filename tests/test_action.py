import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from wmspro.action import Action, ActionList
from wmspro.const import (
    WMS_WebControl_pro_API_actionDescription,
    WMS_WebControl_pro_API_actionType,
)


class ActionTests(unittest.TestCase):
    def make_destination(self, persist=None):
        control = SimpleNamespace(
            _persist=persist,
            _action=lambda **kwargs: kwargs,
            host="webcontrol",
        )
        destination = SimpleNamespace(
            id=7,
            host="webcontrol",
            _persist=persist,
            _control=control,
        )
        return destination

    def test_properties_and_representation(self):
        destination = self.make_destination()
        action = Action(
            destination,
            id=3,
            actionType=0,
            actionDescription=8,
            minValue=0,
            maxValue=100,
        )

        self.assertEqual(action.id, 3)
        self.assertEqual(action.host, "webcontrol")
        self.assertEqual(
            action.actionType, WMS_WebControl_pro_API_actionType.Percentage
        )
        self.assertEqual(
            action.actionDescription,
            WMS_WebControl_pro_API_actionDescription.LightDimming,
        )
        self.assertEqual(action.minValue, 0)
        self.assertEqual(action["missing"], None)
        self.assertIn("LightDimming", repr(action))

    def test_params_overwrites_and_deletion(self):
        destination = self.make_destination()
        action = Action(
            destination,
            id=3,
            actionType=0,
            actionDescription=8,
            minValue=0,
        )
        action._update_params({"percentage": 25})

        action["percentage"] = 50
        self.assertEqual(action["percentage"], 50)

        action["minValue"] = 10
        self.assertEqual(action.minValue, 10)
        self.assertTrue(action._needs_save)

        del action["minValue"]
        self.assertEqual(action.minValue, 0)
        self.assertNotIn("minValue", action._overwrites)

    def test_wms_prefix_bypasses_overwrite_and_params(self):
        destination = self.make_destination()
        action = Action(
            destination,
            id=6,
            actionType=2,
            actionDescription=3,
            minValue=-127,
            maxValue=127,
        )
        action._update_params({"rotation": 25})
        action["minValue"] = -75

        self.assertEqual(action.minValue, -75)
        self.assertEqual(action.wms__minValue, -127)
        self.assertEqual(action["rotation"], 25)

    def test_prep_and_diagnostics(self):
        destination = self.make_destination()
        action = Action(
            destination,
            id=3,
            actionType=0,
            actionDescription=8,
            minValue=0,
        )
        action._update_params({"percentage": 25})

        prepared = action.prep(percentage=75)
        self.assertIsInstance(prepared, ActionList)
        self.assertEqual(
            prepared,
            [
                {
                    "destinationId": 7,
                    "actionId": 3,
                    "parameters": {"percentage": 75},
                }
            ],
        )
        self.assertEqual(action.diag()["params"]["percentage"], 25)


class ActionAsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_action_call_sends_destination_action_and_parameters(self):
        async def _action(**kwargs):
            return kwargs

        control = SimpleNamespace(
            _action=_action,
            host="webcontrol",
            _persist=None,
        )
        destination = SimpleNamespace(
            id=45319,
            host="webcontrol",
            _persist=None,
            _control=control,
        )
        action = Action(
            destination,
            id=0,
            actionType=0,
            actionDescription=2,
            minValue=0,
            maxValue=100,
        )

        response = await action(percentage=75)

        self.assertEqual(
            response["actions"],
            [
                {
                    "destinationId": 45319,
                    "actionId": 0,
                    "parameters": {"percentage": 75},
                }
            ],
        )
        self.assertEqual(response["responseType"], 0)

    async def test_action_list_empty_raises(self):
        control = SimpleNamespace(_action=lambda **kwargs: kwargs)
        action_list = ActionList(control)

        with self.assertRaisesRegex(ValueError, "empty"):
            await action_list()

    async def test_action_list_passes_actions_and_response_type(self):
        async def _action(**kwargs):
            return kwargs

        control = SimpleNamespace(_action=_action)
        action_list = ActionList(control)
        action_list.append({"destinationId": 7, "actionId": 3, "parameters": {}})

        response = await action_list()

        self.assertEqual(response["actions"], action_list)
        self.assertEqual(response["responseType"], 0)

    async def test_persistence_load_save_and_sync(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            control = SimpleNamespace(
                _persist=root,
                _action=lambda **kwargs: kwargs,
                host="webcontrol",
            )
            destination = SimpleNamespace(
                id=7,
                host="webcontrol",
                _persist=root / "7",
                _control=control,
            )
            action = Action(
                destination,
                id=3,
                actionType=0,
                actionDescription=8,
                minValue=0,
            )
            action["minValue"] = 10
            await action.sync()

            persisted = root / "7" / "3.json"
            self.assertTrue(persisted.exists())
            self.assertFalse(action._needs_save)

            reloaded = Action(
                destination,
                id=3,
                actionType=0,
                actionDescription=8,
                minValue=0,
            )
            await reloaded.sync()
            self.assertEqual(reloaded.minValue, 10)
            self.assertFalse(reloaded._needs_load)

    async def test_in_memory_change_not_overwritten_by_disk_on_sync(self):
        """A value set in memory before sync() must survive sync()."""
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            action_dir = root / "7"
            action_dir.mkdir()
            # Simulate previously saved overrides. maxValue is only present on
            # disk, so the test also proves the file is actually read.
            (action_dir / "3.json").write_text(
                json.dumps({"overwrites": {"minValue": 10, "maxValue": 90}})
            )

            control = SimpleNamespace(
                _persist=root,
                _action=lambda **kwargs: kwargs,
                host="webcontrol",
            )
            destination = SimpleNamespace(
                id=7,
                host="webcontrol",
                _persist=root / "7",
                _control=control,
            )
            action = Action(
                destination,
                id=3,
                actionType=0,
                actionDescription=8,
                minValue=0,
                maxValue=100,
            )
            # User changes the override before the first sync
            action["minValue"] = 20

            await action.sync()

            # In-memory change must take priority over the disk value
            self.assertEqual(action.minValue, 20)
            # Disk-only override must have been loaded and merged in
            self.assertEqual(action.maxValue, 90)

            # The new value must also be persisted to disk
            persisted = json.loads((action_dir / "3.json").read_text())
            self.assertEqual(persisted["overwrites"]["minValue"], 20)
            self.assertEqual(persisted["overwrites"]["maxValue"], 90)


if __name__ == "__main__":
    unittest.main()
