/* A module for managing the Wi-Fi connection and provisioning */
#ifndef __WIFI_H__
#define __WIFI_H__

#include "esp_netif.h"

/* Prefix of the SoftAP SSID used during provisioning, the last three bytes of the MAC are appended */
#define WIFI_PROV_SSID_PREFIX "bambootags-"

/* How long the Wi-Fi clear button must be held to clear the credentials */
#define WIFI_CLEAR_HOLD_MS  (4000)

/*
 * Connect to Wi-Fi using the credentials stored in settings. If no credentials
 * have been stored, the ESP-IDF SoftAP provisioning hotspot is started and the
 * credentials received are saved to settings once the device has connected.
 * The hostname is used for DHCP. Blocks until an IP address has been obtained.
 * Returns the STA netif.
 */
esp_netif_t* wifi_connect(const char *hostname);

/*
 * Start monitoring the Wi-Fi clear button. Holding it for WIFI_CLEAR_HOLD_MS clears
 * the stored credentials and restarts the device, which starts the provisioning hotspot.
 */
void wifi_clear_button_init(void);

#endif // __WIFI_H__
