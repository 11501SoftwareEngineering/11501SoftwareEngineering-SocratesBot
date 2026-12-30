"""Print a remote-write request with one sample: sample.py <vm> <seconds ago>."""

import struct
import sys
import time


def varint(number: int) -> bytes:
    out = bytearray()
    while number > 127:
        out.append(number & 127 | 128)
        number >>= 7
    return bytes([*out, number])


def field(number: int, body: bytes) -> bytes:
    return varint(number << 3 | 2) + varint(len(body)) + body


vm, age = sys.argv[1], int(sys.argv[2])
labels = {"__name__": "late_sample", "vm": vm}
milliseconds = (int(time.time()) - age) * 1000
series = b"".join(field(1, field(1, k.encode()) + field(2, v.encode())) for k, v in labels.items())
series += field(2, b"\x09" + struct.pack("<d", 1) + b"\x10" + varint(milliseconds))
request = field(1, series)
# Snappy: the length, then the data as one uncompressed literal of up to 256 bytes.
sys.stdout.buffer.write(varint(len(request)) + bytes([60 << 2, len(request) - 1]) + request)
