# V8 builds

[V8](https://v8.dev) runs the scripts of the application that embeds it. It takes long to
build, so it is built once here for each system, and the engine only links the result.

**Version**: 15.9.128.73, the one of Chrome 159.

| System | Archive |
|---|---|
| macOS, Apple Silicon | `prebuilt/macos-arm64.tar.xz` |
| Linux, x64 | `prebuilt/linux-x64.tar.xz` |
| Windows, x64 | `prebuilt/windows-x64.tar.xz` |

## Using it

```cmake
include(V8.cmake)
target_link_libraries(MyGame PRIVATE v8)
```

The archive is checked with its SHA256, then unpacked in the build folder. It holds `include/`, `lib/`, `licenses/`,
`definitions.txt`, what the headers need to be told, and `args.gn`, the options that it was built with.

The one of Windows holds V8 twice, in `lib/` and `lib/debug/`: MSVC does not link a program built in debug with a library
that uses the release version of its C++ library. Both are the same optimized V8. CMake takes the right one.

## Building it

On the computer it is for: nothing is built for another system.

```sh
python3 build.py
cmake -S test -B work/test -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build work/test
work/test/V8Check
work/test/V8CheckInside
```

| System | What is needed |
|---|---|
| All | Python 3.12 or later, git, ninja, CMake for the test |
| macOS | Xcode |
| Linux | The headers of the C++ library of the system (`g++`) |
| Windows | Visual Studio 2022 with C++ and the Windows SDK, and its "x64 Native Tools" prompt |

`build.py` takes V8 and the 17 repositories that it reads (19 on Windows), without their history, at the revisions that V8 gives. It
puts everything in `work/`, which is never in Git and can be removed. `--clean` does it.

Then commit the archive with its `.sha256`, and the table above.

## Why these options

They are in `OPTIONS`, in `build.py`.

| Option | Why |
|---|---|
| `v8_monolithic` | One static library, instead of dozens |
| `use_custom_libcxx=false` | The C++ library of the system, and not the one of Chromium: otherwise the engine cannot give V8 a `std::unique_ptr` |
| `use_rtti` | The engine can inherit from the classes of V8, such as its `Platform` |
| `use_allocator_shim`, `use_partition_alloc_as_malloc`: `false` | Otherwise V8 replaces `malloc` and `new` in the whole program |
| `v8_enable_sandbox=false` | It is for pages of the web, which nobody trusts, and does not work without the C++ library of Chromium |
| `v8_enable_i18n_support=false` | No ICU, which is large. The scripts have no `Intl` |
| `v8_enable_temporal_support`, `enable_rust`: `false` | No Rust. The scripts have no `Temporal` |
| `v8_enable_webassembly=false` | The scripts are TypeScript |

## What it changes on Windows

`build.py` changes a few files of V8 before the build, and stops if they are not as it knows them:

| Change | Why |
|---|---|
| The newest Windows SDK installed, and the newest Windows that it knows | V8 asks for the exact SDK of Google, 10.0.28000. Built with 10.0.26100 |
| `dbghelp.dll` of the debugging tools is optional | They are not always installed, and the one of Windows is enough |
| `/MD` and `/MDd` instead of `/MT` | CMake builds programs with the DLLs of the C++ library |
| A larger `kThreadCacheStorageSize`, more `constexpr` steps | Only for `/MDd`, whose containers are larger and slower |
| `v8-template.h` includes `v8-fast-api-calls.h`, in the archive | MSVC needs the whole `CFunction` for a `std::span` of it |

## What it changes on Linux

`build.py` changes a few files of V8 before the build, and stops if they are not as it knows them:

| Change | Why |
|---|---|
| `size_t` becomes `std::size_t` in one header of PartitionAlloc | GCC 16 does not put `size_t` in the global namespace |
| `use_lld=false`, so no CREL objects | Chromium's lld writes CREL relocations, which the linker of the system (GNU ld) cannot read |
| Regular archives, not thin ones, unless lld is used | The tools of the build are linked with GNU ld, which needs the index of an archive |
| `v8_monolithic_for_shared_library=true` | The engine is a shared library: without it, V8 uses a thread-local variable that a shared library cannot link |

`V8.cmake` also hides the symbols of V8 in the library that holds it (`--exclude-libs`). Otherwise its calls go through the
PLT, whose lazy binding loses registers, and the optimizing compiler of V8 crashes. `V8CheckInside` checks it.

V8 also locks its tables with a key of the processor (PKU), when it has one. Only the threads made after V8 starts can read
them: a program that runs scripts in older threads must set the flag `--no-memory-protection-keys` before V8 starts.

## Another version

Change `VERSION` and `REVISION` in `build.py`, from <https://chromiumdash.appspot.com/releases>, then build on the three
systems. Each version adds its archives to the history of this repository, so only do it for a reason.

## License

The build system is in the public domain, under CC0 1.0 (see `LICENSE`): `build.py`, `V8.cmake`, `test/` and this README.

The archives in `prebuilt/` are V8, which has the BSD-3-Clause license. The licenses of the parts it holds are in `licenses/`, in each archive.
