import network
import espnow
import time
import socket
import select
import json
import ssl
from machine import Pin, SoftSPI, SoftI2C
import ssd1306 

# --- 1. CONFIG ---
WIFI_SSID = 'DeskTopJak'
WIFI_PASS = '1234567890'

FIREBASE_HOST = 'iot-blockchain-4d487-default-rtdb.firebaseio.com'
FIREBASE_PATH = '/community_data.json'

# Pin OLED
OLED_SCK = 18; OLED_MOSI = 23; OLED_MISO = 19; OLED_CS = 5; OLED_DC = 17; OLED_RST = 16

# --- 2. GLOBAL VARS ---
active_nodes = {} 
stats = {"success": 0, "fail": 0}

# --- 3. HARDWARE INIT ---
print("Init System...")
try:
    spi = SoftSPI(baudrate=2000000, polarity=0, phase=0, sck=Pin(OLED_SCK), mosi=Pin(OLED_MOSI), miso=Pin(OLED_MISO))
    oled = ssd1306.SSD1306_SPI(128, 64, spi, dc=Pin(OLED_DC), res=Pin(OLED_RST), cs=Pin(OLED_CS))
except: oled = None

# --- 4. NETWORK & DISPLAY ---

def upload_to_firebase(payload):
    if not sta.isconnected(): 
        stats["fail"] += 1; return
    try:
        json_str = json.dumps(payload)
        addr = socket.getaddrinfo(FIREBASE_HOST, 443)[0][-1]
        s = socket.socket()
        s.settimeout(3.0)
        s.connect(addr)
        s = ssl.wrap_socket(s)
        req = (f"POST {FIREBASE_PATH} HTTP/1.0\r\nHost: {FIREBASE_HOST}\r\nContent-Type: application/json\r\nContent-Length: {len(json_str)}\r\n\r\n{json_str}")
        s.write(req.encode())
        resp = s.read(64)
        s.close()
        if b"200 OK" in resp: 
            stats["success"] += 1
            print("✅ Cloud OK")
        else: stats["fail"] += 1
    except: stats["fail"] += 1

# 🔥 แก้ไขตำแหน่งการแสดงผลตรงนี้ครับ
def update_oled(ip):
    if not oled: return
    oled.fill(0)
    
    # Header
    oled.text("SENSOR MONITOR", 0, 0, 1)
    oled.hline(0, 10, 128, 1)
    
    # Loop แสดงข้อมูล Node
    # 🔥 ปรับ y จาก 14 เป็น 19 (เลื่อนลง 5 px)
    y = 19 
    current_time = time.ticks_ms()
    
    sorted_nodes = sorted(active_nodes.items(), key=lambda x: x[1]['ts'], reverse=True)
    
    if not sorted_nodes:
        oled.text("Waiting Data...", 0, 25, 1)
    
    for dev_id, info in sorted_nodes[:3]: 
        ago = (current_time - info['ts']) // 1000
        val = info['val']
        
        # ID | ค่า | เวลา
        oled.text(f"{dev_id}", 0, y, 1)
        oled.text(f"{val}", 60, y, 1)
        oled.text(f"({ago}s)", 95, y, 1)
        y += 10

    # Footer
    oled.hline(0, 52, 128, 1)
    status_msg = f"OK:{stats['success']} F:{stats['fail']}"
    if not sta.isconnected(): status_msg = "No WiFi"
    oled.text(status_msg, 0, 55, 1)
    oled.show()

def get_dashboard_html(ip):
    rows = ""
    current_time = time.ticks_ms()
    for dev_id, info in active_nodes.items():
        ago = (current_time - info['ts']) // 1000
        status_color = "#2ecc71" if ago < 60 else "#e74c3c"
        rows += f"""
        <tr>
            <td>{dev_id}</td>
            <td>{info['type']}</td>
            <td style="font-weight:bold; color:#f1c40f">{info['val']}</td>
            <td style="color:{status_color}">{ago} sec ago</td>
        </tr>
        """
    return f"""
    <!DOCTYPE html><html><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="refresh" content="3">
    <style>
        body{{background:#222;color:#fff;font-family:sans-serif;padding:20px}}
        table{{width:100%;border-collapse:collapse;margin-top:20px}}
        th, td{{padding:10px;text-align:left;border-bottom:1px solid #444}}
        th{{color:#aaa;font-size:0.9em}}
        h2{{color:#3498db;text-align:center}}
        .stat-box{{text-align:center; margin-bottom:20px; color:#888}}
    </style>
    </head><body>
        <h2>📡 Node Monitor</h2>
        <div class="stat-box">
            Gateway IP: {ip} <br>
            Cloud Sent: {stats['success']} | Fail: {stats['fail']}
        </div>
        <table>
            <tr><th>ID</th><th>Type</th><th>Value</th><th>Last Seen</th></tr>
            {rows}
        </table>
        <div style="text-align:center;margin-top:20px;font-size:0.8em;color:#555">
            Auto-refresh every 3s
        </div>
    </body></html>
    """

# --- 5. SETUP ---
sta = network.WLAN(network.STA_IF); sta.active(True)
sta.connect(WIFI_SSID, WIFI_PASS)
while not sta.isconnected(): time.sleep(0.5)
ip = sta.ifconfig()[0]

esp = espnow.ESPNow(); esp.active(True)
try: esp.add_peer(b'\xff\xff\xff\xff\xff\xff', b'', 0, network.STA_IF, False)
except: pass

s_web = socket.socket(); s_web.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s_web.bind(('', 80)); s_web.listen(5); s_web.setblocking(False)

# --- 6. LOOP ---
print("Monitor Ready...")
last_oled = 0

while True:
    now = time.ticks_ms()
    
    # รับ ESP-NOW
    try:
        if esp.any():
            host, msg = esp.recv()
            if msg:
                raw = msg.decode()
                parts = raw.split('|')
                if len(parts) >= 4:
                    dev_id = parts[1]
                    d_type = parts[2]
                    main_val = parts[3] 
                    if d_type == "ENV": main_val += "C"
                    elif d_type == "SOIL": main_val += "%"
                    
                    active_nodes[dev_id] = {
                        "ts": now,
                        "type": d_type,
                        "val": main_val
                    }
                    print(f"Update: {dev_id} -> {main_val}")
                    
                    payload = {"device_id": dev_id, "raw_data": raw, "miner_wallet": "YOUR_WALLET"}
                    upload_to_firebase(payload)
    except: pass

    if time.ticks_diff(now, last_oled) > 500:
        update_oled(ip)
        last_oled = now
        
    try:
        r, _, _ = select.select([s_web], [], [], 0)
        if r:
            c, _ = s_web.accept()
            c.recv(1024)
            c.send(b'HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nConnection: close\r\n\r\n' + get_dashboard_html(ip).encode())
            c.close()
    except: pass
