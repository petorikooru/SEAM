// BeanAir TN-RF-004 section 8.3. Keep diagnostics separate from motion data.
const frame = msg.payload;
if (!Buffer.isBuffer(frame) || frame.length < 32 || frame[1] !== 0x03)
    return null;

const rate = frame.readUInt16LE(8);
const count = frame.readUInt16LE(17);
const milliseconds = frame.readUInt16LE(6);
if (!rate || !count || milliseconds > 999)
    return null;

const reference = frame.readUInt32LE(2) + milliseconds / 1000;
const sequence = frame.readUIntLE(14, 3);
const previousCount = frame.readUInt16LE(25);
const last = reference + (sequence * previousCount + count - 1) / rate;
// Track missed sequence numbers, allowing a late packet to clear its estimate.
const modulus = 0x1000000;
const history = 1024;
let state = context.get("streamSequence");
if (!state || reference > state.reference) {
    state = {reference, head: sequence, missing: 0, pending: {}};
} else if (reference === state.reference) {
    const next = (sequence - (state.head % modulus) + modulus) % modulus;
    if (next > 0 && next < modulus / 2) {
        const previousHead = state.head;
        state.head += next;
        state.missing += (next - 1) * previousCount;
        for (const key of Object.keys(state.pending)) {
            if (Number(key) <= state.head - history)
                delete state.pending[key];
        }
        if (previousCount) {
            for (let missing = Math.max(previousHead + 1, state.head - history + 1); missing < state.head; missing++)
                state.pending[missing] = previousCount;
        }
    } else if (next >= modulus / 2) {
        const late = state.head + next - modulus;
        if (Object.prototype.hasOwnProperty.call(state.pending, late)) {
            state.missing -= state.pending[late];
            delete state.pending[late];
        }
    }
}
context.set("streamSequence", state);

const now = Date.now();
if (now - (context.get("lastDiagnosticMs") || 0) < 1000)
    return null;
context.set("lastDiagnosticMs", now);
const latency = now / 1000 - last;
const timestamp = (BigInt(now) * 1000000n).toString();

function envelope(metric, value, unit) {
    return {payload: JSON.stringify({
        schema: "kai.telemetry.v1",
        device_id: env.get("DEVICE_ID"),
        source_topic: msg.topic,
        points: [{metric_name: metric, value, unit, timestamp_ns: timestamp}],
    })};
}

return [
    envelope("INFERRED_SAMPLE_RATE", rate, "Hz"),
    envelope("NTP_STATUS", frame[27] & 1 ? "synchronized" : "not synchronized", null),
    reference > 0 && latency >= 0 ? envelope("DATA_LATENCY_SECONDS", latency, "s") : null,
    envelope("MQTT_DEVICE_STATUS", "receiving", null),
    reference === state.reference ? envelope("ACC_LOST_SAMPLES_COUNT", state.missing, "samples/channel") : null,
];
