idf_component_register(SRCS "settings.c" "restapi.c" "backend.c" "delay.c" "leds.c" "tag.c" "slot.c" "kanota.c" "esp32_tags.c"
INCLUDE_DIRS "."
# Embed the server root certificate into the final binary
EMBED_TXTFILES /home/johkan/git/esp32/ota/server_certs/ca_cert.pem)
# Define `BUILD_FULL_REV` to be used in the source
add_definitions(-DBUILD_FULL_REV="${BUILD_TIMESTAMP}-${GIT_FULL_REV_ID}")
