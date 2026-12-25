# V8 builds

[V8](https://v8.dev) runs the scripts of the application that embeds it. It takes long to
build, so it is built once here for each system, and the engine only links the result.

**Version**: 15.9.128.73, the one of Chrome 159.

| System | Archive |
|---|---|
| macOS, Apple Silicon | `prebuilt/macos-arm64.tar.xz` |
| Linux, x64 | Not built yet |
| Windows, x64 | Not built yet |

## Using it

```cmake
include(V8.cmake)
target_link_libraries(MyGame PRIVATE v8)
```

The archive is checked with its SHA256, then unpacked in the build folder. It holds `include/`, `lib/`, `licenses/`,
`definitions.txt`, what the headers need to be told, and `args.gn`, the options that it was built with.

## Building it

On the computer it is for: nothing is built for another system.

```sh
python3 build.py
cmake -S test -B work/test -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build work/test
work/test/V8Check
```

| System | What is needed |
|---|---|
| All | Python 3.12 or later, git, ninja, CMake for the test |
| macOS | Xcode |
| Linux | The headers of the C++ library of the system (`g++`) |
| Windows | Visual Studio 2022 with C++ and the Windows SDK, and its "x64 Native Tools" prompt |

`build.py` takes V8 and the 17 repositories that it reads, without their history, at the revisions that V8 gives. It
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

## Another version

Change `VERSION` and `REVISION` in `build.py`, from <https://chromiumdash.appspot.com/releases>, then build on the three
systems. Each version adds its archives to the history of this repository, so only do it for a reason.

V8 has the BSD-3-Clause license. Those of the parts it holds are in `licenses/`, in each archive.
