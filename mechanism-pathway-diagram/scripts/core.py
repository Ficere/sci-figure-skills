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
ARTIFACT_EXT = {".svg", ".png", ".pdf", ".md", ".json", ".docx", ".doc", ".txt", ".csv",
                ".tsv", ".xlsx", ".pptx", ".tex", ".html", ".yaml", ".yml", ".zip"}


def looks_like_path(value):
    """True when a contract string names a file artifact rather than a result field."""
    v = str(value or "").strip()
    if not v or " " in v or "\n" in v:
        return False
    if re.search(r"[\u3400-\u9fff]", v):
        return False
    ext = Path(v).suffix.lower()
    return ext in ARTIFACT_EXT


def _contract_values(contract):
    """Yield (field_name, spec_or_string) pairs from any known contract shape."""
    if isinstance(contract, dict):
        for k, v in contract.items():
            yield k, v
    elif isinstance(contract, list):
        for i, x in enumerate(contract):
            if isinstance(x, str):
                yield None, x
            elif isinstance(x, dict):
                name = x.get("field") or x.get("key") or x.get("name")
                val = x.get("value") or x.get("path") or x.get("file")
                if name and val is not None:
                    yield name, val
                elif name:
                    yield name, x
                else:
                    yield None, x
    elif isinstance(contract, str):
        yield None, contract


def parse_contract(case):
    """Split output_contract into (file_fields, result_fields).

    file_fields   = {field: {"value": "figure.svg", "required": bool}}
    result_fields = {field: {"description": "...", "required": bool}}
    A contract may be a list of result field names, a mapping field->path, a
    mapping field->dict(value=path), a mapping field->description, or a mix.
    """
    from_workorder = {}
    wo = find_workorder(case.get("_input_dir") or "")
    if wo:
        wc = wo.get("output_contract") or wo.get("required_outputs") or \
            wo.get("outputs") or wo.get("deliverables") or {}
        if wc:
            from_workorder = wc
    contract = case.get("output_contract")
    if contract is None:
        contract = case.get("outputs") or case.get("required_outputs") or {}
    if not contract and from_workorder:
        contract = from_workorder
    files, results = {}, {}
    for name, spec in _contract_values(contract):
        if name is None:  # unnamed list entry / string
            if isinstance(spec, str):
                if looks_like_path(spec):
                    key = "file_%d" % (len(files) + 1)
                    files[key] = {"value": spec, "required": True}
                else:
                    key = re.sub(r"[^A-Za-z0-9_]+", "_", spec).strip("_") or \
                        ("field_%d" % (len(results) + 1))
                    results[key] = {"description": "", "required": True}
            elif isinstance(spec, dict):
                val = spec.get("value") or spec.get("path") or spec.get("file")
                nm = spec.get("field") or spec.get("key") or spec.get("name")
                if val is not None and looks_like_path(val):
                    files[nm or ("file_%d" % (len(files) + 1))] = {
                        "value": val, "required": bool(spec.get("required", True))}
                elif nm:
                    results[nm] = {"description": str(spec.get("description", "")),
                                   "required": bool(spec.get("required", True))}
            continue
        # named entry
        if isinstance(spec, str):
            if looks_like_path(spec):
                files[name] = {"value": spec, "required": True}
            else:
                results[name] = {"description": spec, "required": True}
        elif isinstance(spec, dict):
            val = spec.get("value") or spec.get("path") or spec.get("file")
            if val is None and isinstance(spec.get("files"), list) and spec["files"]:
                val = spec["files"][0]
            if val is not None:
                if looks_like_path(val):
                    files[name] = {"value": val,
                                   "required": bool(spec.get("required", True))}
                else:
                    results[name] = {"description": str(val),
                                     "required": bool(spec.get("required", True))}
                continue
            inner = {k: v for k, v in spec.items()
                     if k not in ("required", "description", "desc", "note")}
            nested_files, nested_results = parse_contract({"output_contract": inner})
            files.update(nested_files)
            results.update(nested_results)
            if not inner:
                results[name] = {
                    "description": str(spec.get("description", spec.get("desc", ""))),
                    "required": bool(spec.get("required", True))}
        elif spec is None or isinstance(spec, bool):
            results[name] = {"description": "", "required": bool(spec) if spec else True}
        elif isinstance(spec, list):
            for i, x in enumerate(spec):
                if isinstance(x, str) and looks_like_path(x):
                    files["%s_%d" % (name, i + 1)] = {"value": x, "required": True}
                elif isinstance(x, dict):
                    val = x.get("value") or x.get("path") or x.get("file")
                    nm = x.get("field") or x.get("key") or "%s_%d" % (name, i + 1)
                    if val and looks_like_path(val):
                        files[nm] = {"value": val,
                                     "required": bool(x.get("required", True))}
                    else:
                        results[nm] = {"description": str(x.get("description", "")),
                                       "required": bool(x.get("required", True))}
    return files, results


def normalize_contract(case):
    """File deliverables only (kept for backwards compatibility)."""
    return parse_contract(case)[0]


def find_workorder(input_dir):
    """Locate a runtime workorder/contract JSON under input_dir (if any)."""
    if not input_dir:
        return None
    root = Path(input_dir)
    if not root.exists():
        return None
    cands = []
    for p in root.rglob("*.json"):
        low = p.name.lower()
        if "workorder" in low or "work-order" in low or "work_order" in low:
            cands.append(p)
    cands.sort(key=lambda p: (len(p.parts), str(p)))
    for p in cands:
        obj = read_json(p, None)
        if isinstance(obj, dict):
            obj = dict(obj)
            obj["_workorder_path"] = p.relative_to(root).as_posix()
            return obj
    return None


def contract_kind(field, value):
    """Classify a contract deliverable by its filename/field: svg png pdf md json other."""
    s = (str(value or "") + " " + str(field or "")).lower()
    if ".svg" in s or "svg" in str(field or "").lower():
        return "svg"
    if ".png" in s or "png" in str(field or "").lower() or "figure" in s \
            or "image" in s or "preview" in s:
        return "png"
    if ".pdf" in s or "pdf" in str(field or "").lower():
        return "pdf"
    if ".docx" in s or "docx" in str(field or "").lower():
        return "docx"
    if ".md" in s or "note" in s or "change" in s or "record" in s or "log" in s:
        return "md"
    if ".json" in s:
        return "json"
    if "deliverable" in s or "manuscript" in s or "proposal" in s or "report" in s:
        return "md"
    return "other"


def result_field_value(name, ctx):
    """Populate a result.json field requested by the contract (figure family aware).

    ctx keys: editable_source, export_artifact, export_artifacts, content_map,
    compliance_checks, exceptions, status, case_id, sources, files, deliverable,
    preserved_facts, evidence_map, change_log, absolute_paths, validation_ok.
    """
    key = re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")
    direct = ctx.get("direct", {})
    if key in direct:
        return direct[key]
    if key in ("case_id", "id"):
        return ctx.get("case_id")
    if key == "status":
        return ctx.get("status")
    if key in ("editable_source", "source", "source_file", "editable_svg", "svg",
               "editable_artifact", "editable_source_file"):
        return ctx.get("editable_source")
    if key in ("export_artifact", "export", "figure", "image", "png", "preview",
               "rendered_artifact", "export_file"):
        return ctx.get("export_artifact")
    if key in ("content_map", "content_mapping", "element_map", "entity_map",
               "source_map"):
        return ctx.get("content_map")
    if key in ("compliance_checks", "checks", "validation", "validation_checks",
               "export_checks", "quality_checks"):
        return ctx.get("compliance_checks")
    if key in ("exceptions", "exception", "uncertainties", "limitations", "issues",
               "warnings"):
        return ctx.get("exceptions")
    if key in ("sources", "source_refs", "provenance"):
        return ctx.get("sources")
    if key in ("files", "artifacts", "deliverables"):
        return ctx.get("files")
    if key in ("absolute_paths", "paths"):
        return ctx.get("absolute_paths")
    if key in ("deliverable", "manuscript", "document", "draft", "output_document",
               "proposal", "editable_document"):
        return ctx.get("deliverable")
    if key in ("preserved_facts", "facts", "fact_sources"):
        return ctx.get("preserved_facts")
    if key in ("evidence_map", "evidence", "claims_map", "citation_map"):
        return ctx.get("evidence_map")
    if key in ("change_log", "changes", "revision_log", "modifications"):
        return ctx.get("change_log")
    return None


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
