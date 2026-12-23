import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from wmspro.room import Room
from wmspro.scene import Scene


class RoomAndSceneTests(unittest.TestCase):
    def test_room_properties_destinations_scenes_and_diag(self):
        destination = SimpleNamespace(id=1, name="Light")
        scene = SimpleNamespace(id=2, name="Evening")
        control = SimpleNamespace(
            host="webcontrol",
            dests={1: destination},
            scenes={2: scene},
        )
        room = Room(control, 10, "Living", [1], [2])

        self.assertEqual(room.id, 10)
        self.assertEqual(room.name, "Living")
        self.assertEqual(str(room), "Living")
        self.assertIn("Room 10", repr(room))
        self.assertEqual(room.host, "webcontrol")
        self.assertEqual(room.destinations, {1: destination})
        self.assertEqual(room.scenes, {2: scene})
        self.assertEqual(
            room.diag(),
            {
                "id": 10,
                "name": "Living",
                "destinations": {1: "Light"},
                "scenes": {2: "Evening"},
            },
        )

    def test_scene_properties_room_and_diag(self):
        room = SimpleNamespace(
            id=10,
            name="Living",
            _scene_ids=[2],
        )
        control = SimpleNamespace(
            host="webcontrol",
            rooms={10: room},
        )
        scene = Scene(control, 2, ["Evening", ""])

        self.assertEqual(scene.id, 2)
        self.assertEqual(scene.name, "Evening")
        self.assertEqual(str(scene), "Evening")
        self.assertIn("Scene 2", repr(scene))
        self.assertIs(scene.room, room)
        self.assertEqual(scene.host, "webcontrol")
        self.assertEqual(
            scene.diag(),
            {"id": 2, "name": "Evening", "room": {10: "Living"}},
        )

    def test_scene_without_room_returns_none(self):
        control = SimpleNamespace(host="webcontrol", rooms={})
        scene = Scene(control, 2, ["Evening"])

        self.assertIsNone(scene.room)
        self.assertIsNone(scene.diag()["room"])


class SceneAsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_scene_call_forwards_arguments(self):
        control = SimpleNamespace(_sceneActions=AsyncMock(return_value={"status": 0}))
        scene = Scene(control, 2, ["Evening"])

        response = await scene(responseType=1)

        control._sceneActions.assert_awaited_once_with(2, responseType=1)
        self.assertEqual(response, {"status": 0})


if __name__ == "__main__":
    unittest.main()
