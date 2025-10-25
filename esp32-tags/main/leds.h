#ifndef __LEDS_H__
#define __LEDS_H__

#include <stdio.h>
#include <stdint.h>

//#define CONFIG_LED_GPIO_SINKS_CURRENT


#ifdef CONFIG_LED_GPIO_SINKS_CURRENT
 #define LED_ON  (0)
 #define LED_OFF (1)
#else // CONFIG_LED_GPIO_SINKS_CURRENT
#define LED_ON  (1)
#define LED_OFF (0)
#endif // CONFIG_LED_GPIO_SINKS_CURRENT


typedef enum {
    led_state_off = 0,
    led_state_unformatted_tag,
    led_state_ams_updating,
    led_state_ams_synced,
    led_state_ams_error,
    led_state_scanner_error,
} led_state_t;

typedef enum {
    led_global_state_none = 0,
    led_global_state_wifi_provisioning,
    led_global_state_wifi_connecting,
    led_global_state_critical_error,
} led_global_state_t;


void led_init(void);
void led_set(uint32_t slot_index, led_state_t state);
void led_global_set(led_global_state_t state);

#endif // __LEDS_H__
