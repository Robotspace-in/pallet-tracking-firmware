#!/usr/bin/env python3
import serial
import time
import threading
import random
import argparse
import sys
import csv

# This script simulates three different sensors sending data over separate serial ports.
# It's used for Hardware-in-the-Loop (HIL) testing of the RP2040 firmware.
# Each sensor runs in its own thread to send data concurrently.

# --- CONFIGURATION ---
# !!! IMPORTANT !!!
# UPDATE these port names to match the actual serial devices connected to your computer.
# On Linux, you can use `dmesg | grep tty` after plugging in a device to see its name.
COM_PORTS = {
    "RFID":   "/dev/ttyUSB2",  # Connect this to Pico's UART1 RX (GPIO 9)
    "TFmini": "/dev/ttyACM0",  # Connect this to Pico's PIO RX (GPIO 17)
    "TF03":   "/dev/ttyUSB0"   # Connect this to Pico's PIO RX (GPIO 22)
}

BAUD_RATES = {
    "RFID": 57600,
    "TFmini": 9600,
    "TF03": 9600
}

running = True
log_lock = threading.Lock()
csv_writer = None


def parse_args():
    ap = argparse.ArgumentParser(description="Multi-sensor serial simulator for Pico HIL testing")
    ap.add_argument("--rfid-port", default=COM_PORTS["RFID"], help="RFID serial port")
    ap.add_argument("--tfmini-port", default=COM_PORTS["TFmini"], help="TFmini serial port")
    ap.add_argument("--tf03-port", default=COM_PORTS["TF03"], help="TF03 serial port")
    ap.add_argument("--receiver-port", default=None, help="Telemetry receiver port to avoid reusing")
    ap.add_argument("--log", help="Path to save the Stimulus (Input) CSV log")
    return ap.parse_args()


def validate_ports(port_map, receiver_port=None):
    used = {}
    for name, port in port_map.items():
        if not port:
            print(f"[Config Error] {name} port is empty.")
            return False
        if port in used:
            print(f"[Config Error] Duplicate port: {port} used by {used[port]} and {name}.")
            return False
        used[port] = name

    if receiver_port and receiver_port in used:
        print(
            f"[Config Error] Sensor '{used[receiver_port]}' uses {receiver_port}, "
            "which is also set as receiver port."
        )
        return False
    return True

def log_stimulus(sensor_name, payload):
    """Thread-safe logging of generated data."""
    if csv_writer:
        with log_lock:
            csv_writer.writerow([time.time(), sensor_name, payload])

def rfid_emulator(port, baud):
    """Simulates an RFID Reader sending tag IDs followed by a newline."""
    try:
        with serial.Serial(port, baud, timeout=1) as ser:
            print(f"[RFID] Started on {port}")
            while running:
                # Simulate a tag read every 0.5 - 2 seconds
                time.sleep(random.uniform(0.5, 2.0))
                tag_id = f"TAG_{random.randint(1000, 9999)}"
                msg = f"{tag_id}\n"
                log_stimulus("RFID", tag_id)
                ser.write(msg.encode())
                print(f" -> Sent RFID: {tag_id}")
    except Exception as e:
        print(f"[RFID Error] {e}")

def lidar_emulator(name, port, base_dist):
    """Simulates a LiDAR sensor sending distance values followed by a newline."""
    try:
        with serial.Serial(port, BAUD_RATES[name], timeout=1) as ser:
            print(f"[{name}] Started on {port}")
            count = 0
            while running:
                # Simulate 100Hz data stream
                time.sleep(0.01) 
                # Add some noise to the distance
                dist = base_dist + random.randint(-5, 5)
                msg = f"{dist}\n"
                log_stimulus(name, str(dist))
                ser.write(msg.encode())
                count += 1
                if count % 100 == 0: # Print approx every 1 second
                    print(f" -> Sent {name}: {dist}")
    except Exception as e:
        print(f"[{name} Error] {e}")

if __name__ == "__main__":
    args = parse_args()
    COM_PORTS["RFID"] = args.rfid_port
    COM_PORTS["TFmini"] = args.tfmini_port
    COM_PORTS["TF03"] = args.tf03_port

    if not validate_ports(COM_PORTS, args.receiver_port):
        sys.exit(1)

    print("--- Starting Multi-Sensor HIL Simulation ---")
    print(f"[CFG] RFID={COM_PORTS['RFID']} TFmini={COM_PORTS['TFmini']} TF03={COM_PORTS['TF03']}")
    if args.receiver_port:
        print(f"[CFG] Receiver port (must be different): {args.receiver_port}")
    
    # Open CSV Log if requested
    if args.log:
        print(f"[LOG] Logging stimulus data to: {args.log}")
        f = open(args.log, "w", newline="")
        csv_writer = csv.writer(f)
        csv_writer.writerow(["timestamp", "sensor", "payload"])

    # Define sensors: (Name, Function, [Extra Args for function])
    sensors_config = [
        ("RFID",   rfid_emulator,  []),      # No extra args
        ("TFmini", lidar_emulator, [120]),   # base_dist = 120
        ("TF03",   lidar_emulator, [500])    # base_dist = 500
    ]

    active_threads = []

    for name, func, extra_args in sensors_config:
        port = COM_PORTS.get(name)
        if not port: continue

        try:
            if func == rfid_emulator:
                args = (port, BAUD_RATES[name])
            else:
                # lidar_emulator takes (name, port, base_dist)
                args = (name, port, *extra_args)

            t = threading.Thread(target=func, args=args)
            t.start()
            active_threads.append(t)
        except Exception as e:
            print(f"[System] Could not start thread for {name}: {e}")

    if not active_threads:
        print("No sensor COM ports found in configuration. Exiting.")
        running = False

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopping simulation...")
        running = False
        for t in active_threads:
            t.join()
        if args.log:
            f.close()
        print("Done.")
