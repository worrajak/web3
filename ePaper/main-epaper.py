import time
from machine import Pin, SPI
import epd1in54_fixed

# --- Hardware Configuration ---
# SPI Pins (ESP32) - Based on main-1in54.py
EPD_SCK  = 18
EPD_MOSI = 23
EPD_CS   = 5
EPD_DC   = 17
EPD_RST  = 16
EPD_BUSY = 4

def main():
    print("--- E-Paper Test Start ---")
    
    try:
        # 1. Initialize SPI
        # Using Hardware SPI (ID 2) for higher compatibility and speed
        print("Init SPI (HW)...")
        spi = SPI(2, baudrate=4000000, polarity=0, phase=0, sck=Pin(EPD_SCK), mosi=Pin(EPD_MOSI))
        
        # 2. Initialize E-Paper Driver
        # Using the '_fixed' driver which has the correct Reset logic
        print("Init Driver (epd1in54_fixed)...")
        epd = epd1in54_fixed.EPD1IN54(spi, cs=Pin(EPD_CS), dc=Pin(EPD_DC), rst=Pin(EPD_RST), busy=Pin(EPD_BUSY))
        
        # 3. Clear Screen
        print("Clear Screen (White)...")
        epd.fill(1) # 1 = White Background
        
        # 4. Draw Test Pattern
        print("Drawing Text & Shapes...")
        epd.text("Hello World!", 10, 10, 0)       # 0 = Black Ink
        epd.text("EPD 1.54 Fixed", 10, 25, 0)
        
        # Draw a box and line
        epd.rect(10, 50, 180, 50, 0)
        epd.line(10, 50, 190, 100, 0)
        epd.fill_rect(140, 60, 30, 30, 0)
        
        # 5. Refresh Display
        print("Sending Buffer to Display...")
        epd.display()
        
        print("Done! Display should update now.")
        
        # 6. Sleep to save power
        time.sleep(2)
        print("Sleeping...")
        epd.sleep()
        
    except Exception as e:
        print(f"CRITICAL ERROR: {e}")

if __name__ == '__main__':
    main()