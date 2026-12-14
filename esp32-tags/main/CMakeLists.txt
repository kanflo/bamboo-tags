idf_component_register(SRCS "settings.c" "wifi.c" "restapi.c" "backend.c" "delay.c" "leds.c" "tag.c" "slot.c" "shelfota.c" "bambootags.c" "udplog.c" "health.c" "reader.c" "urlcode.c"
INCLUDE_DIRS ".")
# Define `BUILD_FULL_REV` to be used in the source
add_definitions(-DBUILD_FULL_REV="${BUILD_TIMESTAMP}-${GIT_FULL_REV_ID}")
