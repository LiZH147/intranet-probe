"""Tests for generating per-node agent environment files."""

import os
import shutil
import subprocess
import sys
import unittest

from probe_app.util import derive_agent_token
from tests.helpers import make_tempdir


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class RenderAgentEnvsTest(unittest.TestCase):
    def test_generates_one_token_per_node_without_leasing_master_secret(self):
        outdir = make_tempdir("qx-envs-")
        try:
            env = dict(os.environ)
            env["PROBE_HUB_SECRET"] = "render-test-master-secret"
            completed = subprocess.run(
                [sys.executable, os.path.join(ROOT, "scripts", "render_agent_envs.py"),
                 "--fleet", os.path.join(ROOT, "config", "fleet.demo.json"),
                 "--hub", "http://198.51.100.11:8787/", "--outdir", outdir],
                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8",
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            files = sorted(name for name in os.listdir(outdir) if name.endswith(".env"))
            self.assertEqual(len(files), 12)
            tokens = set()
            with open(os.path.join(outdir, "dcn5.env"), "r", encoding="utf-8") as handle:
                text = handle.read()
            self.assertNotIn("render-test-master-secret", text)
            self.assertIn("PROBE_HUB=http://198.51.100.11:8787", text)
            self.assertIn("PROBE_NODE_ID=dcn5", text)
            self.assertIn("PROBE_NODE_NAME=dcn5", text)
            self.assertIn("PROBE_CAMPUS_PORT=10105", text)
            self.assertIn("PROBE_INTRANET_IP=198.51.100.21/24", text)
            self.assertIn("PROBE_INTERVAL=60", text)
            for name in files:
                with open(os.path.join(outdir, name), "r", encoding="utf-8") as handle:
                    content = handle.read()
                values = {}
                for line in content.splitlines():
                    if "=" in line and not line.startswith("#"):
                        key, value = line.split("=", 1)
                        values[key] = value
                node_id = values["PROBE_NODE_ID"]
                self.assertEqual(name, node_id + ".env")
                self.assertEqual(values["PROBE_NODE_TOKEN"], derive_agent_token("render-test-master-secret", node_id))
                self.assertNotIn("PROBE_HUB_SECRET", content)
                tokens.add(values["PROBE_NODE_TOKEN"])
                # Every node maps to its own campus/intranet labels from the fleet file.
                self.assertTrue(values["PROBE_CAMPUS_HOST"])
                if node_id == "serv00":
                    self.assertEqual(values["PROBE_INTRANET_IP"], "node.example.com")
                else:
                    self.assertTrue(values["PROBE_INTRANET_IP"].endswith("/24"))
            self.assertEqual(len(tokens), 12)
            if os.name == "posix":
                mode = os.stat(os.path.join(outdir, "dcn5.env")).st_mode & 0o777
                self.assertEqual(mode, 0o600)
        finally:
            shutil.rmtree(outdir, ignore_errors=True)

    def test_missing_secret_fails_closed(self):
        outdir = make_tempdir("qx-envs-empty-")
        try:
            env = dict(os.environ)
            env.pop("PROBE_HUB_SECRET", None)
            completed = subprocess.run(
                [sys.executable, os.path.join(ROOT, "scripts", "render_agent_envs.py"),
                 "--hub", "http://198.51.100.11:8787", "--outdir", outdir],
                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8",
            )
            self.assertEqual(completed.returncode, 2)
            self.assertIn("PROBE_HUB_SECRET", completed.stderr)
            self.assertEqual([name for name in os.listdir(outdir) if name.endswith(".env")], [])
        finally:
            shutil.rmtree(outdir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
