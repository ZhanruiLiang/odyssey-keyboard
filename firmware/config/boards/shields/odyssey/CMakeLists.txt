if(CONFIG_ODYSSEY_OLED_PORTRAIT)
  zephyr_library_include_directories(${CMAKE_SOURCE_DIR}/include)
  zephyr_library_sources(portrait_status.c)
endif()

# logo on the optional OLED at boot (CONFIG_ODYSSEY_BOOT_LOGO, see Kconfig.defconfig)
if(CONFIG_ODYSSEY_BOOT_LOGO)
  zephyr_library_sources(boot_logo.c)
endif()
