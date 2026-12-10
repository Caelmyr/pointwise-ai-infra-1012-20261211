from crossload.beds.contracts import Bed, Observer
from crossload.beds.service import Inventory
from station_case import Station, registry


class TestBeds(Station):
    def test_inventory_digest_ignores_row_order(self):
        source = registry()
        expected = Inventory.read(source).identity()
        source["observers"].reverse()
        source["beds"].reverse()
        restored = Inventory.read(source)
        self.assertEqual(restored.identity(), expected)

    def test_rack_capacity_conserves_bed_slots(self):
        inventory = Inventory.read(registry())
        self.assertEqual(inventory.rack_sizes(), {"inference": 4})
        self.assertEqual(inventory.matching("decoder", "revised"), ("shed", "vault"))

    def test_observer_generation_must_be_unique_within_device_family(self):
        source = registry()
        source["observers"][1]["generation"] = source["observers"][0]["generation"]
        with self.assertRaisesRegex(ValueError, "duplicate observer generation"):
            Inventory.read(source)

    def test_unregistered_installation_is_rejected_at_import(self):
        source = registry()
        source["beds"][0]["observers"].append("future")
        with self.assertRaisesRegex(ValueError, "uninstalled"):
            Inventory.read(source)

    def test_choice_is_specific_to_one_host(self):
        source = registry()
        source["beds"][0]["observers"].remove("revised")
        inventory = Inventory.read(source)
        with self.assertRaisesRegex(ValueError, "not installed"):
            inventory.installable("vault", "revised")
        self.assertEqual(inventory.installable("shed", "revised").generation, 2)

    def test_inventory_rejects_bool_capacity(self):
        with self.assertRaises(ValueError):
            Bed("vault", "inference", "decoder", True, ("revised",))

    def test_observer_record_retains_rate_flags(self):
        observer = Observer.read(registry()["observers"][0])
        self.assertEqual(observer.record()["rate"], 100)
        self.assertEqual(observer.record()["flags"], ["durations"])
