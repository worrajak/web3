from machine import Pin, SoftSPI
import ssd1306
import time

# --- ตรวจสอบการต่อสาย (Wiring Check) ---
# VCC  -> 3.3V
# GND  -> GND
# D0 (SCK)  -> GPIO 18
# D1 (MOSI) -> GPIO 23
# RES (RST) -> GPIO 16
# DC        -> GPIO 17
# CS        -> GPIO 5

OLED_SCK  = 18
OLED_MOSI = 23
OLED_CS   = 5
OLED_DC   = 17
OLED_RST  = 16

print("1. Manual Reset Display...")
rst = Pin(OLED_RST, Pin.OUT)
rst.value(1)
time.sleep(0.1)
rst.value(0) # ดึง Reset ลง
time.sleep(0.1)
rst.value(1) # ปล่อย Reset ขึ้น
time.sleep(0.1)

print("2. Initializing SoftSPI...")
try:
    # ใช้ SoftSPI ที่ความเร็วต่ำ 500kHz เพื่อความชัวร์
    # miso=Pin(19) ใส่ไว้เฉยๆ เพราะ OLED ไม่ส่งค่ากลับ แต่ SoftSPI ต้องการขาครบ
    spi = SoftSPI(baudrate=500000, polarity=0, phase=0, sck=Pin(OLED_SCK), mosi=Pin(OLED_MOSI), miso=Pin(19))
    
    # Init Driver
    oled = ssd1306.SSD1306_SPI(128, 64, spi, dc=Pin(OLED_DC), res=Pin(OLED_RST), cs=Pin(OLED_CS))
    
    print("3. Drawing...")
    oled.fill(0) # จอดำ
    oled.text("SoftSPI OK!", 10, 10, 1) # ข้อความ
    oled.rect(0, 0, 128, 64, 1) # กรอบ
    oled.line(0, 0, 128, 64, 1) # เส้นทแยง
    
    oled.show()
    print(">> Display Updated <<")
    
    # กระพริบหน้าจอทดสอบ
    time.sleep(1)
    oled.invert(1)
    time.sleep(0.5)
    oled.invert(0)

except Exception as e:
    print(f"Error: {e}")