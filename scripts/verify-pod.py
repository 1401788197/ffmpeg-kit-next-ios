#!/usr/bin/env python3
"""Install the exact candidate ZIP using CocoaPods and compile a clean Swift consumer.

The official release Podspec is never edited. A local copy substitutes only its
download URL, retaining the original SHA-256. No app or simulator is launched.
"""
import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parents[1]
NAME = "FFmpegPodConsumer"
POD = "FFmpegKitNextIOS-GPL"
FRAMEWORKS = {"ffmpegkit", "libavcodec", "libavdevice", "libavfilter", "libavformat",
              "libavutil", "libswresample", "libswscale"}


def run(command, *, cwd, env, log=None, capture=False, timeout=600):
    print("Running:", " ".join(map(str, command)), flush=True)
    if log:
        with log.open("w") as stream:
            subprocess.run(command, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT,
                           check=True, timeout=timeout, text=True)
        return ""
    result = subprocess.run(command, cwd=cwd, env=env, check=True, timeout=timeout, text=True,
                            stdout=subprocess.PIPE if capture else None)
    return result.stdout.strip() if capture else ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, required=True, help="Explicit candidate distribution directory")
    parser.add_argument("--output", type=Path, default=ROOT / "build/pod-consumer")
    parser.add_argument("--ruby", default=shutil.which("ruby"), help="Ruby interpreter with CocoaPods installed")
    args = parser.parse_args()
    if sys.platform != "darwin":
        parser.error("macOS with Xcode is required")
    for tool in ["xcodegen", "xcodebuild", "xcrun", "pod"]:
        if not shutil.which(tool):
            parser.error(f"Required tool is missing: {tool}")
    if not args.ruby:
        parser.error("Ruby with CocoaPods installed is required")
    distribution = args.dist.resolve(strict=True)
    original_spec = distribution / f"{POD}.podspec"
    original_text = original_spec.read_text()
    sha_match = re.search(r":sha256\s*=>\s*'([0-9a-f]{64})'", original_text)
    http_match = re.search(r":http\s*=>\s*'([^']+)'", original_text)
    version_match = re.search(r"s\.version\s*=\s*'([^']+)'", original_text)
    if not (sha_match and http_match and version_match):
        parser.error("Candidate Podspec must contain a real HTTP source, SHA-256 and version")
    archive_name = Path(unquote(urlparse(http_match.group(1)).path)).name
    archive = distribution / archive_name
    if not archive.is_file() or archive.suffix != ".zip" or archive.is_symlink():
        parser.error("Podspec source must identify a regular ZIP inside the given distribution")
    actual_sha = hashlib.sha256(archive.read_bytes()).hexdigest()
    if actual_sha != sha_match.group(1):
        parser.error("Candidate ZIP SHA-256 differs from the original Podspec")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    result_path = output / "pod-validation.json"
    if result_path.exists():
        result_path.unlink()
    environment = os.environ.copy()
    environment.update({"COCOAPODS_DISABLE_STATS": "true", "CP_HOME_DIR": str(output / "cocoapods-home"),
                        "CP_CACHE_DIR": str(output / "cocoapods-cache")})
    # Invoke the selected interpreter explicitly; pod's env-ruby shebang can
    # otherwise select the macOS system Ruby inside a different shell setup.
    pod_command = [str(Path(args.ruby).resolve()), shutil.which("pod")]
    run([*pod_command, "--version"], cwd=output, env=environment)
    served = []

    class CandidateHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            if unquote(urlparse(self.path).path) != "/" + archive_name:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(archive.stat().st_size))
            self.end_headers()
            with archive.open("rb") as stream:
                shutil.copyfileobj(stream, self.wfile)
            served.append(archive_name)

        def log_message(self, *unused):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), CandidateHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        local_url = f"http://127.0.0.1:{server.server_port}/{archive_name}"
        local_text = original_text[:http_match.start(1)] + local_url + original_text[http_match.end(1):]
        local_spec = output / f"{POD}.local.podspec"
        local_spec.write_text(local_text)
        project = {
            "name": NAME, "options": {"deploymentTarget": {"iOS": "15.0"}},
            "settings": {"base": {"CODE_SIGNING_ALLOWED": "NO", "SWIFT_VERSION": "5.0"}},
            "targets": {NAME: {
                "type": "application", "platform": "iOS",
                "sources": [{"path": str(ROOT / "smoke/Consumer.swift")}],
                "settings": {"base": {"PRODUCT_BUNDLE_IDENTIFIER": "org.ffmpegkitnext.distribution.podconsumer",
                                        "TARGETED_DEVICE_FAMILY": "1,2"}},
                "info": {"path": str(output / "Info.plist"), "properties": {"UILaunchScreen": {}}},
            }},
            "schemes": {NAME: {"build": {"targets": {NAME: "all"}}}},
        }
        spec_path = output / "project.json"
        spec_path.write_text(json.dumps(project, indent=2) + "\n")
        run(["xcodegen", "generate", "--spec", str(spec_path), "--project", str(output)],
            cwd=output, env=environment, log=output / "generate.log")
        (output / "Podfile").write_text(
            "platform :ios, '15.0'\n"
            "source 'https://cdn.cocoapods.org/'\n"
            "install! 'cocoapods', :warn_for_unused_master_specs_repo => false\n"
            f"project '{NAME}.xcodeproj'\n"
            f"target '{NAME}' do\n"
            "  use_frameworks!\n"
            f"  pod '{POD}', :podspec => './{local_spec.name}'\n"
            "end\n"
        )
        run([*pod_command, "install", "--no-ansi"], cwd=output, env=environment,
            log=output / "pod-install.log")
        # Verify the local spec retained the source checksum through CocoaPods.
        installed_spec = json.loads((output / f"Pods/Local Podspecs/{POD}.podspec.json").read_text())
        if installed_spec["source"]["sha256"] != actual_sha:
            raise RuntimeError("Installed CocoaPods spec lost the expected ZIP checksum")
        run(["xcodebuild", "-workspace", str(output / f"{NAME}.xcworkspace"), "-scheme", NAME,
             "-configuration", "Debug", "-sdk", "iphonesimulator", "-destination", "generic/platform=iOS Simulator",
             "-derivedDataPath", str(output / "DerivedData"), "CODE_SIGNING_ALLOWED=NO", "ONLY_ACTIVE_ARCH=NO", "build"],
            cwd=output, env=environment, log=output / "build.log", timeout=900)
        product = output / f"DerivedData/Build/Products/Debug-iphonesimulator/{NAME}.app"
        embedded = {path.stem for path in (product / "Frameworks").glob("*.framework")}
        if not FRAMEWORKS.issubset(embedded):
            raise RuntimeError("Consumer app did not embed every required dynamic framework")
        architectures = run(["xcrun", "lipo", "-archs", str(product / NAME)], cwd=output,
                            env=environment, capture=True).split()
        if not {"arm64", "x86_64"}.issubset(set(architectures)):
            raise RuntimeError(f"Consumer was not built for both simulator architectures: {architectures}")
        result = {
            "schema_version": 1, "passed": True, "pod": POD, "version": version_match.group(1),
            "binary_sha256": actual_sha, "source_sha256_preserved": True,
            "local_http_download_requests": len(served), "architectures": architectures,
            "embedded_frameworks": sorted(embedded),
            "validation": {"pod_install": "passed", "swift_module_import": "passed",
                           "async_session_probe_statistics_api_compile": "passed", "simulator_link": "passed"},
            "scope": "local HTTP candidate download and clean Swift simulator build; public Release URL and app runtime not exercised",
        }
        result_path.write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result, indent=2))
        print(f"Consumer result: {result_path}")
    finally:
        server.shutdown()
        server.server_close()
    if original_spec.read_text() != original_text:
        raise RuntimeError("Original distribution Podspec changed during verification")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        sys.exit(str(error))
