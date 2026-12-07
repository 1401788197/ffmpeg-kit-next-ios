#!/usr/bin/env python3
"""Build and run a synthetic SDK probe on an explicitly selected iOS Simulator."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
BUNDLE_ID = "org.ffmpegkitnext.distribution.smoke"
APP_NAME = "FFmpegKitNextSmoke"
REQUIRED_FRAMEWORKS = {
    "ffmpegkit", "libavcodec", "libavdevice", "libavfilter", "libavformat",
    "libavutil", "libswresample", "libswscale",
}


def run(command, *, log=None, timeout=180, capture=False):
    print("Running:", " ".join(str(part) for part in command), flush=True)
    if log:
        with log.open("w") as stream:
            subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT,
                           check=True, timeout=timeout, text=True)
        return ""
    process = subprocess.run(command, check=True, timeout=timeout, text=True,
                             stdout=subprocess.PIPE if capture else None)
    return process.stdout.strip() if capture else ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frameworks", type=Path, required=True,
                        help="Directory containing the complete XCFramework collection")
    parser.add_argument("--simulator", required=True, help="Explicit iOS Simulator UDID; no device is selected automatically")
    parser.add_argument("--output", type=Path, default=ROOT / "build/smoke")
    args = parser.parse_args()
    if sys.platform != "darwin":
        parser.error("macOS with Xcode and an installed iOS Simulator runtime is required")
    for tool in ["xcodegen", "xcodebuild", "xcrun"]:
        if not shutil.which(tool):
            parser.error(f"Required tool is missing: {tool}")
    frameworks = sorted(args.frameworks.resolve().glob("*.xcframework"))
    names = {path.stem for path in frameworks}
    if not REQUIRED_FRAMEWORKS.issubset(names):
        parser.error("Incomplete XCFramework collection: " + ", ".join(sorted(REQUIRED_FRAMEWORKS - names)))
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    result_path = output / "smoke-result.json"
    # A failed rerun must never leave a previous success at the requested path.
    if result_path.exists():
        result_path.unlink()
    devices = json.loads(run(["xcrun", "simctl", "list", "devices", "--json"], capture=True))
    selected = None
    for runtime, entries in devices["devices"].items():
        for device in entries:
            if device["udid"] == args.simulator:
                if "iOS" not in runtime or not device.get("isAvailable"):
                    parser.error("The selected simulator must be an available iOS device")
                selected = device
    if selected is None:
        parser.error("The requested simulator UDID was not found")
    spec = {
        "name": APP_NAME,
        "options": {"deploymentTarget": {"iOS": "15.0"}},
        "settings": {"base": {"CODE_SIGNING_ALLOWED": "NO", "CLANG_ENABLE_OBJC_ARC": "YES"}},
        "targets": {APP_NAME: {
            "type": "application", "platform": "iOS",
            "sources": [{"path": str(ROOT / "smoke/App.m")}],
            "settings": {"base": {
                "PRODUCT_BUNDLE_IDENTIFIER": BUNDLE_ID, "TARGETED_DEVICE_FAMILY": "1,2",
                "LD_RUNPATH_SEARCH_PATHS": "$(inherited) @executable_path/Frameworks",
                "ENABLE_USER_SCRIPT_SANDBOXING": "NO",
            }},
            "info": {"path": str(output / "Info.plist"), "properties": {
                "CFBundleDisplayName": "FFmpeg SDK Probe", "UILaunchScreen": {},
                "CFBundleShortVersionString": "1.0", "CFBundleVersion": "1",
            }},
            "dependencies": [{"framework": str(path), "embed": True, "codeSign": False}
                             for path in frameworks],
        }},
        "schemes": {APP_NAME: {"build": {"targets": {APP_NAME: "all"}}}},
    }
    spec_path = output / "project.json"
    spec_path.write_text(json.dumps(spec, indent=2) + "\n")
    run(["xcodegen", "generate", "--spec", str(spec_path), "--project", str(output)],
        log=output / "generate.log")
    run(["xcodebuild", "-project", str(output / f"{APP_NAME}.xcodeproj"), "-scheme", APP_NAME,
         "-configuration", "Debug", "-sdk", "iphonesimulator", "-destination", f"id={args.simulator}",
         "-derivedDataPath", str(output / "DerivedData"), "CODE_SIGNING_ALLOWED=NO", "build"],
        log=output / "build.log", timeout=600)
    if selected["state"] != "Booted":
        run(["xcrun", "simctl", "boot", args.simulator])
    run(["xcrun", "simctl", "bootstatus", args.simulator, "-b"], timeout=180)
    application = output / f"DerivedData/Build/Products/Debug-iphonesimulator/{APP_NAME}.app"
    run(["xcrun", "simctl", "install", args.simulator, str(application)])
    container = Path(run(["xcrun", "simctl", "get_app_container", args.simulator, BUNDLE_ID, "data"], capture=True))
    device_result = container / "Documents/smoke-result.json"
    if device_result.exists():
        device_result.unlink()
    launch_error = None
    try:
        run(["xcrun", "simctl", "launch", "--terminate-running-process", "--console",
             args.simulator, BUNDLE_ID], log=output / "run.log", timeout=120)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        launch_error = str(exc)
    if not device_result.is_file():
        raise RuntimeError(f"No fresh runtime result; inspect {output / 'run.log'}; {launch_error or ''}")
    # This result is intentionally local: it contains simulator identity. A
    # release manifest must copy only the checks/capabilities it needs.
    result = json.loads(device_result.read_text())
    result["runtime"] = {"platform": "iOS Simulator", "device_name": selected["name"],
                         "simulator_udid": args.simulator}
    if launch_error:
        result["passed"] = False
        result["driver_failure"] = launch_error
    result_path.write_text(json.dumps(result, indent=2) + "\n")
    print(f"Runtime result: {result_path}")
    print(json.dumps({"passed": result.get("passed"), "checks": result.get("checks"),
                      "failure": result.get("failure")}, indent=2))
    if result.get("passed") is not True:
        raise RuntimeError("SDK runtime smoke failed")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        sys.exit(str(error))
