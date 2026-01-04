// ============================================================================
// STM32 LoRaWAN CAT RID01 Sensor Node (OTAA via Helium)
// ============================================================================
// Hardware: STM32F103C8 (Blue Pill) + RFM95 LoRa Module
// Upload: ST-Link (SWD)
// Serial Ports:
//   - Serial1 (PA9=TX, PA10=RX) - Debug/Monitor @ 9600 baud
// BOOT0: Must be connected to GND (0) to run from Flash
// ============================================================================

#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include <Arduino.h>
#include <lmic.h>
#include <hal/hal.h>
#include <SPI.h>
#include <Wire.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_BME280.h>
#include <SSD1306Ascii.h>
#include <SSD1306AsciiWire.h>

// STM32 HAL for ADC
#ifdef STM32F1xx
#include "stm32f1xx_hal.h"
#endif

// ===== HARDWARE SERIAL CONFIGURATION =====
// Serial1 (PA9=TX, PA10=RX) - Debug/Monitor @ 9600 baud
HardwareSerial Serial1(USART1);
#define DEBUG_SERIAL Serial1

// ===== PRESSURE REFERENCE =====
#define SEALEVELPRESSURE_HPA (1013.25)

// ===== SENSOR CONFIGURATION =====
// BME280 Temperature/Humidity/Pressure sensor (I2C)
Adafruit_BME280 bme; // I2C address: 0x76 or 0x77
bool bme280_found = false;  // Flag to track if BME280 sensor is present

// OLED Display SSD1306 (128x64) I2C
#define I2C_ADDRESS 0x3C
#define RST_PIN -1
SSD1306AsciiWire oled;
bool oled_found = false;    // Flag to track if OLED display is present

// ===== SENSOR VARIABLES =====
float temperature = 0;      // Temperature from BME280 (°C)
float humidity = 0;         // Humidity from BME280 (%)
uint16_t tempC_int = 0;    // Temperature * 10 for payload
uint8_t hum_int = 0;       // Humidity * 2 for payload
uint16_t vbat_int = 0;     // Battery voltage in mV

// ===== LoRaWAN OTAA CONFIGURATION (HELIUM) =====
// DevEUI (Unique Device ID - LSB format) - CHANGE THIS from Helium Console
static const u1_t PROGMEM DEVEUI[8] = {
  0x7F, 0x66, 0xEA, 0x12, 0xF1, 0xF9, 0x81, 0x60
};

// AppEUI (Application EUI - LSB format) - CHANGE THIS from Helium Console
static const u1_t PROGMEM APPEUI[8] = {
  0x72, 0x3B, 0xBE, 0xB7, 0xB9, 0xF9, 0x81, 0x60
};

// AppKey (Application Key - MSB format) - CHANGE THIS from Helium Console
static const u1_t PROGMEM APPKEY[16] = {
  0xA9, 0x7D, 0x77, 0x73, 0x56, 0x00, 0xD6, 0x4A, 0x54, 0xED, 0x9D, 0xD0, 0x93, 0xDD, 0x38, 0xDE
};

// OTAA Callback Functions - Get credentials from PROGMEM
void os_getArtEui(u1_t* buf) {
  memcpy_P(buf, APPEUI, 8);
}

void os_getDevEui(u1_t* buf) {
  memcpy_P(buf, DEVEUI, 8);
}

void os_getDevKey(u1_t* buf) {
  memcpy_P(buf, APPKEY, 16);
}

// ===== LoRa RADIO CONFIGURATION =====
// Radio: RFM95 (SPI2) pinout
#define RFM95_CS   PB12   // NSS (Chip Select)
#define RFM95_RST  PA8    // Reset
#define RFM95_INT  PB1    // DIO0 (Interrupt)

// LMIC Pin Mapping for STM32F103C8
const lmic_pinmap lmic_pins = {
  .nss = RFM95_CS,
  .rxtx = LMIC_UNUSED_PIN,
  .rst = RFM95_RST,
  .dio = {RFM95_INT, PB0, PA7}
};

// ===== LoRaWAN CONFIGURATION =====
int txInterval = 60;        // Transmission interval in seconds
#define RATE DR_SF7         // Data Rate: SF7 (Helium manages ADR)

// ===== PAYLOAD STRUCTURE (Simplified - 10 bytes) =====
// Format: [Header|Data] with BME280 + Battery only
struct {
  uint8_t Header1[2] = {0x01, 0x67};  // Temperature header
  char temp[2];                        // Temperature (2 bytes)
  uint8_t Header2[2] = {0x02, 0x68};  // Humidity header
  char humid[1];                       // Humidity (1 byte)
  uint8_t Header3[2] = {0x03, 0x02};  // Battery header
  char vbat[2];                        // Battery voltage (2 bytes)
} mydata;

byte power = 0;             // TX power setting
byte rate2 = 0;             // Data rate setting

// ===== TRANSMISSION CONTROL =====
bool next = false;          // Transmission complete flag
bool TX_done = false;       // TX completion flag
bool joined = false;        // Network join status
unsigned long joinStartTime = 0;  // Timestamp when OTAA join started
unsigned long lastJoinAttempt = 0;  // Last join attempt time for retry tracking
unsigned long lastTxTime = 0;  // Last transmission timestamp
unsigned long lastStatusTime = 0;

// ===== LMIC STATE VARIABLES =====
static osjob_t sendjob;     // Transmission job handle

// ===== LMIC EVENT HANDLER =====
// Processes all LoRaWAN stack events (join, TX, RX, etc.)
void onEvent(ev_t ev) {
  DEBUG_SERIAL.print(millis() / 1000);
  DEBUG_SERIAL.print("s: ");

  switch (ev) {
    // ===== SCAN & BEACON EVENTS =====
    case EV_SCAN_TIMEOUT:
      DEBUG_SERIAL.println(F("[EV] SCAN_TIMEOUT"));
      if (oled_found) oled.println("SCAN TIMEOUT");
      break;
    case EV_BEACON_FOUND:
      DEBUG_SERIAL.println(F("[EV] BEACON_FOUND"));
      break;
    case EV_BEACON_MISSED:
      DEBUG_SERIAL.println(F("[EV] BEACON_MISSED"));
      break;
    case EV_BEACON_TRACKED:
      DEBUG_SERIAL.println(F("[EV] BEACON_TRACKED"));
      break;
      
    // ===== JOIN EVENTS =====
    case EV_JOINING:
      if (joinStartTime == 0) {
        joinStartTime = millis();
        lastJoinAttempt = millis();
      }
      DEBUG_SERIAL.print(F("\n[JOIN] Attempting OTAA join... "));
      DEBUG_SERIAL.print(F("Elapsed: "));
      DEBUG_SERIAL.print((millis() - joinStartTime) / 1000);
      DEBUG_SERIAL.println(F("s"));
      DEBUG_SERIAL.println(F("[JOIN] Waiting for Helium network acceptance..."));
      if (oled_found) oled.println("JOINING...");
      break;
      
    case EV_JOINED:
      DEBUG_SERIAL.println(F("\n╔════════════════════════════════════╗"));
      DEBUG_SERIAL.println(F("║   ✓ OTAA JOIN SUCCESSFUL!          ║"));
      DEBUG_SERIAL.println(F("╚════════════════════════════════════╝"));
      DEBUG_SERIAL.print(F("[JOIN] Time to join: "));
      DEBUG_SERIAL.print((millis() - joinStartTime) / 1000);
      DEBUG_SERIAL.println(F(" seconds"));
      
      // Show network session keys
      DEBUG_SERIAL.print(F("[SESSION] NetID: "));
      DEBUG_SERIAL.println(LMIC.netid);
      DEBUG_SERIAL.print(F("[SESSION] DevAddr: "));
      DEBUG_SERIAL.println(LMIC.devaddr, HEX);
      
      if (oled_found) oled.println("JOINED!");
      joined = true;
      break;
      
    case EV_RFU1:
      DEBUG_SERIAL.println(F("[EV] RFU1"));
      break;
      
    case EV_JOIN_FAILED:
      lastJoinAttempt = millis();
      DEBUG_SERIAL.println(F("\n╔════════════════════════════════════╗"));
      DEBUG_SERIAL.println(F("║   ✗ OTAA JOIN FAILED!              ║"));
      DEBUG_SERIAL.println(F("╚════════════════════════════════════╝"));
      DEBUG_SERIAL.println(F("[JOIN] Possible issues:"));
      DEBUG_SERIAL.println(F("  • DevEUI/AppEUI/AppKey mismatch?"));
      DEBUG_SERIAL.println(F("  • Device not in Helium Console?"));
      DEBUG_SERIAL.println(F("  • Signal too weak?"));
      DEBUG_SERIAL.println(F("  • Wrong frequency band?"));
      DEBUG_SERIAL.println(F("[JOIN] Will retry join in 10 seconds..."));
      if (oled_found) oled.println("JOIN FAILED");
      break;
      
    case EV_REJOIN_FAILED:
      DEBUG_SERIAL.println(F("[JOIN] Re-join to Helium failed - retrying..."));
      break;
      
    // ===== TRANSMISSION EVENTS =====
    case EV_TXCOMPLETE:
      TX_done = true;
      DEBUG_SERIAL.println(F("[EV] TXCOMPLETE - Transmission done"));
      if (LMIC.dataLen) {
        DEBUG_SERIAL.print(F("[RX] Received "));
        DEBUG_SERIAL.print(LMIC.dataLen);
        DEBUG_SERIAL.println(F(" bytes"));
      }
      lastTxTime = millis();
      next = true;
      break;
      
    // ===== OTHER EVENTS =====
    case EV_LOST_TSYNC:
      DEBUG_SERIAL.println(F("[EV] LOST_TSYNC"));
      break;
    case EV_RESET:
      DEBUG_SERIAL.println(F("[EV] RESET"));
      break;
    case EV_RXCOMPLETE:
      DEBUG_SERIAL.println(F("[EV] RXCOMPLETE"));
      break;
    case EV_LINK_DEAD:
      DEBUG_SERIAL.println(F("[EV] LINK_DEAD"));
      break;
    case EV_LINK_ALIVE:
      DEBUG_SERIAL.println(F("[EV] LINK_ALIVE"));
      break;
    default:
      DEBUG_SERIAL.print(F("[EV] Unknown event: "));
      DEBUG_SERIAL.println((unsigned) ev);
      break;
  }
}

// ===== TRANSMISSION FUNCTION =====
// Queues sensor data for LoRaWAN transmission via LMIC
void do_send(osjob_t* j) {
  DEBUG_SERIAL.println(F("[TX] Starting transmission..."));

  // Check if there is a current TX/RX job running
  if (LMIC.opmode & OP_TXRXPEND) {
    DEBUG_SERIAL.println(F("[TX] Radio busy - skipping transmission"));
  } else {
    // Check if device has successfully joined Helium network
    if (!joined) {
      DEBUG_SERIAL.println(F("[TX] Not joined yet - waiting for join..."));
      return;
    }
    
    // Read all sensor data
    readData();
    
    // Queue payload for transmission on port 1 (no confirmation needed)
    LMIC_setTxData2(1, (unsigned char*)&mydata, sizeof(mydata), 0);
    DEBUG_SERIAL.print(F("[TX] Queued "));
    DEBUG_SERIAL.print(sizeof(mydata));
    DEBUG_SERIAL.println(F(" byte payload"));
  }
  
  TX_done = false;
}

// ===== I2C DEVICE MANAGEMENT =====
// Check if an I2C device is available at a specific address
// Returns true if device detected (ACK received)
bool checkI2CDevice(uint8_t address) {
    Wire.beginTransmission(address);
    uint8_t error = Wire.endTransmission();
    return (error == 0);
}

// Scan all I2C addresses (1-126) and report found devices
// Useful for debugging I2C connection issues
void scanI2CDevices() {
    DEBUG_SERIAL.println(F("\n[I2C] Scanning devices..."));
    uint8_t deviceCount = 0;
    
    for (uint8_t address = 1; address < 127; address++) {
        Wire.beginTransmission(address);
        uint8_t error = Wire.endTransmission();
        
        if (error == 0) {
            DEBUG_SERIAL.print(F("  Found device at 0x"));
            if (address < 16) DEBUG_SERIAL.print(F("0"));
            DEBUG_SERIAL.println(address, HEX);
            deviceCount++;
        }
    }
    
    if (deviceCount == 0) {
        DEBUG_SERIAL.println(F("[I2C] No devices found!"));
    } else {
        DEBUG_SERIAL.print(F("[I2C] Total devices: "));
        DEBUG_SERIAL.println(deviceCount);
    }
}

// ===== SENSOR DATA READING =====
// Reads BME280 sensor data and battery voltage
void readData() {
  // ===== BME280 SENSOR (Temperature/Humidity/Pressure) =====
  // Only read if sensor was detected during initialization
  if (bme280_found) {
    temperature = bme.readTemperature();
    humidity = bme.readHumidity();
  }
  tempC_int = temperature * 10;
  hum_int = humidity * 2;

  // ===== BATTERY VOLTAGE (via ADC on PA0) =====
  // Using voltage divider: R1=22k, R2=10k, measures VDD through PA0
  // ADC resolution: 12-bit, 3.3V reference
  int rawValue = analogRead(PA0);
  vbat_int = (rawValue * 33) / 4096;  // Convert to centi-volts

  // ===== PREPARE PAYLOAD (10 bytes) =====
  // Encode all sensor readings into structured payload format
  mydata.temp[0] = tempC_int >> 8;
  mydata.temp[1] = tempC_int;
  mydata.humid[0] = hum_int;
  mydata.vbat[0] = vbat_int >> 8;
  mydata.vbat[1] = vbat_int;

  // Display on OLED (only if available)
  if (oled_found) {
    oled.clear();
    oled.println("CAT Helium RID01");
    oled.println("OTAA AS923");
    if (joined) {
      oled.println("JOINED");
    } else {
      oled.println("JOINING...");
    }
    oled.setCursor(0, 3);
    oled.print("Temp ");
    oled.print(temperature, 1);
    oled.print("C RH");
    oled.print(humidity, 1);
    oled.print("%");
    oled.setCursor(0, 4);
    oled.print("Batt: ");
    oled.print(vbat_int * 0.01);
    oled.print("V");
  }

  DEBUG_SERIAL.print("Temp: ");
  DEBUG_SERIAL.print(temperature);
  DEBUG_SERIAL.print("C, RH: ");
  DEBUG_SERIAL.print(humidity);
  DEBUG_SERIAL.print("%, Batt: ");
  DEBUG_SERIAL.print(vbat_int * 0.01);
  DEBUG_SERIAL.println("V");
}

// ===== INITIALIZATION HELPERS =====
void setup_vdd_sensor() {
  // Not needed for generic STM32F103C8
}

// ===== MAIN SETUP ROUTINE =====
// Initializes all hardware, sensors, LoRaWAN stack
void setup() {
  setup_vdd_sensor();

  // Initialize Serial for debug output
  DEBUG_SERIAL.begin(9600);
  delay(100);
  DEBUG_SERIAL.println(F("\n\n====================================="));
  DEBUG_SERIAL.println(F("STM32F103C8 LoRaWAN OTAA Client"));
  DEBUG_SERIAL.println(F("For Helium Network - CAT RID01"));
  DEBUG_SERIAL.println(F("====================================="));

  // ===== I2C BUS INITIALIZATION (PB6=SCL, PB7=SDA) =====
  Wire.setSDA(PB7);
  Wire.setSCL(PB6);
  Wire.begin();
  delay(200);

  // Scan I2C bus for connected devices
  scanI2CDevices();

  // ===== BME280 TEMPERATURE/HUMIDITY SENSOR =====
  // Checks addresses 0x76 (primary) and 0x77 (alternate)
  // Gracefully continues with default values if not found
  bme280_found = false;
  if (checkI2CDevice(0x76)) {
    DEBUG_SERIAL.println(F("[BME280] Found at 0x76"));
    if (bme.begin(0x76)) {
      bme280_found = true;
      DEBUG_SERIAL.println(F("[BME280] Init OK"));
    }
  } else if (checkI2CDevice(0x77)) {
    DEBUG_SERIAL.println(F("[BME280] Found at 0x77"));
    if (bme.begin(0x77)) {
      bme280_found = true;
      DEBUG_SERIAL.println(F("[BME280] Init OK"));
    }
  } else {
    DEBUG_SERIAL.println(F("[BME280] NOT FOUND - Using default values"));
  }

  // ===== OLED DISPLAY SSD1306 (128x64) =====
  // Checks address 0x3C (standard for SSD1306)
  // Gracefully skips if not found
  oled_found = false;
  if (checkI2CDevice(I2C_ADDRESS)) {
    DEBUG_SERIAL.println(F("[OLED] Found at 0x3C"));
#if RST_PIN >= 0
    oled.begin(&Adafruit128x64, I2C_ADDRESS, RST_PIN);
#else
    oled.begin(&Adafruit128x64, I2C_ADDRESS);
#endif
    oled.setFont(Adafruit5x7);
    oled.println("Initializing...");
    oled_found = true;
    DEBUG_SERIAL.println(F("[OLED] Init OK"));
  } else {
    DEBUG_SERIAL.println(F("[OLED] NOT FOUND - Skipping display"));
  }

  // ===== LoRaWAN STACK INITIALIZATION (MCCI LMIC) =====
  // Initialize LMIC stack for OTAA activation
  DEBUG_SERIAL.println(F("[INIT] Starting LMIC initialization..."));
  DEBUG_SERIAL.flush();  // Ensure serial output is flushed
  delay(100);
  
  os_init();
  DEBUG_SERIAL.println(F("[INIT] LMIC os_init() complete"));
  DEBUG_SERIAL.flush();
  delay(100);
  
  // Reset the MAC state - clears any previous session
  DEBUG_SERIAL.println(F("[INIT] Calling LMIC_reset()..."));
  DEBUG_SERIAL.flush();
  LMIC_reset();
  DEBUG_SERIAL.println(F("[INIT] LMIC_reset() complete"));
  DEBUG_SERIAL.flush();
  delay(100);

  // Start OTAA join procedure
  DEBUG_SERIAL.println(F("[INIT] Calling LMIC_startJoining()..."));
  DEBUG_SERIAL.flush();
  LMIC_startJoining();
  DEBUG_SERIAL.println(F("[INIT] LMIC_startJoining() complete"));
  DEBUG_SERIAL.flush();
  delay(100);

  // ===== LoRaWAN CHANNEL CONFIGURATION (AS923 / Helium) =====
  // Helium uses AS923 band (923.2-924.6 MHz in Asia-Pacific)
  // Disable all channels first, then enable channel 0
  DEBUG_SERIAL.println(F("[INIT] Configuring LoRa channels..."));
  DEBUG_SERIAL.flush();
  for (int c = 0; c < 8; ++c) {
    LMIC_disableChannel(c);
  }
  LMIC_enableChannel(0);
  LMIC_setDrTxpow(RATE, 14);  // SF7, 14dBm power
  DEBUG_SERIAL.println(F("[INIT] Channel config complete"));
  DEBUG_SERIAL.flush();
  delay(100);

  // Clock error adjustment for accuracy
#if F_CPU == 8000000UL
  LMIC_setClockError(MAX_CLOCK_ERROR * 1 / 100);
#endif

  // ===== OTAA JOIN STATUS =====
  DEBUG_SERIAL.println(F("\n╔════════════════════════════════════╗"));
  DEBUG_SERIAL.println(F("║     OTAA Join In Progress...        ║"));
  DEBUG_SERIAL.println(F("╚════════════════════════════════════╝"));
  DEBUG_SERIAL.println(F("[INIT] LoRaWAN stack configured"));
  DEBUG_SERIAL.println(F("[INIT] AS923 band - 923.2 MHz"));
  DEBUG_SERIAL.println(F("[INIT] Waiting for Helium network..."));
  DEBUG_SERIAL.println(F("[INIT] Sending join request..."));
  DEBUG_SERIAL.println(F("\nMonitor this terminal for join status:"));
  DEBUG_SERIAL.println(F("  [JOIN] - Join attempt messages"));
  DEBUG_SERIAL.println(F("  [SESSION] - Network credentials"));
  DEBUG_SERIAL.println(F("  [TX] - Data transmission"));
  DEBUG_SERIAL.flush();
  

  // Display join status on OLED if available
  DEBUG_SERIAL.println(F("[INIT] All initialization complete - Ready to join!"));
  DEBUG_SERIAL.flush();
  
  if (oled_found) {
    oled.clear();
    oled.println("LoRaWAN OTAA");
    oled.println("Waiting for JOIN");
  }
  

  lastTxTime = millis();
}

// ===== MAIN LOOP =====
// Non-blocking event processing with periodic transmission and join status

void loop() {
  // Process LMIC events (receive windows, timeouts, etc.)
  os_runloop_once();
  
  // Show join status every 5 seconds if not yet joined
  if (!joined && (millis() - lastStatusTime >= 5000)) {
    lastStatusTime = millis();
    unsigned long elapsedTime = (millis() - joinStartTime) / 1000;
    DEBUG_SERIAL.print(F("[STATUS] Still joining... "));
    DEBUG_SERIAL.print(elapsedTime);
    DEBUG_SERIAL.println(F(" seconds elapsed"));
  }
  
  // Non-blocking transmission interval check
  if (joined && (millis() - lastTxTime >= txInterval * 1000)) {
    do_send(&sendjob);
  }
}

