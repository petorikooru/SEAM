"""Provision a BeanAir Streaming route from a compatible deployed flow."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from dataclasses import dataclass
from importlib.resources import files
from typing import Any, NotRequired, TypedDict
from uuid import NAMESPACE_URL, uuid5

from kai_bridge_inspection.domain.errors import ConfigurationError

_MAC = re.compile(r"(?:[0-9a-f]{16}|(?:[0-9a-f]{2}:){7}[0-9a-f]{2}|(?:[0-9a-f]{2}-){7}[0-9a-f]{2})", re.I)
_MANAGED = "SEAM-managed BeanAir Streaming route."
_BUILDER = "Build WebSocket telemetry payload"
_TEMPLATE_ERROR = (
    "Deploy one enabled BeanAir Streaming template with DEVICE_ID, MQTT_TOPIC, "
    "a configured MQTT broker, and the WebSocket telemetry payload builder."
)


_DIAGNOSTICS = (
    ("INFERRED_SAMPLE_RATE", "sample-rate", "Hz"),
    ("NTP_STATUS", "clock-sync", ""),
    ("DATA_LATENCY_SECONDS", "latency", "s"),
    ("MQTT_DEVICE_STATUS", "mqtt-status", ""),
    ("ACC_LOST_SAMPLES_COUNT", "lost-samples", "samples/channel"),
)


def _route_id(device: str, key: str) -> str:
    namespace = uuid5(NAMESPACE_URL, f"seam:beanair-streaming:{device}")
    return uuid5(namespace, key).hex[:16]


def _auxiliary_path(device: str, suffix: str) -> str:
    return f"{device}/{suffix}"


def beanair_diagnostic_streams(flows: list[dict[str, Any]], device: str) -> list[dict[str, str]]:
    paths = {
        node.get("path") for node in flows if node.get("type") == "websocket-listener"
        and any(node.get("id") == _route_id(device, f"diagnostic-listener:{suffix}") for _, suffix, _ in _DIAGNOSTICS)
    }
    return [
        {"metric": metric, "path": _auxiliary_path(device, suffix), "unit": unit}
        for metric, suffix, unit in _DIAGNOSTICS if f"/{_auxiliary_path(device, suffix)}" in paths
    ]


def _with_diagnostics(
    flows: list[dict[str, Any]], stream: _Stream,
) -> list[dict[str, Any]] | None:
    device = stream.device
    if stream.tab.get("info") != _MANAGED:
        return None
    function_id = _route_id(device, "diagnostics")
    if any(node.get("id") == function_id for node in flows):
        if len(beanair_diagnostic_streams(flows, device)) == len(_DIAGNOSTICS):
            return None
        raise ConfigurationError("The managed BeanDevice diagnostic routes are incomplete. Review them in Node-RED.")
    existing_paths = {
        node["path"].lstrip("/") for node in flows
        if node.get("type") == "websocket-listener" and isinstance(node.get("path"), str)
    }
    outputs: list[list[str]] = []
    added: list[dict[str, Any]] = []
    tab_id = stream.tab["id"]
    for index, (metric, suffix, _) in enumerate(_DIAGNOSTICS):
        path = _auxiliary_path(device, suffix)
        if path in existing_paths:
            raise ConfigurationError(f"The WebSocket path /{path} is already used in Node-RED.")
        sender = _route_id(device, f"diagnostic-sender:{suffix}")
        listener = _route_id(device, f"diagnostic-listener:{suffix}")
        outputs.append([sender])
        added.extend([
            {"id": sender, "type": "websocket out", "z": tab_id, "name": metric,
             "server": listener, "client": "", "x": 590, "y": 40 + 45 * index, "wires": []},
            {"id": listener, "type": "websocket-listener", "path": "/" + path, "wholemsg": "false"},
        ])
    script = files(__package__).joinpath("beandevice-diagnostics.js").read_text(encoding="utf-8")
    added.append({
        "id": function_id, "type": "function", "z": tab_id, "name": "BeanDevice stream diagnostics",
        "func": script, "outputs": len(outputs), "x": 350, "y": 70, "wires": outputs,
    })
    ids = {node["id"] for node in flows}
    if any(node["id"] in ids for node in added):
        raise ConfigurationError("Managed diagnostic node IDs are already used in Node-RED.")
    source_id = next(node["id"] for node in stream.nodes if node["type"] == "mqtt in")
    updated = deepcopy(flows)
    source = next(node for node in updated if node["id"] == source_id)
    source["datatype"] = "buffer"
    source["wires"][0].append(function_id)
    return [*updated, *added]


def remove_beanair_flow(flows: list[dict[str, Any]], device_id: str) -> list[dict[str, Any]] | None:
    """Remove SEAM-owned flow parts while preserving manually authored tabs and shared brokers."""
    device = beanair_mac(device_id)
    nodes = {node["id"]: node for node in flows}
    tab_id = _route_id(device, "tab")
    sender_id = _route_id(device, "sender")
    listener_id = _route_id(device, "listener")
    tab, sender, listener = (nodes.get(identifier, {}) for identifier in (tab_id, sender_id, listener_id))
    remove: set[str] = set()
    if tab.get("info") == _MANAGED and any(
        entry.get("name") == "DEVICE_ID" and entry.get("value") == device for entry in tab.get("env", [])
    ):
        builders = [
            node for node in flows if node.get("z") == tab_id and node.get("name") == _BUILDER
        ]
        # A disabled tab still belongs to the sensor. Analyze its structure as if enabled.
        possible = {**nodes, tab_id: {**tab, "disabled": False}}
        stream = _stream(builders[0], possible) if len(builders) == 1 else None
        if stream is None:
            raise ConfigurationError("The managed BeanDevice tab was changed. Review it in Node-RED before deletion.")
        remove.update({tab_id, *(node["id"] for node in stream.nodes)})
        remove.update({sender_id, _route_id(device, "diagnostics")})
        for _, suffix, _ in _DIAGNOSTICS:
            diagnostic_sender = _route_id(device, f"diagnostic-sender:{suffix}")
            diagnostic_listener = _route_id(device, f"diagnostic-listener:{suffix}")
            output = nodes.get(diagnostic_sender)
            config = nodes.get(diagnostic_listener)
            if output and (output.get("z") != tab_id or output.get("server") != diagnostic_listener):
                raise ConfigurationError("A diagnostic output was changed. Review it in Node-RED before deletion.")
            if config and (config.get("type") != "websocket-listener"
                           or config.get("path") != "/" + _auxiliary_path(device, suffix)):
                raise ConfigurationError("A diagnostic listener was changed. Review it in Node-RED before deletion.")
            remove.update({diagnostic_sender, diagnostic_listener})
        if any(node.get("z") == tab_id and node["id"] not in remove for node in flows):
            raise ConfigurationError("The managed tab contains additional nodes. Move them before deleting the sensor.")
    elif sender.get("type") == "websocket out" and sender.get("server") == listener_id:
        remove.add(sender_id)
    else:
        return None

    if listener.get("type") == "websocket-listener" and listener.get("path") == "/" + beanair_route_path(device):
        remove.add(listener_id)
    elif listener:
        raise ConfigurationError("The managed WebSocket listener was changed. Review it in Node-RED before deletion.")

    remaining = deepcopy([node for node in flows if node["id"] not in remove])
    for node in remaining:
        for output in node.get("wires", []):
            if sender_id in output and node.get("name") == _BUILDER and node.get("z") == sender.get("z"):
                output.remove(sender_id)
            if any(target in remove for target in output):
                raise ConfigurationError("Another Node-RED flow still references this sensor's nodes.")
        if any(node.get(key) in remove for key in ("z", "server", "client")) or any(
            link in remove for link in node.get("links", [])
        ):
            raise ConfigurationError("Another Node-RED flow still uses this sensor's route.")

    broker_id = uuid5(NAMESPACE_URL, f"seam:beanair-broker:{device}").hex[:16]
    if tab_id in remove and not any(node.get("broker") == broker_id for node in remaining):
        remaining = [node for node in remaining if node["id"] != broker_id or node.get("type") != "mqtt-broker"]
    return remaining


class BeanAirBroker(TypedDict):
    host: str
    port: int
    username: str
    password: str
    tls: bool
    protocol: NotRequired[str]


def _bootstrap_stream(device: str, broker: BeanAirBroker, topic: str) -> list[dict[str, Any]]:
    asset = files(__package__).joinpath("beandevice-streaming-template.json")
    template: list[dict[str, Any]] = json.loads(asset.read_text(encoding="utf-8"))
    broker_id = uuid5(NAMESPACE_URL, f"seam:beanair-broker:{device}").hex[:16]
    for node in template:
        if node["type"] == "mqtt in":
            node["broker"] = broker_id
    broker_node: dict[str, Any] = {
        "id": broker_id, "type": "mqtt-broker", "name": f"SEAM BeanDevice {device}",
        "broker": broker["host"], "port": str(broker["port"]), "usetls": broker["tls"],
        "protocolVersion": broker.get("protocol", "4"), "keepalive": "60", "cleansession": True, "verifyservercert": True,
    }
    generated = provision_beanair_flow([*template, broker_node], device)
    if generated is None:
        raise ConfigurationError("The bundled BeanDevice template did not produce a route.")
    template_ids = {node["id"] for node in template}
    result = [node for node in generated if node["id"] not in template_ids]
    tab = next(node for node in result if node["type"] == "tab")
    next(entry for entry in tab["env"] if entry["name"] == "MQTT_TOPIC")["value"] = topic
    if broker["username"]:
        broker_node["credentials"] = {"user": broker["username"], "password": broker["password"]}
    return result


def beanair_mac(value: str) -> str:
    value = value.strip()
    if not _MAC.fullmatch(value):
        raise ConfigurationError("Enter a 16-digit BeanAir MAC address.")
    return value.replace(":", "").replace("-", "").upper()


def beanair_route_path(device_id: str) -> str:
    return f"{beanair_mac(device_id)}/STREAMING"


def beanair_topic_matches(topic: object, device: str) -> bool:
    if not isinstance(topic, str) or not topic or len(topic.encode("utf-8", errors="replace")) > 512:
        return False
    if any(char in topic for char in ("+", "#", "\0")):
        return False
    macs = [level.upper() for level in topic.split("/") if re.fullmatch(r"[0-9a-fA-F]{16}", level)]
    return macs == [device]


@dataclass
class _Stream:
    tab: dict[str, Any]
    nodes: list[dict[str, Any]]
    builder: dict[str, Any]
    device: str
    topic: str


def _stream(builder: dict[str, Any], nodes: dict[str, dict[str, Any]]) -> _Stream | None:
    tab = nodes.get(builder.get("z", ""), {})
    if tab.get("type") != "tab" or tab.get("disabled"):
        return None
    local = [node for node in nodes.values() if node.get("z") == tab["id"]]
    if not isinstance(builder.get("wires"), list) or len(builder["wires"]) != 1:
        return None
    parents: dict[str, set[str]] = {}
    for node in local:
        for output in node.get("wires", []):
            for target in output:
                if target in nodes:
                    parents.setdefault(target, set()).add(node["id"])
    ancestors = {builder["id"]}
    pending = [builder["id"]]
    while pending:
        upstream = parents.get(pending.pop(), set()) - ancestors
        ancestors.update(upstream)
        pending.extend(upstream)
    stages = [node for node in local if node["id"] in ancestors]
    sources = [node for node in stages if node.get("type") == "mqtt in"]
    roots = ancestors - parents.keys()
    if len(sources) != 1 or roots != {sources[0]["id"]} or any(
        node.get("type") not in {"mqtt in", "function", "join"} or node.get("d") or node.get("g")
        for node in stages
    ):
        return None

    source = sources[0]
    broker = nodes.get(source.get("broker", ""), {})
    if broker.get("type") != "mqtt-broker" or broker.get("z"):
        return None
    env = {entry["name"]: entry.get("value") for entry in tab.get("env", [])}
    device = env.get("DEVICE_ID", "")
    if not isinstance(device, str) or not re.fullmatch(r"[0-9A-F]{16}", device):
        return None
    topic = env.get("MQTT_TOPIC")
    if not isinstance(topic, str) or not beanair_topic_matches(topic, device):
        return None
    if source.get("topic") != "${MQTT_TOPIC}" or not re.search(
        r"""env\.get\(\s*['"]DEVICE_ID['"]\s*\)""", builder.get("func", "")
    ):
        return None
    return _Stream(tab, stages, builder, device, topic)


def provision_beanair_flow(
    flows: list[dict[str, Any]], device_id: str, discovered_broker: BeanAirBroker | None = None,
    discovered_topic: str | None = None,
) -> list[dict[str, Any]] | None:
    """Reuse an active listener or append an isolated copy of the streaming pipeline."""
    device = beanair_mac(device_id)
    path = "/" + beanair_route_path(device)
    if discovered_topic is not None and not beanair_topic_matches(discovered_topic, device):
        raise ConfigurationError("The discovered MQTT topic does not match the BeanDevice MAC.")
    nodes: dict[str, dict[str, Any]] = {}
    for node in flows:
        key = node.get("id")
        if not isinstance(key, str) or not key or key in nodes:
            raise ConfigurationError("The deployed Node-RED flow IDs are invalid.")
        nodes[key] = node

    streams = [
        stream for node in flows
        if node.get("type") == "function" and node.get("name") == _BUILDER
        if (stream := _stream(node, nodes)) is not None
    ]
    listeners = [
        node for node in flows if node.get("type") == "websocket-listener"
        and isinstance(node.get("path"), str) and "/" + node["path"].lstrip("/") == path
    ]
    if listeners:
        if len(listeners) == 1 and listeners[0].get("wholemsg", "false") in (False, "false"):
            listener_id = listeners[0]["id"]
            for stream in streams:
                if stream.device != device or (discovered_topic is not None and stream.topic != discovered_topic):
                    continue
                for output in stream.builder["wires"]:
                    for target in output:
                        sender = nodes.get(target, {})
                        if (sender.get("type") == "websocket out" and not sender.get("d")
                                and not sender.get("client") and sender.get("server") == listener_id
                                and sender.get("z") == stream.tab["id"]):
                            return _with_diagnostics(flows, stream)
        raise ConfigurationError(f"The WebSocket path {path} is in use in Node-RED. Review the existing route.")

    matching = [
        stream for stream in streams if stream.device == device
        and (discovered_topic is None or stream.topic == discovered_topic)
    ]
    templates = [stream for stream in streams if stream.tab.get("info") != _MANAGED]
    if not matching and discovered_broker is not None:
        generated = _bootstrap_stream(device, discovered_broker, discovered_topic or beanair_route_path(device))
        if any(node["id"] in nodes for node in generated):
            raise ConfigurationError("A managed BeanDevice flow already exists. Review it in Node-RED.")
        return [*flows, *generated]
    candidates = matching or templates
    if len(candidates) != 1:
        raise ConfigurationError(_TEMPLATE_ERROR)
    stream = candidates[0]
    def identifier(key: str) -> str:
        return _route_id(device, key)

    sender_id = identifier("sender")
    listener_id = identifier("listener")
    label = f"SEAM BeanAir {device}"
    if matching:
        tab_id = stream.tab["id"]
        updated = deepcopy(flows)
        builder = next(node for node in updated if node["id"] == stream.builder["id"])
    else:
        tab_id = identifier("tab")
        ids = {node["id"]: identifier("stage:" + node["id"]) for node in stream.nodes}
        if any(key in nodes for key in [tab_id, *ids.values()]):
            raise ConfigurationError("A managed BeanAir flow already exists. Review it in Node-RED.")
        tab = {
            "id": tab_id, "type": "tab", "label": label, "disabled": False, "info": _MANAGED,
            "env": deepcopy(stream.tab["env"]),
        }
        overrides = {"DEVICE_ID": device, "MQTT_TOPIC": beanair_route_path(device)}
        for entry in tab["env"]:
            if entry["name"] in overrides:
                entry["value"] = overrides[entry["name"]]
        updated = [*flows, tab]
        for node in stream.nodes:
            stage = deepcopy(node)
            stage.update(
                id=ids[node["id"]], z=tab_id,
                wires=[[ids[target] for target in output if target in ids] for output in node["wires"]],
            )
            updated.append(stage)
        builder = next(node for node in updated if node["id"] == ids[stream.builder["id"]])

    if sender_id in nodes or listener_id in nodes:
        raise ConfigurationError("A managed BeanAir WebSocket already exists. Review it in Node-RED.")
    builder["wires"][0].append(sender_id)
    updated.extend([
        {"id": sender_id, "type": "websocket out", "z": tab_id, "name": label, "server": listener_id,
         "client": "", "x": builder.get("x", 120) + 240, "y": builder.get("y", 100), "wires": []},
        {"id": listener_id, "type": "websocket-listener", "path": path, "wholemsg": "false"},
    ])
    updated_nodes = {node["id"]: node for node in updated}
    new_stream = _stream(builder, updated_nodes)
    if new_stream is not None:
        return _with_diagnostics(updated, new_stream) or updated
    return updated
