"""Minimal Ryu controller app for the live Ryu/Mininet demo (Issue 11).

Behaviour:
  1. Baseline: a standard Ryu L2 learning switch (table-miss -> controller,
     learn src MAC -> port, flood on unknown dst). This is the well-known
     pattern from ryu.app.simple_switch_13 -- it guarantees the topology is
     pingable out of the box, independent of anything this demo installs.
  2. On top of that baseline, this app exposes a small REST API (via
     ryu.app.wsgi, the same mechanism Ryu's own simple_switch_rest_13.py
     example uses) so an external orchestration script can push an
     already-conflict-checked, externally-translated flow rule into the
     running switch's real flow table with a plain HTTP POST:

         POST /demo/flows/<dpid>   body: canonical Rule dict, e.g.
         {"dpid": 1, "table_id": 0, "priority": 10,
          "match": {"eth_type": 2048, "ipv4_dst": "10.0.0.3"},
          "actions": [{"type": "OUTPUT", "port": 3}]}

     The dict shape is exactly the one produced by
     src/parser/intent_parser.py::translate_intent() / consumed by
     src/conflict/rule.py::rule_from_dict() -- this module only converts it
     into a real ryu.ofproto OFPFlowMod and calls datapath.send_msg().

This module does not itself decide whether a rule is safe to install --
that decision (via src/conflict/detector.py) is made by the orchestration
script (scripts/run_demo.py) *before* it ever POSTs here. This app is only
the "actuator" half of the pipeline.
"""

from __future__ import annotations

import json

from ryu.app.wsgi import ControllerBase, Response, WSGIApplication, route
from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import CONFIG_DISPATCHER, MAIN_DISPATCHER, set_ev_cls
from ryu.lib.packet import ether_types, ethernet, packet
from ryu.ofproto import ofproto_v1_3

_INSTANCE_NAME = "demo_app"
_URL = "/demo/flows/{dpid}"


class DemoApp(app_manager.RyuApp):
    """L2 learning switch + REST-driven flow install for the live demo."""

    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]
    _CONTEXTS = {"wsgi": WSGIApplication}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.mac_to_port: dict[int, dict[str, int]] = {}
        self.datapaths: dict[int, object] = {}
        wsgi = kwargs["wsgi"]
        wsgi.register(DemoFlowController, {_INSTANCE_NAME: self})

    # -- baseline: standard learning-switch behaviour ----------------------

    @set_ev_cls(ofp_event.EventOFPSwitchFeatures, CONFIG_DISPATCHER)
    def switch_features_handler(self, ev):
        datapath = ev.msg.datapath
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser

        self.datapaths[datapath.id] = datapath
        self.mac_to_port.setdefault(datapath.id, {})

        # Table-miss flow entry: send unmatched packets to the controller.
        match = parser.OFPMatch()
        actions = [parser.OFPActionOutput(ofproto.OFPP_CONTROLLER, ofproto.OFPCML_NO_BUFFER)]
        self.add_flow(datapath, 0, match, actions)
        self.logger.info("switch %s connected, table-miss flow installed", datapath.id)

    def add_flow(self, datapath, priority, match, actions, buffer_id=None):
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser
        inst = [parser.OFPInstructionActions(ofproto.OFPIT_APPLY_ACTIONS, actions)]
        if buffer_id:
            mod = parser.OFPFlowMod(
                datapath=datapath, buffer_id=buffer_id, priority=priority, match=match, instructions=inst
            )
        else:
            mod = parser.OFPFlowMod(datapath=datapath, priority=priority, match=match, instructions=inst)
        datapath.send_msg(mod)
        return mod

    @set_ev_cls(ofp_event.EventOFPPacketIn, MAIN_DISPATCHER)
    def _packet_in_handler(self, ev):
        msg = ev.msg
        datapath = msg.datapath
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser
        in_port = msg.match["in_port"]

        pkt = packet.Packet(msg.data)
        eth = pkt.get_protocols(ethernet.ethernet)[0]
        if eth.ethertype == ether_types.ETH_TYPE_LLDP:
            return

        dst, src = eth.dst, eth.src
        dpid = datapath.id
        self.mac_to_port.setdefault(dpid, {})
        self.mac_to_port[dpid][src] = in_port

        out_port = self.mac_to_port[dpid].get(dst, ofproto.OFPP_FLOOD)
        actions = [parser.OFPActionOutput(out_port)]

        if out_port != ofproto.OFPP_FLOOD:
            match = parser.OFPMatch(in_port=in_port, eth_dst=dst, eth_src=src)
            if msg.buffer_id != ofproto.OFP_NO_BUFFER:
                self.add_flow(datapath, 1, match, actions, msg.buffer_id)
                return
            self.add_flow(datapath, 1, match, actions)

        data = msg.data if msg.buffer_id == ofproto.OFP_NO_BUFFER else None
        out = parser.OFPPacketOut(
            datapath=datapath, buffer_id=msg.buffer_id, in_port=in_port, actions=actions, data=data
        )
        datapath.send_msg(out)

    # -- externally-translated rule install ---------------------------------

    def install_canonical_rule(self, dpid: int, rule: dict) -> dict:
        """Install a canonical Rule dict (see module docstring) on `dpid`.

        Raises KeyError if the switch is not connected, ValueError if the
        rule references a match/action field this demo doesn't translate.
        """
        datapath = self.datapaths[dpid]
        parser = datapath.ofproto_parser
        match = parser.OFPMatch(**_translate_match(rule.get("match", {})))
        actions = _translate_actions(datapath, rule.get("actions", []))
        priority = rule.get("priority")
        priority = 1 if priority is None else priority
        mod = self.add_flow(datapath, priority, match, actions)
        self.logger.info("installed rule on dpid=%s priority=%s: %s", dpid, priority, rule)
        return {"dpid": dpid, "priority": priority, "match": rule.get("match", {}), "cookie": mod.cookie}


# Canonical field names (see conflict/rule.py, parser/intent_parser.py) map
# 1:1 onto Ryu's OFPMatch OXM kwarg names for every field this demo uses.
_MATCH_PASSTHROUGH = {
    "in_port",
    "eth_src",
    "eth_dst",
    "eth_type",
    "ip_proto",
    "ipv4_src",
    "ipv4_dst",
    "tcp_src",
    "tcp_dst",
    "udp_src",
    "udp_dst",
    "icmpv4_type",
}


def _translate_match(match: dict) -> dict:
    kwargs = {}
    for name, value in match.items():
        if name not in _MATCH_PASSTHROUGH:
            raise ValueError(f"demo_app cannot translate match field {name!r}")
        if name in ("ipv4_src", "ipv4_dst") and isinstance(value, str) and value.endswith("/32"):
            value = value[: -len("/32")]
        kwargs[name] = value
    return kwargs


def _translate_actions(datapath, actions: list) -> list:
    parser = datapath.ofproto_parser
    out = []
    for action in actions:
        kind = str(action.get("type", "")).upper()
        if kind == "OUTPUT":
            out.append(parser.OFPActionOutput(int(action["port"])))
        elif kind == "DROP":
            continue  # empty instruction list == drop in OpenFlow
        elif kind == "SET_QUEUE":
            out.append(parser.OFPActionSetQueue(int(action["queue_id"])))
        else:
            raise ValueError(f"demo_app cannot translate action type {kind!r}")
    return out


class DemoFlowController(ControllerBase):
    def __init__(self, req, link, data, **config):
        super().__init__(req, link, data, **config)
        self.demo_app: DemoApp = data[_INSTANCE_NAME]

    @route("demo_flows", _URL, methods=["POST"])
    def post_flow(self, req, **kwargs):
        dpid = int(kwargs["dpid"])
        try:
            rule = json.loads(req.body) if req.body else {}
        except ValueError:
            return Response(status=400, body=json.dumps({"error": "invalid JSON"}))
        try:
            result = self.demo_app.install_canonical_rule(dpid, rule)
        except KeyError:
            return Response(status=404, body=json.dumps({"error": f"dpid {dpid} not connected"}))
        except ValueError as e:
            return Response(status=422, body=json.dumps({"error": str(e)}))
        return Response(content_type="application/json", body=json.dumps(result))
