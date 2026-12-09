"""Apply the reviewed Tela patch only to a clean checkout at the pinned commit."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
MANIFEST = json.loads((HERE / "manifest.json").read_bytes())
PATCH = HERE / "bridge-v0.5.1.patch"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--check", action="store_true", help="Do not modify the checkout")
    options = parser.parse_args()
    source = options.source.resolve(strict=True)

    def git(*args):
        return subprocess.check_output(["git", "-C", str(source), *args], text=True).strip()

    if hashlib.sha256(PATCH.read_bytes()).hexdigest() != MANIFEST["patch_sha256"]:
        raise SystemExit("Patch SHA-256 mismatch. Fetch a clean copy with LF line endings.")
    if git("rev-parse", "--show-prefix") or git("rev-parse", "HEAD") != MANIFEST["base"]:
        raise SystemExit("Expected the root of a clean Tela v0.5.1 checkout at " + MANIFEST["base"])
    if git("status", "--porcelain"):
        raise SystemExit("Checkout contains changes. Use a separate clean clone.")
    if git("branch", "--show-current") in ("main", "master"):
        raise SystemExit("Create a development branch before applying the patch.")
    git("apply", "--check", "--index", str(PATCH))
    if options.check:
        print("Patch and base verified. Nothing applied.")
        return
    git("apply", "--index", str(PATCH))
    tree = git("write-tree")
    if tree != MANIFEST["tree"]:
        raise SystemExit("Unexpected staged tree " + tree + ". Inspect git diff --cached before building.")
    print("Validated staged tree " + tree + ". No commit or push performed.")


if __name__ == "__main__":
    main()
