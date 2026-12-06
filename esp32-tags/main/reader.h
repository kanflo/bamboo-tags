#ifndef __READER_H_
#define __READER_H_

#include <stdint.h>
#include <stdbool.h>

#include "rc522.h"
#include "leds.h"

/*
 * Keeps an eye on the tag readers, one per slot, and pauses one that fails over and over or holds
 * the RC522 mutex that all readers share for too long. A paused reader is tried again after a
 * while, or when the backend asks for it with /reader.
 */

typedef enum {
    reader_state_ok = 0,
    // Has had errors since it last worked
    reader_state_failing,
    // Paused after too many errors in a row, tried again later
    reader_state_disabled,
    // Did not start
    reader_state_absent,
} reader_state_t;

typedef struct {
    reader_state_t state;
    // Errors of the reader since the start, from the driver
    uint32_t errors;
    // Times the reader was disabled since the start
    uint32_t disabled_count;
    // Disabled by the user with reader_set_enabled(), not tried again by itself
    bool disabled_by_user;
} reader_info_t;

/**
 * @brief Register the reader of a slot, NULL if it did not start. Call for each slot before
 *        reader_start_monitor().
 */
void reader_init(uint32_t index, rc522_handle_t scanner);

/**
 * @brief Start the task that watches the readers
 */
void reader_start_monitor(void);

/**
 * @brief Stop watching the readers, call before they are destroyed (rc522_destroy). Their state
 *        is left as it is, the shelf restarts after an upgrade.
 */
void reader_stop(void);

/**
 * @brief A tag in the slot was read (success) or could not be read after all attempts
 */
void reader_note_read(uint32_t index, bool success);

reader_state_t reader_get_state(uint32_t index);
void reader_get_info(uint32_t index, reader_info_t *info);
const char *reader_state_name(reader_state_t state);

/**
 * @brief Enable or disable a reader by the user. A reader enabled by the user starts over, as after a
 *        restart. A reader disabled by the user stays disabled until enabled again or the shelf restarts.
 *
 * @return false if there is no such reader or it did not start
 */
bool reader_set_enabled(uint32_t index, bool enabled);

/**
 * @brief The LED of a disabled reader's slot shows that it is disabled. Called with a state the
 *        backend sets: if the reader is disabled, the state is kept to show when it is enabled
 *        again, and true is returned.
 */
bool reader_hold_led(uint32_t index, led_state_t state);

#endif // __READER_H_
