#include <Arduino.h>
#include "driver/gpio.h"
#include "driver/uart.h"
#include "esp_timer.h"

// Waveshare ESP32-S3-RELAY-1CH, from OpenHVAC-NIBE/NibeSniffer.
constexpr uart_port_t BUS = UART_NUM_1;
constexpr int BUS_RX = 18, BUS_TX = 17;
constexpr gpio_num_t ENABLE = GPIO_NUM_21;

QueueHandle_t events;
uint8_t frame[256];
size_t used = 0;
bool damaged = false;
bool active = false;
int baud = 9600;
char mode[4] = "8N1";
char command[96];
size_t commandSize = 0;
bool commandOverflow = false;
int64_t lastTransmit = -1000000;
int64_t lastActivity = -1000000;
int64_t readSession = 0;
uint32_t receivedBytes = 0, uartErrors = 0, sentFrames = 0;
static constexpr char VERSION[] = "OpenHVAC-RTU-20261215.4";

// Observe logic on the MCU pads without changing the RS485 drive signals.
volatile uint32_t txEdges = 0, rxEdges = 0;
void IRAM_ATTR onTx(void*) { txEdges = txEdges + 1; }
void IRAM_ATTR onRx(void*) { rxEdges = rxEdges + 1; }

void configure(int rate, const char* format) {
  gpio_set_level(ENABLE, 0);
  uart_config_t config{};
  config.baud_rate = rate;
  config.data_bits = UART_DATA_8_BITS;
  config.parity = format[1] == 'E' ? UART_PARITY_EVEN :
                  format[1] == 'O' ? UART_PARITY_ODD : UART_PARITY_DISABLE;
  config.stop_bits = format[2] == '2' ? UART_STOP_BITS_2 : UART_STOP_BITS_1;
  config.flow_ctrl = UART_HW_FLOWCTRL_DISABLE;
  config.source_clk = UART_SCLK_DEFAULT;
  ESP_ERROR_CHECK(uart_param_config(BUS, &config));
  ESP_ERROR_CHECK(uart_set_pin(BUS, active ? BUS_TX : UART_PIN_NO_CHANGE, BUS_RX,
                               UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));
  ESP_ERROR_CHECK(gpio_input_enable(gpio_num_t(BUS_RX)));
  ESP_ERROR_CHECK(gpio_set_intr_type(gpio_num_t(BUS_RX), GPIO_INTR_ANYEDGE));
  ESP_ERROR_CHECK(gpio_isr_handler_add(gpio_num_t(BUS_RX), onRx, nullptr));
  if (active) {
    ESP_ERROR_CHECK(gpio_input_enable(gpio_num_t(BUS_TX)));
    ESP_ERROR_CHECK(gpio_set_intr_type(gpio_num_t(BUS_TX), GPIO_INTR_ANYEDGE));
    ESP_ERROR_CHECK(gpio_isr_handler_add(gpio_num_t(BUS_TX), onTx, nullptr));
  } else {
    gpio_isr_handler_remove(gpio_num_t(BUS_TX));
  }
  // Separate legal RTU frames before the next start bit arrives.
  const int bits = strcmp(format, "8N1") == 0 ? 10 : 11;
  ESP_ERROR_CHECK(uart_set_rx_timeout(BUS, rate <= 19200 ? 3 :
                                      (1750 * rate) / (bits * 1000000)));
  ESP_ERROR_CHECK(uart_flush_input(BUS));
  xQueueReset(events);
  used = 0;
  damaged = false;
  baud = rate;
  memcpy(mode, format, sizeof mode);
  Serial.printf("CONFIG %d %s %s\n", baud, mode, active ? "READ" : "PASSIVE");
}

void receive() {
  uart_event_t event;
  while (xQueueReceive(events, &event, 0) == pdTRUE) {
    lastActivity = esp_timer_get_time();
    if (event.type == UART_DATA) {
      receivedBytes += event.size;
      size_t remaining = event.size;
      while (remaining) {
        uint8_t bytes[128];
        int n = uart_read_bytes(BUS, bytes, min(remaining, sizeof bytes), 0);
        if (n <= 0) { damaged = true; break; }
        remaining -= n;
        size_t kept = min(size_t(n), sizeof frame - used);
        memcpy(frame + used, bytes, kept);
        used += kept;
        damaged |= kept != size_t(n);
      }
      if (event.timeout_flag && (used || damaged)) {
        Serial.printf("RX %lld %d %s %s ", esp_timer_get_time(), baud, mode,
                      damaged ? "DAMAGED" : "OK");
        for (size_t i = 0; i < used; ++i) Serial.printf("%02X", frame[i]);
        Serial.println();
        used = 0;
        damaged = false;
      }
    } else {
      damaged = true;
      ++uartErrors;
      Serial.printf("UART_ERROR %lld %d\n", esp_timer_get_time(), event.type);
      if (event.type == UART_FIFO_OVF || event.type == UART_BUFFER_FULL) {
        uart_flush_input(BUS);
        xQueueReset(events);
      }
    }
  }
}

uint16_t crc16(const uint8_t* bytes, size_t count) {
  uint16_t crc = 0xFFFF;
  while (count--) {
    crc ^= *bytes++;
    for (int bit = 0; bit < 8; ++bit)
      crc = (crc >> 1) ^ ((crc & 1) ? 0xA001 : 0);
  }
  return crc;
}

// Hardware UART loopback. Keep the line driver disabled throughout.
void localTest() {
  if (active) { Serial.println("REJECT"); return; }
  gpio_set_level(ENABLE, 0);
  uint8_t expected[] = {0x01,0x03,0x00,0x00,0x00,0x01,0x84,0x0A};
  uint8_t got[sizeof(expected)] = {};
  uart_flush_input(BUS);
  xQueueReset(events);
  ESP_ERROR_CHECK(uart_set_loop_back(BUS, true));
  int sent = uart_write_bytes(BUS, expected, sizeof(expected));
  esp_err_t tx = uart_wait_tx_done(BUS, pdMS_TO_TICKS(100));
  int n = uart_read_bytes(BUS, got, sizeof(got), pdMS_TO_TICKS(100));
  ESP_ERROR_CHECK(uart_set_loop_back(BUS, false));
  uart_flush_input(BUS);
  xQueueReset(events);
  bool ok = sent == sizeof(expected) && tx == ESP_OK && n == sizeof(got)
         && !memcmp(got, expected, sizeof(expected)) && crc16(got, sizeof(got)) == 0;
  Serial.printf("SELFTEST %s loopback_bytes=%d RS485_TX_DISABLED\n", ok ? "OK" : "FAIL", n);
}

void handleCommand() {
  if (!strcmp(command,"STATUS")) {
    Serial.printf("STATUS %s %d %s %s RX_LEVEL=%d BYTES=%lu ERRORS=%lu SENT=%lu RX_EDGES=%lu\n",
                  VERSION, baud, mode, active ? "READ" : "PASSIVE",
                  gpio_get_level(gpio_num_t(BUS_RX)), (unsigned long)receivedBytes,
                  (unsigned long)uartErrors, (unsigned long)sentFrames, (unsigned long)rxEdges);
    return;
  }
  if (!strcmp(command,"SELFTEST")) { localTest(); return; }
  int rate, id, fc, address, count;
  char format[4], extra;
  if (sscanf(command, "CONFIG %d %3s %c", &rate, format, &extra) == 2 &&
      (rate == 4800 || rate == 9600 || rate == 19200 || rate == 38400 ||
       rate == 57600 || rate == 115200) &&
      (!strcmp(format, "8N1") || !strcmp(format, "8E1") ||
       !strcmp(format, "8O1") || !strcmp(format, "8N2"))) {
    configure(rate, format);
    return;
  }
  if (!strcmp(command, "ENABLE_READ")) {
    active = true;
    readSession = esp_timer_get_time();
    configure(baud, mode);
    return;
  }
  if (!strcmp(command, "PASSIVE")) {
    active = false;
    pinMode(BUS_TX, INPUT);
    configure(baud, mode);
    return;
  }
  // WRITE <id> <address> <hex words>: FC16, 1..4 registers, e.g. WRITE 1 719 00000019
  char hex[17];
  uint8_t request[17];
  size_t len = 0;
  bool write = sscanf(command, "WRITE %d %d %16s %c", &id, &address, hex, &extra) == 3;
  if (write) {
    size_t digits = strlen(hex);
    count = digits / 4;
    bool ok = active && digits % 4 == 0 && count >= 1 && count <= 4 &&
              id >= 1 && id <= 247 && address >= 0 && address + count <= 65536 &&
              esp_timer_get_time() - lastTransmit >= 500000;
    for (size_t i = 0; ok && i < digits; ++i) ok = isxdigit((unsigned char)hex[i]);
    if (!ok) {
      Serial.println("REJECT");
      return;
    }
    request[0] = uint8_t(id);
    request[1] = 16;
    request[2] = uint8_t(address >> 8);
    request[3] = uint8_t(address);
    request[4] = 0;
    request[5] = uint8_t(count);
    request[6] = uint8_t(2 * count);
    len = 7;
    for (int i = 0; i < 2 * count; ++i) {
      char pair[3] = {hex[2 * i], hex[2 * i + 1], 0};
      request[len++] = uint8_t(strtoul(pair, nullptr, 16));
    }
  } else {
    if (!active || sscanf(command, "READ %d %d %d %d %c", &id, &fc, &address, &count, &extra) != 4 ||
        id < 1 || id > 247 || address < 0 || address > 65535 ||
        count < 1 || count > 120 || address + count > 65536 ||
        !((fc >= 1 && fc <= 4) || (fc == 43 && address <= 255 && count == 1)) ||
        esp_timer_get_time() - lastTransmit < 500000) {
      Serial.println("REJECT");
      return;
    }
    request[0] = uint8_t(id);
    request[1] = uint8_t(fc);
    request[2] = uint8_t(address >> 8);
    request[3] = uint8_t(address);
    request[4] = uint8_t(count >> 8);
    request[5] = uint8_t(count);
    len = 6;
    if (fc == 43) {
      request[2] = 14;
      request[3] = 1;
      request[4] = uint8_t(address);
      len = 5;
    }
  }
  uint16_t crc = crc16(request, len);
  request[len++] = uint8_t(crc);
  request[len++] = uint8_t(crc >> 8);
  size_t pending = 0;
  if (uart_get_buffered_data_len(BUS, &pending) != ESP_OK || pending || used || damaged ||
      uxQueueMessagesWaiting(events) || !gpio_get_level(gpio_num_t(BUS_RX)) ||
      esp_timer_get_time() - lastActivity < 100000) {
    Serial.println("BUS_BUSY");
    return;
  }
  Serial.printf("TX %lld %d %s ", esp_timer_get_time(), baud, mode);
  for (size_t i = 0; i < len; ++i) Serial.printf("%02X", request[i]);
  Serial.println();
  uint32_t beforeTx = txEdges;
  gpio_set_level(ENABLE, 1);
  delayMicroseconds(100);
  int deHigh = gpio_get_level(ENABLE);
  int accepted = uart_write_bytes(BUS, request, len);
  esp_err_t result = uart_wait_tx_done(BUS, pdMS_TO_TICKS(100));
  gpio_set_level(ENABLE, 0);
  lastTransmit = esp_timer_get_time();
  delayMicroseconds(5);
  int deLow = gpio_get_level(ENABLE);
  uint32_t actual = txEdges - beforeTx;
  int expectedEdges = 0;
  if (!strcmp(mode, "8N1") || !strcmp(mode, "8N2")) {
    for (size_t j=0; j<len; ++j) {
      int prev=0;
      expectedEdges++;
      for (int bit=0; bit<8; ++bit) {
        int now = (request[j]>>bit)&1;
        expectedEdges += now != prev;
        prev = now;
      }
      expectedEdges += !prev;
    }
  }
  Serial.printf("PADS DE=%d,%d TX_EDGES=%lu EXPECTED_8N=%d RX_EDGES=%lu\n",
                deHigh, deLow, (unsigned long)actual, expectedEdges, (unsigned long)rxEdges);
  readSession = lastTransmit;
  if (result != ESP_OK || accepted != len) Serial.println("TX_ERROR");
  else {
    ++sentFrames;
    Serial.printf("TX_DONE %lld %d\n", lastTransmit, accepted);
  }
}

void setup() {
  gpio_set_level(ENABLE, 0);
  gpio_set_direction(ENABLE, GPIO_MODE_INPUT_OUTPUT);
  esp_err_t irq = gpio_install_isr_service(0);
  if (irq != ESP_OK && irq != ESP_ERR_INVALID_STATE) ESP_ERROR_CHECK(irq);
  pinMode(BUS_TX, INPUT);
  Serial.begin(115200);
  ESP_ERROR_CHECK(uart_driver_install(BUS, 4096, 0, 64, &events, 0));
  uart_set_always_rx_timeout(BUS, true);
  configure(9600, "8N1");
}

void loop() {
  receive();
  if (active && esp_timer_get_time() - readSession > 30000000) {
    active = false;
    pinMode(BUS_TX, INPUT);
    configure(baud, mode);
  }
  while (Serial.available()) {
    int c = Serial.read();
    if (c == '\n') {
      command[commandSize] = 0;
      if (!commandOverflow) handleCommand();
      commandSize = 0;
      commandOverflow = false;
    } else if (commandSize + 1 < sizeof command) {
      command[commandSize++] = c;
    } else {
      commandOverflow = true;
    }
  }
  delay(1);
}
