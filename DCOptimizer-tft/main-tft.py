import network
import espnow
import time
import socket
import select
import os
from machine import Pin, ADC, SoftSPI, SoftI2C
import st7735  # Driver TFT
try:
    import ds1307
    has_ds1307_lib = True
except ImportError:
    has_ds1307_lib = False

# --- Config ---
WIFI_SSID = 'Solar-Master'
WIFI_PASS = 'solar1234'
WIFI_CHANNEL = 1 
TARGET_BATT_VOLTAGE = 28.8
BATT_PIN = 34
VOLTAGE_MULTIPLIER = 0.0072
LOG_FILENAME = 'solar_log.csv'

# I2C Pins
I2C_SCL = 22
I2C_SDA = 21

# SPI Pins
TFT_SCK  = 18
TFT_MOSI = 23
TFT_CS   = 5
TFT_DC   = 17
TFT_RST  = 16

# --- Hardware Init ---
print("Init System (Landscape)...")

# 1. RTC
rtc = None
try:
    i2c = SoftI2C(scl=Pin(I2C_SCL), sda=Pin(I2C_SDA))
    if 0x68 in i2c.scan() and has_ds1307_lib:
        rtc = ds1307.DS1307(i2c); rtc.halt(False)
        print("RTC: OK")
except: rtc = None

# 2. TFT Display (Landscape Setup)
tft = None
try:
    spi = SoftSPI(baudrate=20000000, polarity=0, phase=0, sck=Pin(TFT_SCK), mosi=Pin(TFT_MOSI), miso=Pin(19))
    # สลับ Width/Height เป็น 160x128
    tft = st7735.ST7735(spi, cs=Pin(TFT_CS), dc=Pin(TFT_DC), rst=Pin(TFT_RST), width=160, height=128)
    
    # [Rotation Fix] ส่งคำสั่งหมุนจอ (MADCTL 0x36) -> 0xA0 (Landscape BGR)
    # หมายเหตุ: ค่า 0xA0, 0xA8, 0x60, 0x68 ขึ้นอยู่กับล็อตจอ ถ้าสีเพี้ยนหรือกลับหัวให้ลองแก้ค่านี้
    tft.dc(0); tft.cs(0); tft.spi.write(b'\x36'); tft.cs(1)
    tft.dc(1); tft.cs(0); tft.spi.write(b'\xA0'); tft.cs(1) 
    
    tft.fill(0)
    tft.text("Solar System", 35, 50, st7735.WHITE)
    tft.text("Landscape Mode", 30, 65, st7735.CYAN)
    tft.show()
    print("TFT: OK")
except Exception as e:
    print(f"TFT Error: {e}")

# 3. Sensors
batt_sensor = ADC(Pin(BATT_PIN)); batt_sensor.atten(ADC.ATTN_11DB)

# --- Helpers ---
def get_datetime():
    if rtc:
        try:
            t = rtc.datetime()
            return "{:04d}-{:02d}-{:02d} {:02d}:{:02d}:{:02d}".format(t[0], t[1], t[2], t[4], t[5], t[6])
        except: pass
    s = int(time.ticks_ms() / 1000)
    m, s = divmod(s, 60); h, m = divmod(m, 60)
    return f"Up {h}:{m:02d}:{s:02d}"

def get_time_short():
    if rtc:
        try:
            t = rtc.datetime()
            return "{:02d}:{:02d}".format(t[4], t[5])
        except: pass
    s = int(time.ticks_ms() / 1000)
    m = (s // 60) % 60; h = (s // 3600) % 24
    return "{:02d}:{:02d}".format(h, m)

def log_data(total_p, batt_v):
    try:
        with open(LOG_FILENAME, 'a') as f:
            if os.stat(LOG_FILENAME)[6] == 0: f.write("Time,Battery,TotalPower\n")
            f.write(f"{get_datetime()},{batt_v:.2f},{total_p:.2f}\n")
    except: pass

def get_storage():
    try:
        s = os.statvfs('/')
        tot = (s[0]*s[2])/1024; used = tot - ((s[0]*s[3])/1024)
        return tot, used
    except: return 0, 0

# --- TFT Graphics (Landscape Layout 160x128) ---
def draw_tft_dashboard(total_p, batt_v, mode, slaves):
    if not tft: return
    
    tft.fill(st7735.BLACK)
    
    # 1. Header (Blue Bar)
    tft.fill_rect(0, 0, 160, 18, st7735.BLUE)
    tft.text("SOLAR HUB", 5, 5, st7735.WHITE)
    tft.text(get_time_short(), 115, 5, st7735.YELLOW)
    
    # --- Split Screen Layout ---
    # Left: Power | Right: Battery & Status
    
    # 2. Power Section (Left Side)
    tft.text("OUTPUT", 5, 25, 0x8410) # Grey
    
    p_col = st7735.GREEN if total_p > 10 else st7735.WHITE
    tft.text(f"{total_p:.1f}", 5, 40, p_col) # Big Watt
    tft.text("W", 60, 40, st7735.WHITE)
    
    # Bar Graph
    bar_w = int(min(total_p, 200) / 200 * 70)
    tft.rect(5, 52, 70, 6, st7735.WHITE)
    tft.fill_rect(6, 53, bar_w, 4, p_col)
    
    # Divider Line (Vertical)
    tft.vline(80, 20, 45, 0x8410)
    
    # 3. Battery Section (Right Side)
    tft.text("BATT", 85, 25, 0x8410)
    
    bat_col = st7735.GREEN
    if batt_v < 25.5: bat_col = st7735.RED
    elif batt_v < 26.5: bat_col = st7735.YELLOW
    
    tft.text(f"{batt_v:.1f}V", 85, 40, bat_col)
    tft.text(mode, 130, 40, st7735.CYAN)
    
    # Batt Icon Mini
    pct = max(0, min(1, (batt_v-24)/4.8))
    tft.rect(85, 52, 30, 6, st7735.WHITE)
    tft.fill_rect(86, 53, int(28*pct), 4, bat_col)
    
    # 4. Modules List (Bottom Half)
    tft.hline(0, 65, 160, st7735.WHITE)
    tft.text("ACTIVE MODULES", 5, 70, 0x8410)
    
    y_pos = 82
    count = 0
    sorted_slaves = sorted(slaves.items(), key=lambda x: x[1]['p'], reverse=True)
    
    for mac, info in sorted_slaves:
        if count >= 3: break # Show top 3
        
        id_col = [st7735.MAGENTA, st7735.CYAN, st7735.YELLOW][count % 3]
        
        # Format: #ID  Vin  Power
        # ใช้พื้นที่ความกว้าง 160px ให้คุ้ม
        row_str = f"#{mac[-4:]}"
        tft.text(row_str, 5, y_pos, st7735.WHITE)
        tft.text(f"{info['vin']:.1f}V", 55, y_pos, st7735.WHITE)
        tft.text(f"{info['p']:.1f}W", 110, y_pos, id_col)
        
        y_pos += 12
        count += 1
        
    if len(slaves) == 0:
        tft.text("No Connection...", 25, 95, st7735.RED)
    elif len(slaves) > 3:
        tft.text(f"+ {len(slaves)-3} more...", 50, y_pos, 0x8410)

    # 5. Footer (Memory)
    tot_kb, used_kb = get_storage()
    used_pct = int((used_kb/tot_kb)*160) if tot_kb else 0
    tft.hline(0, 127, used_pct, st7735.RED)
    
    tft.show()

# --- WEB UI (Dark Mode) ---
def get_solar_svg(power):
    col = "#2ecc71" if power > 5 else "#7f8c8d"
    return f"""<svg width="60" height="40" viewBox="0 0 100 80">
    <rect x="20" y="30" width="60" height="40" rx="2" fill="#34495e" stroke="{col}" stroke-width="3"/>
    <line x1="50" y1="30" x2="50" y2="70" stroke="#7f8c8d" stroke-width="1"/>
    <line x1="20" y1="50" x2="80" y2="50" stroke="#7f8c8d" stroke-width="1"/>
    </svg>"""

def get_html(v_batt, mode, total_p):
    tot_kb, used_kb = get_storage()
    pct = (used_kb/tot_kb)*100 if tot_kb else 0
    cards = ""
    for mac, info in slaves.items():
        r = info.get('rssi', -999)
        sig_col = "#e74c3c" # Red
        if r > -70: sig_col = "#2ecc71" # Green
        elif r > -85: sig_col = "#f1c40f" # Yellow
        rssi_txt = f"{r} dBm" if r > -900 else "N/A"
        
        cards += f"""
        <div class="card module">
            <div class="head"><span>#{mac[-5:]}</span><span style="color:{sig_col};font-size:0.8em">📶{rssi_txt}</span></div>
            <div class="icon">{get_solar_svg(info['p'])}</div>
            <div class="val">{info['p']:.1f} <small>W</small></div>
            <div class="sub">{info['vin']:.1f}V | {info['iin']:.1f}A</div>
        </div>"""

    return f"""
    <!DOCTYPE html><html><head>
    <meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Solar Monitor</title>
    <style>
        body {{ background-color: #121212; color: #e0e0e0; font-family: sans-serif; margin: 0; padding: 10px; text-align: center; }}
        h2 {{ color: #f39c12; margin: 5px 0 15px 0; }}
        .header {{ display: flex; justify-content: space-between; background: #1e1e1e; padding: 15px; border-radius: 12px; margin-bottom: 20px; }}
        .stat {{ width: 48%; }} .stat-val {{ font-size: 1.8em; font-weight: bold; }}
        .green {{ color: #2ecc71; }} .blue {{ color: #3498db; }}
        .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; }}
        .card {{ background: #1e1e1e; border-radius: 12px; padding: 10px; }}
        .module {{ border-top: 3px solid #f39c12; }}
        .head {{ display: flex; justify-content: space-between; font-size: 0.8em; color: #777; margin-bottom: 5px; }}
        .val {{ font-size: 1.5em; font-weight: bold; color: #fff; margin: 5px 0; }}
        .sub {{ font-size: 0.8em; color: #aaa; background: #252525; padding: 4px; border-radius: 4px; }}
        .footer {{ margin-top: 20px; padding: 15px; }}
        .bar-bg {{ background: #333; height: 8px; border-radius: 4px; overflow: hidden; margin: 5px 0; }}
        .bar-fill {{ background: #2ecc71; height: 100%; width: {pct}%; }}
        .btn {{ background: #333; color: white; padding: 8px 15px; border-radius: 5px; text-decoration: none; border: 1px solid #555; margin: 5px; display: inline-block; }}
    </style>
    </head><body>
    <h2>☀️ Solar System</h2>
    <div class="header">
        <div class="stat"><div style="color:#aaa">Total Power</div><div class="stat-val green">{total_p:.1f} W</div></div>
        <div class="stat"><div style="color:#aaa">Battery</div><div class="stat-val blue">{v_batt:.2f} V</div></div>
    </div>
    <div class="grid">{cards}</div>
    <div class="card footer">
        <div style="text-align:left; font-size:0.8em; color:#888">
            Storage: {used_kb:.0f}/{tot_kb:.0f} KB ({pct:.1f}%)
            <div class="bar-bg"><div class="bar-fill"></div></div>
        </div>
        <br><a href="/download" class="btn">📥 CSV</a> <a href="/delete" class="btn" onclick="return confirm('Clear?')">🗑️ Reset</a>
    </div>
    <script>setTimeout(() => location.reload(), 3000);</script>
    </body></html>
    """

def format_mac(b): return ':'.join('{:02X}'.format(x) for x in b)

# --- Main Logic ---
print("Booting...")
sta = network.WLAN(network.STA_IF); sta.active(True); sta.disconnect()
try: sta.config(channel=WIFI_CHANNEL)
except: pass
ap = network.WLAN(network.AP_IF); ap.active(True)
try: ap.config(essid=WIFI_SSID, password=WIFI_PASS, authmode=3, channel=WIFI_CHANNEL)
except: ap.config(essid=WIFI_SSID, password=WIFI_PASS, channel=WIFI_CHANNEL)
e = espnow.ESPNow(); e.active(True); 
try: e.add_peer(b'\xff\xff\xff\xff\xff\xff')
except: pass

s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(('', 80)); s.listen(5); s.setblocking(False)

slaves = {}
SLAVE_TIMEOUT = 60000

def main():
    print("Ready.")
    last_cmd = 0; last_tft = 0; last_log = 0
    rssi = -999
    
    while True:
        now = time.ticks_ms()
        
        try:
            if e.any():
                data = e.recv()
                if data:
                    if len(data) == 3: host, msg, rssi = data
                    else: host, msg = data
                    if msg and msg.startswith(b'DATA'):
                        parts = msg.decode().split(':')
                        mac = format_mac(host)
                        slaves[mac] = {
                            'ts': now, 'vin': float(parts[1]), 'iin': float(parts[2]), 'p': float(parts[3]),
                            'rssi': rssi
                        }
        except: pass

        total_p = sum([d['p'] for m,d in slaves.items()])
        dead = [m for m,d in slaves.items() if time.ticks_diff(now, d['ts']) > SLAVE_TIMEOUT]
        for m in dead: del slaves[m]
        
        adc = 0; 
        for _ in range(3): adc += batt_sensor.read()
        batt_v = (adc/3) * VOLTAGE_MULTIPLIER
        mode = "CV" if batt_v >= TARGET_BATT_VOLTAGE else "MPPT"

        if time.ticks_diff(now, last_cmd) > 20000:
            target = TARGET_BATT_VOLTAGE/len(slaves) if slaves else 0
            try: e.send(b'\xff\xff\xff\xff\xff\xff', f"CMD:{mode}:{target:.2f}")
            except: pass
            last_cmd = now

        if time.ticks_diff(now, last_tft) > 1000:
            draw_tft_dashboard(total_p, batt_v, mode, slaves)
            last_tft = now

        if time.ticks_diff(now, last_log) > 60000:
            log_data(total_p, batt_v); last_log = now

        try:
            r, _, _ = select.select([s], [], [], 0)
            if r:
                c, a = s.accept(); c.settimeout(1.0)
                try:
                    req = c.recv(1024).decode()
                    if 'GET /download' in req:
                        c.send(b'HTTP/1.1 200 OK\r\nContent-Type: text/csv\r\n\r\n')
                        with open(LOG_FILENAME, 'rb') as f:
                            while True:
                                ch = f.read(512); 
                                if not ch: break
                                c.send(ch)
                    elif 'GET /delete' in req:
                        try: os.remove(LOG_FILENAME)
                        except: pass
                        c.send(b'HTTP/1.1 303 See Other\r\nLocation: /\r\n\r\n')
                    else:
                        c.send(get_html(batt_v, mode, total_p).encode('utf-8'))
                except: pass
                c.close()
        except: pass
        
        time.sleep_ms(20)

if __name__ == '__main__':
    main()