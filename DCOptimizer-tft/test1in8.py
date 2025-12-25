from machine import Pin, SPI
import st7735
import time

# --- Wiring Check ---
# LED  -> 3.3V (สำคัญ!)
# VCC  -> 3.3V
# GND  -> GND
# CS   -> GPIO 5
# RESET-> GPIO 16
# A0/DC-> GPIO 17
# SDA  -> GPIO 23 (MOSI)
# SCK  -> GPIO 18

print("Init TFT 1.8...")

try:
    spi = SPI(2, baudrate=20000000, polarity=0, phase=0, sck=Pin(18), mosi=Pin(23))
    
    # 1.8" Resolution is 128x160
    tft = st7735.ST7735(spi, cs=Pin(5), dc=Pin(17), rst=Pin(16), width=128, height=160)
    
    print("Filling Red...")
    tft.fill(st7735.RED)
    tft.show()
    time.sleep(1)
    
    print("Filling Black & Text...")
    tft.fill(st7735.BLACK)
    
    # Draw Frame
    tft.rect(0, 0, 128, 160, st7735.WHITE)
    tft.rect(5, 5, 118, 150, st7735.YELLOW)
    
    tft.text("TFT 1.8 Inch", 15, 20, st7735.CYAN)
    tft.text("128x160 Px", 20, 35, st7735.GREEN)
    
    # Color Bars
    tft.fill_rect(10, 60, 30, 30, st7735.RED)
    tft.fill_rect(50, 60, 30, 30, st7735.GREEN)
    tft.fill_rect(90, 60, 30, 30, st7735.BLUE)
    
    tft.show()
    print("Done!")

except Exception as e:
    print(f"Error: {e}")