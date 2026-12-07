#!/usr/bin/env python3
"""Create a candidate binary ZIP, corresponding sources, checksums and real Podspec.

This command performs no build or upload. It never marks an untested candidate as a release.
The only source roots it reads are the explicitly provided upstream and this distribution repo.
"""

import argparse
import datetime
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("verify_frameworks", ROOT / "scripts/verify-frameworks.py")
verification = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verification)
POD_NAME = "FFmpegKitNextIOS-GPL"
REPOSITORY = "1401788197/ffmpeg-kit-next-ios"
UPSTREAM_COMMIT = "9f04bf1e3c97def70b98e198cb80a57b43ef5b45"
SOURCE_NAMES = {"ffmpeg", "x264", "kvazaar", "config"}
SOURCE_SUFFIXES = {".c", ".h", ".m", ".mm", ".cc", ".cpp", ".hpp", ".S", ".s", ".asm", ".inc", ".in", ".sh", ".pl", ".py", ".awk"}
BUILD_SUFFIXES = {".a", ".o", ".obj", ".dylib", ".so", ".dll", ".exe", ".zip"}


def run(*args, binary=False, cwd=None):
    result = subprocess.run(args, check=True, capture_output=True, cwd=cwd)
    return result.stdout if binary else result.stdout.decode().strip()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def safe_source_name(name):
    path = Path(name)
    if path.is_absolute() or ".." in path.parts or ".git" in path.parts:
        raise ValueError(f"Unsafe source path: {name}")
    if path.suffix in BUILD_SUFFIXES or any(item.endswith((".framework", ".xcframework")) for item in path.parts):
        raise ValueError(f"Compiled artifact in tracked source: {name}")
    return path


def extract_git_archive(data, destination):
    """Only extract regular source files and safe in-tree symlinks from git archive."""
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
        members = archive.getmembers()
        for item in members:
            relative = safe_source_name(item.name)
            if not (item.isfile() or item.isdir() or item.issym()):
                raise ValueError(f"Unsupported archive entry: {item.name}")
            if item.issym():
                target = (destination / relative.parent / item.linkname).resolve()
                if not target.is_relative_to(destination.resolve()):
                    raise ValueError(f"External source symlink: {item.name}")
            archive.extract(item, destination)


def source_snapshot(repo, expected_commit, destination, patch_path):
    actual = run("git", "-C", str(repo), "rev-parse", "HEAD")
    if actual != expected_commit or not re.fullmatch(r"[0-9a-f]{40}", expected_commit):
        raise ValueError(f"Source commit mismatch for {repo.name}")
    tracked_entries = []
    tree = run("git", "-C", str(repo), "ls-tree", "-r", "-z", "HEAD", binary=True).decode()
    for item in filter(None, tree.split("\0")):
        metadata, name = item.split("\t", 1)
        mode, kind, object_sha = metadata.split()
        safe_source_name(name)
        tracked_entries.append({"path": name, "mode": mode, "kind": kind, "object": object_sha})
    extract_git_archive(run("git", "-C", str(repo), "archive", "--format=tar", "HEAD", binary=True), destination)
    numstat = run("git", "-C", str(repo), "diff", "--numstat", "HEAD")
    if any(line.startswith("-\t") for line in numstat.splitlines()):
        raise ValueError(f"Binary source modifications require explicit handling: {repo.name}")
    patch = run("git", "-C", str(repo), "diff", "--no-ext-diff", "--no-renames", "HEAD", "--", binary=True)
    patch_path.parent.mkdir(parents=True, exist_ok=True)
    patch_path.write_bytes(patch)
    if patch:
        subprocess.run(["git", "apply", "--check", "--" , str(patch_path)], cwd=destination, check=True, capture_output=True)
        subprocess.run(["git", "apply", "--", str(patch_path)], cwd=destination, check=True, capture_output=True)
    added = []
    untracked = run("git", "-C", str(repo), "ls-files", "--others", "--exclude-standard", "-z", binary=True).decode().split("\0")
    for name in filter(None, untracked):
        relative = Path(name)
        if relative.suffix not in SOURCE_SUFFIXES:
            continue
        safe_source_name(name)
        source = repo / relative
        if source.is_symlink() or not source.is_file() or not source.resolve().is_relative_to(repo.resolve()):
            raise ValueError(f"Unsupported added source: {name}")
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        added.append({"path": name, "sha256": verification.sha256(source)})
    return {"commit": actual, "base_tree_sha": run("git", "-C", str(repo), "rev-parse", "HEAD^{tree}"),
            "patch_sha256": verification.sha256(patch_path), "added_source_files": added,
            "tracked_entries": tracked_entries}


def license_files(upstream, frameworks, destination):
    destination.mkdir()
    sources = {
        "GPL-3.0.txt": upstream / "tools/license/LICENSE.GPLv3",
        "FFmpegKitNext-LGPL-3.0.txt": upstream / "LICENSE",
        "x264-COPYING.txt": upstream / "src/x264/COPYING",
        "kvazaar-LICENSE.txt": upstream / "src/kvazaar/LICENSE",
        "kvazaar-threadwrapper-LICENSE.txt": upstream / "src/kvazaar/src/threadwrapper/LICENSE",
        "FFmpeg-LICENSE.md": upstream / "src/ffmpeg/LICENSE.md",
        "distribution-MIT.txt": ROOT / "LICENSE",
    }
    for source in sorted((upstream / "src/kvazaar").glob("LICENSE.*")):
        sources[f"kvazaar-{source.name}.txt"] = source
    for source in sorted((upstream / "src/ffmpeg").glob("COPYING*")):
        sources[f"FFmpeg-{source.name}.txt"] = source
    if not any(name.startswith("FFmpeg-COPYING") for name in sources):
        raise ValueError("Missing FFmpeg license texts")
    for source in sorted(frameworks.glob("**/LICENSE*")):
        if not source.is_file():
            continue
        name = f"bundled-{source.name}.txt"
        if name in sources and sources[name].read_bytes() != source.read_bytes():
            raise ValueError(f"Conflicting bundled license texts: {source.name}")
        sources[name] = source
    records = []
    for name, source in sorted(sources.items()):
        if not source.is_file() or source.stat().st_size < 20:
            raise ValueError(f"Missing or empty license: {source}")
        shutil.copyfile(source, destination / name)
        records.append({"file": f"LICENSES/{name}", "sha256": verification.sha256(destination / name)})
    return records


def podspec(version, tag, filename, checksum):
    return f"""# Generated from a real candidate ZIP. Publish this file only with matching immutable assets.
Pod::Spec.new do |s|
  s.name = '{POD_NAME}'
  s.version = '{version}'
  s.summary = 'FFmpegKitNext iOS dynamic XCFrameworks with x264 and kvazaar (GPL).'
  s.homepage = 'https://github.com/{REPOSITORY}'
  s.author = {{ 'Jackson' => 'https://github.com/1401788197' }}
  s.license = {{ :type => 'GPL-3.0-or-later', :file => 'LICENSES/GPL-3.0.txt' }}
  s.ios.deployment_target = '15.0'
  s.source = {{
    :http => 'https://github.com/{REPOSITORY}/releases/download/{tag}/{filename}',
    :sha256 => '{checksum}'
  }}
  s.vendored_frameworks = 'Frameworks/*.xcframework'
  s.module_name = 'ffmpegkit'
  s.preserve_paths = 'LICENSES/*', 'BUILD-MANIFEST.json'
end
"""


def validate_record(record):
    if record.get("build_status") != "succeeded":
        raise ValueError("Packaging requires a completed successful build record")
    if record.get("upstream_commit") != UPSTREAM_COMMIT:
        raise ValueError("Unexpected upstream commit; update the reviewed pin before packaging")
    version = record.get("distribution_version", "9.0.2.1")
    if not re.fullmatch(r"\d+(?:\.\d+){2,3}", version):
        raise ValueError("Invalid distribution_version")
    if record.get("pod_name", POD_NAME) != POD_NAME or record.get("tag", f"v{version}") != f"v{version}":
        raise ValueError("Pod name / tag mismatch")
    commits = record.get("source_commits", {})
    if set(commits) != SOURCE_NAMES:
        raise ValueError(f"Source inventory must match enabled external components: {sorted(SOURCE_NAMES)}")
    command = record.get("build_command")
    if not isinstance(command, list) or not all(isinstance(item, str) for item in command):
        raise ValueError("build_command must contain the exact argument array")
    required = {"--enable-gpl", "--enable-lib-x264", "--enable-lib-kvazaar", "--target=15.0",
                "--enable-lib-ios-videotoolbox", "--enable-lib-ios-audiotoolbox"}
    if not required.issubset(command):
        raise ValueError(f"Required build options missing: {sorted(required - set(command))}")
    if not record.get("xcode_version") or not record.get("sdk_versions"):
        raise ValueError("Missing actual toolchain versions")
    return version


def package(args):
    upstream, frameworks = args.upstream.resolve(), args.frameworks.resolve()
    record = json.loads(args.build_record.read_text())
    version = validate_record(record)
    tag = f"v{version}"
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    binary_name = f"{POD_NAME}-{version}.zip"
    source_name = f"{POD_NAME}-{version}-sources.tar.gz"
    names = [binary_name, source_name, f"{POD_NAME}.podspec", "SHA256SUMS", "BUILD-MANIFEST.json"]
    if any((output / name).exists() for name in names):
        raise ValueError("Output assets already exist; choose a new empty output directory")
    with tempfile.TemporaryDirectory(prefix="ffmpeg-kit-package-") as temporary:
        work = Path(temporary)
        binary = work / "binary"
        binary.mkdir()
        binary_frameworks = binary / "Frameworks"
        binary_frameworks.mkdir()
        for framework in sorted(frameworks.glob("*.xcframework")):
            shutil.copytree(framework, binary_frameworks / framework.name, symlinks=True)
        static = verification.verify(binary_frameworks)
        licenses = license_files(upstream, frameworks, binary / "LICENSES")
        source_root = work / "sources"
        source_root.mkdir()
        source_upstream = source_root / "ffmpeg-kit-next"
        source_records = {"ffmpeg-kit-next": source_snapshot(upstream, record["upstream_commit"], source_upstream, source_root / "patches/ffmpeg-kit-next.patch")}
        for name, commit in sorted(record["source_commits"].items()):
            relative = Path(".tmp/source/config") if name == "config" else Path("src") / name
            source_records[name] = source_snapshot(upstream / relative, commit, source_upstream / relative,
                                                    source_root / "patches" / f"{name}.patch")
        inventory = {name: item.pop("tracked_entries") for name, item in source_records.items()}
        write_json(source_root / "SOURCE-INVENTORY.json", inventory)
        distribution = source_root / "distribution"
        distribution.mkdir()
        # Explicit allowlist: never recursively scoop up a workstation or application directory.
        for relative in ("scripts", "config", "smoke", "LICENSE", "README.md", "docs/distribution.md"):
            source = ROOT / relative
            if source.is_dir():
                shutil.copytree(source, distribution / relative, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            elif source.is_file():
                (distribution / relative).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, distribution / relative)
        public_record = {key: record[key] for key in ("build_command", "xcode_version", "sdk_versions", "enabled_libraries", "validation", "tool_versions") if key in record}
        manifest = {
            "schema_version": 1, "status": "candidate", "pod_name": POD_NAME,
            "distribution_version": version, "upstream_version": "9.0.2", "tag": tag,
            "created_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "license": "GPL-3.0-or-later", "deployment_target": "15.0", "module_name": "ffmpegkit",
            "build": public_record, "sources": source_records, "licenses": licenses,
            "static_verification": static,
            "source_inventory_sha256": verification.sha256(source_root / "SOURCE-INVENTORY.json"),
            "runtime_validation": record.get("validation", {"runtime_status": "not_run"}),
            "notice": "Candidate packaging is not proof of runtime compatibility or a published release.",
        }
        write_json(binary / "BUILD-MANIFEST.json", manifest)
        write_json(source_root / "BUILD-MANIFEST.json", manifest)
        (source_root / "SOURCE-NOTES.txt").write_text(
            "Corresponding sources for the candidate binary. Each directory contains the pinned Git tree with recorded text patches already applied, plus listed added source files.\n"
            "Original text patches and commit identifiers are retained for audit; do not apply the patches a second time.\n"
            "The distribution/scripts and distribution/config directories contain the packaging/build inputs. Xcode and external host build tools are not redistributed.\n"
            "Offline source preparation: python3 distribution/scripts/rebuild-from-source.py --prepare-only\n"
            "Offline source rebuild: python3 distribution/scripts/rebuild-from-source.py\n"
            "The offline entry point reconstructs temporary Git metadata for the exact original base trees, while retaining the already-patched working files. Synthetic commit IDs are explicitly different from the original upstream commit IDs.\n"
            "The original Git tree hashes are verified before building; source snapshots are not patched a second time. Submodule Git tree entries are retained as metadata; unpopulated test-only submodules are not downloaded or used by the SDK build.\n"
            "Generated objects, caches, logs, credentials, Git metadata, application source and private media are excluded.\n"
        )
        # ditto preserves framework symlinks and file modes without AppleDouble metadata.
        run("ditto", "-c", "-k", "--norsrc", "--noextattr", "--noqtn", str(binary), str(work / binary_name))
        with tarfile.open(work / source_name, "w:gz", format=tarfile.PAX_FORMAT) as archive:
            archive.add(source_root, arcname=f"{POD_NAME}-{version}-sources", recursive=True)
        checksum = verification.sha256(work / binary_name)
        (work / f"{POD_NAME}.podspec").write_text(podspec(version, tag, binary_name, checksum))
        run("ruby", "-c", str(work / f"{POD_NAME}.podspec"))
        write_json(work / "BUILD-MANIFEST.json", manifest)
        (work / "SHA256SUMS").write_text("".join(f"{verification.sha256(work / name)}  {name}\n" for name in names if name != "SHA256SUMS"))
        for name in names:
            shutil.copyfile(work / name, output / name)
    return {"status": "candidate", "output": str(output), "files": names, "binary_sha256": checksum}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, required=True)
    parser.add_argument("--frameworks", type=Path, required=True)
    parser.add_argument("--build-record", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    print(json.dumps(package(args), indent=2))


if __name__ == "__main__":
    main()
