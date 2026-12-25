#!/usr/bin/env python3
"""Builds V8 as one static library, and packs it in prebuilt/<system>-<processor>.tar.xz.

    python3 build.py            everything: sources, tools, build, archive
    python3 build.py --clean    the same, then removes work/ (several GB)

It runs on macOS, Linux and Windows, for the computer it runs on. It needs Python 3.11, git and ninja, with Xcode on
macOS, or Visual Studio on Windows. depot_tools is not needed: only the few repositories that V8 reads are taken, at
the revisions that its own DEPS file gives. The compiler and gn are those of Chromium, checked by their SHA256 for the
first, asked by their revision for the second.
"""

import argparse
import hashlib
import io
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# The V8 of Chrome 159, stable in December 2026: https://chromiumdash.appspot.com/releases
VERSION = "15.9.128.73"
REVISION = "ac27cdef9f6b34eb0df0842974001cc4fcca4dbc"

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "work"
V8 = WORK / "v8"
OUT = V8 / "out" / "release"

# What V8 reads from other repositories, by its path in DEPS.
REPOSITORIES = [
    "build",
    "buildtools",
    "third_party/abseil-cpp",
    "third_party/boringssl/src",
    "third_party/dragonbox/src",
    "third_party/fast_float/src",
    "third_party/fp16/src",
    "third_party/googletest/src",
    "third_party/highway/src",
    "third_party/icu",
    "third_party/jinja2",
    "third_party/llvm-libc/src",
    "third_party/markupsafe",
    "third_party/partition_alloc",
    "third_party/simdutf",
    "third_party/zlib",
    "tools/clang",
]

# The options of the build. README.md says why.
OPTIONS = {
    "is_debug": "false",
    "is_component_build": "false",
    "v8_monolithic": "true",
    "v8_use_external_startup_data": "false",
    "use_custom_libcxx": "false",
    "use_rtti": "true",
    "use_allocator_shim": "false",
    "use_partition_alloc_as_malloc": "false",
    "v8_enable_sandbox": "false",
    "v8_enable_i18n_support": "false",
    "v8_enable_temporal_support": "false",
    "v8_enable_webassembly": "false",
    "v8_enable_fuzztest": "false",
    "v8_use_metagen": "false",
    "enable_rust": "false",
    "use_sysroot": "false",
    "symbol_level": "0",
    "clang_use_chrome_plugins": "false",
    "treat_warnings_as_errors": "false",
}


def system_name():
    system = {"Darwin": "macos", "Linux": "linux", "Windows": "windows"}[platform.system()]
    processor = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
    return system, processor


def run(command, folder, **changes):
    print(">", " ".join(map(str, command)), flush=True)
    subprocess.run([str(part) for part in command], cwd=folder, check=True, env={**os.environ, **changes})


def download(url):
    print("> download", url, flush=True)
    with urllib.request.urlopen(url) as answer:
        return answer.read()


def fetch(url, revision, folder):
    """One commit of a repository, without its history."""
    mark = folder / ".git" / "age_revision"
    if mark.is_file() and mark.read_text() == revision:
        return
    folder.mkdir(parents=True, exist_ok=True)
    if not (folder / ".git").exists():
        run(["git", "init", "-q"], folder)
    run(["git", "-c", "core.autocrlf=false", "fetch", "-q", "--depth", "1", url, revision], folder)
    run(["git", "-c", "core.autocrlf=false", "-c", "advice.detachedHead=false", "checkout", "-q", "-f", "FETCH_HEAD"],
        folder)
    mark.write_text(revision)


def read_deps():
    """DEPS is Python that calls Var and Str."""
    names = {"Str": str}
    names["Var"] = lambda name: names["vars"][name]
    exec((V8 / "DEPS").read_text(encoding="utf-8"), names)
    return names


def fetch_sources():
    fetch("https://chromium.googlesource.com/v8/v8.git", REVISION, V8)
    deps = read_deps()

    def fetch_one(path):
        entry = deps["deps"][path]
        url, revision = (entry if isinstance(entry, str) else entry["url"]).rsplit("@", 1)
        fetch(url, revision, V8 / path)

    # Each one waits for the network, not for the processor.
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(fetch_one, REPOSITORIES))
    # What gclient would write.
    (V8 / "build" / "config" / "gclient_args.gni").write_text("checkout_src_internal = false\n")
    return deps


def fetch_clang(deps, system, processor):
    folder = V8 / "third_party" / "llvm-build" / "Release+Asserts"
    prefix = {"macos": "Mac_arm64" if processor == "arm64" else "Mac", "linux": "Linux_x64", "windows": "Win"}[system]
    entry = deps["deps"]["third_party/llvm-build/Release+Asserts"]
    package = next(one for one in entry["objects"] if one["object_name"].startswith(prefix + "/clang-llvmorg"))
    mark = folder / "age_package"
    if mark.is_file() and mark.read_text() == package["sha256sum"]:
        return
    data = download(f"https://commondatastorage.googleapis.com/{entry['bucket']}/{package['object_name']}")
    if hashlib.sha256(data).hexdigest() != package["sha256sum"]:
        sys.exit("clang: the SHA256 is not the one of DEPS")
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        archive.extractall(folder, filter="data")
    mark.write_text(package["sha256sum"])


def fetch_gn(deps, system, processor):
    name = {"macos": "mac", "linux": "linux", "windows": "windows"}[system]
    cpu = "arm64" if processor == "arm64" else "amd64"
    program = WORK / "gn" / ("gn.exe" if system == "windows" else "gn")
    version = deps["vars"]["gn_version"]
    mark = WORK / "gn" / "age_version"
    if not (mark.is_file() and mark.read_text() == version):
        data = download(f"https://chrome-infra-packages.appspot.com/dl/gn/gn/{name}-{cpu}/+/{version}")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            archive.extract(program.name, program.parent)
        program.chmod(0o755)
        mark.write_text(version)
    return program


def configure(gn, system, processor):
    OUT.mkdir(parents=True, exist_ok=True)
    options = {**OPTIONS, "target_cpu": f'"{processor}"', "v8_target_cpu": f'"{processor}"'}
    (OUT / "args.gn").write_text("".join(f"{name} = {value}\n" for name, value in options.items()))
    run([gn, "gen", OUT, f"--script-executable={sys.executable}"], V8)


def build():
    # -k 0: every error in one go, since the build is long.
    run(["ninja", "-k", "0", "-C", OUT, "v8_monolith"], V8)


def header_definitions(gn):
    """What a program must define to include the headers of V8, one a line."""
    asked = subprocess.run([gn, "desc", OUT, "//:headers_config", "defines", f"--script-executable={sys.executable}"],
                           cwd=V8, check=True, capture_output=True, text=True)
    # Warnings about what is deprecated are for those who follow V8, not for a fixed version.
    return "".join(f"{line}\n" for line in asked.stdout.split() if "DEPRECATION_WARNINGS" not in line)


def pack(gn, system, processor):
    """include/, lib/, licenses/, definitions.txt and args.gn, in one archive."""
    folder = WORK / "package"
    shutil.rmtree(folder, ignore_errors=True)
    shutil.copytree(V8 / "include", folder / "include",
                    ignore=lambda _, names: [name for name in names if name in ("DEPS", "OWNERS", "DIR_METADATA")])
    # V8 stops at the start when they are not those of the library.
    (folder / "definitions.txt").write_text(header_definitions(gn))
    (folder / "lib").mkdir()
    library = "v8_monolith.lib" if system == "windows" else "libv8_monolith.a"
    shutil.copy(OUT / "obj" / library, folder / "lib" / library)
    shutil.copy(OUT / "args.gn", folder / "args.gn")
    (folder / "VERSION").write_text(VERSION + "\n")
    copy_licenses(folder / "licenses")

    archive = ROOT / "prebuilt" / f"{system}-{processor}.tar.xz"
    archive.parent.mkdir(exist_ok=True)
    with tarfile.open(archive, "w:xz", preset=9) as writer:
        for path in sorted(folder.iterdir()):
            writer.add(path, path.name)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_name(archive.name + ".sha256").write_text(f"{digest}  {archive.name}\n")
    print(f"{archive.relative_to(ROOT)}: {archive.stat().st_size / 1e6:.1f} MB, SHA256 {digest}")


def copy_licenses(folder):
    folder.mkdir()
    for path in sorted(V8.glob("LICENSE*")):
        shutil.copy(path, folder / f"v8-{path.name}")
    for repository in REPOSITORIES:
        for path in sorted((V8 / repository).glob("LICENSE*")):
            if path.is_file():
                shutil.copy(path, folder / f"{repository.replace('third_party/', '').replace('/', '-')}-{path.name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--clean", action="store_true", help="removes work/ once the archive is made")
    parser.add_argument("--configure-only", action="store_true", help="stops before the build, which is long")
    arguments = parser.parse_args()
    system, processor = system_name()
    # Windows: the Visual Studio of this computer, and not the one of Google.
    os.environ["DEPOT_TOOLS_WIN_TOOLCHAIN"] = "0"
    deps = fetch_sources()
    fetch_clang(deps, system, processor)
    gn = fetch_gn(deps, system, processor)
    configure(gn, system, processor)
    if arguments.configure_only:
        return
    build()
    pack(gn, system, processor)
    if arguments.clean:
        shutil.rmtree(WORK)


if __name__ == "__main__":
    main()
