"""SkyBridge recording file (.skyrec).

A recording is the four shared-memory mappings (camera, world, actors, gear) sampled
over time. It is not a save and it contains no game assets: only the bytes the
SKSE plugin would have written, or a synthetic stand-in with the same layout
(shared/BridgeShared.h).

File, little-endian:

    char magic[4] = "SBR1"
    uint32 version = 1
    uint32 header_json_bytes
    utf-8 JSON object (notes, beats). No fixed schema beyond "beats" being optional.

    then records until EOF:
        uint8  channel     1 camera, 2 world, 3 actors, 4 gear
        uint8  encoding    0 raw mapping bytes, 1 compact (see bridge_logic.expand_*)
        float64 t          seconds from the start of the recording
        uint32 payload_bytes
        uint8  payload[payload_bytes]

Compact payloads are the header plus only the used slots (nModels, nRefs, ...).
expand_* scatters them back to the offsets in BridgeShared.h and zero-fills the
rest, which is what a reader of the live mapping sees. Camera payloads are the
packet itself (300, 436 or 500 bytes for v1, v2, v3).

Replay on Windows copies each expanded buffer into Local\\SkyrimUnrealBridge_* at
time t. The cross-platform fake keeps those buffers in process.
"""
import json
import struct

import bridge_logic as BL

MAGIC = b"SBR1"
VERSION = 1
CHANNEL_CAMERA, CHANNEL_WORLD, CHANNEL_ACTORS, CHANNEL_GEAR = 1, 2, 3, 4
ENC_RAW, ENC_COMPACT = 0, 1
CHANNEL_NAME = {1: "camera", 2: "world", 3: "actors", 4: "gear"}
NAME_CHANNEL = {v: k for k, v in CHANNEL_NAME.items()}
MAPPING_NAME = {
    "camera": "Local\\SkyrimUnrealBridge_v1",
    "world": "Local\\SkyrimUnrealBridge_world_v1",
    "actors": "Local\\SkyrimUnrealBridge_actors_v1",
    "gear": "Local\\SkyrimUnrealBridge_gear_v1",
}
MAPPING_SIZE = {
    "camera": BL.PKT_SIZE_V3,
    "world": BL.WORLD_SIZE,
    "actors": BL.ACTORS_SIZE,
    "gear": BL.GEAR_SIZE,
}


class Record:
    def __init__(self, channel, encoding, t, payload):
        self.channel = channel
        self.encoding = encoding
        self.t = float(t)
        self.payload = bytes(payload)


def write_recording(path, header, records):
    """Write records sorted by time, then channel. Header is a JSON object."""
    blob = json.dumps(header, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ordered = sorted(records, key=lambda r: (r.t, r.channel))
    with open(path, "wb") as f:
        f.write(MAGIC)
        f.write(struct.pack("<II", VERSION, len(blob)))
        f.write(blob)
        for rec in ordered:
            f.write(struct.pack("<BBdI", rec.channel, rec.encoding, rec.t, len(rec.payload)))
            f.write(rec.payload)
    return ordered


def read_recording(path):
    with open(path, "rb") as f:
        magic = f.read(4)
        if magic != MAGIC:
            raise ValueError("not a SkyBridge recording (magic %r)" % magic)
        version, n = struct.unpack("<II", f.read(8))
        if version != VERSION:
            raise ValueError("recording version %d is not supported" % version)
        header = json.loads(f.read(n).decode("utf-8"))
        records = []
        while True:
            head = f.read(14)
            if not head:
                break
            if len(head) != 14:
                raise ValueError("truncated record header")
            channel, encoding, t, nbytes = struct.unpack("<BBdI", head)
            payload = f.read(nbytes)
            if len(payload) != nbytes:
                raise ValueError("truncated record at t=%s" % t)
            records.append(Record(channel, encoding, t, payload))
    return header, records


def expand_record(rec):
    """Full mapping bytes for one record."""
    if rec.channel == CHANNEL_CAMERA:
        buf = bytearray(BL.PKT_SIZE_V3)
        n = min(len(rec.payload), BL.PKT_SIZE_V3)
        buf[:n] = rec.payload[:n]
        return bytes(buf)
    if rec.encoding == ENC_RAW:
        size = MAPPING_SIZE[CHANNEL_NAME[rec.channel]]
        if len(rec.payload) != size:
            raise ValueError("%s raw payload is %d bytes, mapping is %d" % (
                CHANNEL_NAME[rec.channel], len(rec.payload), size))
        return rec.payload
    if rec.channel == CHANNEL_WORLD:
        return bytes(BL.expand_world(rec.payload))
    if rec.channel == CHANNEL_ACTORS:
        return bytes(BL.expand_actors(rec.payload))
    if rec.channel == CHANNEL_GEAR:
        return bytes(BL.expand_gear(rec.payload))
    raise ValueError("unknown channel %s" % rec.channel)


def publish(dst, src):
    """Copy src into dst using the seqlock at byte 8: odd while the copy is in progress, then even.

    dst and src are bytearrays or anything memoryview accepts. src's seq is forced even.
    Bytes of dst past len(src) are left alone; callers zero a camera tail themselves.
    """
    if len(src) < 12:
        raise ValueError("publish needs a header with a seq field")
    seq = struct.unpack_from("<I", src, 8)[0] & ~1
    mv = memoryview(dst)
    struct.pack_into("<I", mv, 8, seq | 1)
    mv[0:8] = src[0:8]
    if len(src) > 12:
        mv[12:len(src)] = src[12:]
    struct.pack_into("<I", mv, 8, seq)


def frame_delay(prev_t, next_t, speed):
    """Seconds to wait between two recorded timestamps. speed 2 plays twice as fast."""
    if speed <= 0:
        raise ValueError("speed must be positive")
    return max(0.0, (next_t - prev_t) / float(speed))


def duration_of(records):
    return max((r.t for r in records), default=0.0)


def latest_by_channel(records, t):
    """The newest record of each channel with time <= t."""
    found = {}
    for rec in records:
        if rec.t <= t + 1e-9:
            prev = found.get(rec.channel)
            if prev is None or rec.t >= prev.t:
                found[rec.channel] = rec
    return found


def empty_buffers():
    return {name: bytearray(size) for name, size in MAPPING_SIZE.items()}
