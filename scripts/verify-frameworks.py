#!/usr/bin/env python3
"""Read-only validation of the actual iOS dynamic XCFramework binaries."""

import argparse
import hashlib
import json
from pathlib import Path
import plistlib
import re
import subprocess


REQUIRED_FRAMEWORKS = {
    "ffmpegkit", "libavcodec", "libavdevice", "libavfilter", "libavformat",
    "libavutil", "libswresample", "libswscale",
}
REQUIRED_SLICES = {("ios", "arm64"), ("simulator", "arm64"), ("simulator", "x86_64")}


def command(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout.strip()


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def version_tuple(value):
    if not re.fullmatch(r"\d+(?:\.\d+){0,2}", value):
        raise ValueError(f"Invalid deployment version: {value!r}")
    return tuple(int(item) for item in value.split(".")) + (0,) * (3 - len(value.split(".")))


def parse_build_version(load_commands):
    """Parse per-architecture LC_BUILD_VERSION, avoiding plist-only assertions."""
    block = re.search(r"cmd LC_BUILD_VERSION\s+(.+?)(?=Load command \d+|\Z)", load_commands, re.S)
    if not block:
        raise ValueError("Missing LC_BUILD_VERSION in a current-toolchain binary")
    platform = re.search(r"^\s*platform\s+(\S+)", block.group(1), re.M)
    minimum = re.search(r"^\s*minos\s+(\S+)", block.group(1), re.M)
    sdk = re.search(r"^\s*sdk\s+(\S+)", block.group(1), re.M)
    if not all((platform, minimum, sdk)):
        raise ValueError("Incomplete LC_BUILD_VERSION")
    platforms = {"2": "ios", "IOS": "ios", "7": "simulator", "IOSSIMULATOR": "simulator"}
    name = platforms.get(platform.group(1).upper())
    if not name:
        raise ValueError(f"Unexpected Mach-O platform: {platform.group(1)}")
    return {"platform": name, "minimum_os": minimum.group(1), "sdk": sdk.group(1)}


def parse_dependencies(otool_output):
    return [match.group(1) for line in otool_output.splitlines()
            if (match := re.match(r"\s+(\S+)\s+\(compatibility version", line))]


def validate_dependency(dependency, names):
    if dependency.startswith(("/System/Library/Frameworks/", "/usr/lib/")):
        return
    match = re.fullmatch(r"@rpath/([A-Za-z0-9_]+)\.framework/\1", dependency)
    if match and match.group(1) in names:
        return
    raise ValueError(f"Unbundled or nonportable dynamic dependency: {dependency}")


def verify(root, deployment_target="15.0"):
    root = Path(root).resolve()
    frameworks = sorted(root.glob("*.xcframework"))
    names = {item.stem for item in frameworks}
    if names != REQUIRED_FRAMEWORKS:
        raise ValueError(f"Framework set mismatch; missing={sorted(REQUIRED_FRAMEWORKS - names)}, "
                         f"unexpected={sorted(names - REQUIRED_FRAMEWORKS)}")
    results = []
    for xcframework in frameworks:
        for entry in xcframework.rglob("*"):
            if entry.is_symlink() and not entry.resolve().is_relative_to(xcframework.resolve()):
                raise ValueError(f"External framework symlink: {entry.relative_to(root)}")
        with (xcframework / "Info.plist").open("rb") as stream:
            info = plistlib.load(stream)
        observed = set()
        slices = []
        for library in info.get("AvailableLibraries", []):
            if library.get("SupportedPlatform") != "ios":
                raise ValueError(f"Non-iOS library in {xcframework.name}")
            variant = library.get("SupportedPlatformVariant", "ios")
            if variant not in ("ios", "simulator"):
                raise ValueError(f"Unexpected variant {variant} in {xcframework.name}")
            identifier, relative = library["LibraryIdentifier"], library["LibraryPath"]
            framework = (xcframework / identifier / relative).resolve()
            if not framework.is_relative_to(xcframework) or framework.suffix != ".framework":
                raise ValueError(f"Invalid framework path: {relative}")
            with (framework / "Info.plist").open("rb") as stream:
                framework_info = plistlib.load(stream)
            executable = framework_info.get("CFBundleExecutable", framework.stem)
            binary = (framework / executable).resolve()
            if not binary.is_relative_to(framework) or not binary.is_file():
                raise ValueError(f"Invalid executable: {xcframework.name}/{identifier}")
            actual_archs = set(command("xcrun", "lipo", "-archs", str(binary)).split())
            if actual_archs != set(library["SupportedArchitectures"]):
                raise ValueError(f"Plist/Mach-O architecture mismatch: {binary}")
            for arch in sorted(actual_archs):
                key = (variant, arch)
                if key in observed:
                    raise ValueError(f"Duplicate slice: {xcframework.name} {key}")
                observed.add(key)
                header = command("xcrun", "otool", "-arch", arch, "-hv", str(binary))
                if not re.search(r"\bDYLIB\b", header):
                    raise ValueError(f"Expected a dynamic framework: {xcframework.name} {key}")
                build = parse_build_version(command("xcrun", "otool", "-arch", arch, "-l", str(binary)))
                if build["platform"] != variant:
                    raise ValueError(f"Plist/Mach-O platform mismatch: {xcframework.name} {key}")
                if version_tuple(build["minimum_os"]) > version_tuple(deployment_target):
                    raise ValueError(f"Deployment version too new: {xcframework.name} {key}: {build['minimum_os']}")
                dependencies = parse_dependencies(command("xcrun", "otool", "-arch", arch, "-L", str(binary)))
                expected_id = f"@rpath/{framework.name}/{executable}"
                if not dependencies or dependencies[0] != expected_id:
                    raise ValueError(f"Invalid install name: {xcframework.name} {key}: {dependencies[:1]}")
                for dependency in dependencies:
                    validate_dependency(dependency, names)
                slices.append({"identifier": identifier, "architecture": arch, **build,
                               "binary": str(binary.relative_to(root)), "sha256": sha256(binary),
                               "dependencies": dependencies})
            if framework.stem == "ffmpegkit":
                modulemap = (framework / "Modules/module.modulemap").read_text()
                if not re.search(r"\bframework\s+module\s+ffmpegkit\b", modulemap):
                    raise ValueError("ffmpegkit module name was not found in module.modulemap")
        if observed != REQUIRED_SLICES:
            raise ValueError(f"Slice set mismatch in {xcframework.name}: {sorted(observed)}")
        results.append({"name": xcframework.stem, "linkage": "dynamic", "slices": slices})
    return {"status": "passed", "deployment_target": deployment_target, "frameworks": results,
            "scope": "Static structure, architecture, Mach-O platform, deployment version and dynamic dependencies; not runtime validation."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frameworks", type=Path)
    parser.add_argument("--deployment-target", default="15.0")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = verify(args.frameworks, args.deployment_target)
    payload = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.write_text(payload)
    else:
        print(payload, end="")


if __name__ == "__main__":
    main()
