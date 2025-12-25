from machine import SPI, Pin
import time
import framebuf

# Constants
SWRESET = 0x01
SLPOUT  = 0x11
DISPON  = 0x29
CASET   = 0x2A
RASET   = 0x2B
RAMWR   = 0x2C
MADCTL  = 0x36
COLMOD  = 0x3A

# Colors
BLACK = 0x0000
BLUE  = 0x001F
RED   = 0xF800
GREEN = 0x07E0
CYAN  = 0x07FF
MAGENTA = 0xF81F
YELLOW = 0xFFE0
WHITE = 0xFFFF

class ST7735(framebuf.FrameBuffer):
    def __init__(self, spi, cs, dc, rst, width=128, height=160):
        self.spi = spi
        self.cs = cs
        self.dc = dc
        self.rst = rst
        self.width = width
        self.height = height
        
        # Offsets for 1.8" Black Tab (Common)
        self.xstart = 0
        self.ystart = 0
        
        self.cs.init(self.cs.OUT, value=1)
        self.dc.init(self.dc.OUT, value=0)
        self.rst.init(self.rst.OUT, value=0)
        
        self.reset()
        self.init_cmds()
        
        self.buffer = bytearray(self.width * self.height * 2)
        super().__init__(self.buffer, self.width, self.height, framebuf.RGB565)

    def reset(self):
        self.rst(0)
        time.sleep_ms(50)
        self.rst(1)
        time.sleep_ms(50)

    def _write_cmd(self, cmd):
        self.dc(0)
        self.cs(0)
        self.spi.write(bytearray([cmd]))
        self.cs(1)

    def _write_data(self, data):
        self.dc(1)
        self.cs(0)
        self.spi.write(data)
        self.cs(1)

    def init_cmds(self):
        self._write_cmd(SWRESET)
        time.sleep_ms(150)
        self._write_cmd(SLPOUT)
        time.sleep_ms(255)
        
        # Color Mode: 16-bit
        self._write_cmd(COLMOD)
        self._write_data(b'\x05')
        
        # Orientation (MADCTL)
        # 0xC0 = BGR (Common for 1.8")
        # 0xC8 = RGB
        self._write_cmd(MADCTL)
        self._write_data(b'\xC0') 
        
        # Gamma / Power sequence (Generic)
        self._write_cmd(0xB1)
        self._write_data(b'\x01\x2C\x2D')
        self._write_cmd(0xB2)
        self._write_data(b'\x01\x2C\x2D')
        self._write_cmd(0xB3)
        self._write_data(b'\x01\x2C\x2D\x01\x2C\x2D')
        self._write_cmd(0xB4) # Column inversion
        self._write_data(b'\x07')
        
        self._write_cmd(DISPON)
        time.sleep_ms(100)

    def show(self):
        # Set Window
        # Adjust xstart/ystart if image is shifted
        x0 = self.xstart
        x1 = self.xstart + self.width - 1
        y0 = self.ystart
        y1 = self.ystart + self.height - 1
        
        self._write_cmd(CASET)
        self._write_data(bytearray([0, x0, 0, x1]))
        
        self._write_cmd(RASET)
        self._write_data(bytearray([0, y0, 0 >> 8, y1])) # High byte support needed for >255
        # Note: 1.8" height 160 < 255, so bytearray above is OK for standard logic
        # For full generic support, explicit byte packing is better:
        # self._write_data(bytearray([y0 >> 8, y0 & 0xFF, y1 >> 8, y1 & 0xFF]))
        
        self._write_cmd(RAMWR)
        self.dc(1)
        self.cs(0)
        self.spi.write(self.buffer)
        self.cs(1)
