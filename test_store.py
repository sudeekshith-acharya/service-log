import unittest

import store


class VehicleTests(unittest.TestCase):
    def setUp(self):
        self.conn = store.connect()

    def tearDown(self):
        self.conn.close()

    def test_a_new_vehicle_starts_at_zero(self):
        vehicle_id = store.add_vehicle(self.conn, "Honda Shine")
        vehicle = store.get_vehicle(self.conn, vehicle_id)
        self.assertEqual(vehicle["name"], "Honda Shine")
        self.assertEqual(vehicle["odometer_km"], 0)
        self.assertEqual(vehicle["reg_no"], "")

    def test_a_vehicle_needs_a_name(self):
        with self.assertRaises(store.InvalidInput):
            store.add_vehicle(self.conn, "   ")

    def test_an_unknown_vehicle_is_not_found(self):
        with self.assertRaises(store.NotFound):
            store.get_vehicle(self.conn, 99)

    def test_vehicles_come_back_in_the_order_they_were_added(self):
        store.add_vehicle(self.conn, "First")
        store.add_vehicle(self.conn, "Second")
        self.assertEqual([v["name"] for v in store.list_vehicles(self.conn)], ["First", "Second"])


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.conn = store.connect()
        self.vehicle = store.add_vehicle(self.conn, "Honda Shine", "KA 15 EA 1234")

    def tearDown(self):
        self.conn.close()

    def test_a_service_is_stored_and_listed(self):
        store.add_service(self.conn, self.vehicle, "2026-12-01", 12000, 850.5, "oil and filter")
        rows = store.list_services(self.conn, self.vehicle)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["cost"], 850.5)
        self.assertEqual(rows[0]["notes"], "oil and filter")

    def test_the_vehicle_odometer_follows_the_latest_service(self):
        store.add_service(self.conn, self.vehicle, "2026-12-01", 12000, 500)
        self.assertEqual(store.get_vehicle(self.conn, self.vehicle)["odometer_km"], 12000)
        store.add_service(self.conn, self.vehicle, "2026-12-20", 13000, 500)
        self.assertEqual(store.get_vehicle(self.conn, self.vehicle)["odometer_km"], 13000)

    def test_the_odometer_cannot_go_backwards(self):
        store.add_service(self.conn, self.vehicle, "2026-12-01", 12000, 500)
        with self.assertRaises(store.InvalidInput):
            store.add_service(self.conn, self.vehicle, "2026-12-02", 11000, 500)

    def test_a_bad_date_is_refused_in_words(self):
        with self.assertRaises(store.InvalidInput) as caught:
            store.add_service(self.conn, self.vehicle, "12/01/2026", 1000, 500)
        self.assertIn("YYYY-MM-DD", str(caught.exception))

    def test_a_negative_cost_is_refused(self):
        with self.assertRaises(store.InvalidInput):
            store.add_service(self.conn, self.vehicle, "2026-12-01", 1000, -1)

    def test_a_service_on_an_unknown_vehicle_is_not_found(self):
        with self.assertRaises(store.NotFound):
            store.add_service(self.conn, 99, "2026-12-01", 1000, 100)


class SummaryTests(unittest.TestCase):
    def setUp(self):
        self.conn = store.connect()
        self.vehicle = store.add_vehicle(self.conn, "Honda Shine")

    def tearDown(self):
        self.conn.close()

    def test_an_empty_log_has_no_cost_per_km(self):
        result = store.summary(self.conn, self.vehicle)
        self.assertEqual(result["services"], 0)
        self.assertIsNone(result["cost_per_km"])
        self.assertEqual(result["next_due_km"], 3000)

    def test_cost_per_km_uses_the_distance_between_the_first_and_last_service(self):
        store.add_service(self.conn, self.vehicle, "2026-01-10", 10000, 600)
        store.add_service(self.conn, self.vehicle, "2026-06-10", 12500, 900)
        result = store.summary(self.conn, self.vehicle)
        self.assertEqual(result["total_cost"], 1500)
        self.assertEqual(result["distance_km"], 2500)
        self.assertEqual(result["cost_per_km"], 0.6)
        self.assertEqual(result["last_service"], {"date": "2026-06-10", "odometer_km": 12500})

    def test_the_next_service_is_one_interval_past_the_last_one(self):
        store.add_service(self.conn, self.vehicle, "2026-06-10", 12500, 900)
        self.assertEqual(store.summary(self.conn, self.vehicle)["next_due_km"], 15500)
        self.assertEqual(store.summary(self.conn, self.vehicle, interval_km=5000)["next_due_km"], 17500)

    def test_the_same_odometer_twice_does_not_divide_by_zero(self):
        store.add_service(self.conn, self.vehicle, "2026-06-10", 12500, 900)
        store.add_service(self.conn, self.vehicle, "2026-06-11", 12500, 100)
        self.assertIsNone(store.summary(self.conn, self.vehicle)["cost_per_km"])


if __name__ == "__main__":
    unittest.main()
