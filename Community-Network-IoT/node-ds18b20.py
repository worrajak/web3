import network
import espnow
import time
from machine import Pin
import onewire, ds18x20

# ==========================================
# ⚙️ 1. CONFIGURATION
# ==========================================
DEVICE_ID = "TMP_003"    # 🔥 ชื่อ Node ตามที่ขอครับ
DATA_PIN = 4             # ขา Data ต่อที่ GPIO 4 (D2 บน ESP8266)
INTERVAL = 30            # ส่งข้อมูลทุกๆ 30 วินาที

# ==========================================
# 🌡️ 2. SETUP SENSOR (DS18B20)
# ==========================================
# อย่าลืมต่อตัวต้านทาน 4.7k Pull-up ระหว่างขา Data กับ 3.3V นะครับ
ds_pin = Pin(DATA_PIN)
ds_sensor = ds18x20.DS18X20(onewire.OneWire(ds_pin))

# สแกนหาเซนเซอร์
roms = ds_sensor.scan()
print(f'Found DS devices: {roms}')

# ==========================================
# 📡 3. SETUP WIFI (ESP-NOW)
# ==========================================
w0 = network.WLAN(network.STA_IF)
w0.active(True)
# w0.config(channel=1) # ถ้า Master Fix Channel ไว้ ต้องแก้ให้ตรงกันครับ

esp = espnow.ESPNow()
esp.active(True)

# เพิ่ม Peer แบบ Broadcast (ส่งหาทุกคน)
peer = b'\xff\xff\xff\xff\xff\xff'
try:
    esp.add_peer(peer, b'', 0, network.STA_IF, False)
except Exception as e:
    pass # Peer อาจจะมีอยู่แล้ว ไม่เป็นไร

print(f"--- Node {DEVICE_ID} Started ---")

# ==========================================
# 🚀 4. MAIN LOOP
# ==========================================
while True:
    try:
        # 1. สั่งอ่านค่า (Convert) และรอ 750ms
        ds_sensor.convert_temp()
        time.sleep_ms(750)
        
        if len(roms) > 0:
            # อ่านค่าจากตัวแรกที่เจอ
            temp = ds_sensor.read_temp(roms[0])
            
            # 2. เตรียมข้อมูลส่ง
            # Format: PROJ_TEMP | ID | TYPE | VALUE | Checksum
            # TYPE = ENV (Environment) ให้ Master รู้ว่าเป็นข้อมูลสภาพแวดล้อม
            msg = f"PROJ_TEMP|{DEVICE_ID}|ENV|{temp:.2f}|0"
            
            # 3. ส่งผ่าน ESP-NOW
            esp.send(peer, msg)
            print(f"Sent: {msg}")
        else:
            print("❌ Sensor not found! Check wiring.")
            # ลองสแกนใหม่เผื่อสายหลวม
            roms = ds_sensor.scan()
            
    except Exception as e:
        print(f"Error: {e}")

    # หลับรอรอบต่อไป
    time.sleep(INTERVAL)