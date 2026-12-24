"""Storage, rate derivation, alert state machine and read-model tests."""

import os
import shutil
import unittest

from probe_app.alerts import DEFAULT_THRESHOLDS, merge_thresholds
from probe_app.storage import Store
from tests.helpers import make_meta, make_sample, make_tempdir


class StorageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = make_tempdir("qx-store-")
        self.db = os.path.join(self.tmp, "probe.db")
        self.store = Store(self.db)
        self.thresholds = merge_thresholds()

    def tearDown(self):
        self.store.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_ingest_persists_and_derives_rates(self):
        meta = make_meta("node-a")
        first = make_sample(counters={"net_rx_bytes": 1000, "net_tx_bytes": 2000, "disk_read_bytes": 3000, "disk_write_bytes": 4000})
        result = self.store.ingest(meta, first, thresholds=self.thresholds, now=1000)
        self.assertTrue(result["ok"])
        self.assertEqual(result["rates"], {"rx_bps": 0.0, "tx_bps": 0.0, "read_bps": 0.0, "write_bps": 0.0})
        self.assertEqual(result["fired"], [])
        second = make_sample(cpu=30.0, mem=55.0, counters={"net_rx_bytes": 2000, "net_tx_bytes": 4000, "disk_read_bytes": 6000, "disk_write_bytes": 8000})
        result = self.store.ingest(meta, second, thresholds=self.thresholds, now=1010)
        self.assertEqual(result["rates"], {"rx_bps": 100.0, "tx_bps": 200.0, "read_bps": 300.0, "write_bps": 400.0})
        overview = self.store.overview(now=1012, thresholds=self.thresholds, range_key="1h")
        self.assertEqual(overview["summary"]["total"], 1)
        self.assertEqual(overview["summary"]["online"], 1)
        self.assertEqual(overview["summary"]["healthy"], 1)
        self.assertEqual(overview["summary"]["avg_cpu"], 30.0)
        self.assertEqual(overview["summary"]["avg_mem"], 55.0)
        self.assertEqual(overview["summary"]["avg_disk"], 50.0)
        self.assertEqual(overview["nodes"][0]["status"], "online")
        self.assertEqual(overview["nodes"][0]["latest"]["net_rx_bps"], 100.0)
        self.assertEqual(len(overview["series"]["points"]), 1)
        self.assertAlmostEqual(overview["series"]["points"][0]["cpu"], 25.0, places=2)
        detail = self.store.node_detail("node-a", now=1012, thresholds=self.thresholds, range_key="1h")
        self.assertEqual(detail["node"]["first_seen"], 1000)
        self.assertEqual(detail["node"]["last_seen"], 1010)
        self.assertEqual(detail["node"]["source"], "push")
        self.assertEqual(detail["node"]["latest"]["detail"]["memory"]["pct"], 55.0)
        self.assertEqual(len(detail["node"]["latest"]["detail"]["cpu"]["per_core"]), 4)
        self.assertIsNone(self.store.node_detail("missing", now=1012, thresholds=self.thresholds))

    def test_metric_alert_state_machine_and_deduplication(self):
        meta = make_meta("hot-node")
        counters = {"net_rx_bytes": 100, "net_tx_bytes": 200, "disk_read_bytes": 300, "disk_write_bytes": 400}
        result = self.store.ingest(meta, make_sample(cpu=96.0, counters=counters), thresholds=self.thresholds, now=2000)
        self.assertEqual([item["rule"] for item in result["fired"]], ["cpu"])
        self.assertEqual(result["fired"][0]["severity"], "critical")
        overview = self.store.overview(now=2001, thresholds=self.thresholds, range_key="1h")
        self.assertEqual(overview["nodes"][0]["status"], "critical")
        self.assertEqual(overview["summary"]["metric_critical"], 1)
        self.assertEqual(overview["summary"]["active_alerts"], 1)
        alert = overview["alerts"][0]
        self.assertEqual(alert["rule"], "cpu")
        self.assertEqual(alert["severity"], "critical")
        self.assertEqual(alert["value"], 96.0)
        self.assertEqual(alert["threshold"], 95.0)
        self.assertEqual(alert["started_at"], 2000)
        # Same node/rule escalates down to warning: one row, same identity.
        result = self.store.ingest(meta, make_sample(cpu=86.0, counters=counters), thresholds=self.thresholds, now=2010)
        self.assertEqual(result["fired"], [])
        self.assertEqual(result["resolved"], [])
        overview = self.store.overview(now=2011, thresholds=self.thresholds, range_key="1h")
        self.assertEqual(overview["nodes"][0]["status"], "warning")
        self.assertEqual(overview["summary"]["active_alerts"], 1)
        self.assertEqual(overview["summary"]["metric_warning"], 1)
        self.assertEqual(overview["alerts"][0]["severity"], "warning")
        self.assertEqual(overview["alerts"][0]["threshold"], 85.0)
        # Back below warning: auto-resolve and archive.
        result = self.store.ingest(meta, make_sample(cpu=50.0, counters=counters), thresholds=self.thresholds, now=2020)
        self.assertEqual([item["rule"] for item in result["resolved"]], ["cpu"])
        overview = self.store.overview(now=2021, thresholds=self.thresholds, range_key="1h")
        self.assertEqual(overview["nodes"][0]["status"], "online")
        self.assertEqual(overview["summary"]["active_alerts"], 0)
        alerts = self.store.list_alerts(status="all", now=2021, thresholds=self.thresholds)
        self.assertEqual(alerts["counts"]["active"], 0)
        self.assertEqual(alerts["counts"]["resolved"], 1)
        self.assertEqual(alerts["alerts"][0]["resolved_at"], 2020)
        self.assertEqual(alerts["alerts"][0]["started_at"], 2000)
        self.assertEqual(len(self.store.list_alerts(status="active", now=2021, thresholds=self.thresholds)["alerts"]), 0)

    def test_multiple_rules_and_offline_recovery(self):
        meta = make_meta("multi-node")
        counters = {"net_rx_bytes": 100, "net_tx_bytes": 200, "disk_read_bytes": 300, "disk_write_bytes": 400}
        sample = make_sample(cpu=97.0, mem=96.0, disk=86.0, load=(20.0, 18.0, 16.0), cores=4, counters=counters)
        result = self.store.ingest(meta, sample, thresholds=self.thresholds, now=3000)
        rules = sorted(item["rule"] for item in result["fired"])
        self.assertEqual(rules, ["cpu", "disk", "load", "memory"])
        result = self.store.ingest(meta, make_sample(cpu=20.0, mem=40.0, disk=50.0, load=(0.5, 0.4, 0.3), cores=4, counters=counters),
                                   thresholds=self.thresholds, now=3010)
        self.assertEqual(sorted(item["rule"] for item in result["resolved"]), ["cpu", "disk", "load", "memory"])
        overview = self.store.overview(now=3200, thresholds=self.thresholds, range_key="1h")
        node = overview["nodes"][0]
        self.assertEqual(node["status"], "offline")
        self.assertEqual([alert["rule"] for alert in node["active_alerts"]], ["offline"])
        self.assertEqual(overview["summary"]["offline"], 1)
        self.assertEqual(overview["summary"]["online"], 0)
        self.assertEqual(overview["summary"]["active_alerts"], 1)
        offline_alert = overview["alerts"][0]
        self.assertEqual(offline_alert["message"], "节点离线")
        self.assertEqual(offline_alert["value"], 190.0)
        self.assertEqual(offline_alert["threshold"], 180.0)
        # A later heartbeat clears the offline alert without duplicating history.
        result = self.store.ingest(meta, make_sample(cpu=20.0, counters=counters), thresholds=self.thresholds, now=3210)
        self.assertEqual([item["rule"] for item in result["resolved"]], ["offline"])
        overview = self.store.overview(now=3211, thresholds=self.thresholds, range_key="1h")
        self.assertEqual(overview["nodes"][0]["status"], "online")
        self.assertEqual(overview["summary"]["active_alerts"], 0)
        all_alerts = self.store.list_alerts(status="all", now=3211, thresholds=self.thresholds)
        self.assertEqual(all_alerts["counts"]["resolved"], 5)

    def test_never_seen_node_is_visible_and_flagged(self):
        self.store.register_node(make_meta("ghost", name="新机器", group="端口映射"), source="push", now=5000)
        overview = self.store.overview(now=5001, thresholds=self.thresholds, range_key="1h")
        self.assertEqual(overview["summary"]["total"], 1)
        self.assertEqual(overview["summary"]["offline"], 1)
        node = overview["nodes"][0]
        self.assertIsNone(node["latest"])
        self.assertEqual(node["status"], "offline")
        self.assertEqual(node["active_alerts"][0]["message"], "等待首次上报")
        self.assertEqual(node["active_alerts"][0]["value"], 0.0)
        # Recovery by first heartbeat resolves the offline alert automatically.
        result = self.store.ingest(make_meta("ghost", name="新机器"), make_sample(), thresholds=self.thresholds, now=5010)
        self.assertEqual([item["rule"] for item in result["resolved"]], ["offline"])
        overview = self.store.overview(now=5011, thresholds=self.thresholds, range_key="1h")
        self.assertEqual(overview["nodes"][0]["status"], "online")

    def test_ingest_preserves_inventory_metadata_and_survives_reopen(self):
        self.store.register_node({
            "id": "dcn5", "name": "机房节点 .21", "group": "端口映射",
            "campus_host": "192.0.2.20", "campus_port": 10105, "intranet_ip": "198.51.100.21/24",
        }, source="push", now=6000)
        meta = {"id": "dcn5", "name": "重命名后的节点"}
        self.store.ingest(meta, make_sample(cpu=33.0), thresholds=self.thresholds, now=6010)
        detail = self.store.node_detail("dcn5", now=6011, thresholds=self.thresholds, range_key="1h")
        self.assertEqual(detail["node"]["group"], "端口映射")
        self.assertEqual(detail["node"]["campus_port"], 10105)
        self.assertEqual(detail["node"]["campus_endpoint"], "192.0.2.20:10105")
        self.assertEqual(detail["node"]["intranet_ip"], "198.51.100.21/24")
        self.assertEqual(detail["node"]["name"], "重命名后的节点")
        self.store.close()
        self.store = Store(self.db)
        overview = self.store.overview(now=6011, thresholds=self.thresholds, range_key="1h")
        self.assertEqual(overview["summary"]["total"], 1)
        self.assertEqual(overview["nodes"][0]["name"], "重命名后的节点")
        self.assertEqual(overview["nodes"][0]["latest"]["cpu_pct"], 33.0)

    def test_series_downsampling_prune_and_health(self):
        meta = make_meta("series-node")
        for index in range(10):
            sample = make_sample(cpu=10.0 + index, counters={"net_rx_bytes": 1000 + index * 100, "net_tx_bytes": 2000,
                                                           "disk_read_bytes": 3000, "disk_write_bytes": 4000})
            self.store.ingest(meta, sample, thresholds=self.thresholds, now=7000 + index * 30)
        detail = self.store.node_detail("series-node", now=7000 + 9 * 30, thresholds=self.thresholds, range_key="1h")
        points = detail["series"]["points"]
        self.assertTrue(points)
        self.assertLessEqual(len(points), 121)
        self.assertEqual(detail["series"]["range_sec"], 3600)
        self.assertGreaterEqual(detail["series"]["bucket_sec"], 5)
        self.assertAlmostEqual(points[0]["cpu"], 10.0, places=2)
        self.assertAlmostEqual(points[-1]["cpu"], 19.0, places=2)
        health = self.store.health(now=8000)
        self.assertEqual(health["nodes"], 1)
        self.assertEqual(health["samples"], 10)
        # Retention removes only old samples; nodes and active state stay.
        deleted = self.store.prune(now=7300 + 7 * 86400 + 100, sample_days=7, alert_days=30)
        self.assertEqual(deleted["samples_deleted"], 10)
        self.assertEqual(self.store.health(now=8000)["samples"], 0)
        overview = self.store.overview(now=7300 + 7 * 86400 + 100, thresholds=self.thresholds, range_key="1h")
        self.assertEqual(overview["summary"]["total"], 1)
        self.assertEqual(overview["summary"]["offline"], 1)
        self.assertEqual(overview["series"]["points"], [])

    def test_legacy_ids_migrate_to_dcn_names_and_keep_history(self):
        legacy = Store(os.path.join(self.tmp, "legacy.db"))
        try:
            # Simulate an older database written before the dcnX rename.
            legacy._conn.execute(
                "INSERT INTO nodes (id,name,group_name,campus_host,campus_port,intranet_ip,source,first_seen,last_seen) "
                "VALUES ('rack-21','机房节点 .21','端口映射','192.0.2.20',10105,'198.51.100.21/24','ssh',1000,1010)"
            )
            legacy._conn.commit()
            legacy.seed_samples([{
                "node_id": "rack-21", "ts": 1010, "cpu_pct": 12.0, "mem_pct": 20.0, "swap_pct": 0.0,
                "disk_pct": 30.0, "load1": 0.2, "load5": 0.2, "load15": 0.2, "net_rx_bps": 0.0,
                "net_tx_bps": 0.0, "disk_read_bps": 0.0, "disk_write_bps": 0.0, "uptime_sec": 100,
                "proc_count": 10, "detail_json": "{}", "counters_json": "{}",
            }])
            legacy.seed_resolved_alert("rack-21", "cpu", "warning", "CPU 使用率偏高", 86.0, 85.0, 1005, 1008)
        finally:
            legacy.close()

        migrated = Store(os.path.join(self.tmp, "legacy.db"))
        try:
            self.assertEqual(migrated.migrated_node_ids, [("rack-21", "dcn5")])
            detail = migrated.node_detail("dcn5", now=1015, thresholds=self.thresholds, range_key="1h")
            self.assertIsNotNone(detail)
            self.assertEqual(detail["node"]["name"], "dcn5")
            self.assertEqual(detail["node"]["latest"]["cpu_pct"], 12.0)
            self.assertEqual(len(detail["node"]["resolved_alerts"]), 1)
            self.assertIsNone(migrated.node_detail("rack-21", now=1015, thresholds=self.thresholds))
            # Reopening an already migrated database must be a no-op.
            migrated.close()
        finally:
            pass
        again = Store(os.path.join(self.tmp, "legacy.db"))
        try:
            self.assertEqual(again.migrated_node_ids, [])
            self.assertEqual(again.health()["nodes"], 1)
        finally:
            again.close()

    def test_legacy_ids_are_rejected_on_write(self):
        with self.assertRaises(ValueError):
            self.store.register_node(make_meta("rack-22"), source="ssh")
        with self.assertRaises(ValueError):
            self.store.ingest(make_meta("campus-29"), make_sample(), thresholds=self.thresholds)

    def test_nodes_are_sorted_naturally_not_lexicographically(self):
        for node_id in ("dcn12", "dcn2", "serv00", "dcn1", "dcn10"):
            self.store.ingest(make_meta(node_id), make_sample(), thresholds=self.thresholds, now=1000)
        overview = self.store.overview(now=1001, thresholds=self.thresholds, range_key="1h")
        self.assertEqual([node["id"] for node in overview["nodes"]],
                         ["dcn1", "dcn2", "dcn10", "dcn12", "serv00"])
        self.assertEqual([node["id"] for node in self.store.nodes_index()],
                         ["dcn1", "dcn2", "dcn10", "dcn12", "serv00"])

    def test_seed_resolved_alert_and_invalid_payloads(self):
        self.store.register_node(make_meta("history-node"), source="demo", now=8000)
        self.store.seed_samples([{
            "node_id": "history-node", "ts": 8000, "cpu_pct": 20.0, "mem_pct": 40.0, "swap_pct": 0.0,
            "disk_pct": 30.0, "load1": 0.2, "load5": 0.2, "load15": 0.2, "net_rx_bps": 10.0, "net_tx_bps": 20.0,
            "disk_read_bps": 1.0, "disk_write_bps": 2.0, "uptime_sec": 300, "proc_count": 10,
            "detail_json": "{}", "counters_json": "{}",
        }])
        self.store.seed_resolved_alert("history-node", "cpu", "warning", "CPU 使用率偏高", 88.0, 85.0, 8010, 8090)
        self.store.set_node_last_seen("history-node", 8085)
        alerts = self.store.list_alerts(status="resolved", now=8100, thresholds=self.thresholds)
        self.assertEqual(alerts["counts"]["active"], 0)
        self.assertEqual(alerts["counts"]["resolved"], 1)
        self.assertEqual(alerts["alerts"][0]["node_name"], "测试节点 history-node")
        self.assertEqual(alerts["alerts"][0]["resolved_at"], 8090)
        with self.assertRaises(ValueError):
            self.store.ingest(make_meta("bad-node"), {"cpu": {"pct": float("nan")}}, thresholds=self.thresholds, now=8100)
        with self.assertRaises(ValueError):
            self.store.ingest({"id": "../bad"}, make_sample(), thresholds=self.thresholds, now=8100)


if __name__ == "__main__":
    unittest.main()
