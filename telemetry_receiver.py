#!/usr/bin/env python3
import argparse
import sys
import time
import json
import csv

import serial
from serial.tools import list_ports

# Protocol constants
# Match SiK AT setting S1=115 (115200 bps).
BAUD_RATE = 115200
# Your current setup: receiver radio enumerates as /dev/ttyUSB1.
DEFAULT_RECEIVER_PORT = "/dev/ttyUSB1"

SENSOR_MAP = {
    0x01: "TFmini",
    0x02: "TF03",
    0x03: "RFID",
}

def auto_pick_port(preferred: str | None = None) -> str | None:
    ports = list(list_ports.comports())
    if not ports:
        return None

    if preferred:
        for p in ports:
            if preferred in p.device:
                return p.device

    # Prefer common USB serial names
    priorities = ("ttyUSB", "ttyACM", "COM")
    for key in priorities:
        for p in ports:
            if key in p.device:
                return p.device

    return ports[0].device


def main() -> int:
    ap = argparse.ArgumentParser(description="Receive RP2040 telemetry packets")
    ap.add_argument("--port", default=DEFAULT_RECEIVER_PORT, help="Serial port (example: /dev/ttyUSB1 or COM5)")
    ap.add_argument("--baud", type=int, default=BAUD_RATE, help="Baud rate (default: 115200)")
    ap.add_argument("--timeout", type=float, default=0.2, help="Serial read timeout in seconds")
    ap.add_argument("--list", action="store_true", help="List available serial ports and exit")
    ap.add_argument("--log", help="Path to save the Response (Output) CSV log")
    args = ap.parse_args()

    ports = list(list_ports.comports())
    if args.list:
        if not ports:
            print("No serial ports found.")
            return 1
        print("Available serial ports:")
        for p in ports:
            print(f" - {p.device} | {p.description}")
        return 0

    port = args.port or auto_pick_port(DEFAULT_RECEIVER_PORT)
    if not port:
        print("No serial port available. Connect the receiver SiK radio USB and retry.")
        return 1

    print(f"Telemetry receiver on {port} @ {args.baud} bps")
    print("Packet format: JSON Lines")

    csv_file = None
    csv_writer = None
    if args.log:
        print(f"[LOG] Logging response data to: {args.log}")
        csv_file = open(args.log, "w", newline="")
        csv_writer = csv.writer(csv_file)
        csv_writer.writerow(["timestamp", "sensor", "payload", "seq", "mcu_ts"])


    try:
        with serial.Serial(
            port=port,
            baudrate=args.baud,
            timeout=args.timeout,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            xonxoff=False,
            rtscts=False,
            dsrdtr=False,
        ) as ser:
            while True:
                line = ser.readline()
                if not line:
                    continue
                
                try:
                    # Parse JSON from Pico
                    raw = line.decode("utf-8", errors="replace").strip()
                    if not raw: continue
                    
                    frame = json.loads(raw)
                    sid = frame.get("sid")
                    data = frame.get("data")
                    seq = frame.get("seq")
                    mcu_ts = frame.get("ts")

                    name = SENSOR_MAP.get(sid, f"ID_{sid}")
                    print(f"[RX] #{seq:<5} {name:<8} {data}")

                    if csv_writer:
                        csv_writer.writerow([time.time(), name, data, seq, mcu_ts])

                except json.JSONDecodeError:
                    print(f"[WARN] Bad JSON: {raw}")

    except serial.SerialException as e:
        print(f"Serial error on {port}: {e}")
        return 1
    except KeyboardInterrupt:
        print("\nStopped.")
        return 0
    finally:
        if csv_file: csv_file.close()


if __name__ == "__main__":
    sys.exit(main())
