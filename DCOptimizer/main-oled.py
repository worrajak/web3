import network
import espnow
import time
import socket
import select
import os
from machine import Pin, ADC, SoftSPI, SoftI2C
import ssd1306 # Driver OLED
import ds1307  # Driver RTC

# --- Config ---
WIFI_SSID = 'Solar-Master'
WIFI_PASS = 'solar1234'
WIFI_CHANNEL = 1 
TARGET_BATT_VOLTAGE = 28.8
BATT_PIN = 34
VOLTAGE_MULTIPLIER = 0.0072
LOG_FILENAME = 'solar_log.csv'

# I2C (RTC)
I2C_SCL = 22
I2C_SDA = 21

# SPI (OLED)
OLED_SCK  = 18
OLED_MOSI = 23
OLED_CS   = 5
OLED_DC   = 17
OLED_RST  = 16

# --- Hardware Init ---
print("Init System (OLED SPI Graphic)...")

# 1. RTC (I2C)
try:
    i2c = SoftI2C(scl=Pin(I2C_SCL), sda=Pin(I2C_SDA))
    if 0x68 in i2c.scan():
        rtc = ds1307.DS1307(i2c)
        rtc.halt(False)
        print("RTC: OK")
    else:
        rtc = None
        print("RTC: Not Found")
except: rtc = None

# 2. OLED SPI Display (SoftSPI)
try:
    spi = SoftSPI(baudrate=1000000, polarity=0, phase=0, sck=Pin(OLED_SCK), mosi=Pin(OLED_MOSI), miso=Pin(19))
    oled = ssd1306.SSD1306_SPI(128, 64, spi, dc=Pin(OLED_DC), res=Pin(OLED_RST), cs=Pin(OLED_CS))
    oled.fill(0)
    oled.text("Solar System", 15, 25, 1)
    oled.show()
    print("OLED: OK")
except Exception as e:
    oled = None
    print(f"OLED Error: {e}")

# 3. Sensors
batt_sensor = ADC(Pin(BATT_PIN))
batt_sensor.atten(ADC.ATTN_11DB)

# --- Helper Functions ---
def get_datetime_str():
    if rtc:
        try:
            t = rtc.datetime()
            return "{:04d}-{:02d}-{:02d} {:02d}:{:02d}:{:02d}".format(t[0], t[1], t[2], t[4], t[5], t[6])
        except: pass
    return "No Clock"

def get_storage_info():
    try:
        s = os.statvfs('/')
        total = (s[0] * s[2]) / 1024 
        used = total - ((s[0] * s[3]) / 1024)
        return total, used
    except: return 0, 0

def log_data(total_p, batt_v):
    dt = get_datetime_str()
    try:
        with open(LOG_FILENAME, 'a') as f:
            if os.stat(LOG_FILENAME)[6] == 0: 
                f.write("Time,Battery,TotalPower\n")
            f.write(f"{dt},{batt_v:.2f},{total_p:.2f}\n")
    except: pass

# --- OLED Graphic Functions (Pixel Art) ---
def draw_sun(oled, x, y, frame):
    # Sun Body
    oled.fill_rect(x-2, y-2, 5, 5, 1)
    # Sun Rays (Animation)
    if frame % 2 == 0:
        oled.line(x, y-5, x, y-3, 1) # Top
        oled.line(x, y+3, x, y+5, 1) # Bottom
        oled.line(x-5, y, x-3, y, 1) # Left
        oled.line(x+3, y, x+5, y, 1) # Right
    else:
        oled.pixel(x-3, y-3, 1)
        oled.pixel(x+3, y-3, 1)
        oled.pixel(x-3, y+3, 1)
        oled.pixel(x+3, y+3, 1)

def draw_battery(oled, x, y, voltage, target):
    oled.rect(x, y, 20, 10, 1)
    oled.rect(x+20, y+2, 2, 6, 1)
    percent = max(0, min(1, (voltage - 24.0) / (target - 24.0)))
    fill_w = int(16 * percent)
    oled.fill_rect(x+2, y+2, fill_w, 6, 1)

def draw_solar_panel(oled, x, y):
    oled.hline(x+4, y, 12, 1)
    oled.hline(x, y+12, 20, 1)
    oled.line(x+4, y, x, y+12, 1)
    oled.line(x+16, y, x+20, y+12, 1)
    oled.line(x+10, y, x+10, y+12, 1)
    oled.line(x+2, y+6, x+18, y+6, 1)

def update_oled(total_p, batt_v, mode, slaves, frame):
    if not oled: return
    oled.fill(0)
    
    # 1. Header (Sun + Text)
    draw_sun(oled, 10, 8, frame)
    oled.text("SOLAR SYS", 25, 4, 1)
    
    # WiFi indicator (Top Right)
    oled.pixel(125, 2, 1); oled.pixel(127, 2, 1)
    
    oled.hline(0, 16, 128, 1)
    
    # 2. Main Power (Center Big)
    oled.text("POWER:", 5, 22, 1)
    oled.text(f"{total_p:.1f} W", 55, 22, 1)
    
    # 3. Footer Left (Panel Icon + Count)
    draw_solar_panel(oled, 5, 40)
    oled.text(f"x{len(slaves)}", 30, 42, 1)
    
    # 4. Footer Right (Battery + Mode)
    draw_battery(oled, 70, 40, batt_v, TARGET_BATT_VOLTAGE)
    oled.text(f"{batt_v:.1f}V", 95, 42, 1)
    oled.text(mode, 95, 52, 1)
    
    # 5. Memory Bar (Bottom Line)
    tot, used = get_storage_info()
    pct = int((used/tot)*128) if tot > 0 else 0
    oled.hline(0, 63, pct, 1)
    
    oled.show()

# --- Network & Server ---
print("Net Init...")
sta = network.WLAN(network.STA_IF); sta.active(True); sta.disconnect()
try: sta.config(channel=WIFI_CHANNEL)
except: pass

ap = network.WLAN(network.AP_IF); ap.active(True)
try: ap.config(essid=WIFI_SSID, password=WIFI_PASS, authmode=3, channel=WIFI_CHANNEL)
except: ap.config(essid=WIFI_SSID, password=WIFI_PASS, channel=WIFI_CHANNEL)

e = espnow.ESPNow(); e.active(True)
try: e.add_peer(b'\xff\xff\xff\xff\xff\xff')
except: pass

s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(('', 80)); s.listen(5); s.setblocking(False)

slaves = {}
SLAVE_TIMEOUT = 60000

# --- HTML Generator (Web Dashboard) ---
# ฟังก์ชันสร้าง HTML สวยๆ ที่มีกราฟิก SVG และ Dark Theme
def get_solar_icon_svg(power, vin):
    opacity = min(power / 150.0, 1.0)
    sun_color = f"rgba(241, 196, 15, {0.3 + (opacity * 0.7)})"
    panel_stroke = "#2ecc71" if power > 5 else "#7f8c8d"
    
    svg = f"""
    <svg width="100" height="80" viewBox="0 0 100 80">
        <circle cx="80" cy="20" r="15" fill="{sun_color}" stroke="none">
            <animate attributeName="r" values="14;16;14" dur="2s" repeatCount="indefinite" />
        </circle>
        <line x1="50" y1="70" x2="50" y2="80" stroke="#95a5a6" stroke-width="3"/>
        <line x1="40" y1="80" x2="60" y2="80" stroke="#95a5a6" stroke-width="3"/>
        <rect x="20" y="30" width="60" height="40" rx="2" fill="#34495e" stroke="{panel_stroke}" stroke-width="2" transform="skewX(-10)"/>
        <line x1="38" y1="32" x2="38" y2="68" stroke="#7f8c8d" stroke-width="1" transform="skewX(-10)"/>
        <line x1="62" y1="32" x2="62" y2="68" stroke="#7f8c8d" stroke-width="1" transform="skewX(-10)"/>
        <line x1="22" y1="50" x2="78" y2="50" stroke="#7f8c8d" stroke-width="1" transform="skewX(-10)"/>
    </svg>
    """
    return svg

def get_html(v_batt, mode, total_p):
    total_kb, used_kb = get_storage_info()
    pct_used = (used_kb/total_kb)*100 if total_kb else 0
    cards_html = ""
    for mac, info in slaves.items():
        svg = get_solar_icon_svg(info['p'], info['vin'])
        age = int((time.ticks_ms() - info['ts']) / 1000)
        status_dot = "🟢" if age < 25 else "🔴"
        cards_html += f"""
        <div class="card module-card">
            <div class="card-header"><span class="mod-id">#{mac[-5:]}</span><span class="mod-status">{status_dot}</span></div>
            <div class="icon-area">{svg}</div>
            <div class="mod-data">
                <div class="big-watt">{info['p']:.1f} <small>W</small></div>
                <div class="mod-details"><span>{info['vin']:.1f} V</span><span>{info['iin']:.1f} A</span></div>
            </div>
        </div>"""

    return f"""
    <!DOCTYPE html><html><head>
    <meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Solar Monitor</title>
    <style>
        body {{ background-color: #121212; color: #e0e0e0; font-family: sans-serif; margin: 0; padding: 10px; }}
        h2 {{ text-align: center; color: #f39c12; margin-bottom: 5px; }}
        .header-stats {{ display: flex; justify-content: space-between; background: #1e1e1e; padding: 15px; border-radius: 12px; margin-bottom: 20px; box-shadow: 0 4px 6px rgba(0,0,0,0.3); }}
        .stat-box {{ text-align: center; width: 48%; }}
        .stat-val {{ font-size: 1.8em; font-weight: bold; }}
        .stat-label {{ font-size: 0.8em; color: #aaa; }}
        .green {{ color: #2ecc71; }} .blue {{ color: #3498db; }}
        .grid-container {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; }}
        .card {{ background: #1e1e1e; border-radius: 12px; padding: 10px; box-shadow: 0 2px 4px rgba(0,0,0,0.2); transition: transform 0.2s; }}
        .module-card {{ text-align: center; border-top: 3px solid #f39c12; }}
        .card-header {{ display: flex; justify-content: space-between; font-size: 0.8em; color: #777; margin-bottom: 5px; }}
        .icon-area {{ margin: 10px 0; }}
        .big-watt {{ font-size: 1.5em; font-weight: bold; color: #fff; }}
        .mod-details {{ display: flex; justify-content: space-around; font-size: 0.8em; color: #aaa; margin-top: 5px; background: #252525; padding: 4px; border-radius: 4px; }}
        .btn-area {{ margin-top: 20px; text-align: center; }}
        .btn {{ background: #333; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px; font-size: 0.9em; border: 1px solid #444; margin: 2px; }}
        .storage-info {{ margin-bottom: 15px; text-align: left; font-size: 0.8em; color: #888; }}
        .prog-track {{ width: 100%; background: #333; height: 8px; border-radius: 4px; overflow: hidden; margin: 5px 0; }}
        .prog-bar {{ height: 100%; background: #2ecc71; width: {pct_used}%; }}
    </style>
    </head><body>
    <h2>☀️ Solar System</h2>
    <div class="header-stats">
        <div class="stat-box"><div class="stat-label">Total Power</div><div class="stat-val green">{total_p:.1f} W</div></div>
        <div class="stat-box"><div class="stat-label">Battery ({mode})</div><div class="stat-val blue">{v_batt:.2f} V</div></div>
    </div>
    <div class="grid-container">{cards_html}</div>
    <div class="card btn-area">
        <div class="storage-info">
            Memory Usage: {pct_used:.1f}% ({used_kb:.0f}/{total_kb:.0f} KB)
            <div class="prog-track"><div class="prog-bar"></div></div>
        </div>
        <a href="/download" class="btn">📥 CSV</a>
        <a href="/delete" class="btn" onclick="return confirm('Reset?')">🗑️ Clear</a>
    </div>
    <script>setTimeout(() => location.reload(), 3000);</script>
    </body></html>
    """

# --- Main Loop ---
def main():
    print("Running...")
    last_cmd = 0; last_oled = 0; last_log = 0
    frame = 0
    
    while True:
        now = time.ticks_ms()
        
        # 1. ESP-NOW Recv
        try:
            if e.any():
                host, msg = e.recv()
                if msg and msg.startswith(b'DATA'):
                    parts = msg.decode().split(':')
                    mac = ':'.join('{:02X}'.format(b) for b in host)
                    slaves[mac] = {'ts': now, 'vin': float(parts[1]), 'iin': float(parts[2]), 'p': float(parts[3])}
        except: pass

        # 2. Calc
        total_p = sum([d['p'] for m,d in slaves.items()])
        dead = [m for m,d in slaves.items() if time.ticks_diff(now, d['ts']) > SLAVE_TIMEOUT]
        for m in dead: del slaves[m]
        
        adc = 0; 
        for _ in range(3): adc += batt_sensor.read()
        batt_v = (adc/3) * VOLTAGE_MULTIPLIER
        mode = "CV" if batt_v >= TARGET_BATT_VOLTAGE else "MPPT"

        # 3. CMD (20s)
        if time.ticks_diff(now, last_cmd) > 20000:
            target = TARGET_BATT_VOLTAGE/len(slaves) if slaves else 0
            try: e.send(b'\xff\xff\xff\xff\xff\xff', f"CMD:{mode}:{target:.2f}")
            except: pass
            last_cmd = now

        # 4. OLED Update (0.5s - Animation Frame)
        if time.ticks_diff(now, last_oled) > 500:
            update_oled(total_p, batt_v, mode, slaves, frame)
            frame += 1
            last_oled = now

        # 5. Log (1 min)
        if time.ticks_diff(now, last_log) > 60000:
            log_data(total_p, batt_v)
            last_log = now

        # 6. Web Server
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
                        delete_log(); c.send(b'HTTP/1.1 303 See Other\r\nLocation: /\r\n\r\n')
                    else:
                        c.send(get_html(batt_v, mode, total_p).encode('utf-8'))
                except: pass
                c.close()
        except: pass
        
        time.sleep_ms(20)

if __name__ == '__main__':
    main()