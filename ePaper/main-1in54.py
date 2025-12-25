import network
import espnow
import time
import socket
import select
import os
from machine import Pin, ADC, SPI, SoftI2C
import epd1in54_fixed as epd1in54 # Driver จอ 1.54"
import ds1307   # Driver RTC

# --- Config ---
WIFI_SSID = 'Solar-Master'
WIFI_PASS = 'solar1234'
WIFI_CHANNEL = 1 
TARGET_BATT_VOLTAGE = 28.8
BATT_PIN = 34
VOLTAGE_MULTIPLIER = 0.0072
LOG_FILENAME = 'solar_log.csv'

# I2C Pins (RTC)
I2C_SCL = 22
I2C_SDA = 21

# SPI Pins (E-Ink)
EINK_SCK  = 18
EINK_MOSI = 23
EINK_CS   = 5
EINK_DC   = 17
EINK_RST  = 16
EINK_BUSY = 4

# --- Hardware Init ---
print("Init System (1.54 Screen)...")

# 1. RTC Initialization (Robust Check)
rtc = None
try:
    i2c = SoftI2C(scl=Pin(I2C_SCL), sda=Pin(I2C_SDA))
    # Scan หาอุปกรณ์ก่อน
    devices = i2c.scan()
    if 0x68 in devices: # 0x68 คือ Address ของ DS1307
        rtc = ds1307.DS1307(i2c)
        rtc.halt(False)
        print("RTC: Found & Active")
    else:
        print("RTC: Not Found (Skipping)")
except Exception as e:
    print(f"RTC Error: {e} (Skipping)")
    rtc = None

# 2. E-Ink 1.54" Initialization
eink = None
try:
    spi = SPI(2, baudrate=4000000, polarity=0, phase=0, sck=Pin(EINK_SCK), mosi=Pin(EINK_MOSI))
    eink = epd1in54.EPD1IN54(spi, cs=Pin(EINK_CS), dc=Pin(EINK_DC), rst=Pin(EINK_RST), busy=Pin(EINK_BUSY))
    eink.fill(1) # Clear White
    eink.text("Solar System", 50, 90, 0)
    eink.text("Booting...", 60, 105, 0)
    eink.display()
    print("E-Ink: OK")
except Exception as e:
    print(f"E-Ink Error: {e}")

# 3. Sensors
batt_sensor = ADC(Pin(BATT_PIN))
batt_sensor.atten(ADC.ATTN_11DB)

# --- Helper Functions ---
def get_time_str():
    """อ่านเวลา ถ้าไม่มี RTC ให้แสดง --:--"""
    if rtc:
        try:
            t = rtc.datetime()
            return "{:02d}:{:02d}".format(t[4], t[5])
        except: return "Err"
    return "--:--"

def get_full_datetime():
    """อ่านวันเวลาเต็ม หรือใช้ Uptime"""
    if rtc:
        try:
            t = rtc.datetime()
            return "{:04d}-{:02d}-{:02d} {:02d}:{:02d}:{:02d}".format(t[0], t[1], t[2], t[4], t[5], t[6])
        except: pass
    
    # Fallback: Uptime
    s = int(time.ticks_ms()/1000)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"Up {h}:{m:02d}:{s:02d}"

def log_data(total_p, batt_v):
    dt = get_full_datetime()
    try:
        with open(LOG_FILENAME, 'a') as f:
            if os.stat(LOG_FILENAME)[6] == 0: 
                f.write("Time,Battery,TotalPower\n")
            f.write(f"{dt},{batt_v:.2f},{total_p:.2f}\n")
    except: pass

def draw_eink_dashboard(total_p, batt_v, mode, slaves):
    if not eink: return
    
    try:
        eink.fill(1) # Clear
        
        # --- Layout for 200x200 Square ---
        
        # 1. Header (Black Bar)
        eink.fill_rect(0, 0, 200, 24, 0)
        eink.text("SOLAR MONITOR", 5, 8, 1)
        eink.text(get_time_str(), 155, 8, 1) # จะแสดง --:-- ถ้าไม่มี RTC
        
        # 2. Main Power (Center)
        eink.text("TOTAL OUTPUT", 55, 40, 0)
        
        # วาดกล่องรอบตัวเลข
        p_str = f"{total_p:.1f} W"
        x_pos = 100 - (len(p_str) * 4) 
        
        eink.rect(30, 55, 140, 40, 0)
        eink.text(p_str, x_pos, 70, 0) 
        
        # Bar Graph
        bar_w = int(min(total_p, 500) / 500 * 180)
        eink.fill_rect(10, 105, bar_w, 8, 0)
        eink.rect(10, 105, 180, 8, 0) 
        
        # 3. Battery Info
        eink.text("BATTERY", 20, 125, 0)
        eink.rect(20, 138, 40, 15, 0) 
        eink.fill_rect(60, 141, 3, 9, 0)
        pct = max(0, min(1, (batt_v-24)/4.8))
        eink.fill_rect(22, 140, int(36*pct), 11, 0)
        eink.text(f"{batt_v:.1f}V", 20, 158, 0)
        
        # 4. Status Info
        eink.text("STATUS", 130, 125, 0)
        eink.text(f"Mode:{mode}", 110, 140, 0)
        eink.text(f"Nodes:{len(slaves)}", 110, 155, 0)
        
        # 5. Storage / Footer
        try:
            s = os.statvfs('/')
            used_p = 100 - ((s[3]/s[2])*100)
            eink.text(f"Mem: {used_p:.0f}%", 70, 185, 0)
        except: pass
        
        eink.hline(0, 180, 200, 0)
        
        eink.display()
    except Exception as e:
        print(f"Display Error: {e}")

# --- Network & Server Init ---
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

# Global Vars
slaves = {}
SLAVE_TIMEOUT = 60000

# HTML Generator
def get_html(v, m, p):
    t_str = get_full_datetime()
    rtc_st = "✅ Active" if rtc else "❌ Not Found"
    
    return f"""HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n
    <html><meta http-equiv="refresh" content="5"><body style='font-family:sans-serif;text-align:center'>
    <h1>Solar 1.54" Master</h1>
    <h2>{p:.1f} W | {v:.1f} V</h2>
    <p>Time: {t_str}</p>
    <small>RTC Status: {rtc_st}</small>
    <br><br><a href="/download">Download Log</a>
    </body></html>"""

# --- Main Loop ---
def main():
    print("Running...")
    last_cmd = 0; last_update = 0; last_log = 0
    
    # Initial Draw
    draw_eink_dashboard(0, 0, "Wait", {})
    
    while True:
        now = time.ticks_ms()
        
        # 1. ESP-NOW Recv
        try:
            if e.any():
                host, msg = e.recv()
                if msg and msg.startswith(b'DATA'):
                    parts = msg.decode().split(':')
                    mac = ':'.join('{:02X}'.format(b) for b in host)
                    slaves[mac] = {'ts': now, 'p': float(parts[3])}
        except: pass

        # 2. Calculate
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

        # 4. E-Ink Update (1 Minute)
        if time.ticks_diff(now, last_update) > 60000:
            draw_eink_dashboard(total_p, batt_v, mode, slaves)
            last_update = now
            print("Display Updated")
            
        # 5. Logger (1 Minute)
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
                        sz = os.stat(LOG_FILENAME)[6]
                        c.send(b'HTTP/1.1 200 OK\r\nContent-Type: text/csv\r\n')
                        c.send(f'Content-Disposition: attachment; filename={LOG_FILENAME}\r\n\r\n'.encode())
                        with open(LOG_FILENAME, 'rb') as f:
                            while True:
                                ch = f.read(512); 
                                if not ch: break
                                c.send(ch)
                    elif 'GET /set_time' in req:
                        # (Logic ตั้งเวลาใส่ตรงนี้ถ้าต้องการ)
                        c.send(b'HTTP/1.1 200 OK\r\n\r\nOK')
                    else:
                        c.send(get_html(batt_v, mode, total_p).encode('utf-8'))
                except: pass
                c.close()
        except: pass
        
        time.sleep_ms(50)

if __name__ == '__main__':
    main()