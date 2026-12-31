// Signet Raspberry Pi 4B Dual-CDC Debug Probe (RP2040 / Pi Pico)
//
// Wiring:
//   Pico GP0 (UART0 TX, Pin 1)  -> Pi 4B Pin 10 (GPIO 15 RXD)
//   Pico GP1 (UART0 RX, Pin 2)  <- Pi 4B Pin 8  (GPIO 14 TXD)
//   Pico GND (Pin 3)            -- Pi 4B Pin 6  (GND)
//   Pico GP2 (Pin 4)            -> 10k resistor -> NPN (2N2222/BC547) base
//                                  (or 2N7000 N-MOSFET gate)
//                                  Collector/Drain -> Pi 4B GLOBAL_EN
//                                  Emitter/Source  -> GND
//
// USB interfaces:
//   CDC 0 (/dev/ttySignetPi4):    115200 8N1 UART bridge (never glitches reset)
//   CDC 1 (/dev/ttySignetPi4Ctl): Line commands: RESET | HOLD | RELEASE | PING

#include <string.h>
#include "pico/stdlib.h"
#include "hardware/uart.h"
#include "hardware/gpio.h"
#include "tusb.h"

#define UART_ID          uart0
#define UART_BAUD        115200
#define UART_TX_PIN      0
#define UART_RX_PIN      1

// Active-HIGH output into NPN/N-MOSFET stage that pulls Pi 4B GLOBAL_EN to GND.
#define RESET_DRIVE_PIN  2
#define RESET_PULSE_MS   250

#ifdef PICO_DEFAULT_LED_PIN
#define LED_PIN          PICO_DEFAULT_LED_PIN
#endif

static bool reset_pulsing = false;
static absolute_time_t reset_release_at;

static char ctl_line[64];
static size_t ctl_len = 0;

static void ctl_reply(const char *s) {
    tud_cdc_n_write_str(1, s);
    tud_cdc_n_write_flush(1);
}

static void handle_ctl_command(void) {
    ctl_line[ctl_len] = '\0';
    if (strcmp(ctl_line, "RESET") == 0 || strcmp(ctl_line, "reset") == 0) {
        gpio_put(RESET_DRIVE_PIN, 1);
#ifdef LED_PIN
        gpio_put(LED_PIN, 0);
#endif
        reset_pulsing = true;
        reset_release_at = make_timeout_time_ms(RESET_PULSE_MS);
        ctl_reply("OK RESET\r\n");
    } else if (strcmp(ctl_line, "HOLD") == 0 || strcmp(ctl_line, "hold") == 0) {
        reset_pulsing = false;
        gpio_put(RESET_DRIVE_PIN, 1);
#ifdef LED_PIN
        gpio_put(LED_PIN, 0);
#endif
        ctl_reply("OK HOLD\r\n");
    } else if (strcmp(ctl_line, "RELEASE") == 0 || strcmp(ctl_line, "release") == 0) {
        reset_pulsing = false;
        gpio_put(RESET_DRIVE_PIN, 0);
#ifdef LED_PIN
        gpio_put(LED_PIN, 1);
#endif
        ctl_reply("OK RELEASE\r\n");
    } else if (strcmp(ctl_line, "PING") == 0 || strcmp(ctl_line, "ping") == 0) {
        ctl_reply("PONG signet-pico-probe\r\n");
    } else if (ctl_len > 0) {
        ctl_reply("ERR UNKNOWN (use RESET|HOLD|RELEASE|PING)\r\n");
    }
    ctl_len = 0;
}

static void uart_bridge_task(void) {
    // Host (CDC 0) -> Pi 4B UART0 TX
    if (tud_cdc_n_available(0)) {
        uint8_t buf[64];
        uint32_t n = tud_cdc_n_read(0, buf, sizeof(buf));
        for (uint32_t i = 0; i < n; i++) {
            uart_putc_raw(UART_ID, (char) buf[i]);
        }
    }

    // Pi 4B UART0 RX -> Host (CDC 0)
    uint8_t rx_buf[64];
    uint32_t rx_n = 0;
    while (uart_is_readable(UART_ID) && rx_n < sizeof(rx_buf)) {
        rx_buf[rx_n++] = (uint8_t) uart_getc(UART_ID);
    }
    if (rx_n > 0) {
        tud_cdc_n_write(0, rx_buf, rx_n);
        tud_cdc_n_write_flush(0);
    }
}

static void ctl_task(void) {
    if (reset_pulsing && time_reached(reset_release_at)) {
        gpio_put(RESET_DRIVE_PIN, 0);
#ifdef LED_PIN
        gpio_put(LED_PIN, 1);
#endif
        reset_pulsing = false;
    }

    while (tud_cdc_n_available(1)) {
        char c = (char) tud_cdc_n_read_char(1);
        if (c == '\r' || c == '\n') {
            if (ctl_len > 0) {
                handle_ctl_command();
            }
        } else if (ctl_len + 1 < sizeof(ctl_line)) {
            ctl_line[ctl_len++] = c;
        }
    }
}

int main(void) {
    // Safe default: transistor OFF -> GLOBAL_EN released (Pi 4B runs normally)
    gpio_init(RESET_DRIVE_PIN);
    gpio_set_dir(RESET_DRIVE_PIN, GPIO_OUT);
    gpio_put(RESET_DRIVE_PIN, 0);

#ifdef LED_PIN
    gpio_init(LED_PIN);
    gpio_set_dir(LED_PIN, GPIO_OUT);
    gpio_put(LED_PIN, 1);
#endif

    uart_init(UART_ID, UART_BAUD);
    uart_set_format(UART_ID, 8, 1, UART_PARITY_NONE);
    uart_set_fifo_enabled(UART_ID, true);
    gpio_set_function(UART_TX_PIN, GPIO_FUNC_UART);
    gpio_set_function(UART_RX_PIN, GPIO_FUNC_UART);

    tusb_init();

    while (true) {
        tud_task();
        uart_bridge_task();
        ctl_task();
    }
}
