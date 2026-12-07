#!/usr/bin/env python3
"""Build pinned FFmpegKitNext sources without copying ambient credentials into logs."""
import argparse
import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def run(args, cwd=None, capture=False, env=None):
    result = subprocess.run(args, cwd=cwd, check=True, text=True,
                            stdout=subprocess.PIPE if capture else None, env=env)
    return result.stdout.strip() if capture else None


def checkout(spec, destination):
    """Fetch once and fail on an unexpected checkout instead of overwriting it."""
    if not destination.exists():
        destination.parent.mkdir(parents=True, exist_ok=True)
        if spec.get("ref"):
            run(["git", "clone", "--depth", "1", "--branch", spec["ref"],
                 "--single-branch", spec["url"], str(destination)])
        else:
            run(["git", "clone", "--no-checkout", "--depth", "1", spec["url"], str(destination)])
            run(["git", "fetch", "--depth", "1", "origin", spec["commit"]], cwd=destination)
            run(["git", "checkout", "--detach", spec["commit"]], cwd=destination)
    actual = run(["git", "rev-parse", "HEAD"], cwd=destination, capture=True)
    if actual != spec["commit"]:
        raise RuntimeError(f"Unexpected commit at {destination}: {actual}; expected {spec['commit']}")
    origin = run(["git", "remote", "get-url", "origin"], cwd=destination, capture=True)
    if origin.removesuffix(".git") != spec["url"].removesuffix(".git"):
        raise RuntimeError(f"Unexpected remote for {destination}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, default=ROOT / "build/upstream")
    parser.add_argument("--record", type=Path, default=ROOT / "build/build-record.json")
    parser.add_argument("--jobs", type=int, default=min(os.cpu_count() or 4, 8))
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if sys.platform != "darwin":
        raise RuntimeError("Apple SDK builds require macOS and Xcode 26 or later")
    config = json.loads((ROOT / "config/build.json").read_text())
    required = ["git", "xcrun", "xcodebuild", "clang", "make", "autoconf",
                "autoreconf", "automake", "glibtoolize", "pkg-config", "nasm", "gsed"]
    missing = [name for name in required if not shutil.which(name)]
    if missing:
        raise RuntimeError("Missing build tools: " + ", ".join(missing))
    xcode = run(["xcodebuild", "-version"], capture=True)
    if int(xcode.split()[1].split(".")[0]) < 26:
        raise RuntimeError("Xcode 26 or later is required")
    upstream = args.upstream.resolve()
    # The upstream script sources this user customization automatically. Reject it
    # here so a recorded release cannot silently use different compiler options.
    if (Path.home() / ".xcode.for.ffmpeg.kit.sh").exists():
        raise RuntimeError("Move ~/.xcode.for.ffmpeg.kit.sh aside before a reproducible release build")
    checkout(config["upstream"], upstream)
    for spec in config["sources"].values():
        checkout(spec, upstream / spec["path"])
    record = {
        "distribution_version": config["distribution_version"], "pod_name": config["pod_name"],
        "tag": config["tag"], "upstream_commit": config["upstream"]["commit"],
        "source_commits": {key: value["commit"] for key, value in config["sources"].items()},
        "build_command": ["./ios.sh", *config["arguments"], f"--jobs={args.jobs}"],
        "xcode_version": xcode,
        "sdk_versions": {sdk: run(["xcrun", "--sdk", sdk, "--show-sdk-version"], capture=True)
                         for sdk in ["iphoneos", "iphonesimulator"]},
        "enabled_libraries": [arg.removeprefix("--enable-lib-") for arg in config["arguments"]
                              if arg.startswith("--enable-lib-")],
        "tool_versions": {}, "validation": {"runtime": "not_run", "consumer_pod_install": "not_run"},
        "build_status": "prepared"
    }
    for tool in ["autoconf", "automake", "glibtoolize", "pkg-config", "nasm", "gsed"]:
        record["tool_versions"][tool] = run([tool, "--version"], capture=True).splitlines()[0]
    args.record.parent.mkdir(parents=True, exist_ok=True)

    def save():
        args.record.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n")

    save()
    if args.prepare_only:
        print(f"Pinned sources ready. Build record: {args.record}")
        return
    # Upstream prints its environment into build.log; never inherit tokens,
    # credential variables or package-manager settings from the caller.
    build_env = {key: os.environ[key] for key in ["HOME", "PATH", "TMPDIR", "USER", "LOGNAME"]
                 if key in os.environ}
    build_env.update({"LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "SED": shutil.which("gsed")})
    if "DEVELOPER_DIR" in os.environ:
        build_env["DEVELOPER_DIR"] = os.environ["DEVELOPER_DIR"]
    record["started_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    record["build_status"] = "running"
    save()
    try:
        run(record["build_command"], cwd=upstream, env=build_env)
    except subprocess.CalledProcessError:
        record["build_status"] = "failed"
        save()
        raise
    record["build_status"] = "succeeded"
    record["finished_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    save()
    print(f"Build completed. Record: {args.record}")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
