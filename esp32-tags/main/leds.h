#ifndef __LEDS_H__
#define __LEDS_H__

#include <stdio.h>
#include <stdint.h>

#define LED_ON  (0)
#define LED_OFF (1)


typedef enum {
    led_state_off = 0,
    led_state_unformatted_tag,
    led_state_ams_updating,
    led_state_ams_synced,
    led_state_ams_error,
    led_state_scanner_error,
    // The slot's tag reader is disabled after failing over and over, see reader.h
    led_state_reader_disabled,
} led_state_t;

typedef enum {
    led_global_state_none = 0,
    led_global_state_wifi_provisioning,
    led_global_state_wifi_connecting,
    led_global_state_identifying,
    led_global_state_ota_updating,
    led_global_state_critical_error,
    led_global_state_waiting_for_backend,
} led_global_state_t;


void led_init(void);
void led_set(uint32_t slot_index, led_state_t state);
// The state of a slot, led_state_off for a slot index out of range
led_state_t led_get(uint32_t slot_index);
void led_global_set(led_global_state_t state);
void led_progress_set(uint32_t leds_lit);
void led_progress_stop(void);

#endif // __LEDS_H__
