"""Inspect, validate or edit a Tela-H3 timeline. No rendering or workflow persistence."""
import argparse
import json
import os
from pathlib import Path
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request

import direction


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("files", "editors", "read", "plan", "check", "apply"))
    parser.add_argument("--url", default=os.environ.get("TELA_COMFY_URL", "http://127.0.0.1:8188"))
    parser.add_argument("--patch", type=Path)
    parser.add_argument("--cues", type=Path, help="Local-only event list in absolute frames [start,end)")
    parser.add_argument("--live", action="store_true", help="Use the open timeline instead of the saved workflow")
    parser.add_argument("--editor", type=int, help="Select a timeline by its displayed Agent number when multiple are open")
    parser.add_argument("--revision", type=int, help="Revision from the last live read. Required for apply.")
    parser.add_argument("--save", type=Path, help="Save the response locally to a new file")
    args = parser.parse_args()
    parts = urlsplit(args.url)
    if parts.scheme not in ("https", "http") or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment:
        parser.error("Give a trusted ComfyUI URL without embedded credentials")
    if args.action == "apply" and (not args.live or args.revision is None or not args.patch):
        parser.error("apply requires --live, --revision and --patch")
    if args.action not in ("plan", "check", "apply") and (args.patch or args.cues):
        parser.error("Only plan/check/apply accept --patch or --cues")
    if args.action in ("files", "editors") and args.live:
        parser.error("files/editors do not need --live")
    if args.editor is not None and (not args.live or args.editor < 1):
        parser.error("--editor requires --live and a positive editor number")
    if args.action != "apply" and args.revision is not None:
        parser.error("Only apply accepts --revision")
    opener = build_opener(ProxyHandler({}), NoRedirect())
    base = "/tela_bridge/timeline"

    def request(path, data=None, method="GET"):
        headers = {"Content-Type": "application/json"}
        raw = None if data is None else json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
        req = Request(args.url.rstrip("/") + path, data=raw, method=method, headers=headers)
        with opener.open(req, timeout=25) as response:
            return json.load(response)

    def live_path(editor):
        return base + "/live" + (f"?editor={editor}" if editor is not None else "")

    def read():
        if args.live:
            return request(live_path(args.editor))
        graph = request("/userdata/workflows%2FTela%20Bridge%2FTela-H3.json")
        nodes = [n for n in graph["nodes"] if n["type"] == "TelaBridgeTimeline"]
        if len(nodes) != 1:
            raise ValueError("Expected one TelaBridgeTimeline in Tela-H3")
        return {"node": nodes[0]["id"], "data": json.loads(nodes[0]["widgets_values"][0])}

    if args.action in ("files", "editors"):
        result = request(base + "/" + args.action)
    elif args.action == "read":
        result = read()
    else:
        patch = json.loads(args.patch.read_text(encoding="utf-8-sig")) if args.patch else {}
        cues = json.loads(args.cues.read_text(encoding="utf-8-sig")) if args.cues else []
        if not isinstance(cues, list):
            raise ValueError("--cues requires a JSON array")
        snap = read()
        if args.action == "apply" and snap["revision"] != args.revision:
            raise ValueError("Editor changed. Read the timeline again and merge edits.")
        if args.action == "plan":
            payload = direction.schedule(snap["data"], patch)
            result = {"timing": request(base + "/preview", payload, "POST")}
        else:
            result = request(base + "/edit", {"data": snap["data"], "patch": patch}, "POST")
        notes = direction.report(result["timing"], result.get("data"), cues)
        if args.live:
            result.update(revision=snap["revision"], editor=snap["editor"])
        if args.action == "apply":
            expected = result["data"]
            target = live_path(snap["editor"])
            result = request(target, {"revision": args.revision, "patch": patch}, "PATCH")
            saved = request(target)
            if saved["revision"] != result["revision"] or expected != saved["data"]:
                raise ValueError("Read-back changed. Inspect again before retrying.")
        result["direction"] = notes
    output = json.dumps(result, ensure_ascii=False, indent=2)
    if args.save:
        with args.save.open("x", encoding="utf8") as f:
            f.write(output + "\n")
        print(args.save)
    else:
        print(output)


if __name__ == "__main__":
    try:
        main()
    except HTTPError as exc:
        print(f"HTTP {exc.code}: {exc.read(800).decode('utf8', 'replace')}", file=sys.stderr)
        sys.exit(1)
    except (URLError, OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
