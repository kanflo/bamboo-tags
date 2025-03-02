#ifndef __SLOT_H_
#define __SLOT_H_

#include <stdio.h>
#include <stdint.h>

#include "tag.h"


typedef enum led_status_t {
    OFF = 0,
    OK = 1,
    TAG_UNFORMATTED = 2,
    AMS_UPDATING = 3,
    AMS_ERROR = 4,
    FLASH_ALTERNATE = 5,
    CRITICAL_ERROR = 6,
};

typedef struct slot_t {
    tag_t *tag;
    uint32_t red_led_pin;
    uint32_t green_led_pin;
};

void init_slot(slot_t *slot, tag_t *tag, uint32_t green_led_pin, uint32_t red_led_pin);

#endif // __SLOT_H_
