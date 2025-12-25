import network
import espnow
import time
import socket
import json
import ssl
import struct
from machine import Pin, SPI
import framebuf
import select

# ==========================================
# 🎨 1. MINI ST7735 DRIVER (Landscape Mode)
# ==========================================
class ST7735(framebuf.FrameBuffer):
    def __init__(self, width, height, spi, cs, dc, rst):
        self.width = width
        self.height = height
        self.spi = spi
        self.cs = cs
        self.dc = dc
        self.rst = rst
        self.cs.init(self.cs.OUT, value=1)
        self.dc.init(self.dc.OUT, value=0)
        self.rst.init(self.rst.OUT, value=1)
        self.reset()
        self.init_cmds()
        self.buffer = bytearray(self.width * self.height * 2)
        super().__init__(self.buffer, self.width, self.height, framebuf.RGB565)

    def reset(self):
        self.rst(0); time.sleep_ms(50); self.rst(1); time.sleep_ms(50)
    def write_cmd(self, cmd):
        self.dc(0); self.cs(0); self.spi.write(bytearray([cmd])); self.cs(1)
    def write_data(self, buf):
        self.dc(1); self.cs(0); self.spi.write(buf); self.cs(1)
    
    def init_cmds(self):
        for cmd, data in [
            (0x01, None), (0x11, None), 
            (0x3A, b'\x05'), 
            # 🔥 แก้ตรงนี้: 0xA0 คือแนวนอน (Landscape)
            (0x36, b'\xA0'), 
            (0x29, None)
        ]:
            self.write_cmd(cmd)
            if data: self.write_data(data)
            time.sleep_ms(100)
            
    def show(self):
        self.write_cmd(0x2A); self.write_data(bytearray([0,0,0,self.width-1]))
        self.write_cmd(0x2B); self.write_data(bytearray([0,0,0,self.height-1]))
        self.write_cmd(0x2C); self.write_data(self.buffer)

BLACK=0x0000; WHITE=0xFFFF; RED=0xF800; GREEN=0x07E0; BLUE=0x001F; YELLOW=0xFFE0; CYAN=0x07FF

# ==========================================
# ⚙️ 2. CONFIGURATION
# ==========================================
WIFI_SSID = "Khuankhai_2.4GHz_plus"
WIFI_PASS = "053811519"

FIREBASE_HOST = 'iot-blockchain-4d487-default-rtdb.firebaseio.com'
FIREBASE_PATH = '/community_data.json'

TFT_SCK=18; TFT_MOSI=23; TFT_CS=5; TFT_DC=17; TFT_RST=16

active_nodes = {}
stats = {"success": 0, "fail": 0}

# ==========================================
# 🌐 3. DASHBOARD HTML
# ==========================================
HTML_PAGE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>DePIN Gateway Monitor</title>
    <style>
        :root { --bg: #0f172a; --card: #1e293b; --text: #e2e8f0; --accent: #38bdf8; --green: #22c55e; --red: #ef4444; }
        body { background: var(--bg); color: var(--text); font-family: 'Segoe UI', sans-serif; margin: 0; padding: 20px; }
        .container { max-width: 800px; margin: 0 auto; }
        .header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; border-bottom: 2px solid var(--card); padding-bottom: 15px; }
        h1 { margin: 0; color: var(--accent); font-size: 1.5rem; text-transform: uppercase; }
        .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 15px; margin-bottom: 25px; }
        .card { background: var(--card); padding: 20px; border-radius: 12px; text-align: center; }
        .number { font-size: 2.5rem; font-weight: bold; }
        .text-green { color: var(--green); } .text-red { color: var(--red); }
        table { width: 100%; border-collapse: collapse; margin-top: 10px; }
        th { background: #334155; padding: 10px; text-align: left; color: #cbd5e1; }
        td { padding: 12px 10px; border-bottom: 1px solid #334155; }
        .status-dot { height: 10px; width: 10px; border-radius: 50%; display: inline-block; margin-right: 8px; }
        .online { background: var(--green); box-shadow: 0 0 8px var(--green); }
        .offline { background: var(--red); }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>DePIN Monitor</h1>
            <span id="gw-ip" style="background: var(--card); padding: 5px 10px; border-radius: 5px;">IP: Loading...</span>
        </div>
        <div class="grid">
            <div class="card"><h3>Cloud Sent</h3><div class="number text-green" id="stat-ok">0</div></div>
            <div class="card"><h3>Errors</h3><div class="number text-red" id="stat-fail">0</div></div>
        </div>
        <div class="card" style="text-align:left;">
            <table>
                <thead><tr> <th>STATUS</th> <th>DEVICE ID</th> <th>TYPE</th> <th>VALUE</th> <th>SEEN</th> </tr></thead>
                <tbody id="node-list"><tr><td colspan="5" style="text-align:center;">Waiting...</td></tr></tbody>
            </table>
        </div>
    </div>
    <script>
        function updateDashboard() {
            fetch('/api/data').then(r=>r.json()).then(d=>{
                document.getElementById('gw-ip').textContent = 'IP: ' + d.ip;
                document.getElementById('stat-ok').textContent = d.stats.success;
                document.getElementById('stat-fail').textContent = d.stats.fail;
                const tb = document.getElementById('node-list'); tb.innerHTML = '';
                if(d.nodes.length===0) tb.innerHTML='<tr><td colspan="5" align="center">No nodes</td></tr>';
                d.nodes.forEach(n=>{
                    const st = n.ago<60?'online':'offline';
                    tb.innerHTML += `<tr><td><span class="status-dot ${st}"></span></td><td><b>${n.id}</b></td><td>${n.type}</td><td style="color:#38bdf8;font-weight:bold">${n.val}</td><td style="color:#94a3b8">${n.ago}s</td></tr>`;
                });
            }).catch(e=>console.log(e));
        }
        setInterval(updateDashboard, 2000); updateDashboard();
    </script>
</body>
</html>
"""

# ==========================================
# 🔌 4. SYSTEM SETUP
# ==========================================
print("Init System (Landscape)...")
sta = network.WLAN(network.STA_IF); sta.active(True); sta.connect(WIFI_SSID, WIFI_PASS)
spi = SPI(2, baudrate=20000000, polarity=0, phase=0, sck=Pin(TFT_SCK), mosi=Pin(TFT_MOSI))

# 🔥 แก้ตรงนี้: สลับ Width=160, Height=128
tft = ST7735(160, 128, spi, cs=Pin(TFT_CS), dc=Pin(TFT_DC), rst=Pin(TFT_RST))

esp = espnow.ESPNow(); esp.active(True)
try: esp.add_peer(b'\xff\xff\xff\xff\xff\xff', b'', 0, network.STA_IF, False)
except: pass

s_web = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s_web.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s_web.bind(('', 80)); s_web.listen(5); s_web.setblocking(False)

# ==========================================
# 📡 5. FUNCTIONS
# ==========================================
def upload_to_firebase(payload):
    if not sta.isconnected(): stats["fail"]+=1; return
    try:
        json_str = json.dumps(payload)
        addr = socket.getaddrinfo(FIREBASE_HOST, 443)[0][-1]
        s = socket.socket()
        s.settimeout(3.0); s.connect(addr); s = ssl.wrap_socket(s)
        req = (f"POST {FIREBASE_PATH} HTTP/1.0\r\nHost: {FIREBASE_HOST}\r\n"
               f"Content-Type: application/json\r\nContent-Length: {len(json_str)}\r\n\r\n{json_str}")
        s.write(req.encode()); s.read(64); s.close()
        stats["success"]+=1; print("✅ Firebase OK")
    except: stats["fail"]+=1

def update_tft():
    if not tft: return
    tft.fill(WHITE)
    
    # 🔥 ปรับ Layout แนวนอน (กว้าง 160px)
    tft.fill_rect(0,0,160,25,BLUE) # หัวข้อกว้างเต็มจอ
    tft.text("MASTER GATEWAY",25,8,WHITE) # จัดกึ่งกลางมากขึ้น
    
    ip = sta.ifconfig()[0] if sta.isconnected() else "Connecting..."
    tft.text(f"IP: {ip}",2,30,BLACK)
    
    # ขยับตำแหน่ง Stats ให้ใช้พื้นที่ด้านขวา
    tft.text(f"Sent:{stats['success']}", 2, 45, GREEN)
    tft.text(f"Fail:{stats['fail']}", 90, 45, RED) # ขยับไปขวา (x=90)
    
    tft.hline(0,58,160,0xAAAA) # เส้นกั้นยาวเต็มจอ
    
    y=65; now=time.ticks_ms()
    sorted_nodes = sorted(active_nodes.items(), key=lambda x: x[1]['ts'], reverse=True)
    
    for dev_id, info in sorted_nodes[:4]: # แนวนอนบรรทัดน้อยลง โชว์ 4 ตัวพอ
        ago = (now - info['ts']) // 1000
        color = BLACK if ago < 60 else RED
        
        # จัด Layout แถวข้อมูลใหม่
        # ID (ซ้าย) | Value (กลาง) | Time (ขวา)
        tft.text(dev_id[:7], 0, y, color)
        tft.text(str(info['val']), 65, y, BLUE)     # ขยับกลาง
        tft.text(f"({ago}s)", 115, y, 0xAAAA)       # ขยับขวาสุด
        
        y+=15
    tft.show()

# ==========================================
# 🚀 6. MAIN LOOP
# ==========================================
print("Waiting WiFi...")
while not sta.isconnected(): 
    tft.fill(BLACK)
    tft.text("Connecting...", 40, 60, WHITE)
    tft.show()
    time.sleep(0.5)

print(f"IP: {sta.ifconfig()[0]}")
update_tft()
last_tft=0

while True:
    now = time.ticks_ms()
    try:
        r, _, _ = select.select([s_web], [], [], 0)
        if r:
            conn, _ = s_web.accept()
            req = conn.recv(1024).decode()
            if "GET /api/data" in req:
                node_list = []
                for k, v in active_nodes.items():
                    node_list.append({"id": k, "type": v['type'], "val": v['val'], "ago": (now - v['ts']) // 1000})
                node_list.sort(key=lambda x: x['ago'])
                resp_json = json.dumps({"ip": sta.ifconfig()[0], "stats": stats, "nodes": node_list})
                conn.send('HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n'.encode() + resp_json.encode())
            else:
                conn.send('HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n'.encode() + HTML_PAGE.encode())
            conn.close()
    except Exception as e: print(f"Web Err: {e}")

    try:
        if esp.any():
            host, msg = esp.recv()
            if msg:
                raw = msg.decode(); parts = raw.split('|')
                if len(parts) >= 4:
                    dev_id=parts[1]; d_type=parts[2]; main_val=parts[3]
                    if d_type=="ENV": main_val+="C"
                    elif d_type=="SOIL": main_val+="%"
                    active_nodes[dev_id] = {"ts": now, "type": d_type, "val": main_val}
                    upload_to_firebase({"device_id": dev_id, "raw_data": raw, "timestamp": {".sv": "timestamp"}})
                    update_tft(); last_tft=now
    except: pass

    if time.ticks_diff(now, last_tft) > 2000:
        update_tft(); last_tft=now
