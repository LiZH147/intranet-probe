"""Tests for the supplied 11-node inventory and deterministic demo fleet."""

import json
import os
import shutil
import unittest

from probe_app.alerts import evaluate_metrics, merge_thresholds
from probe_app.demo import DEMO_PROFILES, OFFLINE_NODE, build_demo_sample
from probe_app.fleet import default_fleet, load_fleet
from tests.helpers import make_tempdir


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXPECTED = [
    ("dcn1", "dcn1", "192.0.2.11", 22, "198.51.100.11/24", "probe"),
    ("dcn2", "dcn2", "192.0.2.12", 22, "198.51.100.12/24", "probe"),
    ("dcn3", "dcn3", "192.0.2.13", 22, "198.51.100.13/24", "probe"),
    ("dcn5", "dcn5", "192.0.2.20", 10105, "198.51.100.21/24", "probe"),
    ("dcn6", "dcn6", "192.0.2.20", 10106, "198.51.100.22/24", "probe"),
    ("dcn7", "dcn7", "192.0.2.20", 10107, "198.51.100.23/24", "probe"),
    ("dcn8", "dcn8", "192.0.2.20", 10108, "198.51.100.24/24", "probe"),
    ("dcn9", "dcn9", "192.0.2.20", 10109, "198.51.100.25/24", "probe"),
    ("dcn10", "dcn10", "192.0.2.20", 10110, "198.51.100.26/24", "probe"),
    ("dcn11", "dcn11", "192.0.2.20", 10111, "198.51.100.27/24", "probe"),
    ("dcn12", "dcn12", "192.0.2.20", 10112, "198.51.100.28/24", "probe"),
    ("serv00", "serv00", "node.example.com", 22, "node.example.com", "probe"),
]


class FleetAndDemoTest(unittest.TestCase):
    def test_default_fleet_matches_user_table_exactly(self):
        fleet = default_fleet()
        nodes = fleet["nodes"]
        self.assertEqual(len(nodes), 12)
        actual = [(node["id"], node["name"], node["campus_host"], node["campus_port"], node["intranet"], node["ssh_user"]) for node in nodes]
        self.assertEqual(actual, EXPECTED)
        self.assertEqual(len(set(node["id"] for node in nodes)), 12)
        for node in nodes:
            self.assertNotIn("/24", node["campus_host"])
            if node["id"] == "serv00":
                self.assertEqual(node["intranet"], node["campus_host"])
            else:
                self.assertTrue(node["intranet"].endswith("/24"))

    def test_example_json_round_trips_and_validates(self):
        path = os.path.join(ROOT, "config", "fleet.demo.json")
        loaded = load_fleet(path)
        fleet = default_fleet()
        self.assertEqual(len(loaded["nodes"]), 12)
        self.assertEqual(loaded["defaults"]["interval"], 60)
        self.assertEqual(loaded["defaults"]["ssh_user"], "root")
        self.assertEqual(loaded["defaults"]["ssh_key"], "~/.ssh/qingxun_probe_ed25519")
        for expected, actual in zip(fleet["nodes"], loaded["nodes"]):
            for key in ("id", "name", "group", "campus_host", "campus_port", "intranet_ip", "ssh_user"):
                expected_value = expected[key] if key in expected else expected["intranet"]
                self.assertEqual(expected_value, actual[key], (expected["id"], key))
            self.assertEqual(actual["intranet"], actual["intranet_ip"])
        fleet_ids = set(node["id"] for node in fleet["nodes"])
        self.assertEqual(set(DEMO_PROFILES), set(x for x in fleet_ids if x.startswith("dcn")))
        self.assertNotIn("serv00", DEMO_PROFILES)
        self.assertIn("serv00", fleet_ids)
        tmp = make_tempdir("qx-fleet-")
        try:
            bad = os.path.join(tmp, "bad.json")
            with open(bad, "w", encoding="utf-8") as handle:
                json.dump({"nodes": [{"id": "dup"}, {"id": "dup"}]}, handle)
            with self.assertRaises(ValueError):
                load_fleet(bad)
            with open(bad, "w", encoding="utf-8") as handle:
                json.dump({"nodes": [{"id": "bad id"}]}, handle)
            with self.assertRaises(ValueError):
                load_fleet(bad)
            with open(bad, "w", encoding="utf-8") as handle:
                json.dump({"missing": []}, handle)
            with self.assertRaises(ValueError):
                load_fleet(bad)
            with open(bad, "w", encoding="utf-8") as handle:
                json.dump({"defaults": {"strict_host_key": "no"}, "nodes": [{"id": "one"}]}, handle)
            with self.assertRaises(ValueError):
                load_fleet(bad)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self.assertEqual(load_fleet(path)["defaults"]["interval"], 60)

    def test_demo_profiles_produce_expected_alert_states(self):
        thresholds = merge_thresholds()
        fleet = [node for node in default_fleet()["nodes"] if node["id"] in DEMO_PROFILES]
        now = 1800000000
        states = {}
        for node in fleet:
            profile = DEMO_PROFILES[node["id"]]
            sample = build_demo_sample(node, profile, now, now)
            self.assertEqual(sample["meta"]["id"], node["id"])
            self.assertEqual(sample["meta"]["intranet_ip"], node["intranet"])
            self.assertEqual(sample["meta"]["os"], "Ubuntu 20.04.6 LTS")
            self.assertEqual(len(sample["cpu"]["per_core"]), profile["cores"])
            self.assertEqual(len(sample["filesystems"]), 2)
            self.assertTrue(sample["processes"]["top"])
            self.assertTrue(sample["network"])
            breaches = evaluate_metrics(sample, thresholds)
            states[node["id"]] = dict((item["rule"], item["severity"]) for item in breaches)
        self.assertEqual(states["dcn7"], {"cpu": "critical"})
        self.assertEqual(states["dcn2"], {"memory": "warning"})
        self.assertEqual(states["dcn10"], {"disk": "warning"})
        for node_id in ("dcn1", "dcn3", "dcn5", "dcn6", "dcn8", "dcn9", "dcn11", "dcn12"):
            self.assertEqual(states[node_id], {}, node_id)
        self.assertEqual(OFFLINE_NODE, "dcn12")
        rack_26 = build_demo_sample([n for n in fleet if n["id"] == "dcn10"][0], DEMO_PROFILES["dcn10"], now, now)
        self.assertEqual(rack_26["disk_mount"], "/data")
        self.assertEqual(rack_26["disk_pct"], max(item["pct"] for item in rack_26["filesystems"]))
        again = build_demo_sample([n for n in fleet if n["id"] == "dcn10"][0], DEMO_PROFILES["dcn10"], now, now)
        self.assertEqual(rack_26, again)

    def test_demo_history_counters_are_monotonic_and_rates_positive(self):
        node = [n for n in default_fleet()["nodes"] if n["id"] == "dcn5"][0]
        profile = DEMO_PROFILES["dcn5"]
        now = 1800000000
        earlier = build_demo_sample(node, profile, now - 3600, now, detailed=False)
        later = build_demo_sample(node, profile, now, now, detailed=False)
        for key in ("net_rx_bytes", "net_tx_bytes", "disk_read_bytes", "disk_write_bytes"):
            self.assertGreater(later["counters"][key], earlier["counters"][key], key)
            self.assertGreater(earlier["counters"][key], 0, key)
        self.assertEqual(earlier["filesystems"], [])
        self.assertEqual(earlier["processes"]["top"], [])
        # Live demo ticks advance `now` together with `ts`; counters must still increase.
        first = build_demo_sample(node, profile, now, now)
        second = build_demo_sample(node, profile, now + 3, now + 3)
        for key in ("net_rx_bytes", "net_tx_bytes", "disk_read_bytes", "disk_write_bytes"):
            self.assertGreater(second["counters"][key], first["counters"][key], key)


if __name__ == "__main__":
    unittest.main()
