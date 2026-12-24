"""Tests for the self-contained Linux /proc collector using fixture files."""

import os
import shutil
import unittest

from probe_app import collector
from probe_app.ssh_pull import build_remote_source
from tests.helpers import make_tempdir


STAT_V1 = """cpu  100 0 50 800 50 0 0 0 0 0
cpu0 50 0 25 400 25 0 0 0 0 0
cpu1 50 0 25 400 25 0 0 0 0 0
intr 0
ctxt 1000
"""

STAT_V2 = """cpu  160 0 60 840 60 0 0 0 0 0
cpu0 85 0 30 440 30 0 0 0 0 0
cpu1 75 0 30 400 30 0 0 0 0 0
intr 0
ctxt 1100
"""

MEMINFO = """MemTotal:       16384000 kB
MemFree:         2000000 kB
MemAvailable:    8192000 kB
Buffers:          500000 kB
Cached:          3000000 kB
SwapTotal:       4194304 kB
SwapFree:        3145728 kB
"""

NET_DEV = """Inter-|   Receive                                                |  Transmit
 face |bytes    packets errs drop fifo frame compressed multicast|bytes    packets errs drop fifo colls carrier compressed
    lo: 9000000 10 0 0 0 0 0 0 9000000 10 0 0 0 0 0 0
  eth0: 1000000 20 0 0 0 0 0 0 2000000 30 0 0 0 0 0 0
docker0: 3000000 40 0 0 0 0 0 0 4000000 50 0 0 0 0 0 0
"""

DISKSTATS = """   8       0 sda 100 0 2048 10 50 0 1024 20 0 30 30
   8       1 sda1 100 0 4096 10 50 0 2048 20 0 30 30
   7       0 loop0 1 0 999 0 1 0 999 0 0 0 0
 253       0 dm-0 10 0 512 1 5 0 256 2 0 2 3
"""

MOUNTS = """/dev/sda1 / ext4 rw,relatime 0 0
/dev/sdb1 /data ext4 rw,relatime 0 0
/dev/sda1 /boot ext4 rw,relatime 0 0
tmpfs /run tmpfs rw,nosuid 0 0
proc /proc proc rw 0 0
sysfs /sys sysfs rw 0 0
"""

OS_RELEASE = """NAME="Ubuntu"
VERSION="20.04.6 LTS (Focal Fossa)"
PRETTY_NAME="Ubuntu 20.04.6 LTS"
ID=ubuntu
"""

CPUINFO = """processor : 0
model name : Example Xeon E5-2680 v4 @ 2.40GHz
flags : fpu vme
"""

FS_SIZES = {
    "/": (100 * 1024 ** 3, 60 * 1024 ** 3, 40 * 1024 ** 3),
    "/data": (200 * 1024 ** 3, 170 * 1024 ** 3, 30 * 1024 ** 3),
    "/boot": (1 * 1024 ** 3, 512 * 1024 ** 2, 512 * 1024 ** 2),
}


def fake_fs_probe(mount):
    return FS_SIZES[mount]


def proc_stat_line(pid, name, utime, stime, rss_pages):
    rest = ["S", "1", "1", "1", "0", "-1", "4194304", "0", "0", "0", "0",
            str(utime), str(stime), "0", "0", "20", "0", "1", "0", "0", "1000", str(rss_pages)]
    return "%d (%s) %s" % (pid, name, " ".join(rest))


def write_tree(root, version):
    proc = os.path.join(root, "proc")
    sysdir = os.path.join(root, "sys")
    etc = os.path.join(root, "etc")
    for directory in (proc, os.path.join(proc, "net"), os.path.join(sysdir, "block"), etc):
        if not os.path.isdir(directory):
            os.makedirs(directory)
    with open(os.path.join(proc, "stat"), "w") as handle:
        handle.write(STAT_V1 if version == 1 else STAT_V2)
    with open(os.path.join(proc, "meminfo"), "w") as handle:
        handle.write(MEMINFO)
    with open(os.path.join(proc, "loadavg"), "w") as handle:
        handle.write("1.20 0.80 0.45 2/300 12345\n")
    with open(os.path.join(proc, "uptime"), "w") as handle:
        handle.write("12345.67 9999.00\n")
    with open(os.path.join(proc, "net", "dev"), "w") as handle:
        handle.write(NET_DEV)
    with open(os.path.join(proc, "diskstats"), "w") as handle:
        handle.write(DISKSTATS)
    with open(os.path.join(proc, "mounts"), "w") as handle:
        handle.write(MOUNTS)
    with open(os.path.join(proc, "cpuinfo"), "w") as handle:
        handle.write(CPUINFO)
    with open(os.path.join(etc, "os-release"), "w") as handle:
        handle.write(OS_RELEASE)
    for device in ("sda", "loop0", "dm-0"):
        os.makedirs(os.path.join(sysdir, "block", device), exist_ok=True)
    for pid in (101, 102):
        pdir = os.path.join(proc, str(pid))
        os.makedirs(pdir, exist_ok=True)
        if version == 1:
            text = proc_stat_line(101, "python3", 15, 5, 1000) if pid == 101 else proc_stat_line(102, "mysqld", 40, 10, 3000)
        else:
            text = proc_stat_line(101, "python3", 20, 10, 1000) if pid == 101 else proc_stat_line(102, "worker", 55, 15, 3500)
        with open(os.path.join(pdir, "stat"), "w") as handle:
            handle.write(text + "\n")
    # A non-numeric entry such as self must not be counted as a process.
    os.makedirs(os.path.join(proc, "self"), exist_ok=True)
    return proc, sysdir, etc


class CollectorFixtureTest(unittest.TestCase):
    def setUp(self):
        self.tmp = make_tempdir("qx-collector-")
        self.proc, self.sysdir, self.etc = write_tree(self.tmp, 1)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_parse_cpu_and_memory(self):
        stats = collector.parse_cpu_stat(STAT_V1)
        self.assertEqual(stats["cpu"], {"total": 1000, "idle": 850})
        self.assertEqual(stats["cpu0"]["total"], 500)
        memory = collector.parse_meminfo(MEMINFO)
        self.assertEqual(memory["total_bytes"], 16384000 * 1024)
        self.assertEqual(memory["pct"], 50.0)
        self.assertEqual(memory["swap_pct"], 25.0)
        self.assertEqual(collector.parse_loadavg("1.2 0.8 0.4 1/2 3"), [1.2, 0.8, 0.4])
        self.assertEqual(collector.parse_uptime("123.5 456"), 123.5)

    def test_network_aggregation_skips_loopback_and_virtual(self):
        rows = collector.parse_net_dev(NET_DEV)
        self.assertEqual(len(rows), 3)
        totals = collector.aggregate_network(rows)
        self.assertEqual(totals, {"rx_bytes": 1000000, "tx_bytes": 2000000})
        self.assertTrue(collector.is_virtual_interface("docker0"))
        self.assertFalse(collector.is_virtual_interface("ens192"))
        # Containers may only expose virtual interfaces; never discard every interface.
        only_virtual = collector.aggregate_network([{"name": "eth0", "rx_bytes": 7, "tx_bytes": 8}])
        self.assertEqual(only_virtual["rx_bytes"], 7)

    def test_diskstats_whole_devices_and_pseudo_devices(self):
        allowed = collector.whole_block_devices(self.sysdir)
        self.assertEqual(allowed, {"sda", "dm-0"})
        devices = collector.parse_diskstats(DISKSTATS, allowed)
        self.assertEqual(set(devices), {"sda", "dm-0"})
        self.assertEqual(devices["sda"]["read_bytes"], 2048 * 512)
        self.assertEqual(sum(item["write_bytes"] for item in devices.values()), (1024 + 256) * 512)

    def test_mounts_and_filesystems(self):
        mounts = collector.parse_mounts(MOUNTS)
        self.assertEqual([item["mount"] for item in mounts], ["/", "/data", "/boot"])
        filesystems = collector.collect_filesystems(mounts, fake_fs_probe)
        by_mount = dict((item["mount"], item) for item in filesystems)
        self.assertEqual(filesystems[0]["mount"], "/")
        self.assertEqual(set(by_mount), {"/", "/data", "/boot"})
        self.assertEqual(by_mount["/"]["pct"], 60.0)
        self.assertEqual(by_mount["/data"]["pct"], 85.0)
        self.assertEqual(collector._unescape_mount("/mnt/My\\040Disk"), "/mnt/My Disk")

    def test_stateful_collector_derives_deltas(self):
        probe = collector.ProbeCollector(proc_root=self.proc, sys_root=self.sysdir, etc_root=self.etc,
                                         fs_probe=fake_fs_probe, first_wait=0.05)
        first = probe.sample()
        self.assertEqual(first["cpu"]["pct"], 0.0)
        self.assertEqual(len(first["cpu"]["per_core"]), 2)
        self.assertEqual(first["processes"]["total"], 2)
        self.assertEqual(first["processes"]["top"][0]["name"], "mysqld")
        page_size = first["processes"]["top"][0]["rss_bytes"] // 3000
        write_tree(self.tmp, 2)
        second = probe.sample()
        self.assertAlmostEqual(second["cpu"]["pct"], 58.33, places=2)
        self.assertAlmostEqual(second["cpu"]["per_core"][0], 47.06, places=1)
        self.assertAlmostEqual(second["cpu"]["per_core"][1], 85.71, places=1)
        self.assertEqual(second["disk_pct"], 85.0)
        self.assertEqual(second["disk_mount"], "/data")
        self.assertEqual(second["memory"]["pct"], 50.0)
        self.assertEqual(second["load"], [1.2, 0.8, 0.45])
        self.assertEqual(second["processes"]["total"], 2)
        self.assertEqual(second["processes"]["top"][0]["name"], "worker")
        self.assertEqual(second["processes"]["top"][0]["rss_bytes"], 3500 * page_size)
        self.assertEqual(second["counters"]["net_rx_bytes"], 1000000)
        self.assertEqual(second["counters"]["disk_read_bytes"], (2048 + 512) * 512)
        self.assertEqual(second["counters"]["disk_write_bytes"], (1024 + 256) * 512)
        self.assertEqual(second["meta"]["os"], "Ubuntu 20.04.6 LTS")
        self.assertEqual(second["meta"]["cpu_model"], "Example Xeon E5-2680 v4 @ 2.40GHz")
        self.assertEqual(second["meta"]["cores"], 2)
        self.assertIn("collected_at", second)

    def test_collect_once_and_remote_source_are_standalone(self):
        sample = collector.collect_once(wait=0.05, proc_root=self.proc, sys_root=self.sysdir,
                                        etc_root=self.etc, fs_probe=fake_fs_probe)
        self.assertEqual(sample["disk_mount"], "/data")
        self.assertEqual(len(sample["filesystems"]), 3)
        source = build_remote_source()
        compile(source, "remote_collector.py", "exec")
        self.assertNotIn("from .", source)
        self.assertIn("collect_once(wait=0.55)", source)


if __name__ == "__main__":
    unittest.main()
