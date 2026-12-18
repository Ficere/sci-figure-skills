#!/usr/bin/env python3
"""core.py - shared helpers for the apparatus / technical-route diagram Skill.

Standard library only (optional python-docx / pdftotext / PIL are probed lazily).
Everything in this module is deterministic: same input bytes -> same output.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

TEXT_EXT = {".md", ".txt", ".json", ".csv", ".tsv", ".yaml", ".yml", ".tex",
            ".py", ".rst", ".html", ".xml", ".svg", ".toml", ".ini", ".log"}
SKIP_NAMES = {"case.json", "task.md"}


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def write_json(path, obj, indent=2):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=indent, sort_keys=False)
        fh.write("\n")
    return path


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_dir(path):
    Path(path).mkdir(parents=True, exist_ok=True)
    return Path(path)


# ---------------------------------------------------------------- input files
def discover_input_files(input_dir):
    """Return deterministic metadata for every input file (case.json/task.md included)."""
    root = Path(input_dir)
    rows = []
    if not root.exists():
        return rows
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        if any(part in ("__pycache__", ".git", ".venv", "venv") for part in p.parts):
            continue
        rel = p.relative_to(root).as_posix()
        if rel.startswith("output/") or rel.startswith("work/"):
            continue
        row = {"path": rel, "name": p.name, "bytes": p.stat().st_size,
               "sha256": sha256_file(p), "kind": kind_of(p)}
        rows.append(row)
    return rows


def kind_of(path):
    ext = Path(path).suffix.lower()
    if ext in (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".gif", ".webp", ".bmp"):
        return "image"
    if ext == ".pdf":
        return "pdf"
    if ext in (".docx", ".pptx", ".xlsx"):
        return "office"
    if ext in (".svg",):
        return "svg"
    if ext in TEXT_EXT:
        return "text"
    return "binary"


def material_files(input_dir):
    """Text-bearing material files (case.json and task.md excluded)."""
    out = []
    for row in discover_input_files(input_dir):
        if row["name"] in SKIP_NAMES:
            continue
        if row["kind"] in ("text", "svg", "pdf", "office", "image"):
            out.append(row)
    return out


# ------------------------------------------------------------ text extraction
def _decode(data):
    for enc in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            return data.decode(enc)
        except Exception:
            continue
    return data.decode("utf-8", "replace")


def _docx_text(path):
    try:
        import docx  # type: ignore
        d = docx.Document(str(path))
        lines = [p.text for p in d.paragraphs]
        for t in d.tables:
            for r in t.rows:
                lines.append(" | ".join(c.text for c in r.cells))
        return "\n".join(lines)
    except Exception:
        pass
    try:  # raw xml fallback: docx is a zip of WordprocessingML
        with zipfile.ZipFile(str(path)) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
        xml = re.sub(r"</w:p>", "\n", xml)
        xml = re.sub(r"<w:tab[^>]*/>", "\t", xml)
        return re.sub(r"<[^>]+>", "", xml)
    except Exception:
        return ""


def _pdf_text(path):
    if shutil.which("pdftotext"):
        r = subprocess.run(["pdftotext", "-layout", str(path), "-"],
                           capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout
    for mod in ("pypdf", "PyPDF2", "fitz"):
        try:
            m = __import__(mod)
            if mod == "fitz":
                doc = m.open(str(path))
                return "\n".join(page.get_text() for page in doc)
            reader = m.PdfReader(str(path))
            return "\n".join((pg.extract_text() or "") for pg in reader.pages)
        except Exception:
            continue
    return ""


def load_text(path):
    """Return (text, extractor) for a material file; never raises."""
    path = Path(path)
    ext = path.suffix.lower()
    try:
        if ext in TEXT_EXT:
            return _decode(path.read_bytes()), "utf8"
        if ext == ".docx":
            txt = _docx_text(path)
            return txt, "docx" if txt else "docx-empty"
        if ext == ".pdf":
            txt = _pdf_text(path)
            return txt, "pdf" if txt else "pdf-no-text-layer"
        if ext in (".pptx", ".xlsx"):
            try:
                import pptx  # type: ignore
                if ext == ".pptx":
                    prs = pptx.Presentation(str(path))
                    parts = []
                    for slide in prs.slides:
                        for shp in slide.shapes:
                            if hasattr(shp, "text"):
                                parts.append(shp.text)
                    return "\n".join(parts), "pptx"
            except Exception:
                pass
            return "", ext.lstrip(".") + "-unsupported"
    except Exception as exc:  # pragma: no cover - defensive
        return "", "error:" + str(exc)[:80]
    return "", "binary"


def numbered_lines(text):
    return text.splitlines()


def parse_source_ref(ref):
    """'file.md#L12-L14' -> ('file.md', 12, 14); 'file.md' -> ('file.md', None, None)."""
    if not ref:
        return None, None, None
    m = re.match(r"^(.*?)(?:#L(\d+)(?:-L?(\d+))?)?$", str(ref).strip())
    if not m:
        return str(ref), None, None
    name, a, b = m.group(1), m.group(2), m.group(3)
    if name.endswith("#"):
        name = name[:-1]
    a = int(a) if a else None
    b = int(b) if b else a
    return name, a, b


def resolve_material(input_dir, name):
    """Resolve a source file name (relative path or basename) inside input_dir."""
    root = Path(input_dir)
    if not name:
        return None
    cand = root / name
    if cand.is_file():
        return cand
    base = Path(name).name
    hits = [p for p in root.rglob(base) if p.is_file()]
    hits.sort(key=lambda p: (len(p.parts), str(p)))
    return hits[0] if hits else None


def load_cited_text(input_dir, ref, cache=None):
    """Return (text, start_line, end_line, resolved_path) for a source ref."""
    name, a, b = parse_source_ref(ref)
    p = resolve_material(input_dir, name)
    if p is None:
        return "", a, b, None
    key = str(p)
    if cache is not None and key in cache:
        full = cache[key]
    else:
        full, _ = load_text(p)
        if cache is not None:
            cache[key] = full
    lines = numbered_lines(full)
    if a is None:
        return full, None, None, p
    a = max(1, a)
    b = max(a, min(len(lines), b or a))
    return "\n".join(lines[a - 1:b]), a, b, p


def normalize_ws(s):
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def quote_found(quote, haystack):
    """Loose quote match: whitespace-normalised, case-insensitive, ellipsis-aware."""
    if not quote:
        return False
    hay = normalize_ws(haystack)
    for part in re.split(r"\.\.\.|…", str(quote)):
        part = normalize_ws(part)
        if part and part not in hay:
            return False
    return True


# --------------------------------------------------------------- output contract
def normalize_contract(case):
    """Return {field: {value, required}} from many plausible case.json shapes."""
    contract = case.get("output_contract")
    if contract is None:
        contract = case.get("outputs") or case.get("required_outputs") or {}
    fields = {}
    if isinstance(contract, dict):
        for k, v in contract.items():
            if isinstance(v, str):
                fields[k] = {"value": v, "required": True}
            elif isinstance(v, dict):
                val = v.get("value") or v.get("path") or v.get("file") or v.get("name")
                if val is None and isinstance(v.get("files"), list):
                    val = v["files"][0] if v["files"] else None
                if val is None:
                    # nested map of other fields
                    for k2, v2 in v.items():
                        if isinstance(v2, str):
                            fields[k2] = {"value": v2, "required": True}
                        elif isinstance(v2, dict):
                            fields[k2] = {
                                "value": v2.get("value") or v2.get("path"),
                                "required": bool(v2.get("required", True))}
                    continue
                fields[k] = {"value": val,
                             "required": bool(v.get("required", True))}
            elif isinstance(v, list):
                if v and all(isinstance(x, str) for x in v):
                    for i, x in enumerate(v):
                        fields["%s_%d" % (k, i + 1)] = {"value": x, "required": True}
                elif v and all(isinstance(x, dict) for x in v):
                    for i, x in enumerate(v):
                        val = x.get("value") or x.get("path") or x.get("file") or x.get("name")
                        fields[x.get("field") or x.get("key") or "%s_%d" % (k, i + 1)] = {
                            "value": val, "required": bool(x.get("required", True)),
                            "description": x.get("description", "")}
    elif isinstance(contract, list):
        for i, x in enumerate(contract):
            if isinstance(x, str):
                fields["output_%d" % (i + 1)] = {"value": x, "required": True}
            elif isinstance(x, dict):
                val = x.get("value") or x.get("path") or x.get("file") or x.get("name")
                fields[x.get("field") or x.get("key") or "output_%d" % (i + 1)] = {
                    "value": val, "required": bool(x.get("required", True)),
                    "description": x.get("description", "")}
    return fields


def contract_kind(field, value):
    """Classify a contract deliverable by its filename/field: svg png pdf md json other."""
    s = (str(value or "") + " " + str(field or "")).lower()
    if s.endswith(".svg") or ".svg" in s or "svg" in str(field).lower():
        return "svg"
    if ".png" in s or "png" in str(field).lower() or "figure" in str(field).lower() \
            or "image" in str(field).lower():
        return "png"
    if ".pdf" in s or "pdf" in str(field).lower():
        return "pdf"
    if ".md" in s or "note" in str(field).lower() or "change" in str(field).lower() \
            or "record" in str(field).lower() or "log" in str(field).lower():
        return "md"
    if ".json" in s:
        return "json"
    return "other"


# ------------------------------------------------------------------ misc utils
def h8(text):
    return hashlib.sha1(str(text).encode("utf-8", "replace")).hexdigest()[:8]


def is_cjk(text):
    return bool(re.search(r"[\u3400-\u9fff\uf900-\ufaff]", str(text or "")))


def file_table(root, exclude_dirs=("__pycache__", ".git")):
    root = Path(root)
    rows = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        if any(part in exclude_dirs for part in p.parts):
            continue
        rows.append({"path": p.relative_to(root).as_posix(),
                     "bytes": p.stat().st_size,
                     "sha256": sha256_file(p)})
    return rows
