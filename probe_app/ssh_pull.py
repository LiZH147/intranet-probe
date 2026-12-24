"""Optional zero-install SSH pull mode for the given campus entry points."""

import json
import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import __version__


def build_remote_source():
    """collector.py is standalone, so it can be piped to `python3 -` remotely."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "collector.py")
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def build_ssh_command(host, port, user, key=None, connect_timeout=5, strict_host_key="accept-new", known_hosts=None):
    command = [
        "ssh",
        "-p", str(int(port)),
        "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=%d" % max(2, int(connect_timeout)),
        "-o", "StrictHostKeyChecking=" + str(strict_host_key or "accept-new"),
        "-o", "LogLevel=ERROR",
    ]
    if known_hosts:
        command.extend(["-o", "UserKnownHostsFile=" + os.path.expanduser(str(known_hosts))])
    if key:
        command.extend(["-i", os.path.expanduser(str(key)), "-o", "IdentitiesOnly=yes"])
    command.extend(["%s@%s" % (user or "root", host), "python3", "-"])
    return command


def parse_snapshot_output(stdout):
    text = (stdout or "").strip()
    if not text:
        raise ValueError("远端没有返回指标数据")
    try:
        result = json.loads(text)
    except ValueError:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        result = None
        for line in reversed(lines):
            if line.startswith("{"):
                try:
                    result = json.loads(line)
                    break
                except ValueError:
                    continue
        if result is None:
            raise ValueError("远端返回的不是合法 JSON 指标")
    if not isinstance(result, dict) or "cpu" not in result or "memory" not in result:
        raise ValueError("远端返回的指标结构不完整")
    return result


def run_remote_snapshot(command, source, timeout):
    try:
        completed = subprocess.run(
            command,
            input=source,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError:
        raise RuntimeError("未找到 ssh 客户端，请先安装 openssh-client")
    except subprocess.TimeoutExpired:
        raise RuntimeError("SSH 采集超时")
    if completed.returncode != 0:
        detail = (completed.stderr or "").strip().splitlines()
        raise RuntimeError("SSH 失败：" + (detail[-1][:200] if detail else "exit %s" % completed.returncode))
    return parse_snapshot_output(completed.stdout)


class SshPoller(object):
    def __init__(self, store, fleet, thresholds, remote_source=None, runner=None, log=None):
        self.store = store
        self.fleet = fleet
        self.thresholds = thresholds
        self.source = remote_source if remote_source is not None else build_remote_source()
        self.runner = runner or run_remote_snapshot
        self.log = log or (lambda message: None)
        defaults = fleet.get("defaults") or {}
        self.default_user = defaults.get("ssh_user") or "root"
        self.default_key = defaults.get("ssh_key") or "~/.ssh/id_ed25519"
        self.interval = max(5, int(defaults.get("interval") or 60))
        self.connect_timeout = max(2, int(defaults.get("connect_timeout") or 5))
        self.strict_host_key = str(defaults.get("strict_host_key") or "accept-new").strip().lower()
        if self.strict_host_key not in ("yes", "accept-new"):
            raise ValueError("ssh strict_host_key 仅支持 yes 或 accept-new")
        self.known_hosts = str(defaults.get("known_hosts") or "").strip()
        self.stop_event = threading.Event()
        self._last_errors = {}
        self._last_results = {}

    def _poll_node(self, node):
        host = node.get("campus_host") or ""
        port = int(node.get("campus_port") or 22)
        user = node.get("ssh_user") or self.default_user
        key = node.get("ssh_key") or self.default_key
        if not host:
            raise ValueError("缺少 campus_host")
        command = build_ssh_command(host, port, user, key, self.connect_timeout,
                                    self.strict_host_key, self.known_hosts or None)
        remote_timeout = self.connect_timeout + 20
        sample = self.runner(command, self.source, remote_timeout)
        # The node may have been removed from the UI while this SSH poll was in flight.
        if not any(item.get("id") == node.get("id") for item in (self.fleet.get("nodes") or [])):
            return None
        remote_meta = sample.get("meta") if isinstance(sample.get("meta"), dict) else {}
        meta = {
            "id": node["id"],
            "name": node["name"],
            "group": node["group"],
            "campus_host": host,
            "campus_port": port,
            "intranet_ip": node.get("intranet_ip") or "",
            "hostname": remote_meta.get("hostname", ""),
            "os": remote_meta.get("os", ""),
            "kernel": remote_meta.get("kernel", ""),
            "arch": remote_meta.get("arch", ""),
            "cpu_model": remote_meta.get("cpu_model", ""),
            "agent_version": remote_meta.get("agent_version", __version__),
        }
        return self.store.ingest(meta, sample, thresholds=self.thresholds, source="ssh")

    def poll_all(self):
        nodes = self.fleet.get("nodes") or []
        results = {}
        if not nodes:
            return results
        # All 11 hosts fit in one wave on a Windows/Linux workstation; capping lower
        # doubled wall-clock time for the last three nodes without saving real resources.
        workers = min(16, len(nodes))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = dict((pool.submit(self._poll_node, node), node) for node in nodes)
            for future in as_completed(futures):
                node = futures[future]
                node_id = node["id"]
                try:
                    result = future.result()
                    if result is None:
                        # Node was deleted while polling; just drop the stale result.
                        results[node_id] = False
                        self._last_errors.pop(node_id, None)
                        continue
                    results[node_id] = True
                    self._last_errors.pop(node_id, None)
                    self._last_results[node_id] = time.time()
                    if result.get("fired") or result.get("resolved"):
                        self.log("[ssh] %s 告警状态变化：触发 %d，恢复 %d" % (node_id, len(result.get("fired") or []), len(result.get("resolved") or [])))
                except Exception as exc:
                    message = str(exc) or exc.__class__.__name__
                    results[node_id] = False
                    self.store.record_poll_error(node_id, message)
                    if self._last_errors.get(node_id) != message:
                        self.log("[ssh] %s 采集失败：%s" % (node_id, message))
                    self._last_errors[node_id] = message
        return results

    def run(self):
        while not self.stop_event.is_set():
            started = time.monotonic()
            try:
                self.poll_all()
            except Exception as exc:
                self.log("[ssh] 轮询器异常：%s" % exc)
            elapsed = time.monotonic() - started
            # Read interval dynamically so a change saved from the settings page applies on the next loop.
            interval = max(5, int((self.fleet.get("defaults") or {}).get("interval") or self.interval))
            self.stop_event.wait(max(1.0, interval - elapsed))

    def start(self):
        thread = threading.Thread(target=self.run, name="qingxun-ssh-poller", daemon=True)
        thread.start()
        return thread

    def stop(self):
        self.stop_event.set()
