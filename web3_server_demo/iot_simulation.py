import time
import random
import socketio
import threading
from eth_account import Account

# Enable Mnemonic features if needed, but basic create is fine
Account.enable_unaudited_hdwallet_features()

# Configuration
SERVER_URL = 'http://127.0.0.1:5000'
NUM_DEVICES = 2
SEND_INTERVAL = 60  # seconds

# Generate 10 Virtual Devices with independent Wallets
DEVICES = []
for i in range(1, NUM_DEVICES + 1):
    acct = Account.create()
    DEVICES.append({
        'id': f'IoT-Device-{i:02d}',
        'wallet': acct.address,
        'private_key': acct.key.hex()
    })

print(f"Generated {NUM_DEVICES} IoT Devices with unique wallets.")

def run_device(device_config):
    sio = socketio.Client()

    @sio.event
    def connect():
        print(f"[{device_config['id']}] Connected to server")

    @sio.event
    def disconnect():
        print(f"[{device_config['id']}] Disconnected")

    try:
        sio.connect(SERVER_URL)
    except Exception as e:
        print(f"[{device_config['id']}] Connection Error: {e}")
        return

    while True:
        # Simulate Sensor Data
        temp = round(random.uniform(20.0, 35.0), 1)
        humidity = round(random.uniform(40.0, 80.0), 1)
        # Approx Dewpoint Calc
        dewpoint = round(temp - ((100 - humidity) / 5.0), 1)

        payload = {
            'device_id': device_config['id'],
            'wallet_address': device_config['wallet'],
            'temp': temp,
            'humidity': humidity,
            'dewpoint': dewpoint
        }

        try:
            sio.emit('iot_data', payload)
            print(f"[{device_config['id']}] Sent Data -> Temp: {temp}C")
        except Exception as e:
            print(f"[{device_config['id']}] Send Error: {e}")

        time.sleep(SEND_INTERVAL)

# Start Threads
threads = []
for device in DEVICES:
    t = threading.Thread(target=run_device, args=(device,))
    t.daemon = True # Allow script to exit if main thread dies
    t.start()
    threads.append(t)
    # Stagger starts slightly
    time.sleep(0.5)

print("All devices running. Press Ctrl+C to stop.")

try:
    while True:
        time.sleep(1)
except KeyboardInterrupt:
    print("Stopping simulation...")
