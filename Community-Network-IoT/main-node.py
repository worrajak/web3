import network
import espnow
import time
import random

# --- Config ---
WIFI_CHANNEL = 2
BROADCAST = b'\xff\xff\xff\xff\xff\xff'

# Identity
PROJECT = "PROJ_WX"
DEV_ID = "WX_001"

# Setup Network
w = network.WLAN(network.STA_IF)
w.active(True)
w.disconnect()
try: w.config(channel=WIFI_CHANNEL)
except: pass

e = espnow.ESPNow()
e.active(True)
try: e.add_peer(BROADCAST, b'', WIFI_CHANNEL, network.STA_IF, False) # For ESP32
except: 
    try: e.add_peer(BROADCAST) # For ESP8266
    except: pass

print(f"Node {DEV_ID} Started on Ch {WIFI_CHANNEL}")

count = 0
while True:
    # 1. จำลองค่า (Simulation)
    temp = 30.0 + random.uniform(-2, 2) # 28-32 C
    hum = 60 + random.randint(-5, 5)    # 55-65 %
    lux = 1000 + random.randint(-100, 100)
    
    count += 1
    
    # 2. สร้างแพ็กเกจข้อมูล
    # Format: PROJ_WX|WX_001|ENV|Temp|Hum|Lux|Count
    msg = f"{PROJECT}|{DEV_ID}|ENV|{temp:.2f}|{hum}|{lux}|{count}"
    
    # 3. ส่ง
    try:
        if w.config('channel') != WIFI_CHANNEL: w.config(channel=WIFI_CHANNEL)
        e.send(BROADCAST, msg)
        print(f"Sent: {msg}")
    except Exception as x:
        print(f"Err: {x}")
        
    time.sleep(20) # ส่งทุก 20 วิ
