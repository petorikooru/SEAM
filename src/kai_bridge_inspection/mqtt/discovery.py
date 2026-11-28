"""Short-lived BeanDevice discovery. Telemetry collection remains in Node-RED."""

from __future__ import annotations

import re
import socket
import ssl
from dataclasses import dataclass
from threading import Event
from time import monotonic
from typing import Any

from paho.mqtt import client as mqtt

from kai_bridge_inspection.domain.errors import MqttConnectionError
from kai_bridge_inspection.nodered.beanair_routes import BeanAirBroker

DEFAULT_TOPIC_FILTER = "#/STREAMING"
MQTT_PROTOCOLS = {"3": mqtt.MQTTv31, "4": mqtt.MQTTv311, "5": mqtt.MQTTv5}
_MAX_TOPIC_BYTES = 512
_MAX_DEVICES = 256
_MAC = re.compile(r"[0-9a-fA-F]{16}")


# BeanAir TN-RF-004, table 21 and section 8.3.
_DEVICE_TYPES = {
    0x01: ("AX-3D", "beandevice_accelerometer"),
    0x02: ("HI-INC Mono", "beandevice_inclinometer"),
    0x03: ("HI-INC Bi", "beandevice_inclinometer"),
    0x04: ("X-INC Mono", "beandevice_combo"),
    0x05: ("X-INC Bi", "beandevice_combo"),
    0x06: ("AX-3DS", "beandevice_accelerometer"),
}


@dataclass(frozen=True)
class BeanDeviceDetection:
    topic: str
    model: str = ""
    profile: str = ""


def detect_beandevice(topic: str, payload: bytes) -> BeanDeviceDetection:
    # A Streaming frame has a 29-byte header and at least one 3-byte sample.
    if len(payload) >= 32 and payload[1] == 0x03:
        model, profile = _DEVICE_TYPES.get(payload[0], ("", ""))
        return BeanDeviceDetection(topic, model, profile)
    return BeanDeviceDetection(topic)


def discovery_subscription(filter_text: str) -> str:
    if filter_text == DEFAULT_TOPIC_FILTER:
        return "#"
    if not filter_text or "\0" in filter_text or len(filter_text.encode("utf-8")) > _MAX_TOPIC_BYTES:
        raise ValueError("Enter a valid MQTT topic filter or #/STREAMING.")
    levels = filter_text.split("/")
    for index, level in enumerate(levels):
        if level == "+" or (level == "#" and index == len(levels) - 1):
            continue
        if "+" in level or "#" in level:
            raise ValueError("Enter a valid MQTT topic filter or #/STREAMING.")
    return filter_text


def discover_beandevices(
    broker: BeanAirBroker, topic_filter: str, cancelled: Event,
) -> dict[str, BeanDeviceDetection]:
    """Collect one topic and optional hardware model per MAC."""
    subscription = discovery_subscription(topic_filter)
    protocol = MQTT_PROTOCOLS[broker.get("protocol", "4")]
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=protocol)
    client.connect_timeout = 5.0
    devices: dict[str, BeanDeviceDetection] = {}
    deadline: float | None = None
    broker_accepted = False
    error = ""
    endpoint = f"{broker['host']}:{broker['port']}"
    filter_hint = " Try +/STREAMING if the broker restricts #." if topic_filter == DEFAULT_TOPIC_FILTER else ""

    def connected(
        connection: Any, _userdata: object, _flags: object, reason: Any, _properties: object,
    ) -> None:
        nonlocal broker_accepted, error
        if reason.is_failure:
            error = f"The MQTT broker rejected login at {endpoint} ({reason})."
            return
        broker_accepted = True
        if connection.subscribe(subscription, qos=0)[0] != mqtt.MQTT_ERR_SUCCESS:
            error = "Could not send the MQTT subscription."

    def subscribed(
        _client: Any, _userdata: object, _mid: int, reasons: list[Any], _properties: object,
    ) -> None:
        nonlocal deadline, error
        if not reasons or any(reason.is_failure for reason in reasons):
            error = f"The broker denied subscription to {subscription}.{filter_hint}"
        else:
            deadline = monotonic() + 10.0

    def received(_client: Any, _userdata: object, message: Any) -> None:
        if message.retain:
            return
        topic: str = message.topic
        if len(topic.encode("utf-8")) > _MAX_TOPIC_BYTES or any(char in topic for char in "+#\0"):
            return
        if topic_filter == DEFAULT_TOPIC_FILTER and not topic.endswith("/STREAMING"):
            return
        macs = [level for level in topic.split("/") if _MAC.fullmatch(level)]
        if len(macs) != 1:
            return
        mac = macs[0].upper()
        existing = devices.get(mac)
        if existing is None and len(devices) < _MAX_DEVICES:
            devices[mac] = detect_beandevice(topic, message.payload)
        elif existing is not None and not existing.model and existing.topic == topic:
            devices[mac] = detect_beandevice(topic, message.payload)

    client.on_connect = connected
    client.on_subscribe = subscribed
    client.on_message = received
    try:
        if cancelled.is_set():
            return {}
        if broker["username"]:
            client.username_pw_set(broker["username"], broker["password"])
        if broker["tls"]:
            client.tls_set()
        if client.connect(broker["host"], broker["port"], keepalive=30) != mqtt.MQTT_ERR_SUCCESS:
            raise MqttConnectionError("Could not start the MQTT connection.")
        handshake_end = monotonic() + 7.0
        while not cancelled.is_set():
            time_left = (deadline if deadline is not None else handshake_end) - monotonic()
            if time_left <= 0:
                if deadline is not None:
                    return devices
                if broker_accepted:
                    raise MqttConnectionError(f"The broker did not confirm subscription to {subscription}.{filter_hint}")
                raise MqttConnectionError(f"{endpoint} accepted TCP but did not reply to MQTT CONNECT. Check the broker listener and TLS setting.")
            code = client.loop(timeout=min(0.2, time_left))
            if error:
                raise MqttConnectionError(error)
            if code != mqtt.MQTT_ERR_SUCCESS:
                if deadline is not None:
                    raise MqttConnectionError("The MQTT connection closed during discovery.")
                if broker_accepted:
                    raise MqttConnectionError(f"The broker closed the connection during subscription to {subscription}.{filter_hint}")
                raise MqttConnectionError(f"{endpoint} closed the connection before MQTT login completed. Check the broker listener and TLS setting.")
        return {}
    except socket.gaierror as exc:
        raise MqttConnectionError(f"SEAM could not resolve the MQTT broker hostname {broker['host']}.") from exc
    except ConnectionRefusedError as exc:
        raise MqttConnectionError(
            f"TCP connection to {endpoint} was refused from the SEAM machine. "
            "Use an MQTT listener address reachable from this machine."
        ) from exc
    except TimeoutError as exc:
        raise MqttConnectionError(f"Connection to {endpoint} timed out from the SEAM machine.") from exc
    except ssl.SSLCertVerificationError as exc:
        raise MqttConnectionError(f"SEAM could not verify the TLS certificate for {endpoint}.") from exc
    except ssl.SSLError as exc:
        raise MqttConnectionError(f"TLS negotiation failed at {endpoint}. Check the MQTT port and TLS setting.") from exc
    except (OSError, ValueError) as exc:
        raise MqttConnectionError(f"Could not open an MQTT connection to {endpoint}. Check the host, port, and TLS setting.") from exc
    finally:
        client.disconnect()
