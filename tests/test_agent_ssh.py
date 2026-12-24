"""Tests for push-agent helpers, SSH pull mode, CLI helpers and Python 3.8 syntax."""

import io
import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout

from probe_app import cli
from probe_app.agent import build_payload, detect_intranet_ip, resolve_agent_token
from probe_app.alerts import merge_thresholds
from probe_app.ssh_pull import SshPoller, build_remote_source, build_ssh_command, parse_snapshot_output
from probe_app.storage import Store
from probe_app.util import derive_agent_token, token_matches, valid_node_id
from tests.helpers import make_sample


class AgentAndSshTest(unittest.TestCase):
    def test_per_node_tokens_and_validation(self):
        token = derive_agent_token("fleet-secret", "dcn1")
        self.assertEqual(len(token), 64)
        self.assertTrue(token_matches("fleet-secret", "dcn1", token))
        self.assertFalse(token_matches("fleet-secret", "dcn2", token))
        self.assertFalse(token_matches("other-secret", "dcn1", token))
        self.assertFalse(token_matches("fleet-secret", "dcn1", ""))
        self.assertNotEqual(token, derive_agent_token("fleet-secret", "dcn2"))
        self.assertTrue(valid_node_id("dcn1"))
        self.assertTrue(valid_node_id("rack_21.lab"))
        for bad in ("../etc", "", "with space", "中文"):
            self.assertFalse(valid_node_id(bad), bad)

    def test_build_payload_includes_inventory_and_remote_meta(self):
        config = {"id": "dcn1", "name": "校园网节点 .29", "group": "校园直连",
                  "campus_host": "192.0.2.11", "campus_port": 22, "intranet_ip": "198.51.100.11/24"}
        sample = make_sample(cpu=31.0)
        payload = build_payload(config, sample)
        self.assertEqual(set(payload), {"node", "sample"})
        self.assertEqual(payload["node"]["id"], "dcn1")
        self.assertEqual(payload["node"]["intranet_ip"], "198.51.100.11/24")
        self.assertEqual(payload["node"]["os"], "Ubuntu 20.04.6 LTS")
        self.assertEqual(payload["node"]["hostname"], "test-host")
        self.assertEqual(payload["node"]["agent_version"], "0.1.0")
        self.assertIs(payload["sample"], sample)
        self.assertEqual(detect_intranet_ip("http://127.0.0.1:8787"), "127.0.0.1")

    def test_agent_token_resolution_prefers_per_node_token(self):
        self.assertEqual(resolve_agent_token("per-node-token", "master-secret", "dcn1"), "per-node-token")
        self.assertEqual(resolve_agent_token("", "master-secret", "dcn1"),
                         derive_agent_token("master-secret", "dcn1"))
        self.assertEqual(resolve_agent_token("", "", "dcn1", allow_anonymous=True), "")
        with self.assertRaises(ValueError):
            resolve_agent_token("", "", "dcn1")

    def test_ssh_command_is_non_interactive_and_explicit(self):
        command = build_ssh_command("192.0.2.20", 10105, "ops", "~/.ssh/id_ed25519", 7)
        self.assertEqual(command[0], "ssh")
        self.assertIn("-p", command)
        self.assertEqual(command[command.index("-p") + 1], "10105")
        self.assertIn("BatchMode=yes", command)
        self.assertIn("ConnectTimeout=7", command)
        self.assertIn("StrictHostKeyChecking=accept-new", command)
        self.assertIn("IdentitiesOnly=yes", command)
        self.assertEqual(command[-3:], ["ops@192.0.2.20", "python3", "-"])
        without_key = build_ssh_command("192.0.2.11", 22, "root", "", 5)
        self.assertNotIn("-i", without_key)
        self.assertEqual(without_key[-3:], ["root@192.0.2.11", "python3", "-"])
        pinned = build_ssh_command("192.0.2.20", 10105, "ops", "~/.ssh/id_ed25519", 7,
                                   "yes", "~/.ssh/qingxun_known_hosts")
        self.assertIn("StrictHostKeyChecking=yes", pinned)
        self.assertIn("UserKnownHostsFile=" + os.path.expanduser("~/.ssh/qingxun_known_hosts"), pinned)

    def test_parse_snapshot_output_accepts_clean_and_noisy_stdout(self):
        payload = {"cpu": {"pct": 1.5}, "memory": {"pct": 2.5}, "meta": {"os": "Ubuntu"}}
        clean = json.dumps(payload)
        self.assertEqual(parse_snapshot_output(clean), payload)
        noisy = "Warning: something on stdout\n" + clean + "\n"
        self.assertEqual(parse_snapshot_output(noisy), payload)
        for text in ("", "not json", "{}", '{"cpu": {}, "unrelated": true}'):
            with self.assertRaises(ValueError):
                parse_snapshot_output(text)

    def test_remote_source_is_compilable_and_self_contained(self):
        source = build_remote_source()
        compile(source, "remote_collector.py", "exec")
        self.assertNotIn("from .", source)
        self.assertIn("collect_once(wait=0.55)", source)

    def test_ssh_poller_ingests_without_agent_and_records_errors(self):
        store = Store(":memory:")
        fleet = {"defaults": {"ssh_user": "root", "ssh_key": "~/.ssh/id_ed25519", "interval": 15, "connect_timeout": 5,
                                      "strict_host_key": "yes", "known_hosts": "~/.ssh/qingxun_known_hosts"},
                 "nodes": [
                     {"id": "dcn5", "name": "机房节点 .21", "group": "端口映射", "campus_host": "192.0.2.20",
                      "campus_port": 10105, "intranet_ip": "198.51.100.21/24"},
                     {"id": "dcn1", "name": "校园网节点 .29", "group": "校园直连", "campus_host": "192.0.2.11",
                      "campus_port": 22, "intranet_ip": "198.51.100.11/24"},
                 ]}
        thresholds = merge_thresholds()
        calls = []
        logs = []

        def runner(command, source, timeout):
            calls.append((command, source, timeout))
            sample = make_sample(cpu=33.0)
            host = "dcn5" if "10105" in command else "dcn1"
            sample["meta"]["hostname"] = "srv-" + host
            return sample

        poller = SshPoller(store, fleet, thresholds, remote_source="SOURCE", runner=runner, log=logs.append)
        result = poller.poll_all()
        self.assertEqual(result, {"dcn5": True, "dcn1": True})
        self.assertEqual(len(calls), 2)
        for command, source, timeout in calls:
            self.assertEqual(source, "SOURCE")
            self.assertGreaterEqual(timeout, 20)
            self.assertIn("BatchMode=yes", command)
            self.assertIn("StrictHostKeyChecking=yes", command)
            self.assertIn("UserKnownHostsFile=" + os.path.expanduser("~/.ssh/qingxun_known_hosts"), command)
        self.assertTrue(any("10105" in command for command, _, _ in calls))
        overview = store.overview(thresholds=thresholds, range_key="1h")
        self.assertEqual(overview["summary"]["total"], 2)
        self.assertEqual(overview["summary"]["online"], 2)
        self.assertEqual(overview["summary"]["avg_cpu"], 33.0)
        by_id = dict((node["id"], node) for node in overview["nodes"])
        self.assertEqual(by_id["dcn5"]["source"], "ssh")
        self.assertEqual(by_id["dcn5"]["campus_endpoint"], "192.0.2.20:10105")
        self.assertEqual(by_id["dcn5"]["intranet_ip"], "198.51.100.21/24")
        self.assertEqual(by_id["dcn5"]["hostname"], "srv-dcn5")
        self.assertEqual(by_id["dcn1"]["campus_endpoint"], "192.0.2.11")

        def failing_runner(command, source, timeout):
            if "10105" in command:
                raise RuntimeError("SSH 失败：Permission denied")
            return runner(command, source, timeout)

        poller.runner = failing_runner
        result = poller.poll_all()
        self.assertEqual(result, {"dcn5": False, "dcn1": True})
        overview = store.overview(thresholds=thresholds, range_key="1h")
        by_id = dict((node["id"], node) for node in overview["nodes"])
        self.assertIn("Permission denied", by_id["dcn5"]["last_error"])
        self.assertEqual(by_id["dcn5"]["latest"]["cpu_pct"], 33.0)
        self.assertTrue(logs)
        poller.runner = runner
        self.assertTrue(poller.poll_all()["dcn5"])
        overview = store.overview(thresholds=thresholds, range_key="1h")
        by_id = dict((node["id"], node) for node in overview["nodes"])
        self.assertIsNone(by_id["dcn5"]["last_error"])
        store.close()

    def test_cli_helpers_do_not_start_servers(self):
        parser = cli.build_parser()
        args = parser.parse_args(["token", "--id", "dcn1", "--secret", "abc"])
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.run_token(args), 0)
        self.assertEqual(out.getvalue().strip(), derive_agent_token("abc", "dcn1"))
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        check_args = parser.parse_args(["check-fleet", "--config", os.path.join(root, "config", "fleet.demo.json")])
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.run_check_fleet(check_args), 0)
        text = out.getvalue()
        self.assertIn("共 12 台节点", text)
        self.assertIn("192.0.2.20:10105", text)
        self.assertIn("198.51.100.28/24", text)
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(cli.main(["serve"]), 2)
        self.assertIn("PROBE_HUB_SECRET", err.getvalue())
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(cli.main(["agent", "--hub", "ftp://nope", "--id", "x", "--secret", "s", "--once"]), 2)
        self.assertIn("--hub", err.getvalue())
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(cli.main(["token", "--id", "dcn1"]), 2)
        self.assertIn("密钥", err.getvalue())

    def test_every_python_file_parses_as_python_38(self):
        import ast
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        checked = 0
        for base in ("probe_app", "tests"):
            for dirpath, dirnames, filenames in os.walk(os.path.join(root, base)):
                dirnames[:] = [d for d in dirnames if d != "__pycache__"]
                for filename in filenames:
                    if not filename.endswith(".py"):
                        continue
                    path = os.path.join(dirpath, filename)
                    with open(path, "r", encoding="utf-8") as handle:
                        ast.parse(handle.read(), filename=path, feature_version=(3, 8))
                    checked += 1
        with open(os.path.join(root, "probe.py"), "r", encoding="utf-8") as handle:
            ast.parse(handle.read(), filename="probe.py", feature_version=(3, 8))
        checked += 1
        self.assertGreaterEqual(checked, 12)


if __name__ == "__main__":
    unittest.main()
