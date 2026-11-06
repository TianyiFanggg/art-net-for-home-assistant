#!/usr/bin/env python3
"""Send a fixed ArtDmx frame to one IPv4 destination for bench testing."""

import argparse
import socket
import struct
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", help="Home Assistant IPv4 address")
    parser.add_argument("universe", type=int, help="Zero-based Art-Net port address")
    parser.add_argument("slots", nargs="+", metavar="CHANNEL=VALUE")
    args = parser.parse_args()
    if not 0 <= args.universe <= 32767:
        parser.error("Universe must be 0–32767.")

    slots = bytearray(512)
    for item in args.slots:
        try:
            channel, value = map(int, item.split("="))
        except ValueError:
            parser.error(f"Expected CHANNEL=VALUE, received {item!r}")
        if not 1 <= channel <= 512 or not 0 <= value <= 255:
            parser.error("Channels must be 1–512 and values must be 0–255.")
        slots[channel - 1] = value

    header = b"Art-Net\x00" + struct.pack("<H", 0x5000) + struct.pack(">H", 14)
    header += (
        b"\x00\x00" + struct.pack("<H", args.universe) + struct.pack(">H", len(slots))
    )
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        for _ in range(20):
            sender.sendto(header + slots, (args.host, 6454))
            time.sleep(0.05)


if __name__ == "__main__":
    main()
