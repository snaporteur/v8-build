# Links a small program with the library of this computer: cmake -S test -B work/test && cmake --build work/test
cmake_minimum_required(VERSION 3.28)
project(V8Check LANGUAGES C CXX)
set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
include(../V8.cmake)
add_executable(V8Check Check.cpp)
target_link_libraries(V8Check PRIVATE v8)
# As the engine uses it: V8 inside a dynamic library.
add_library(V8Inside SHARED Check.cpp)
target_link_libraries(V8Inside PRIVATE v8)
target_compile_definitions(V8Inside PRIVATE main=checkV8)
set_target_properties(V8Inside PROPERTIES WINDOWS_EXPORT_ALL_SYMBOLS ON)
# The same checks, run from there.
add_executable(V8CheckInside Inside.cpp)
target_link_libraries(V8CheckInside PRIVATE V8Inside)
