#ifndef __SLOT_H_
#define __SLOT_H_

#include <stdio.h>
#include <stdint.h>

#include "tag.h"


typedef struct slot_t {
    tag_t *tag;
    uint32_t red_led_pin;
    uint32_t green_led_pin;
};

void init_slot(slot_t *slot, tag_t *tag, uint32_t green_led_pin, uint32_t red_led_pin);

#endif // __SLOT_H_
