import json
from crossload.control.service import Control, parse_message_length
from station_case import Station, installed_plan


class TestControl(Station):
    def setUp(self):
        super().setUp()
        self.api = Control(self.ledger)

    def post(self, route, payload):
        return self.api.exchange("POST", route, json.dumps(payload).encode())

    def test_get_control_dispatches(self):
        result = self.api.exchange("GET", "/healthz")
        self.assertEqual(result.status, 200)
        self.assertEqual(result.value, {"ready": True})

    def test_wrong_method_preserves_supported_verb(self):
        result = self.api.exchange("GET", "/experiment/report")
        self.assertEqual(result.status, 405)
        self.assertEqual(result.value["allow"], "POST")

    def test_lease_visibility_uses_committed_control_state(self):
        self.assertEqual(self.post("/dispatch/deploy", installed_plan()).status, 200)
        current = self.post(
            "/dispatch/claim", {"job": "sample", "queue": "live", "host": "shed"}
        )
        self.assertEqual(current.value["observer"], "revised")
        station = self.api.exchange("GET", "/station")
        self.assertEqual(station.value["active_leases"], 1)

    def test_report_uses_committed_timings(self):
        appended = self.post("/experiment/timings", self.messages)
        self.assertEqual(appended.value["new_runs"], 8)
        response = self.post(
            "/experiment/report",
            {"experiment": "b3", "observer": "revised", "cutoff": 50},
        )
        self.assertEqual(
            response.value["raw_modes"]["vault"]["raw_delta"], {"num": 5, "den": 1}
        )

    def test_transport_rejects_ambiguous_message_length(self):
        with self.assertRaisesRegex(ValueError, "decimal"):
            parse_message_length(["12", "13"], None)
        self.assertEqual(parse_message_length(["12"], None), 12)

    def test_timing_collision_maps_to_conflict(self):
        self.post("/experiment/timings", [self.row()])
        collision = self.post("/experiment/timings", [self.row(laps=[0, 27])])
        self.assertEqual(collision.status, 409)
        self.assertIn("conflicting timing", collision.value["error"])
