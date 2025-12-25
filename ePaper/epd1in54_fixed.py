# epd1in54.py
# MicroPython driver for Waveshare 1.54" (200x200) B/W e-Paper
#
# Compatible API with common examples:
#   from machine import Pin, SPI
#   import epd1in54
#   epd = epd1in54.EPD1IN54(spi, cs=Pin(...), dc=Pin(...), rst=Pin(...), busy=Pin(...))
#   epd.fill(1); epd.text("Hello", 0, 0); epd.show(); epd.sleep()
#
# Notes:
# - Many 1.54" B/W modules use an IL3820-compatible command set.
# - BUSY polarity differs across boards; default assumes BUSY=1 while busy.
# - Includes full and partial LUTs (from a known working 1.54" driver).

from micropython import const
import framebuf
import time

# --- Panel geometry ---
EPD_WIDTH  = const(200)
EPD_HEIGHT = const(200)

# --- Commands (IL3820-compatible) ---
DRIVER_OUTPUT_CONTROL                = const(0x01)
BOOSTER_SOFT_START_CONTROL           = const(0x0C)
GATE_SCAN_START_POSITION             = const(0x0F)
DEEP_SLEEP_MODE                      = const(0x10)
DATA_ENTRY_MODE_SETTING              = const(0x11)
SW_RESET                             = const(0x12)
TEMPERATURE_SENSOR_CONTROL           = const(0x1A)
MASTER_ACTIVATION                    = const(0x20)
DISPLAY_UPDATE_CONTROL_1             = const(0x21)
DISPLAY_UPDATE_CONTROL_2             = const(0x22)
WRITE_RAM                            = const(0x24)
WRITE_VCOM_REGISTER                  = const(0x2C)
WRITE_LUT_REGISTER                   = const(0x32)
SET_DUMMY_LINE_PERIOD                = const(0x3A)
SET_GATE_TIME                        = const(0x3B)
BORDER_WAVEFORM_CONTROL              = const(0x3C)
SET_RAM_X_ADDRESS_START_END_POSITION = const(0x44)
SET_RAM_Y_ADDRESS_START_END_POSITION = const(0x45)
SET_RAM_X_ADDRESS_COUNTER            = const(0x4E)
SET_RAM_Y_ADDRESS_COUNTER            = const(0x4F)
TERMINATE_FRAME_READ_WRITE           = const(0xFF)

# --- LUTs (Full / Partial) ---
# Source: a widely used working 1.54" MicroPython implementation.
LUT_FULL_UPDATE = bytes((
    0x02, 0x02, 0x01, 0x11, 0x12, 0x12, 0x22, 0x22,
    0x66, 0x69, 0x69, 0x59, 0x58, 0x99, 0x99, 0x88,
    0x00, 0x00, 0x00, 0x00, 0xF8, 0xB4, 0x13, 0x51,
    0x35, 0x51, 0x51, 0x19, 0x01, 0x00
))

LUT_PARTIAL_UPDATE = bytes((
    0x10, 0x18, 0x18, 0x08, 0x18, 0x18, 0x08, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x13, 0x14, 0x44, 0x12,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00
))


class EPD1IN54(framebuf.FrameBuffer):
    """
    Waveshare 1.54" B/W EPD driver (200x200) for MicroPython.

    Parameters:
      spi: machine.SPI instance
      cs, dc, rst, busy: machine.Pin instances
      baudrate: SPI baudrate (default 2MHz). Some boards tolerate higher, but 2MHz is safe.
      busy_active: BUSY pin active level while panel is busy (default 1). Try 0 if stuck.
      timeout_ms: wait timeout to prevent lock-ups (default 15000ms)
      partial: start with partial LUT (default False)
    """

    def __init__(self, spi, *, cs, dc, rst, busy,
                 baudrate=2_000_000, busy_active=1, timeout_ms=15_000, partial=False):
        self.spi = spi
        self.cs = cs
        self.dc = dc
        self.rst = rst
        self.busy = busy

        self.baudrate = int(baudrate)
        self.busy_active = 1 if busy_active else 0
        self.timeout_ms = int(timeout_ms)

        # Pin init (use pull-ups where possible; ok if ignored)
        self.cs.init(self.cs.OUT, value=1)
        self.dc.init(self.dc.OUT, value=0)
        self.rst.init(self.rst.OUT, value=1)
        try:
            self.busy.init(self.busy.IN, pull=self.busy.PULL_UP)
        except Exception:
            self.busy.init(self.busy.IN)

        # Framebuffer: 1 bit per pixel
        self.width = EPD_WIDTH
        self.height = EPD_HEIGHT
        self.buffer = bytearray(self.width * self.height // 8)
        super().__init__(self.buffer, self.width, self.height, framebuf.MONO_HLSB)

        # LUT selection
        self.lut = LUT_PARTIAL_UPDATE if partial else LUT_FULL_UPDATE

        # Init panel
        self.init()

    # --- Low-level IO ---
    def _spi_write(self, buf):
        # Re-init SPI (portable across ports; harmless if already configured)
        try:
            self.spi.init(baudrate=self.baudrate, polarity=0, phase=0)
        except TypeError:
            # Some ports use write-only SPI objects; ignore
            pass
        self.spi.write(buf)

    def _command(self, cmd):
        self.cs(0)
        self.dc(0)
        self._spi_write(bytes((cmd,)))
        self.cs(1)

    def _data(self, data):
        self.cs(0)
        self.dc(1)
        if isinstance(data, int):
            self._spi_write(bytes((data & 0xFF,)))
        else:
            self._spi_write(data)
        self.cs(1)

    def _wait_until_idle(self, timeout_ms=None):
        timeout_ms = self.timeout_ms if timeout_ms is None else int(timeout_ms)
        t0 = time.ticks_ms()
        while self.busy() == self.busy_active:
            if time.ticks_diff(time.ticks_ms(), t0) > timeout_ms:
                raise RuntimeError("EPD BUSY timeout (check wiring and busy_active polarity)")
            time.sleep_ms(20)

    def _reset(self):
        self.rst(0)
        time.sleep_ms(10)
        self.rst(1)
        time.sleep_ms(10)

    # --- Panel init / config ---
    def set_lut(self, lut=None):
        if lut is not None:
            self.lut = lut
        self._command(WRITE_LUT_REGISTER)
        self._data(self.lut)

    def set_memory_area(self, x_start=0, y_start=0, x_end=EPD_WIDTH - 1, y_end=EPD_HEIGHT - 1):
        # X must be byte addressed (8 pixels per byte)
        x_start &= 0xF8
        x_end &= 0xF8

        self._command(SET_RAM_X_ADDRESS_START_END_POSITION)
        self._data(bytes(((x_start >> 3) & 0xFF, (x_end >> 3) & 0xFF)))

        self._command(SET_RAM_Y_ADDRESS_START_END_POSITION)
        self._data(bytes((
            y_start & 0xFF, (y_start >> 8) & 0xFF,
            y_end & 0xFF, (y_end >> 8) & 0xFF
        )))

    def set_memory_pointer(self, x, y):
        # X must be byte addressed
        self._command(SET_RAM_X_ADDRESS_COUNTER)
        self._data((x >> 3) & 0xFF)

        self._command(SET_RAM_Y_ADDRESS_COUNTER)
        self._data(bytes((y & 0xFF, (y >> 8) & 0xFF)))

        self._wait_until_idle()

    def init(self):
        # Soft reset sequence
        self._reset()
        self._command(SW_RESET)
        time.sleep_ms(10)
        # Some boards pull BUSY during reset; do not require it but try to wait safely
        try:
            self._wait_until_idle(timeout_ms=5_000)
        except Exception:
            pass

        # Driver output: (height-1) LSB/MSB and GD = 0
        self._command(DRIVER_OUTPUT_CONTROL)
        self._data(bytes((
            (EPD_HEIGHT - 1) & 0xFF,
            ((EPD_HEIGHT - 1) >> 8) & 0xFF,
            0x00
        )))

        self._command(BOOSTER_SOFT_START_CONTROL)
        self._data(bytes((0xD7, 0xD6, 0x9D)))

        # VCOM (tuned value commonly used on 1.54")
        self._command(WRITE_VCOM_REGISTER)
        self._data(0xA8)

        # Dummy line period / Gate time (timing)
        self._command(SET_DUMMY_LINE_PERIOD)
        self._data(0x1A)

        self._command(SET_GATE_TIME)
        self._data(0x08)

        # Data entry mode: X+, Y+ (0x03)
        self._command(DATA_ENTRY_MODE_SETTING)
        self._data(0x03)

        # Border waveform (safe default; can be omitted)
        self._command(BORDER_WAVEFORM_CONTROL)
        self._data(0x03)

        # Load LUT
        self.set_lut(self.lut)

        # Default full memory window
        self.set_memory_area(0, 0, self.width - 1, self.height - 1)
        self.set_memory_pointer(0, 0)

    # --- High-level API ---
    def _write_frame(self):
        self.set_memory_area(0, 0, self.width - 1, self.height - 1)
        self.set_memory_pointer(0, 0)

        self._command(WRITE_RAM)
        self._data(self.buffer)

    def show(self):
        """Push framebuffer to EPD and trigger refresh (full/partial based on LUT)."""
        self._write_frame()

        self._command(DISPLAY_UPDATE_CONTROL_2)
        # 0xC4 is a commonly working "display update" setting for this panel.
        self._data(0xC4)

        self._command(MASTER_ACTIVATION)
        self._command(TERMINATE_FRAME_READ_WRITE)
        self._wait_until_idle()

    def display(self):
        """Alias of show() for compatibility."""
        self.show()

    def clear(self, white=True):
        """Clear to white (default) or black, then refresh."""
        self.fill(1 if white else 0)
        self.show()

    def set_full_update(self):
        self.set_lut(LUT_FULL_UPDATE)

    def set_partial_update(self):
        self.set_lut(LUT_PARTIAL_UPDATE)

    def sleep(self):
        """Deep-sleep the panel. You must call init() after waking (power-cycle ok)."""
        # Recommended: stop display update first (optional)
        try:
            self._command(DISPLAY_UPDATE_CONTROL_2)
            self._data(0xC3)
            self._command(MASTER_ACTIVATION)
            self._command(TERMINATE_FRAME_READ_WRITE)
            self._wait_until_idle(timeout_ms=5_000)
        except Exception:
            pass

        self._command(DEEP_SLEEP_MODE)
        # Many controllers require a check code 0x01
        self._data(0x01)
        time.sleep_ms(50)
