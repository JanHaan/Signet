cmake_minimum_required(VERSION 3.13)

include($ENV{PICO_SDK_PATH}/external/pico_sdk_import.cmake)

project(signet_pico_probe C CXX ASM)
set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 17)

pico_sdk_init()

add_executable(signet_pico_probe
    main.c
    usb_descriptors.c
)

target_include_directories(signet_pico_probe PRIVATE ${CMAKE_CURRENT_LIST_DIR})

target_link_libraries(signet_pico_probe
    pico_stdlib
    hardware_uart
    hardware_gpio
    tinyusb_device
    tinyusb_board
)

pico_add_extra_outputs(signet_pico_probe)
