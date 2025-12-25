import framebuf
import time
from micropython import const

EPD_WIDTH       = const(200)
EPD_HEIGHT      = const(200)

class EPD1IN54(framebuf.FrameBuffer):
    def __init__(self, spi, cs, dc, rst, busy):
        self.spi = spi
        self.cs = cs
        self.dc = dc
        self.rst = rst
        self.busy = busy
        
        self.cs.init(self.cs.OUT, value=1)
        self.dc.init(self.dc.OUT, value=0)
        self.busy.init(self.busy.IN)
        
        # [FIXED] Init Reset Pin to High (Inactive)
        self.rst.init(self.rst.OUT, value=1)
        
        self.width = EPD_WIDTH
        self.height = EPD_HEIGHT
        self.buffer = bytearray(self.width * self.height // 8)
        super().__init__(self.buffer, self.width, self.height, framebuf.MONO_HLSB)
        self.init()

    def _command(self, command, data=None):
        self.cs(0)
        self.dc(0)
        self.spi.write(bytearray([command]))
        self.cs(1)
        if data is not None:
            self._data(data)

    def _data(self, data):
        self.cs(0)
        self.dc(1)
        self.spi.write(data)
        self.cs(1)

    def _wait_until_idle(self):
        t_start = time.ticks_ms()
        while self.busy.value() == 1:
            if time.ticks_diff(time.ticks_ms(), t_start) > 5000:
                print("EPD Busy Timeout!")
                break
            time.sleep_ms(10)

    def _reset(self):
        # [FIXED] Explicit Pulse
        self.rst(1)
        time.sleep_ms(20)
        self.rst(0)
        time.sleep_ms(5)
        self.rst(1)
        time.sleep_ms(20)

    def init(self):
        self._reset()
        self._wait_until_idle()
        self._command(0x12) # SWRESET
        self._wait_until_idle()
        self._command(0x01, b'\xC7\x00\x00') 
        self._command(0x11, b'\x03') 
        self._command(0x44, b'\x00\x18') 
        self._command(0x45, b'\x00\x00\xC7\x00') 
        self._command(0x3C, b'\x05') 
        self._command(0x18, b'\x80') 
        self._command(0x4E, b'\x00') 
        self._command(0x4F, b'\x00\x00') 
        self._wait_until_idle()

    def display(self):
        self._command(0x24, self.buffer)
        self._command(0x22, b'\xF7')
        self._command(0x20)
        self._wait_until_idle()

    def sleep(self):
        self._command(0x10, b'\x01')