#!/usr/bin/env python3
"""Probe runtime tools for figure reading (images, OCR, PDF, Python libs)."""
from __future__ import annotations

import argparse
import importlib.util
import json
import platform
import shutil
import sys
from pathlib import Path


def which(name):
    return shutil.which(name) or ""


def has(mod):
    try:
        return bool(importlib.util.find_spec(mod))
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/app/work")
    a = ap.parse_args()
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    info = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "tools": {b: which(b) for b in
                  ["pdftotext", "pdftoppm", "mutool", "tesseract", "magick", "convert",
                   "identify", "ffmpeg", "python3", "qlmanage"]},
        "modules": {m: has(m) for m in
                    ["PIL", "numpy", "scipy", "cv2", "pytesseract", "skimage", "matplotlib",
                     "pandas", "pyzbar", "imagehash"]},
    }
    info["routes"] = {
        "image_decode": "Pillow" if info["modules"]["PIL"] else "stdlib-png-decoder",
        "ocr": "tesseract" if info["tools"]["tesseract"] else "unavailable",
        "pdf_render": "pdftoppm" if info["tools"]["pdftoppm"] else
                      "mutool" if info["tools"]["mutool"] else "unavailable",
    }
    (work / "environment.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    print("PYTHON", info["python"])
    for k, v in info["routes"].items():
        print(f"ROUTE {k}={v}")
    print("TOOLS", " ".join(k for k, v in info["tools"].items() if v) or "(none)")
    print("MODULES", " ".join(k for k, v in info["modules"].items() if v) or "(none)")
    print("WROTE", work / "environment.json")


if __name__ == "__main__":
    main()
