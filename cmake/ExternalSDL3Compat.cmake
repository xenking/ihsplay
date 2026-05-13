# Build SDL3 plus sdl2-compat and expose it as the SDL2 package variables used
# by IHSplay. This mirrors Moonlight-Qt's Linux AppImage approach: application
# code still targets the SDL2 ABI, while controller/HID support comes from the
# SDL3 runtime under sdl2-compat.
#
# This module is intentionally for normal Linux builds. webOS still uses
# webosbrew/SDL-webOS, because upstream SDL3 does not currently ship a webOS
# backend.

if (POLICY CMP0135)
    cmake_policy(SET CMP0135 NEW)
endif ()

include(ExternalProject)

set(IHSPLAY_SDL3_REVISION "release-3.4.8" CACHE STRING "SDL3 git tag/branch for sdl2-compat builds")
set(IHSPLAY_SDL2_COMPAT_REVISION "release-2.32.68" CACHE STRING "sdl2-compat git tag/branch")

set(EXT_SDL3_COMPAT_TOOLCHAIN_ARGS)
if (CMAKE_TOOLCHAIN_FILE)
    list(APPEND EXT_SDL3_COMPAT_TOOLCHAIN_ARGS "-DCMAKE_TOOLCHAIN_FILE:string=${CMAKE_TOOLCHAIN_FILE}")
endif ()
if (CMAKE_TOOLCHAIN_ARGS)
    list(APPEND EXT_SDL3_COMPAT_TOOLCHAIN_ARGS "-DCMAKE_TOOLCHAIN_ARGS:string=${CMAKE_TOOLCHAIN_ARGS}")
endif ()

if (CMAKE_BUILD_TYPE STREQUAL "Release")
    set(EXT_SDL3_COMPAT_BUILD_TYPE "Release")
else ()
    set(EXT_SDL3_COMPAT_BUILD_TYPE "RelWithDebInfo")
endif ()

if (CMAKE_SHARED_LIBRARY_SUFFIX STREQUAL ".so")
    set(EXT_SDL3_LIBRARY_NAME "${CMAKE_SHARED_LIBRARY_PREFIX}SDL3.so")
    set(EXT_SDL2_COMPAT_LIBRARY_NAME "${CMAKE_SHARED_LIBRARY_PREFIX}SDL2-2.0.so.0")
else ()
    set(EXT_SDL3_LIBRARY_NAME "${CMAKE_SHARED_LIBRARY_PREFIX}SDL3${CMAKE_SHARED_LIBRARY_SUFFIX}")
    set(EXT_SDL2_COMPAT_LIBRARY_NAME "${CMAKE_SHARED_LIBRARY_PREFIX}SDL2-2.0${CMAKE_SHARED_LIBRARY_SUFFIX}")
endif ()

ExternalProject_Add(ext_sdl3
        GIT_REPOSITORY "https://github.com/libsdl-org/SDL.git"
        GIT_TAG "${IHSPLAY_SDL3_REVISION}"
        CMAKE_ARGS ${EXT_SDL3_COMPAT_TOOLCHAIN_ARGS}
        -DCMAKE_BUILD_TYPE:string=${EXT_SDL3_COMPAT_BUILD_TYPE}
        -DCMAKE_INSTALL_PREFIX:PATH=<INSTALL_DIR>
        -DSDL_TEST_LIBRARY=OFF
        -DSDL_INSTALL_DOCS=OFF
        BUILD_BYPRODUCTS <INSTALL_DIR>/lib/${EXT_SDL3_LIBRARY_NAME}
)
ExternalProject_Get_Property(ext_sdl3 INSTALL_DIR)
set(EXT_SDL3_INSTALL_DIR "${INSTALL_DIR}")
file(MAKE_DIRECTORY ${EXT_SDL3_INSTALL_DIR}/lib ${EXT_SDL3_INSTALL_DIR}/include)

ExternalProject_Add(ext_sdl2_compat
        DEPENDS ext_sdl3
        GIT_REPOSITORY "https://github.com/libsdl-org/sdl2-compat.git"
        GIT_TAG "${IHSPLAY_SDL2_COMPAT_REVISION}"
        CMAKE_ARGS ${EXT_SDL3_COMPAT_TOOLCHAIN_ARGS}
        -DCMAKE_BUILD_TYPE:string=${EXT_SDL3_COMPAT_BUILD_TYPE}
        -DCMAKE_INSTALL_PREFIX:PATH=<INSTALL_DIR>
        -DCMAKE_PREFIX_PATH:PATH=${EXT_SDL3_INSTALL_DIR}
        -DSDL2COMPAT_TESTS=OFF
        BUILD_BYPRODUCTS <INSTALL_DIR>/lib/${EXT_SDL2_COMPAT_LIBRARY_NAME}
)
ExternalProject_Get_Property(ext_sdl2_compat INSTALL_DIR)
set(EXT_SDL2_COMPAT_INSTALL_DIR "${INSTALL_DIR}")
file(MAKE_DIRECTORY ${EXT_SDL2_COMPAT_INSTALL_DIR}/lib ${EXT_SDL2_COMPAT_INSTALL_DIR}/include/SDL2)

add_library(ext_sdl2_compat_target SHARED IMPORTED)
set_target_properties(ext_sdl2_compat_target PROPERTIES
        IMPORTED_LOCATION ${EXT_SDL2_COMPAT_INSTALL_DIR}/lib/${EXT_SDL2_COMPAT_LIBRARY_NAME}
        INTERFACE_INCLUDE_DIRECTORIES "${EXT_SDL2_COMPAT_INSTALL_DIR}/include;${EXT_SDL2_COMPAT_INSTALL_DIR}/include/SDL2"
)
add_dependencies(ext_sdl2_compat_target ext_sdl2_compat)

set(SDL2_INCLUDE_DIRS ${EXT_SDL2_COMPAT_INSTALL_DIR}/include ${EXT_SDL2_COMPAT_INSTALL_DIR}/include/SDL2)
set(SDL2_LIBRARIES ext_sdl2_compat_target)
set(SDL2_FOUND TRUE)

if (NOT DEFINED CMAKE_INSTALL_LIBDIR)
    set(CMAKE_INSTALL_LIBDIR lib)
endif ()

install(DIRECTORY ${EXT_SDL3_INSTALL_DIR}/lib/ DESTINATION ${CMAKE_INSTALL_LIBDIR}
        PATTERN "include" EXCLUDE PATTERN "bin" EXCLUDE PATTERN "share" EXCLUDE
        PATTERN "pkgconfig" EXCLUDE PATTERN "cmake" EXCLUDE PATTERN "*.a" EXCLUDE)
install(DIRECTORY ${EXT_SDL2_COMPAT_INSTALL_DIR}/lib/ DESTINATION ${CMAKE_INSTALL_LIBDIR}
        PATTERN "include" EXCLUDE PATTERN "bin" EXCLUDE PATTERN "share" EXCLUDE
        PATTERN "pkgconfig" EXCLUDE PATTERN "cmake" EXCLUDE PATTERN "*.a" EXCLUDE)
