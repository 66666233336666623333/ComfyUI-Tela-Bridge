"""Compatibility entry point for the LAN timeline client."""
import argparse
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    listing = parser.add_mutually_exclusive_group()
    listing.add_argument("--files", action="store_true", help="List available input files")
    listing.add_argument("--editors", action="store_true", help="List connected timelines")
    parser.add_argument("--patch", help="JSON change object")
    parser.add_argument("--revision", type=int, help="Version from the last live read")
    parser.add_argument("--editor", type=int, help="Choose a connected timeline by its displayed number")
    parser.add_argument("--url", help="ComfyUI base URL")
    args = parser.parse_args()
    rest = []
    if args.editor is not None:
        rest.extend(["--editor", str(args.editor)])
    if args.url:
        rest.extend(["--url", args.url])
    if (args.patch is None) != (args.revision is None) or ((args.files or args.editors) and args.patch is not None):
        parser.error("Use --patch and --revision together, or request a listing")
    script = Path(__file__).resolve().parents[1] / "skills/tela-h3/scripts/timeline.py"
    action = ["files"] if args.files else ["editors"] if args.editors else ["read", "--live"]
    if args.patch is not None:
        action = ["apply", "--live", "--revision", str(args.revision), "--patch", args.patch]
    return subprocess.call([sys.executable, "-B", "-X", "utf8", str(script), *action, *rest])


if __name__ == "__main__":
    sys.exit(main())
