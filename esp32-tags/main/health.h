#ifndef __HEALTH_H_
#define __HEALTH_H_

#include <stdint.h>
#include <stddef.h>

/*
 * The shelf's health: uptime, restarts and crashes, free memory, stack headroom of its tasks,
 * WiFi and the tag readers. Sent to the backend's /health endpoint and served at the shelf's
 * own /health endpoint as JSON.
 */

/**
 * @brief Count this start among the restarts, call first thing at boot
 */
void health_init(void);

/** @brief A tag was read in a slot, slot_index 0..N-1 */
void health_count_tag_read(uint32_t slot_index);
/** @brief A tag could not be read in a slot after all attempts, slot_index 0..N-1 */
void health_count_read_error(uint32_t slot_index);
/** @brief The RC522 mutex could not be taken in time */
void health_count_mutex_timeout(void);
/** @brief The shelf lost its WiFi connection, reason is a wifi_err_reason_t */
void health_count_wifi_disconnect(uint8_t reason);
/** @brief Note the stack headroom of the calling task under the name given, the least is kept */
void health_note_stack(const char *name);

/**
 * @brief How long the backend may stay silent before the shelf restarts, 15 min and doubled for
 *        each such restart in a row up to 2 h
 */
uint32_t health_network_restart_after_s(void);
/** @brief The shelf restarts because the backend did not answer, counted since power on */
void health_network_restart(void);
/** @brief The backend answered, the next silence gets the first wait again */
void health_network_answered(void);

/**
 * @brief The backend has accepted a health report with the crash in it, erase the core dump
 */
void health_crash_reported(void);

/**
 * @brief Write the health report as JSON
 *
 * @return The length written, or -1 if the buffer is too small
 */
int health_to_json(char *buffer, size_t size);

// Large enough for health_to_json
#define HEALTH_JSON_MAX_LENGTH  (2048)

#endif // __HEALTH_H_
