/* SPDX-License-Identifier: GPL-2.0-or-later
 * Production USB + verbatim backend/host bodies; hardware/timer/QMK hooks are
 * fixtures. The linked CPU runner separately checks the actual SDCC ABI. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "ak820_usb_test_shim.h"
#include "keyboards/ajazz/ak820/ak820_bytes.h"
#include "host_driver.h"
#include "usb_device_state.h"

volatile uint8_t test_mmio[0x2300];
uint8_t test_rom[0x10000];
volatile uint8_t EA = 1, IE_USB;
bool vial_unlocked, vial_unlock_in_progress;
uint8_t ak820_flash_diagnostic[6];
enum usb_device_state usb_device_state;
struct { bool nkro; } keymap_config;
static const host_driver_t *driver;
static uint16_t last_system_usage, last_consumer_usage, test_clock;
static unsigned waits_us, waits_ms;
static unsigned complete_on_poll;
static uint8_t busy_endpoint, busy_usage;
static unsigned busy_index;
static void complete(uint8_t endpoint);

uint16_t timer_read(void) { return test_clock; }
uint16_t timer_elapsed(uint16_t start) { return test_clock - start; }
void wait_us(uint16_t value) {
    assert(value == 40);
    ++waits_us;
    if (complete_on_poll) {
        assert(EA && test_mmio[busy_index] == busy_usage);
        if (waits_us == complete_on_poll) complete(busy_endpoint);
    }
}
void wait_ms(uint16_t value) { (void)value; ++waits_ms; }
void host_set_driver(const host_driver_t *value) { driver = value; }
void ak820_clock_init(void) {}
void ak820_update_indicators(void) {}
void usb_device_state_init(void) { usb_device_state = USB_DEVICE_STATE_INIT; }
void usb_device_state_set_configuration(bool configured, uint8_t number) {
    (void)number; usb_device_state = configured ? USB_DEVICE_STATE_CONFIGURED : USB_DEVICE_STATE_INIT;
}
void usb_device_state_set_suspend(bool configured, uint8_t number) {
    (void)configured; (void)number; usb_device_state = USB_DEVICE_STATE_SUSPEND;
}
void usb_device_state_set_resume(bool configured, uint8_t number) {
    usb_device_state_set_configuration(configured, number);
}
bool ak820_nvm_ok(void) { return true; }
void ak820_nvm_begin(void) {}
void ak820_nvm_flush(void) {}
void ak820_nvm_end(void) {}
void ak820_nvm_diagnostic(uint8_t *out) { memset(out, 0, 7); }
void raw_hid_receive(uint8_t *data, uint8_t length) { (void)data; (void)length; }
void test_ack_transfer(void) { USB_IF &= (uint8_t)~bUX_IF_D0_TRANS; }
void test_ack_all(void) { USB_IF = 0; }
uint8_t test_read_code(uint16_t address) { return test_rom[address]; }
void clear_keyboard(void);
uint16_t host_last_system_usage(void);
uint16_t host_last_consumer_usage(void);

#include "usb_ak820.c"
#include "backend.inc"
#include "host-extra.inc"

void clear_keyboard(void) {
    report_keyboard_t report;
    memset(&report, 0, sizeof(report));
    send_keyboard(&report);
    host_system_send(0);
    host_consumer_send(0);
}

static void initialize(void) {
    memset((void *)test_mmio, 0, sizeof(test_mmio));
    memset(&last_keyboard_report, 0, sizeof(last_keyboard_report));
    pending_reports = last_keyboard_time = test_clock = 0;
    last_system_usage = last_consumer_usage = 0;
    keymap_config.nkro = false;
    EA = 1;
    USB_Device_Init();
    USB_EnumStatus = D0UsbConfig = 1;
    driver = &ch555_usb_stack_driver;
    complete_on_poll = waits_us = waits_ms = 0;
}

static void complete(uint8_t endpoint) {
    EP_RESPONSE(endpoint) = bUEP_X_AUTO_TOG | UEP_X_RES_NAK;
}

static void assert_no_wait_post(void) {
    waits_us = waits_ms = 0;
    protocol_post_task();
    assert(!waits_us && !waits_ms);
}

static void change(uint8_t kind, uint8_t usage) {
    if (kind == PENDING_SYSTEM) host_system_send(usage);
    else if (kind == PENDING_CONSUMER) host_consumer_send(usage);
    else {
        report_keyboard_t report = {0};
        if (keymap_config.nkro) report.nkro.report_id = REPORT_ID_NKRO;
        report.raw[2] = usage;
        send_keyboard(&report);
    }
}

/* Complete the previous IN at each possible poll, or immediately after
 * timeout. Each in-budget completion must deliver the release first. */
static void release_at_poll_boundary(void) {
    static const struct {
        uint8_t kind, endpoint, report_id, length, first, second;
    } cases[] = {
        {PENDING_KEYBOARD, 1, 0, 8, 4, 8},
        {PENDING_NKRO, 2, REPORT_ID_NKRO, 32, 4, 8},
        {PENDING_SYSTEM, 2, REPORT_ID_SYSTEM, 3, 0x81, 0x82},
        {PENDING_CONSUMER, 2, REPORT_ID_CONSUMER, 3, 0xe9, 0xea},
    };
    unsigned checks = 0;
    for (unsigned i = 0; i < sizeof(cases) / sizeof(*cases); ++i) {
        uint8_t ep = cases[i].endpoint;
        uint8_t kind = cases[i].kind;
        busy_endpoint = ep;
        busy_index = 0x1000 + 64 * ep + (cases[i].length == 3 ? 1 : 2);
        busy_usage = cases[i].first;
        for (unsigned poll = 1; poll <= 251; ++poll) {
            initialize();
            keymap_config.nkro = kind == PENDING_NKRO;
            change(kind, busy_usage);
            assert(!pending_reports && !waits_us && test_mmio[busy_index] == busy_usage);
            change(kind, 0);
            assert(pending_reports == kind && !waits_us && !waits_ms);
            assert_no_wait_post();
            complete_on_poll = poll;
            change(kind, cases[i].second);
            assert(pending_reports == kind && EA);
            if (poll <= 250) {
                assert(waits_us == poll && !test_mmio[busy_index]);
            } else {
                /* No completion. The previous IN is still owned by USB.
                 * As before, only the latest state survives a timeout. */
                assert(waits_us == 250 && test_mmio[busy_index] == busy_usage);
            }
            complete(ep);
            assert_no_wait_post();
            assert(!pending_reports && EA && test_mmio[busy_index] == cases[i].second);
            assert((EP_RESPONSE(ep) & MASK_UEP_X_RES) == UEP_X_RES_ACK);
            assert(EP_LENGTH(ep) == cases[i].length);
            if (ep == 2) assert(test_mmio[0x1080] == cases[i].report_id);
            ++checks;
        }
    }
    printf("release timing: %u IN completion cases PASS\n", checks);
}

static void keyboard_latest(void) {
    report_keyboard_t report;
    initialize();
    memset(&report, 0, sizeof(report));
    report.raw[2] = 4;
    send_keyboard(&report);
    assert(!pending_reports && input_snapshot[2] == 4);
    report.raw[2] = 0;
    send_keyboard(&report);
    assert(!waits_us && (pending_reports & PENDING_KEYBOARD));
    assert(last_keyboard_report[2] == 0 && input_snapshot[2] == 4);
    for (unsigned i = 0; i < 10; ++i) assert_no_wait_post();
    report.raw[2] = 5;
    send_keyboard(&report);
    assert(waits_us == 250 && (pending_reports & PENDING_KEYBOARD));
    complete(1);
    assert_no_wait_post();
    assert(!pending_reports && input_snapshot[2] == 5 && test_mmio[0x1042] == 5);
}

static void mode_change_while_busy(void) {
    report_keyboard_t boot = {0}, nkro = {0};
    initialize();
    boot.raw[2] = 4;
    send_keyboard(&boot);
    boot.raw[2] = 0;
    send_keyboard(&boot);
    keymap_config.nkro = true;
    nkro.nkro.report_id = REPORT_ID_NKRO;
    nkro.nkro.bits[sizeof(nkro.nkro.bits) - 1] = 0x80;
    send_keyboard(&nkro);
    assert(test_mmio[0x1080] == REPORT_ID_NKRO && test_mmio[0x109f] == 0x80);
    nkro.nkro.bits[sizeof(nkro.nkro.bits) - 1] = 0;
    send_keyboard(&nkro);
    assert(pending_reports == (PENDING_KEYBOARD | PENDING_NKRO));
    keymap_config.nkro = false;
    complete(1);
    assert_no_wait_post();
    assert(pending_reports == PENDING_NKRO && test_mmio[0x109f] == 0x80);
    assert(!test_mmio[0x1040] && !test_mmio[0x1042]);
    complete(2);
    assert_no_wait_post();
    assert(!pending_reports && test_mmio[0x1080] == REPORT_ID_NKRO && !test_mmio[0x109f]);
}

static void independent_shared(void) {
    initialize();
    host_system_send(0x81);
    host_consumer_send(0xE9);
    host_system_send(0);
    host_consumer_send(0);
    assert(pending_reports == (PENDING_SYSTEM | PENDING_CONSUMER));
    assert_no_wait_post();
    complete(2);
    assert_no_wait_post();
    assert(test_mmio[0x1080] == REPORT_ID_SYSTEM && test_mmio[0x1081] == 0);
    assert(pending_reports == PENDING_CONSUMER);
    complete(2);
    assert_no_wait_post();
    assert(test_mmio[0x1080] == REPORT_ID_CONSUMER && test_mmio[0x1081] == 0);
    assert(!pending_reports);
}

static void pending_nkro_precedes_shared_reports(void) {
    for (unsigned extra = 0; extra <= 1; ++extra) {
        report_keyboard_t nkro = {0};
        report_extra_t consumer = {.report_id = REPORT_ID_CONSUMER, .usage = 0xe9};
        initialize();
        keymap_config.nkro = true;
        nkro.nkro.report_id = REPORT_ID_NKRO;
        nkro.nkro.mods = 1;
        send_keyboard(&nkro);
        nkro.nkro.mods = 0;
        send_keyboard(&nkro);
        assert(pending_reports == PENDING_NKRO && !waits_us && test_mmio[0x1081] == 1);
        complete(2);
        if (extra) {
            host_consumer_send(consumer.usage);
            assert(pending_reports == PENDING_CONSUMER);
        } else {
            assert(!ak820_usb_try_send(2, (const uint8_t *)&consumer, sizeof(consumer)));
            assert_no_wait_post();
            assert(!pending_reports);
        }
        assert(test_mmio[0x1080] == REPORT_ID_NKRO && !test_mmio[0x1081]);
        complete(2);
        if (extra) assert_no_wait_post();
        else assert(ak820_usb_try_send(2, (const uint8_t *)&consumer, sizeof(consumer)));
        assert(!pending_reports && test_mmio[0x1080] == REPORT_ID_CONSUMER && test_mmio[0x1081] == 0xe9);
    }
}

static void wake_and_reject(void) {
    report_keyboard_t boot = {0};
    uint8_t raw[RAW_EPSIZE] = {0};
    initialize();
    USB_SleepStatus = 3;
    assert(!ak820_usb_send(1, boot.raw, 8, 255));
    assert(!waits_us && !waits_ms);
    boot.raw[2] = 4;
    send_keyboard(&boot);
    assert(!waits_us && waits_ms == 1 && pending_reports == PENDING_KEYBOARD);
    assert_no_wait_post();
    boot.raw[2] = 0;
    send_keyboard(&boot);
    assert(!waits_us && waits_ms == 1 && pending_reports == PENDING_KEYBOARD);
    initialize();
    assert(!ak820_usb_try_send(2, NULL, 0));
    assert(!ak820_usb_send(1, boot.raw, 8, 255));
    raw_state = RAW_WORK;
    assert(!ak820_usb_try_send(3, raw, sizeof(raw)));
    assert(!ak820_usb_send(3, raw, sizeof(raw), AK820_USB_QUEUE));
    assert(raw_state == RAW_WORK && !waits_us && !waits_ms);
    assert(ak820_usb_send(3, raw, sizeof(raw), AK820_USB_WAIT));
    assert(raw_state == RAW_TX_ACTIVE && EA);
}

static void retry_guards(void) {
    uint8_t report[64] = {0};
    unsigned checks = 0;
    for (unsigned ea = 0; ea <= 1; ++ea) {
        for (unsigned state = 0; state < 7; ++state) {
            for (unsigned endpoint = 0; endpoint < 5; ++endpoint) {
                initialize();
                EA = ea;
                report[0] = REPORT_ID_CONSUMER;
                if (state == 1) USB_EnumStatus = 0;
                if (state == 2) USB_SleepStatus = 2;
                if (state == 3) USB_SleepStatus = 3;
                if (state == 4) keyboard_reset = 1;
                if (state == 5 && endpoint) EP_RESPONSE(endpoint) = UEP_X_RES_ACK;
                if (state == 6 && endpoint) EP_RESPONSE(endpoint) = UEP_X_RES_STALL;
                bool sent = ak820_usb_try_send(endpoint, report, endpoint == 1 ? 8 : 3);
                bool expected = state == 0 && (endpoint == 1 || endpoint == 2);
                assert(sent == expected && EA == ea && !waits_us && !waits_ms);
                ++checks;
            }
        }
    }
    /* Ready invalid packets still go through the existing length/ID guards. */
    for (unsigned length = 0; length <= 65; ++length) {
        initialize();
        report[0] = REPORT_ID_CONSUMER;
        bool sent = ak820_usb_try_send(2, report, length);
        assert(sent == (length == 3) && EA == 1 && !waits_us && !waits_ms);
        ++checks;
    }
    printf("retry guards: %u state/endpoint/length cases PASS\n", checks);
}

static void reset_and_suspend(void) {
    report_keyboard_t report;
    initialize();
    memset(&report, 0, sizeof(report));
    report.raw[2] = 4;
    send_keyboard(&report);
    report.raw[2] = 5;
    send_keyboard(&report);
    complete(1);
    USB_SleepStatus = 2;
    assert_no_wait_post();
    assert(test_mmio[0x1042] == 4 && (pending_reports & PENDING_KEYBOARD));
    USB_SleepStatus = 0;
    keyboard_reset = 1;
    assert_no_wait_post();
    assert((EP_RESPONSE(1) & MASK_UEP_X_RES) == UEP_X_RES_NAK);
    protocol_pre_task();
    assert_no_wait_post();
    assert(last_keyboard_report[2] == 0 && test_mmio[0x1042] == 0);
    assert(!(pending_reports & PENDING_KEYBOARD));
}

static void fixed_dispatch_and_startup(void) {
    host_driver_t empty_driver = {0};
    initialize();
    driver = NULL;
    host_system_send(0x81);
    assert(!pending_reports && last_system_usage == 0x81);
    assert(EP_RESPONSE(SHARED_IN_EPNUM) != (bUEP_X_AUTO_TOG | UEP_X_RES_ACK));
    /* The fixed AK820 transport uses the driver only as an initialized marker.
     * A nonnull empty callback table must still reach its direct transport. */
    driver = &empty_driver;
    host_system_send(0x82);
    assert(test_mmio[0x1080] == REPORT_ID_SYSTEM && test_mmio[0x1081] == 0x82);
    assert(!pending_reports);
}

int main(void) {
    fixed_dispatch_and_startup();
    release_at_poll_boundary();
    keyboard_latest();
    mode_change_while_busy();
    independent_shared();
    pending_nkro_precedes_shared_reports();
    wake_and_reject();
    retry_guards();
    reset_and_suspend();
    puts("production backend + USB: ownership, no-wait retry, reset/suspend PASS");
    return 0;
}
