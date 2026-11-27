"""Provision a BeanAir Streaming route from a compatible deployed flow."""

from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import dataclass
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from kai_bridge_inspection.domain.errors import ConfigurationError

_MAC = re.compile(r"(?:[0-9a-f]{16}|(?:[0-9a-f]{2}:){7}[0-9a-f]{2}|(?:[0-9a-f]{2}-){7}[0-9a-f]{2})", re.I)
_MANAGED = "SEAM-managed BeanAir Streaming route."
_BUILDER = "Build WebSocket telemetry payload"
_TEMPLATE_ERROR = (
    "Deploy one enabled BeanAir Streaming template with DEVICE_ID, MQTT_TOPIC, "
    "a configured MQTT broker, and the WebSocket telemetry payload builder."
)


def beanair_mac(value: str) -> str:
    value = value.strip()
    if not _MAC.fullmatch(value):
        raise ConfigurationError("Enter a 16-digit BeanAir MAC address.")
    return value.replace(":", "").replace("-", "").upper()


def beanair_route_path(device_id: str) -> str:
    return f"{beanair_mac(device_id)}/STREAMING"


@dataclass
class _Stream:
    tab: dict[str, Any]
    nodes: list[dict[str, Any]]
    builder: dict[str, Any]
    device: str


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
    if env.get("MQTT_TOPIC") != beanair_route_path(device):
        return None
    if source.get("topic") != "${MQTT_TOPIC}" or not re.search(
        r"""env\.get\(\s*['"]DEVICE_ID['"]\s*\)""", builder.get("func", "")
    ):
        return None
    return _Stream(tab, stages, builder, device)


def provision_beanair_flow(
    flows: list[dict[str, Any]], device_id: str,
) -> list[dict[str, Any]] | None:
    """Reuse an active listener or append an isolated copy of the streaming pipeline."""
    device = beanair_mac(device_id)
    path = "/" + beanair_route_path(device)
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
                if stream.device != device:
                    continue
                for output in stream.builder["wires"]:
                    for target in output:
                        sender = nodes.get(target, {})
                        if (sender.get("type") == "websocket out" and not sender.get("d")
                                and not sender.get("client") and sender.get("server") == listener_id
                                and sender.get("z") == stream.tab["id"]):
                            return None
        raise ConfigurationError(f"The WebSocket path {path} is in use in Node-RED. Review the existing route.")

    matching = [stream for stream in streams if stream.device == device]
    templates = [stream for stream in streams if stream.tab.get("info") != _MANAGED]
    candidates = matching or templates
    if len(candidates) != 1:
        raise ConfigurationError(_TEMPLATE_ERROR)
    stream = candidates[0]
    namespace = uuid5(NAMESPACE_URL, f"seam:beanair-streaming:{device}")

    def identifier(key: str) -> str:
        return uuid5(namespace, key).hex[:16]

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
    return updated
