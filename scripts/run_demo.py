#!/usr/bin/env python3
"""Live Ryu/Mininet demo for Issue 11.

Two scenarios, run end-to-end from a single command:

  Scenario A (conflict blocked): a real Shadowing conflict pair from
  data/ibnbench/FlowConflict-Ryu.xlsx is parsed with
  conflict/parse_rule.py::parse_rule() and checked with
  conflict/detector.py::detect_conflict() *before* any install is
  attempted. The detector flags the conflict and the script refuses to
  install the second rule. This part needs no live switch at all, so it
  always runs, even without root/Mininet.

  Scenario B (successful install): a non-conflicting pair of flow rules
  (dpid=1, ports matching controller/demo_topo.py's 3-host topology) is
  checked by the same detector, clears, and is installed into a real Open
  vSwitch instance via controller/demo_app.py's REST API. The install is
  verified two ways: (1) `ovs-ofctl dump-flows` on the live switch shows the
  installed entries, (2) a real `ping` between the hosts succeeds. This
  scenario requires root (Mininet) and is skipped with a clear message if
  not run as root.

Usage:
    sudo uv run python scripts/run_demo.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

from conflict.detector import detect_conflict  # noqa: E402
from conflict.parse_rule import parse_rule  # noqa: E402
from conflict.rule import rule_from_dict  # noqa: E402

REST_PORT = 8080
OFP_PORT = 6653


def _hr(title: str) -> None:
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}")


# ---------------------------------------------------------------------------
# Scenario A: conflict detected before install (no live network needed)
# ---------------------------------------------------------------------------


def scenario_a() -> None:
    _hr("SCENARIO A: conflict detected BEFORE install (blocked)")

    try:
        sys.path.insert(0, str(SRC))
        from dataset import load_flow_conflict

        df = load_flow_conflict("Ryu")
        shadow = df[(df["conflicting"]) & (df["conflict_type"] == "Shadowing")].iloc[0]
        raw1, raw2 = shadow["rule1"], shadow["rule2"]
        print("Source: real Shadowing pair from data/ibnbench/FlowConflict-Ryu.xlsx")
    except Exception as e:  # dataset gitignored / not present locally
        print(f"(FlowConflict-Ryu.xlsx unavailable ({e}); using an equivalent synthetic pair)")
        raw1 = json.dumps(
            {
                "dpid": 1,
                "table_id": 0,
                "priority": 100,
                "match": {"eth_type": 2048, "ip_proto": 1, "icmpv4_type": 8, "ipv4_dst": "10.0.0.1"},
                "actions": [{"type": "OUTPUT", "port": 3}],
            }
        )
        raw2 = json.dumps(
            {
                "dpid": 1,
                "table_id": 0,
                "priority": 110,
                "match": {"eth_type": 2048, "ip_proto": 1, "ipv4_dst": "10.0.0.1"},
                "actions": [{"type": "OUTPUT", "port": 4}],
            }
        )

    rule1, _ = parse_rule(raw1, controller="Ryu")
    rule2, _ = parse_rule(raw2, controller="Ryu")

    print(f"\nrule1 (already installed): {raw1}")
    print(f"rule2 (candidate for install): {raw2}")

    conflicting, conflict_type = detect_conflict(rule1, rule2)
    print(f"\ndetect_conflict(rule1, rule2) -> conflicting={conflicting}, type={conflict_type}")

    assert conflicting, "expected this pair to conflict"
    print(
        f"\n[BLOCKED] rule2 conflicts with an already-installed rule "
        f"(type={conflict_type}). NOT sending OFPFlowMod for rule2."
    )
    print("Scenario A result: conflict correctly caught before installation.")


# ---------------------------------------------------------------------------
# Scenario B: clean pair, checked, installed on a live switch, verified
# ---------------------------------------------------------------------------

RULE_B1 = {
    "dpid": 1,
    "table_id": 0,
    "priority": 10,
    "match": {"eth_type": 2048, "ipv4_dst": "10.0.0.3"},
    "actions": [{"type": "OUTPUT", "port": 3}],
}
RULE_B2 = {
    "dpid": 1,
    "table_id": 0,
    "priority": 10,
    "match": {"eth_type": 2048, "ipv4_dst": "10.0.0.1"},
    "actions": [{"type": "OUTPUT", "port": 1}],
}


def _check_clean_pair() -> None:
    r1 = rule_from_dict(RULE_B1)
    r2 = rule_from_dict(RULE_B2)
    conflicting, conflict_type = detect_conflict(r1, r2)
    print(f"detect_conflict(rule_b1, rule_b2) -> conflicting={conflicting}, type={conflict_type}")
    assert not conflicting, "scenario B pair was supposed to be non-conflicting"
    print("[CLEAR] no conflict detected; both rules are safe to install.")


def _start_ryu_manager() -> subprocess.Popen:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(SRC) + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "ryu.cmd.manager",
            "--ofp-tcp-listen-port",
            str(OFP_PORT),
            "--wsapi-port",
            str(REST_PORT),
            "controller.demo_app",
        ],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    return proc


def _wait_for_rest(proc: subprocess.Popen, timeout: float = 20.0) -> bool:
    import urllib.error
    import urllib.request

    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            return False
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{REST_PORT}/", timeout=1)
            return True
        except urllib.error.HTTPError:
            return True  # server is up, just no route at "/"
        except Exception:
            time.sleep(0.5)
    return False


def _post_flow(dpid: int, rule: dict) -> dict:
    import urllib.request

    body = json.dumps(rule).encode()
    req = urllib.request.Request(
        f"http://127.0.0.1:{REST_PORT}/demo/flows/{dpid}", data=body, method="POST"
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read())


def scenario_b() -> None:
    _hr("SCENARIO B: non-conflicting rules installed and verified with real traffic")

    _check_clean_pair()

    if getattr(os, "geteuid", lambda: -1)() != 0:
        print(
            "\nSkipping the live Mininet/Ryu install+ping part of Scenario B: "
            "this process is not running as root. Mininet requires root to "
            "create network namespaces / OVS ports. Re-run with:\n"
            "    sudo uv run python scripts/run_demo.py\n"
            "The conflict-detection-before-install logic above ran for real "
            "and required no elevated privileges."
        )
        return

    from mininet.link import TCLink
    from mininet.log import setLogLevel
    from mininet.net import Mininet
    from mininet.node import OVSSwitch, RemoteController

    sys.path.insert(0, str(SRC / "controller"))
    from demo_topo import DemoTopo

    setLogLevel("warning")

    print("\nStarting ryu-manager (controller.demo_app) ...")
    ryu_proc = _start_ryu_manager()
    net = None
    try:
        if not _wait_for_rest(ryu_proc):
            out = ryu_proc.stdout.read() if ryu_proc.stdout else ""
            print(f"[FAIL] ryu-manager did not come up in time. Output:\n{out[-4000:]}")
            return
        print(f"ryu-manager REST API up on 127.0.0.1:{REST_PORT}")

        print("\nBuilding Mininet topology (1 switch, 3 hosts) ...")
        net = Mininet(topo=DemoTopo(), switch=OVSSwitch, link=TCLink, controller=None, autoSetMacs=True)
        net.addController("c0", controller=RemoteController, ip="127.0.0.1", port=OFP_PORT)
        net.start()

        # Give the switch a moment to complete its OpenFlow handshake.
        time.sleep(2)

        print("\nInstalling rule_b1 and rule_b2 via POST /demo/flows/1 ...")
        result1 = _post_flow(1, RULE_B1)
        print(f"  installed: {result1}")
        result2 = _post_flow(1, RULE_B2)
        print(f"  installed: {result2}")

        s1 = net.get("s1")
        flow_dump = s1.dpctl("dump-flows")
        print("\novs-ofctl dump-flows s1:")
        print(flow_dump)
        found_b1 = "nw_dst=10.0.0.3" in flow_dump or "ipv4_dst=10.0.0.3" in flow_dump
        found_b2 = "nw_dst=10.0.0.1" in flow_dump or "ipv4_dst=10.0.0.1" in flow_dump
        print(f"rule_b1 present in flow table: {found_b1}")
        print(f"rule_b2 present in flow table: {found_b2}")

        h1, h3 = net.get("h1"), net.get("h3")
        print("\nRunning real traffic test: h1 ping h3 ...")
        ping_out = h1.cmd("ping -c 3 -W 1 10.0.0.3")
        print(ping_out)
        loss_ok = "0% packet loss" in ping_out
        print(f"Scenario B result: flows installed={found_b1 and found_b2}, ping succeeded={loss_ok}")
    finally:
        if net is not None:
            net.stop()
        ryu_proc.terminate()
        try:
            ryu_proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            ryu_proc.kill()


def main() -> None:
    scenario_a()
    scenario_b()
    _hr("DEMO COMPLETE")


if __name__ == "__main__":
    main()
