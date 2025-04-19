idf_component_register(SRCS "restapi.c" "tag.c" "slot.c" "kanota.c" "esp32_tags.c"
                    INCLUDE_DIRS "."
                    # Embed the server root certificate into the final binary
                    EMBED_TXTFILES /home/johkan/git/esp32/ota/server_certs/ca_cert.pem)
