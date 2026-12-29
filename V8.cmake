# Gives the target `v8` from prebuilt/<system>-<processor>.tar.xz:
#
#     include(V8.cmake)
#     target_link_libraries(MyGame PRIVATE v8)
#
# The archive is unpacked once in the build folder, and again when it changes.
if(APPLE)
    set(system macos)
elseif(WIN32)
    set(system windows)
else()
    set(system linux)
endif()
if(CMAKE_SYSTEM_PROCESSOR MATCHES "^(arm64|aarch64|ARM64)$")
    set(processor arm64)
else()
    set(processor x64)
endif()
set(archive "${CMAKE_CURRENT_LIST_DIR}/prebuilt/${system}-${processor}.tar.xz")
if(NOT EXISTS "${archive}")
    message(FATAL_ERROR "There is no V8 for ${system}-${processor} yet: run python3 build.py on such a computer")
endif()

file(READ "${archive}.sha256" expected)
string(SUBSTRING "${expected}" 0 64 expected)
file(SHA256 "${archive}" found)
if(NOT found STREQUAL expected)
    message(FATAL_ERROR "${archive} is damaged: its SHA256 is not the one written next to it")
endif()
string(SUBSTRING "${found}" 0 12 short)
set(folder "${CMAKE_BINARY_DIR}/v8-${short}")
if(NOT EXISTS "${folder}/unpacked")
    file(REMOVE_RECURSE "${folder}")
    file(ARCHIVE_EXTRACT INPUT "${archive}" DESTINATION "${folder}")
    file(TOUCH "${folder}/unpacked")
endif()

# The options of the build that the headers must know. V8 stops at the start when they do not match.
file(STRINGS "${folder}/definitions.txt" definitions)

find_package(Threads REQUIRED)
add_library(v8 STATIC IMPORTED GLOBAL)
set_target_properties(v8 PROPERTIES
    IMPORTED_LOCATION "${folder}/lib/${CMAKE_STATIC_LIBRARY_PREFIX}v8_monolith${CMAKE_STATIC_LIBRARY_SUFFIX}"
    INTERFACE_INCLUDE_DIRECTORIES "${folder}/include"
    INTERFACE_COMPILE_DEFINITIONS "${definitions}"
    INTERFACE_COMPILE_FEATURES cxx_std_20
)
target_link_libraries(v8 INTERFACE Threads::Threads ${CMAKE_DL_LIBS})
if(WIN32)
    # The same V8, with the debug version of the C++ library: MSVC links no mix of both.
    set_target_properties(v8 PROPERTIES IMPORTED_LOCATION_DEBUG "${folder}/lib/debug/v8_monolith.lib")
endif()
if(APPLE)
    # The time zone of the computer.
    target_link_libraries(v8 INTERFACE "-framework CoreFoundation")
elseif(WIN32)
    target_compile_options(v8 INTERFACE $<$<CXX_COMPILER_ID:MSVC>:/Zc:__cplusplus>)
    target_link_libraries(v8 INTERFACE dbghelp winmm ws2_32 userenv ntdll synchronization advapi32)
elseif(UNIX)
    # In a shared library, the calls inside V8 would go through the PLT, whose lazy binding loses registers that V8 keeps
    # over some calls (preserve_most): its optimizing compiler crashes. Hidden symbols are called directly.
    target_link_options(v8 INTERFACE "LINKER:--exclude-libs,libv8_monolith.a")
endif()
