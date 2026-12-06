#ifndef __BACKEND_H_
#define __BACKEND_H_

#include <stdio.h>
#include <stdint.h>

void backend_init(char *backend_address, uint32_t backend_port);
void backend_deinit(void);

/**
 * @brief Send a heartbeat now instead of after the current wait, eg. when the backend calls /init
 */
void backend_wake(void);
bool backend_address_known(void);
void backend_post_tag_found(uint16_t slot_number, const char *tag_data, const char *uid);
void backend_post_unformatted_tag_found(uint16_t slot_number, const char *uid);
void backend_post_tag_removed(uint16_t slot_number);
/**
 * @brief Tell the backend that the state of a slot's tag reader changed, see reader.h. Returns at
 *        once, the call is made by another task.
 *
 * @param state A reader_state_name(), not copied
 * @param by_user The reader was disabled by the user with /reader, not because it failed
 */
void backend_post_reader_state(uint16_t slot_number, const char *state, bool by_user);
bool backend_reboot(void);
bool backend_heartbeat(int *http_status);

bool backend_ota_start(void);
typedef enum {
    backend_ota_progress_ok = 0,
    // Not reached or not taken, the upgrade goes on
    backend_ota_progress_failed,
    // The upgrade was cancelled in the web app, stop it
    backend_ota_progress_cancel,
} backend_ota_progress_t;

backend_ota_progress_t backend_ota_progress(uint32_t progress);
bool backend_ota_finish(bool success);

#endif // __BACKEND_H_
