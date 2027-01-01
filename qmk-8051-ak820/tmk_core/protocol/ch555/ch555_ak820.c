/* SPDX-License-Identifier: GPL-2.0-or-later
 * QMK host glue for the AK820 three-IN-endpoint transport.
 */
#include "ak820_bytes.h"
#include "report.h"
#include "host.h"
#include "host_driver.h"
#include "keyboard.h"
#include "action.h"
#include "action_util.h"
#include "usb_device.h"
#include "usb_ak820.h"
#include "usb_device_state.h"
#include "keycode_config.h"
#include "raw_hid.h"
#include "timer.h"
#include "ak820_board.h"
#include "ak820_nvm.h"
#ifdef RGB_MATRIX_ENABLE
#    include "rgb_matrix.h"
#    include "vialrgb.h"
#endif

volatile uint8_t keyboard_idle;
volatile uint8_t keyboard_protocol = 1;

/* Keep the desired state for each wire format apart from the USB
 * FIFO and the accepted GET_REPORT snapshot. Only main uses these slots. */
static uint8_t last_keyboard_report[KEYBOARD_REPORT_SIZE];
#ifdef NKRO_ENABLE
static uint8_t last_nkro_report[sizeof(struct nkro_report)];
#endif
static uint8_t last_system_report[sizeof(report_extra_t)];
static uint8_t last_consumer_report[sizeof(report_extra_t)];
static uint16_t last_keyboard_time;
enum { PENDING_KEYBOARD = 1, PENDING_NKRO = 2, PENDING_SYSTEM = 4, PENDING_CONSUMER = 8,
       PENDING_SHARED = PENDING_NKRO | PENDING_SYSTEM | PENDING_CONSUMER };
static __data uint8_t pending_reports;
static __bit clearing_keyboard;
#ifdef AK820_COMPACT_DYNAMIC_MACRO
bool ak820_keyboard_report_pending(void) { return (pending_reports & (PENDING_KEYBOARD | PENDING_NKRO)) || ak820_usb_keyboard_blocked(); }
#endif

static uint8_t keyboard_leds(void) {
    return KB_USB_SetReport;
}

/* An initial send has a single bit and a new report. A retry selects
 * one pending state in keyboard, system, consumer order. */
static void publish(uint8_t mask, const uint8_t __xdata *source, uint8_t mode) {
    uint8_t endpoint = SHARED_IN_EPNUM;
    uint8_t length = sizeof(report_extra_t);
    uint8_t __xdata *slot;
    uint8_t bit = mask & (uint8_t)-mask;
    if (bit == PENDING_KEYBOARD) {
        slot = last_keyboard_report;
        endpoint = KEYBOARD_IN_EPNUM;
        length = sizeof(last_keyboard_report);
#ifdef NKRO_ENABLE
    } else if (bit == PENDING_NKRO) {
        slot = last_nkro_report;
        length = sizeof(last_nkro_report);
#endif
    } else {
        slot = bit == PENDING_SYSTEM ? last_system_report : last_consumer_report;
    }
    if (source) {
        ak820_copy_bytes(slot, source, length);
        pending_reports |= bit;
        if (clearing_keyboard || (pending_reports & PENDING_SHARED & (bit - 1))) return;
    }
    if (ak820_usb_send(endpoint, slot, length, mode)) {
        pending_reports &= (uint8_t)~bit;
        if (bit == PENDING_KEYBOARD) last_keyboard_time = timer_read();
    }
}

static void enqueue(uint8_t bit, const void __xdata *report) {
    uint8_t previous = pending_reports & (bit == PENDING_KEYBOARD ? PENDING_KEYBOARD : PENDING_SHARED);
    /* One state can wait behind a busy FIFO without blocking the main loop.
     * Give it the bounded send window before a second change replaces it. */
    if (previous && !clearing_keyboard && !(USB_SleepStatus & 2)) publish(previous, NULL, AK820_USB_WAIT);
    publish(bit, report, AK820_USB_QUEUE);
}

static void send_keyboard(report_keyboard_t *report) {
    uint8_t bit = PENDING_KEYBOARD;
    if (clearing_keyboard) return;
#ifdef NKRO_ENABLE
    if (keyboard_protocol && keymap_config.nkro) bit = PENDING_NKRO;
#endif
    enqueue(bit, (const void __xdata *)report);
}

ak820_predicate_t ak820_usb_try_send(uint8_t endpoint, const uint8_t __xdata *report, uint8_t length) {
    if (endpoint == SHARED_IN_EPNUM && (pending_reports & PENDING_SHARED)) return false;
    return ak820_usb_send(endpoint, report, length, AK820_USB_RETRY);
}

static void send_mouse(report_mouse_t *report) {
#ifdef MOUSE_ENABLE
    ak820_usb_try_send(MOUSE_IN_EPNUM, (const uint8_t __xdata *)report, sizeof(report_mouse_t));
#else
    (void)report;
#endif
}

static void send_extra(report_extra_t *report) {
#ifdef EXTRAKEY_ENABLE
    const report_extra_t __xdata *extra = (const report_extra_t __xdata *)report;
    enqueue(extra->report_id == REPORT_ID_SYSTEM ? PENDING_SYSTEM : PENDING_CONSUMER, extra);
#else
    (void)report;
#endif
}

/* This port has one transport. Direct entry points keep report dispatch out of
 * mutable RAM callback tables; the generic driver still marks initialization. */
uint8_t ak820_host_keyboard_leds(void) { return keyboard_leds(); }
void ak820_host_send_keyboard(report_keyboard_t *report) { send_keyboard(report); }
void ak820_host_send_mouse(report_mouse_t *report) { send_mouse(report); }
void ak820_host_send_extra(report_extra_t *report) { send_extra(report); }

#if defined(__SDCC_mcs51) && defined(AK820_BOARD)
/* In this main image host.c tests only the address. It uses direct
 * calls and no consumer of host_get_driver is linked. Keep the type
 * and addressable object for initialization and the offline fixtures. */
host_driver_t ch555_usb_stack_driver;
#else
host_driver_t ch555_usb_stack_driver = {keyboard_leds, send_keyboard, send_mouse, send_extra};
#endif

void raw_hid_send(uint8_t *data, uint8_t length) {
    ak820_usb_raw_send(data, length);
}

void protocol_setup(void) {
    ak820_clock_init();
    usb_device_state_init();
}

void protocol_pre_init(void) {
    ak820_boot_stage = 1;
    /* VIA may reset many individual EEPROM bytes during keyboard_init. */
    ak820_nvm_begin();
    USB_Device_Init();
}

void protocol_post_init(void) {
    ak820_nvm_end();
    host_set_driver(&ch555_usb_stack_driver);
    ak820_boot_stage = 2;
}

void protocol_pre_task(void) {
    /* User hooks and report generation must stay out of the USB interrupt. */
    enum usb_device_state next = (USB_SleepStatus & 2) ? USB_DEVICE_STATE_SUSPEND :
        (D0UsbConfig ? USB_DEVICE_STATE_CONFIGURED : USB_DEVICE_STATE_INIT);
    if (next != usb_device_state) {
        if (next == USB_DEVICE_STATE_SUSPEND) usb_device_state_set_suspend(D0UsbConfig != 0, D0UsbConfig);
        else if (usb_device_state == USB_DEVICE_STATE_SUSPEND) usb_device_state_set_resume(D0UsbConfig != 0, D0UsbConfig);
        else usb_device_state_set_configuration(D0UsbConfig != 0, D0UsbConfig);
#if defined(RGB_MATRIX_ENABLE) && (defined(RGB_MATRIX_SLEEP) || defined(RGB_DISABLE_WHEN_USB_SUSPENDED))
        // Generic USB state hooks do not run the compact RGB sleep handler.
        // Keep LED clearing and resume work in the main loop, outside the ISR.
        rgb_matrix_set_suspend_state(next == USB_DEVICE_STATE_SUSPEND);
#endif
    }
    if (ak820_usb_take_keyboard_reset()) {
#if defined(RGB_MATRIX_ENABLE) && !defined(VIALRGB_NO_DIRECT)
        ak820_direct_cancel();
#endif
        /* SET_PROTOCOL can change the active endpoint before this task.
         * Replace pending state with releases on both formats. Keep pending
         * system/consumer bits until clear_keyboard has cleared their usages. */
        AK820_ZERO_OBJECT(last_keyboard_report);
        /* clear_keyboard may emit a release or suppress it as unchanged.
         * Queue one explicit release per format and skip duplicate sends. */
        pending_reports |= PENDING_KEYBOARD;
#ifdef NKRO_ENABLE
        AK820_ZERO_OBJECT(last_nkro_report);
        last_nkro_report[0] = REPORT_ID_NKRO;
        if (keymap_config.nkro) pending_reports |= PENDING_NKRO;
#endif
        last_keyboard_time = timer_read();
        clearing_keyboard = 1;
        clear_keyboard();
        clearing_keyboard = 0;
    }
}

void protocol_post_task(void) {
    ak820_boot_stage = 3;
    ++ak820_main_heartbeat;
    /* A packet arriving after this hint waits for the next pass. The
     * handler rechecks state and configuration with interrupts masked. */
    if (raw_state == RAW_READY) ak820_usb_raw_task();
#ifdef AK820_COMPACT_KEY_OVERRIDE
    /* A failed save can revoke a held override without a key event.
     * Refresh the projection outside the NVM call chain before retries. */
    if (ak820_override_report_due) {
        ak820_override_report_due = false;
        send_keyboard_report();
    }
#endif
    /* Avoid masking interrupts for a retry while the FIFO is busy.
     * The final send rechecks ownership with interrupts disabled. */
    if ((pending_reports & PENDING_SHARED) && (D0_EP2RES & MASK_UEP_X_RES) == UEP_X_RES_NAK)
        publish(pending_reports & PENDING_SHARED, NULL, AK820_USB_RETRY);
    /* HID idle uses four-ms units for the boot-compatible report. */
    if (((pending_reports & PENDING_KEYBOARD) ||
         (keyboard_idle && (!keyboard_protocol || !keymap_config.nkro) &&
          timer_elapsed(last_keyboard_time) >= (uint16_t)keyboard_idle * 4u)) &&
        (D0_EP1RES & MASK_UEP_X_RES) == UEP_X_RES_NAK)
        publish(PENDING_KEYBOARD, NULL, AK820_USB_RETRY);
    /* LED output state is maintained by SET_REPORT; active-layer state
     * includes held, toggled, momentary and default layers. The indicators
     * are forced dark until USB is configured and awake. */
    ak820_update_indicators();
}
