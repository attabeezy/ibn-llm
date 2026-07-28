"""Minimal Mininet topology for the live Ryu demo (Issue 11).

One switch (s1, dpid=1), three hosts (h1=10.0.0.1, h2=10.0.0.2, h3=10.0.0.3)
attached in host-number order, so Mininet's default OVS port numbering gives
h1 -> s1 port 1, h2 -> s1 port 2, h3 -> s1 port 3. scripts/run_demo.py's
scenario B flow rules assume exactly this dpid/port mapping.
"""

from __future__ import annotations

from mininet.topo import Topo


class DemoTopo(Topo):
    def build(self):
        s1 = self.addSwitch("s1")
        for i in range(1, 4):
            host = self.addHost(f"h{i}", ip=f"10.0.0.{i}/24")
            self.addLink(host, s1)


topos = {"demo": DemoTopo}
