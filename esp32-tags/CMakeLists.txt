# The following lines of boilerplate have to be in your project's CMakeLists
# in this exact order for cmake to work correctly
cmake_minimum_required(VERSION 3.5)

include(${CMAKE_CURRENT_SOURCE_DIR}/version.cmake)

set(PROJECT_VER "${BUILD_TIMESTAMP}-${GIT_FULL_REV_ID}")
message(STATUS "Project Version: ${PROJECT_VER}")
message(STATUS "Date code: ${BUILD_TIMESTAMP}")
message(STATUS "Git rev: ${GIT_FULL_REV_ID}")

# (Not part of the boilerplate)
# This example uses an extra component for common functions such as Wi-Fi and Ethernet connection.
set(EXTRA_COMPONENT_DIRS $ENV{IDF_PATH}/examples/common_components/protocol_examples_common)

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(bambootags)

# ESP-IDF only finds a missing signing key after compiling everything, and then fails with an
# espsecure.py error. Stop here instead, with instructions.
if(CONFIG_SECURE_BOOT_BUILD_SIGNED_BINARIES)
    get_filename_component(signing_key "${CONFIG_SECURE_BOOT_SIGNING_KEY}" ABSOLUTE BASE_DIR "${CMAKE_CURRENT_SOURCE_DIR}")
    if(NOT EXISTS "${signing_key}")
        message(FATAL_ERROR
            "\nThe firmware signing key ${signing_key} does not exist.\n"
            "Create it once, in this folder:\n\n"
            "    mkdir -p keys\n"
            "    espsecure.py generate_signing_key --version 2 --scheme rsa3072 keys/signing_key.pem\n\n"
            "and back it up. See \"Signed firmware\" in README.md.\n")
    endif()
endif()
# Make sure the version is always updated by forcing a reconfigure on every build
add_dependencies(bambootags.elf force_reconfig)
