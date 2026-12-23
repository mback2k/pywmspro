import unittest

from wmspro.const import (
    WMS_WebControl_pro_API_actionDescription,
    WMS_WebControl_pro_API_actionType,
    WMS_WebControl_pro_API_animationType,
    WMS_WebControl_pro_API_drivingCause,
)


class EnumTests(unittest.TestCase):
    def test_action_type_round_trips_known_values(self):
        for value in WMS_WebControl_pro_API_actionType:
            self.assertEqual(WMS_WebControl_pro_API_actionType(value.value), value)

    def test_action_description_round_trips_known_values(self):
        for value in WMS_WebControl_pro_API_actionDescription:
            self.assertEqual(
                WMS_WebControl_pro_API_actionDescription(value.value),
                value,
            )

    def test_animation_type_round_trips_known_values(self):
        for value in WMS_WebControl_pro_API_animationType:
            self.assertEqual(WMS_WebControl_pro_API_animationType(value.value), value)

    def test_driving_cause_round_trips_known_values(self):
        for value in WMS_WebControl_pro_API_drivingCause:
            self.assertEqual(WMS_WebControl_pro_API_drivingCause(value.value), value)


if __name__ == "__main__":
    unittest.main()
