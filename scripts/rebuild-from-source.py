#!/usr/bin/env python3
"""Rebuild an extracted corresponding-source archive without fetching source repositories.

Original source SHA references remain in BUILD-MANIFEST.json. The temporary local Git
commits created here are synthetic tooling metadata, not the upstream commits.
No global Git configuration is changed, and existing Git repositories are not replaced.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def clean_environment():
    gnu_sed = shutil.which("gsed")
    if not gnu_sed:
        raise RuntimeError("Missing build tool: GNU sed (gsed). Install gnu-sed before preparing or rebuilding the source archive.")
    environment = {key: os.environ[key] for key in ("HOME", "PATH", "TMPDIR", "USER", "LOGNAME", "DEVELOPER_DIR") if key in os.environ}
    environment.update({"LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "SED": gnu_sed})
    return environment


def git(repo, *arguments, input_bytes=None):
    # Synthetic source metadata is self-contained: it does not use workstation Git
    # credentials, global signing settings, hooks, or the author's personal identity.
    environment = clean_environment()
    environment.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                        "GIT_AUTHOR_NAME": "Source archive", "GIT_AUTHOR_EMAIL": "source-archive@localhost",
                        "GIT_COMMITTER_NAME": "Source archive", "GIT_COMMITTER_EMAIL": "source-archive@localhost"})
    result = subprocess.run(["git", "-C", str(repo), *arguments], input=input_bytes, capture_output=True,
                            check=True, env=environment)
    return result.stdout.decode().strip()


def initialize_metadata(repo, source, entries, patch, tag=None):
    if (repo / ".git").exists():
        try:
            marker = git(repo, "config", "--get", "ffmpegkit.sourceArchive")
        except subprocess.CalledProcessError:
            marker = ""
        if marker != source["commit"]:
            raise ValueError(f"Refusing to replace existing Git metadata in {repo}")
        actual_tree = git(repo, "rev-parse", "HEAD^{tree}")
        if actual_tree != source["base_tree_sha"]:
            raise ValueError(f"Synthetic base tree changed in {repo}")
        return git(repo, "rev-parse", "HEAD")
    if hashlib.sha256(patch.read_bytes()).hexdigest() != source["patch_sha256"]:
        raise ValueError(f"Source patch checksum mismatch: {patch.name}")
    for added in source["added_source_files"]:
        if hashlib.sha256((repo / added["path"]).read_bytes()).hexdigest() != added["sha256"]:
            raise ValueError(f"Added source checksum mismatch: {added['path']}")
    git(repo, "init", "--initial-branch=source-archive")
    # Stage the patched files, then reverse the recorded text patch IN THE INDEX
    # ONLY. This recovers the original base tree without changing the working source.
    # Upstream's git-checkout-before-patching steps can therefore start from a clean
    # base and do not append a second copy of the FFmpegKit protocols.
    stage_paths = [item["path"] for item in entries if item["kind"] == "blob" and (repo / item["path"]).exists()]
    stage_paths += [item["path"] for item in source["added_source_files"]]
    if stage_paths:
        git(repo, "add", "--force", "--pathspec-from-file=-", "--pathspec-file-nul",
            input_bytes=b"\0".join(item.encode() for item in stage_paths) + b"\0")
    if patch.stat().st_size:
        git(repo, "apply", "--reverse", "--cached", "--check", str(patch))
        git(repo, "apply", "--reverse", "--cached", str(patch))
    for added in source["added_source_files"]:
        git(repo, "rm", "--cached", "--ignore-unmatch", "--", added["path"])
    for item in entries:
        if item["kind"] == "commit":
            git(repo, "update-index", "--add", "--cacheinfo", f"{item['mode']},{item['object']},{item['path']}")
    actual_tree = git(repo, "write-tree")
    if actual_tree != source["base_tree_sha"]:
        raise ValueError(f"Reconstructed source tree mismatch for {repo.name}: {actual_tree}")
    git(repo, "commit", "-m", "Synthetic metadata for corresponding-source rebuild; not an upstream commit")
    git(repo, "config", "ffmpegkit.sourceArchive", source["commit"])
    if tag:
        git(repo, "tag", tag)
    return git(repo, "rev-parse", "HEAD")


def prepare(root):
    manifest = json.loads((root / "BUILD-MANIFEST.json").read_text())
    inventory_path = root / "SOURCE-INVENTORY.json"
    if hashlib.sha256(inventory_path.read_bytes()).hexdigest() != manifest["source_inventory_sha256"]:
        raise ValueError("Source inventory checksum mismatch")
    inventory = json.loads(inventory_path.read_text())
    config = json.loads((root / "distribution/config/build.json").read_text())
    upstream = root / "ffmpeg-kit-next"
    components = {"ffmpeg-kit-next": {"path": ".", "ref": config["upstream"].get("ref")}, **config["sources"]}
    if set(components) != set(manifest["sources"]) or set(inventory) != set(components):
        raise ValueError("Source component inventory mismatch")
    metadata = {}
    for name, component in components.items():
        repo = (upstream / component["path"]).resolve()
        if not repo.is_relative_to(upstream.resolve()):
            raise ValueError(f"Source directory is outside the archive: {name}")
        metadata[name] = initialize_metadata(repo, manifest["sources"][name], inventory[name],
                                             root / "patches" / f"{name}.patch", component.get("ref"))
    build_command = manifest["build"]["build_command"]
    if build_command[0] != "./ios.sh" or any(item.startswith(("--redownload", "--enable-custom")) for item in build_command):
        raise ValueError("Unsupported command in offline source archive")
    # Read the actual upstream cache predicates, without invoking a download or build.
    check = 'export BASEDIR="$1"; source "$BASEDIR/scripts/function.sh"; for lib in ffmpeg x264 kvazaar; do [[ "$(library_is_downloaded "$lib")" == 0 ]] || exit 1; done; [[ -d "$BASEDIR/.tmp/source/config" ]] || exit 1; [[ "$(validate_ffmpeg_source)" == 0 ]] || exit 1'
    subprocess.run(["/bin/bash", "-c", check, "offline-source-check", str(upstream)], check=True,
                   env=clean_environment(), capture_output=True)
    result = {"metadata": "synthetic", "original_commits": {name: item["commit"] for name, item in manifest["sources"].items()},
              "synthetic_commits": metadata, "base_tree_validation": "passed", "source_cache_validation": "passed",
              "full_rebuild": "not_run"}
    (root / "OFFLINE-PREPARATION.json").write_text(json.dumps(result, indent=2) + "\n")
    return upstream, build_command, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--prepare-only", action="store_true", help="Reconstruct source metadata and validate cached sources without compiling")
    args = parser.parse_args()
    upstream, build_command, result = prepare(args.source_root.resolve())
    print(json.dumps(result, indent=2))
    if args.prepare_only:
        return
    if sys.platform != "darwin":
        raise RuntimeError("The SDK rebuild requires macOS, Xcode 26+ and the recorded host build tools")
    if (Path.home() / ".xcode.for.ffmpeg.kit.sh").exists():
        raise RuntimeError("User Xcode customization would change the recorded build")
    subprocess.run(build_command, cwd=upstream, env=clean_environment(), check=True)
    print("Offline SDK rebuild completed. Validate the new binaries before publishing; original checksums do not apply.")


if __name__ == "__main__":
    main()
