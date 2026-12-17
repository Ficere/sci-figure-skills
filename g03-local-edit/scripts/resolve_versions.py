#!/usr/bin/env python3
"""resolve_versions.py (G03) - decide which image is the required base version.

Usage:
  python3 /skills/weekly-skill/scripts/resolve_versions.py \
      --input /input --work /app/work [--base-file current.png | --base-version v1]

Reads versions.json / task.md / capability_scope.json, maps version labels to
image files, hashes every candidate and records the chosen base together with
the reason in <work>/versions_report.json.  Never silently guesses: if the
evidence is ambiguous it prints a warning and exits 2 so the agent must pass
--base-file (after reading task.md itself).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import figlib  # noqa: E402

IMG_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
BASE_KEYS = ("base", "base_version", "base_file", "base_image", "starting_version",
             "starting_base", "selected_version", "current_base", "use_version",
             "based_on", "source_version", "target_version", "from_version",
             "parent", "parent_version", "base_for_this_round", "round_base",
             "this_round_base", "base_version_for_round", "本轮底图", "底图版本",
             "基准版本")
FILE_KEYS = ("file", "path", "filename", "image", "image_file", "src", "png")
LABEL_KEYS = ("version", "id", "label", "name", "tag", "key")


def is_image_name(s):
    return isinstance(s, str) and s.lower().endswith(IMG_EXT)


def collect_versions(obj, out, path=""):
    """Walk any JSON and collect version-label -> image-file pairs."""
    if isinstance(obj, dict):
        # dict version -> "file.png"
        for k, v in obj.items():
            if is_image_name(v):
                if str(k).lower() in FILE_KEYS:
                    continue
                out.append({"label": str(k), "file": v, "source": path})
            elif isinstance(v, dict):
                f = next((v[x] for x in FILE_KEYS if is_image_name(v.get(x))), None)
                if f:
                    lab = next((v[x] for x in LABEL_KEYS if isinstance(v.get(x), str)
                                and not is_image_name(v.get(x))), str(k))
                    out.append({"label": str(lab), "file": f, "source": path,
                                "sha256": v.get("sha256") or v.get("hash")})
        for k, v in obj.items():
            if isinstance(v, (dict, list)):
                collect_versions(v, out, path + "/" + str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            if isinstance(v, dict):
                f = next((v[x] for x in FILE_KEYS if is_image_name(v.get(x))), None)
                if f:
                    lab = next((v[x] for x in LABEL_KEYS if isinstance(v.get(x), str)
                                and not is_image_name(v.get(x))), str(i))
                    out.append({"label": str(lab), "file": f,
                                "source": path + "/[%d]" % i,
                                "sha256": v.get("sha256") or v.get("hash")})
            collect_versions(v, out, path + "/[%d]" % i)


def find_base_hint(obj, path=""):
    """Return (value, where) for the first base-ish key."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in BASE_KEYS and isinstance(v, (str, int)):
                return str(v), path + "/" + str(k)
        for k, v in obj.items():
            if isinstance(v, (dict, list)):
                hit = find_base_hint(v, path + "/" + str(k))
                if hit:
                    return hit
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            hit = find_base_hint(v, path + "/[%d]" % i)
            if hit:
                return hit
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--base-file", default="")
    ap.add_argument("--base-version", default="")
    args = ap.parse_args()
    inp = Path(args.input)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)

    images = []
    for p in sorted(inp.iterdir()) if inp.is_dir() else []:
        if p.is_file() and p.name.lower().endswith(IMG_EXT):
            images.append({"file": p.name, "abs": str(p), "bytes": p.stat().st_size,
                           "sha256": figlib.sha256_file(p)})
    image_names = {i["file"]: i for i in images}
    lower_map = {k.lower(): k for k in image_names}

    mappings = []
    version_files = sorted(inp.glob("*version*.json")) + \
        sorted(inp.glob("*manifest*.json")) if inp.is_dir() else []
    seen = set()
    base_hint = None
    for vf in version_files:
        data = figlib.read_json(vf)
        if data is None:
            continue
        collect_versions(data, mappings)
        hint = find_base_hint(data)
        if hint:
            base_hint = {"value": hint[0], "where": str(vf) + hint[1]}
        seen.add(vf.name)

    task_text = ""
    for cand in (inp / "task.md",):
        if cand.exists():
            task_text += cand.read_text(encoding="utf-8", errors="replace")
    cap = figlib.read_json(inp / "capability_scope.json") or {}
    cap_text = json.dumps(cap, ensure_ascii=False)
    scope_text = task_text + "\n" + cap_text

    def resolve_value(value):
        v = str(value).strip()
        if v.lower() in lower_map:
            return lower_map[v.lower()]
        for m in mappings:
            if m["label"].lower() == v.lower():
                f = m["file"]
                return lower_map.get(f.lower(), f)
        if v.lower() in lower_map:
            return lower_map[v.lower()]
        return None

    base = None
    reason = ""
    confidence = ""
    if args.base_file:
        f = lower_map.get(Path(args.base_file).name.lower())
        if f:
            base, reason, confidence = f, "agent passed --base-file", "explicit"
        else:
            print("ERROR: --base-file %r is not an image in %s" % (args.base_file, inp))
            return 2
    elif args.base_version:
        f = resolve_value(args.base_version)
        if f and f in image_names:
            base, reason, confidence = f, "agent passed --base-version %r" % args.base_version, "explicit"
        else:
            print("ERROR: --base-version %r did not resolve to an image" % args.base_version)
            return 2
    elif base_hint:
        f = resolve_value(base_hint["value"])
        if f and f in image_names:
            base, reason, confidence = f, "versions json base field at %s = %r" % (
                base_hint["where"], base_hint["value"]), "explicit"
    if not base:
        # try to spot a version label / image filename mentioned in the task text
        candidates = []
        for m in mappings:
            if m["label"] and re.search(r"(?<![A-Za-z0-9_])" + re.escape(m["label"]) +
                                        r"(?![A-Za-z0-9_])", scope_text):
                candidates.append((m["label"], m["file"], "labels in task text"))
        for name in image_names:
            if name in scope_text:
                candidates.append(("", name, "filename in task text"))
        uniq = {}
        for lab, f, why in candidates:
            uniq[f] = (lab, f, why)
        if len(uniq) == 1:
            lab, f, why = list(uniq.values())[0]
            base, reason, confidence = f, "resolved from task text (%s)" % why, "text"
        elif len(uniq) > 1:
            # prefer a filename that appears in a "base/基于/底图" sentence
            sentences = re.split(r"[。\n]", scope_text)
            base_sents = [s for s in sentences if any(w in s for w in
                          ("底图", "基于", "版本", "base", "version", "上一轮", "参考"))]
            in_base = set()
            for name in image_names:
                if any(name in s for s in base_sents):
                    in_base.add(name)
            for lab, name in [(m["label"], m["file"]) for m in mappings]:
                if any(lab and lab in s for s in base_sents):
                    in_base.add(name)
            in_base &= set(image_names)
            if len(in_base) == 1:
                base = list(in_base)[0]
                reason = "resolved from base-related sentence in task text"
                confidence = "text"
    if not base:
        report = {"versions": mappings, "images": images, "base": None,
                  "reason": "ambiguous or missing base evidence",
                  "task_text_mentions": [n for n in image_names if n in scope_text],
                  "warnings": ["Pass --base-file <name> or --base-version <label> "
                               "after reading task.md."]}
        figlib.write_json(work / "versions_report.json", report)
        print("WARNING: could not determine the required base version automatically.")
        print("images:", [i["file"] for i in images])
        print("version labels:", [(m["label"], m["file"]) for m in mappings])
        print("task mentions:", report["task_text_mentions"])
        print("Re-run with --base-file or --base-version once you read /input/task.md.")
        return 2

    report = {"versions": mappings, "images": images,
              "base": {"file": base, "label": next((m["label"] for m in mappings
                                                    if m["file"] == base), ""),
                       "sha256": image_names[base]["sha256"],
                       "bytes": image_names[base]["bytes"]},
              "reason": reason, "confidence": confidence,
              "task_text_mentions": [n for n in image_names if n in scope_text],
              "warnings": []}
    figlib.write_json(work / "versions_report.json", report)
    print("base version selected:", base, "| sha256:", image_names[base]["sha256"][:16])
    print("reason:", reason, "| confidence:", confidence)
    for m in mappings:
        print("  version %-8s -> %s" % (m["label"], m["file"]))
    print("wrote", work / "versions_report.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
