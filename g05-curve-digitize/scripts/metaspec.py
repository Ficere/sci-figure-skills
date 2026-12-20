#!/usr/bin/env python3
"""metaspec.py - tolerant interpreter for the case meta.json (chart metadata).

The platform hands each test case a ``meta.json`` that describes the axes
(ticks, scale type, axis names) and the data series (name, colour, chart
type).  Field names are not under our control, so this module recognises many
common layouts and reduces them to one normalised ``spec`` dictionary:

    spec = {
      "case_id", "title", "chart_type", "stacked",
      "x": AXIS, "y": AXIS, "series": [SERIES], "categories",
      "plot_bbox", "legend", "output_contract", "layout_hints", "warnings"
    }

    AXIS = {"label","scale","ticks","tick_labels","tick_pixels","range",
            "unit","pixel_span","categories","raw"}
    SERIES = {"name","color","color_hex","type","raw"}

Nothing here raises on unexpected shapes: unknown keys are ignored and
recorded in ``warnings``.
"""
from __future__ import annotations

import json
import re

_SUP = {"⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5",
        "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9", "⁻": "-", "⁺": "+"}


def _unsup(s):
    out = []
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch in _SUP:
            j = i
            digs = []
            while j < n and s[j] in _SUP:
                digs.append(_SUP[s[j]])
                j += 1
            out.append("^(" + "".join(digs).replace("+", "") + ")")
            i = j
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def parse_number(v):
    """Parse a tick value/label into a float; return None if not numeric."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        return f if f == f else None
    if not isinstance(v, str):
        return None
    s = v.strip()
    if not s:
        return None
    s = (s.replace("−", "-").replace("–", "-").replace("—", "-")
         .replace("×", "x").replace("·", "x"))
    s = _unsup(s)
    s2 = re.sub(r"\s+", "", s).replace(",", "").replace("$", "")
    m = re.fullmatch(r"10\^\(?([-+]?\d+(?:\.\d+)?)\)?", s2)
    if m:
        try:
            return 10.0 ** float(m.group(1))
        except (ValueError, OverflowError):
            return None
    m = re.fullmatch(r"([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)(?:[a-zA-ZµμΩ%°]+)?", s2)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            return None
    return None


def _norm(k):
    return re.sub(r"[\s_\-\.]+", "", str(k).lower())


def _ci_items(d):
    return [(_norm(k), k, v) for k, v in d.items()]


# ---------------------------------------------------------------------------
# ticks / ranges / scales
# ---------------------------------------------------------------------------

TICK_KEYS = {
    "ticks", "tickvalues", "ticklabels", "tickpositions", "tickpixels",
    "tickpositionspx", "tickpos", "tickposition", "ticksvalues", "tick",
    "scalevalues", "axisticks", "marks", "刻度", "坐标刻度", "tickmarks",
    "tickvals", "tickpositionspixel", "tickpositionspx",
}

RANGE_KEYS = {
    "range", "limits", "lim", "bounds", "minmax", "extent", "domain",
    "span", "interval", "axisrange", "datarange", "valuerange", "lims",
    "scale_range", "坐标范围", "范围",
}

MIN_KEYS = {"min", "minimum", "lo", "low", "lower", "start", "from", "vmin", "xmin", "ymin"}
MAX_KEYS = {"max", "maximum", "hi", "high", "upper", "end", "to", "vmax", "xmax", "ymax"}

PIXEL_KEYS = {
    "pixels", "px", "pixelrange", "pixelspan", "pixelpositions",
    "tickpixels", "tickpositions", "tickpos", "positions", "pixel",
    "pxrange", "pixelpoints", "screen", "屏幕位置",
}


def _extract_ticks(value):
    """Normalise many tick representations to {values, labels, pixels, kind}."""
    out = {"values": [], "labels": [], "pixels": [], "kind": "none",
           "labels_explicit": False}

    def _set_pairs(pairs, explicit=False):
        if explicit:
            out["labels_explicit"] = True
        vals, labs, pix = [], [], []
        for v, lab, px in pairs:
            num = v if isinstance(v, (int, float)) and not isinstance(v, bool) else parse_number(v)
            vals.append(float(num) if num is not None else None)
            labs.append(str(lab))
            pix.append(float(px) if isinstance(px, (int, float)) else None)
        out["values"] = vals
        out["labels"] = labs
        out["pixels"] = pix
        if all(v is not None for v in vals):
            out["kind"] = "numeric"
        elif vals and any(v is not None for v in vals):
            out["kind"] = "mixed"
        else:
            out["kind"] = "category"

    if value is None:
        return out

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return out

    if isinstance(value, str):
        nums = []
        for tok in re.split(r"[\s,;]+", value.strip()):
            if not tok:
                continue
            f = parse_number(tok)
            if f is None:
                return out
            nums.append((f, tok, None))
        if nums:
            _set_pairs(nums)
        return out

    if isinstance(value, (list, tuple)):
        if all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in value):
            _set_pairs([(float(x), _fmt_plain(x), None) for x in value], explicit=False)
            return out
        if all(isinstance(x, str) for x in value):
            _set_pairs([(x, x, None) for x in value], explicit=True)
            return out
        if all(isinstance(x, dict) for x in value):
            pairs = []
            explicit = False
            for it in value:
                low = {_norm(k): v for k, v in it.items()}
                lab = None
                for k in ("label", "ticklabel", "text", "name", "display", "tick"):
                    if k in low and isinstance(low[k], (str, int, float)):
                        lab = low[k]
                        if k != "tick":
                            explicit = True
                        break
                val = None
                for k in ("value", "val", "tick", "v", "data", "position_value", "number"):
                    if k in low:
                        val = low[k]
                        break
                px = None
                for k in ("pixel", "px", "pos", "position", "screen", "location", "coord",
                          "pixelposition", "pixelpos", "x", "y"):
                    if k in low and isinstance(low[k], (int, float)):
                        px = low[k]
                        break
                if val is None and lab is not None:
                    val = lab
                if val is None:
                    continue
                if lab is None:
                    lab = val
                pairs.append((val, lab, px))
            if pairs:
                _set_pairs(pairs, explicit=explicit)
            return out
        # mixed scalars and dicts
        pairs = []
        for x in value:
            if isinstance(x, dict):
                low = {_norm(k): v for k, v in x.items()}
                val = low.get("value", low.get("val", low.get("tick")))
                lab = low.get("label", low.get("text", val))
                px = low.get("pixel", low.get("px", low.get("pos", low.get("position"))))
                if val is not None:
                    pairs.append((val, lab if lab is not None else val, px))
            elif isinstance(x, (int, float, str)):
                pairs.append((x, x, None))
        if pairs:
            _set_pairs(pairs)
        return out

    if isinstance(value, dict):
        low = {_norm(k): v for k, v in value.items()}
        # {"values": [...], "positions"/"pixels": [...]}
        vlist = None
        for k in ("values", "value", "ticks", "tickvalues", "labels"):
            if k in low and isinstance(low[k], (list, tuple)):
                vlist = low[k]
                break
        plist = None
        for k in ("pixels", "positions", "positionspx", "pixelpositions", "tickpositions",
                  "px", "pos", "pixel"):
            if k in low and isinstance(low[k], (list, tuple)):
                plist = low[k]
                break
        if vlist is not None:
            ll = None
            for k in ("labels", "ticklabels", "texts"):
                if k in low and isinstance(low[k], (list, tuple)) and low[k] is not vlist:
                    ll = low[k]
                    break
            pairs = []
            for i, v in enumerate(vlist):
                px = plist[i] if plist is not None and i < len(plist) else None
                lab = ll[i] if ll is not None and i < len(ll) else v
                pairs.append((v, lab, px))
            if pairs:
                _set_pairs(pairs, explicit=(ll is not None))
            return out
        # mapping value -> pixel or pixel -> value
        items = list(value.items())
        if items and all(isinstance(k, (str, int, float)) for k, _ in items):
            nums_k = [parse_number(k) for k, _ in items]
            nums_v = [parse_number(v) if not isinstance(v, (list, tuple, dict)) else None
                      for _, v in items]
            if all(n is not None for n in nums_k) and all(n is not None for n in nums_v):
                kk = [float(n) for n in nums_k]
                vv = [float(n) for n in nums_v]
                # decide orientation: the "nicer" set is the tick value
                if _niceness(kk) >= _niceness(vv):
                    pairs = [(k, _fmt_plain(k), v) for k, _, v in zip(kk, nums_k, vv)]
                else:
                    pairs = [(v, _fmt_plain(v), k) for k, _, v in zip(kk, nums_k, vv)]
                _set_pairs(pairs)
                return out
            if all(n is None for n in nums_k) and all(n is not None for n in nums_v):
                # {"A": 120, "B": 340} -> category labels with pixels
                pairs = [(k, str(k), v) for k, _, v in zip(nums_k, [i[0] for i in items], nums_v)]
                _set_pairs(pairs)
                return out
            if all(n is not None for n in nums_k) and all(n is None for n in nums_v):
                # {"120": "0.0"} pixel -> label
                pairs = [(str(v), str(v), k) for k, _, v in zip(nums_k, [i[0] for i in items], nums_v)]
                _set_pairs(pairs)
                return out
    return out


def _fmt_plain(x):
    try:
        f = float(x)
    except (TypeError, ValueError):
        return str(x)
    if f == int(f) and abs(f) < 1e12:
        return str(int(f))
    return ("%.8g" % f)


def _niceness(nums):
    score = 0.0
    for v in nums:
        a = abs(v)
        if a == 0:
            score += 1.0
            continue
        r = round(v)
        if abs(v - r) < 1e-9:
            score += 1.0
        else:
            # nice decimals: 0.2, 0.25, 2.5 ...
            for d in (1, 2, 3, 4):
                if abs(round(v, d) - v) < 1e-9:
                    score += 0.8 - 0.1 * d
                    break
        if a in (1, 2, 5) or any(abs(a - p) / p < 1e-9 for p in (10, 100, 1000, 1e4, 1e5, 1e6)):
            score += 0.3
    return score / max(1, len(nums))


def _parse_scale(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return "log" if value else None
    if isinstance(value, (int, float)):
        if value in (10, 2, math_e()):
            return "log"
        return None
    s = str(value).strip().lower()
    if not s:
        return None
    if any(w in s for w in ("height_fraction", "heightfraction", "fraction", "ratio",
                            "proportion", "relative_height", "frame_height",
                            "height ratio", "normalized height", "框高", "比例")):
        return "height_fraction"
    if any(w in s for w in ("log", "对数")):
        return "log"
    if any(w in s for w in ("categor", "nominal", "discrete", "类别", "分类", "字符串")):
        return "category"
    if any(w in s for w in ("linear", "lin", "线性", "linear_scale")):
        return "linear"
    return None


def math_e():
    import math
    return math.e


def _parse_range(value):
    if value is None:
        return None
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        a = parse_number(value[0])
        b = parse_number(value[1])
        if a is not None and b is not None:
            return [min(a, b), max(a, b)]
        return None
    if isinstance(value, dict):
        low = {_norm(k): v for k, v in value.items()}
        a = None
        b = None
        for k in MIN_KEYS:
            if k in low:
                a = parse_number(low[k])
                break
        for k in MAX_KEYS:
            if k in low:
                b = parse_number(low[k])
                break
        if a is None:
            for k in ("xmin", "ymin", "x0", "y0", "start", "vmin"):
                if k in low:
                    a = parse_number(low[k])
                    break
        if b is None:
            for k in ("xmax", "ymax", "x1", "y1", "end", "vmax"):
                if k in low:
                    b = parse_number(low[k])
                    break
        if a is not None and b is not None:
            return [min(a, b), max(a, b)]
        # nested {"x": [..], "y": [..]}
        return None
    return None


def _parse_box(value):
    if value is None:
        return None
    if isinstance(value, (list, tuple)) and len(value) == 4:
        nums = [parse_number(v) for v in value]
        if all(n is not None for n in nums):
            return [float(n) for n in nums]
        return None
    if isinstance(value, dict):
        low = {_norm(k): v for k, v in value.items()}

        def g(names):
            for nm in names:
                if nm in low:
                    return parse_number(low[nm])
            return None

        x0 = g(["x0", "left", "xmin", "x", "startx", "lx", "xleft", "leftpx", "xmin_px"])
        y0 = g(["y0", "top", "ymin", "y", "starty", "ty", "ytop", "toppx", "ymin_px"])
        x1 = g(["x1", "right", "xmax", "endx", "rx", "xright", "rightpx", "xmax_px"])
        y1 = g(["y1", "bottom", "ymax", "endy", "by", "ybottom", "bottompx", "ymax_px"])
        if all(v is not None for v in (x0, y0, x1, y1)):
            return [float(x0), float(y0), float(x1), float(y1)]
        for k in ("bbox", "box", "rect", "pixelbbox", "plotbox", "plotarea", "area"):
            if k in low:
                b = _parse_box(low[k])
                if b:
                    return b
    return None


# ---------------------------------------------------------------------------
# axis parsing
# ---------------------------------------------------------------------------

def empty_axis(which):
    return {"which": which, "label": "", "unit": "", "scale": None,
            "ticks": [], "tick_labels": [], "tick_pixels": [], "range": None,
            "pixel_span": None, "categories": None, "raw": None,
            "invert": False, "tick_labels_explicit": False}


LABEL_KEYS = {"label", "name", "title", "axislabel", "axisname", "text", "caption",
              "lable", "display", "xlabel", "ylabel", "legendtitle", "轴名称", "名称",
              "titletext", "quantity", "variablename", "axistitle"}
UNIT_KEYS = {"unit", "units", "axisunit", "单位"}
SCALE_KEYS = {"scale", "type", "axistype", "kind", "mode", "axisscale", "transform",
              "scaletype", "coordinate", "coordinatetype", "axis_scale", "axis_scale_type",
              "logscale", "plotscale", "轴类型", "类型", "坐标类型"}
LOG_BOOL_KEYS = {"log", "islog", "logarithmic", "islogarithmic", "uselog"}


def parse_axis_dict(d, which, warnings=None):
    axis = empty_axis(which)
    if not isinstance(d, dict):
        return axis
    axis["raw"] = d
    for nk0, k0, v0 in _ci_items(d):
        if nk0 in {"categories", "categorylabels", "catlabels", "classes",
                   "groupnames", "categorynames", "类别"} and isinstance(v0, (list, tuple)):
            if all(isinstance(x, (str, int, float)) for x in v0):
                axis["categories"] = [str(x) for x in v0]
                break
    low = _ci_items(d)
    # labels / units
    for nk, k, v in low:
        if nk in LABEL_KEYS and isinstance(v, (str, int, float)) and not isinstance(v, bool):
            if not axis["label"]:
                axis["label"] = str(v)
    for nk, k, v in low:
        if nk in UNIT_KEYS and isinstance(v, str):
            axis["unit"] = v
    # scale
    scale = None
    for nk, k, v in low:
        if nk in SCALE_KEYS:
            s = _parse_scale(v)
            if s:
                scale = s
                break
        if nk in ("logbase", "base", "log_base") and isinstance(v, (int, float)) and v:
            scale = "log"
    if scale is None:
        for nk, k, v in low:
            if nk in LOG_BOOL_KEYS and isinstance(v, bool) and v:
                scale = "log"
                break
    axis["scale"] = scale
    # ticks / range / pixels
    for nk, k, v in low:
        if nk in TICK_KEYS and isinstance(v, (list, dict, str)):
            t = _extract_ticks(v)
            if t["kind"] != "none":
                axis["ticks"] = t["values"]
                axis["tick_labels"] = t["labels"]
                axis["tick_pixels"] = t["pixels"]
                axis["_tick_kind"] = t["kind"]
                axis["tick_labels_explicit"] = bool(t.get("labels_explicit"))
                break
    for nk, k, v in low:
        if nk in RANGE_KEYS:
            r = _parse_range(v)
            if r:
                axis["range"] = r
                break
    if axis["range"] is None:
        a = None
        b = None
        for nk, k, v in low:
            if nk in MIN_KEYS and a is None:
                a = parse_number(v)
            if nk in MAX_KEYS and b is None:
                b = parse_number(v)
        if a is not None and b is not None:
            axis["range"] = [min(a, b), max(a, b)]
    # a dedicated range dict may carry x/y sub-ranges
    if axis["range"] is None and "range" in d and isinstance(d["range"], dict):
        r = d["range"].get(which, d["range"].get(which.upper()))
        axis["range"] = _parse_range(r)
    # axis pixel span (frame edges in pixels)
    span = None
    for nk, k, v in low:
        if nk in PIXEL_KEYS:
            b = _parse_range(v)
            if b:
                span = b
                break
        if nk in ("pixelspan", "pixels", "pixelrange", "axis_pixels", "axispixels",
                  "framepixels", "plotpixels", "pxspan"):
            b = _parse_range(v)
            if b:
                span = b
                break
    axis["pixel_span"] = span
    for nk, k, v in low:
        if nk in ("invert", "inverted", "reversed", "reverse") and isinstance(v, bool):
            axis["invert"] = v
            break
    if axis["unit"] and axis["label"] and axis["unit"] not in axis["label"]:
        axis["label"] = "%s (%s)" % (axis["label"], axis["unit"])
    elif axis["unit"] and not axis["label"]:
        axis["label"] = axis["unit"]
    return axis


X_NAMES = {"x", "xaxis", "xaxes", "horizontalaxis", "horizontal", "abscissa",
           "x_axis", "x轴", "横轴", "xcoord", "xcoordinate", "xdimension"}
Y_NAMES = {"y", "yaxis", "yaxes", "verticalaxis", "vertical", "ordinate",
           "y_axis", "y轴", "纵轴", "ycoord", "ycoordinate", "ydimension"}


def _axis_role(d):
    """Return 'x'/'y' if a dict self-identifies as an axis."""
    if not isinstance(d, dict):
        return None
    for k in ("axis", "which", "name", "id", "orientation", "kind", "dim", "dimension",
              "type", "coord", "role"):
        v = d.get(k)
        if isinstance(v, str):
            n = _norm(v)
            if n in ("x", "xaxis", "horizontal", "横轴", "x轴"):
                return "x"
            if n in ("y", "yaxis", "vertical", "纵轴", "y轴"):
                return "y"
    return None


def find_axis_dicts(meta):
    xd = yd = None
    if not isinstance(meta, dict):
        return None, None

    def consider(key, val):
        nonlocal xd, yd
        if not isinstance(val, dict):
            return
        nk = _norm(key)
        if nk in X_NAMES and xd is None:
            xd = val
        elif nk in Y_NAMES and yd is None:
            yd = val

    for k, v in meta.items():
        consider(k, v)
    # nested containers
    for container_key in ("axes", "axis", "coordinate_system", "coords", "coordinates",
                          "layout", "plot", "figure", "chart"):
        cont = None
        for k, v in meta.items():
            if _norm(k) == _norm(container_key) and isinstance(v, (dict, list)):
                cont = v
                break
        if cont is None:
            continue
        if isinstance(cont, dict):
            for k, v in cont.items():
                consider(k, v)
            if xd is None or yd is None:
                role = _axis_role(cont)
                if role == "x" and xd is None:
                    xd = cont
                elif role == "y" and yd is None:
                    yd = cont
        elif isinstance(cont, list):
            for item in cont:
                if isinstance(item, dict):
                    role = _axis_role(item)
                    if role == "x" and xd is None:
                        xd = item
                    elif role == "y" and yd is None:
                        yd = item
    # fallback: a dict value that looks like an axis spec and is titled x/y
    if xd is None or yd is None:
        for k, v in meta.items():
            if isinstance(v, dict) and ("ticks" in {_norm(kk) for kk in v} or
                                        "range" in {_norm(kk) for kk in v} or
                                        "scale" in {_norm(kk) for kk in v}):
                role = _axis_role(v)
                nk = _norm(k)
                if role == "x" or (xd is None and ("x" in nk or "横" in nk)):
                    if xd is None and role != "y":
                        xd = v
                        continue
                if role == "y" or (yd is None and ("y" in nk or "纵" in nk)):
                    if yd is None:
                        yd = v
    return xd, yd


FLAT_FIELDS = [
    ("label", {"label", "name", "title", "axislabel", "axisname", "text", "lable", "轴名称", "名称"}),
    ("unit", {"unit", "units", "单位"}),
    ("scale", {"scale", "type", "axistype", "kind", "mode", "axisscale", "scaletype", "轴类型"}),
    ("log", {"log", "islog", "logarithmic"}),
    ("ticks", {"ticks", "tickvalues", "ticklabels", "tickvals", "tick", "刻度"}),
    ("tick_pixels", {"tickpixels", "tickpositions", "tickpos", "tickposition", "tickpositionspx"}),
    ("range", {"range", "lim", "limits", "range", "lims", "bounds", "范围"}),
    ("min", {"min", "minimum", "low", "lower", "xmin", "ymin"}),
    ("max", {"max", "maximum", "high", "upper", "xmax", "ymax"}),
    ("pixel_span", {"pixelspan", "pixels", "pixelrange", "pixels_range", "framepixels"}),
    ("categories", {"categories", "categorylabels", "labels", "categorieslabels"}),
]


def fill_axis_from_flat(axis, meta, which):
    """Handle top-level keys such as x_label / x_scale / x_ticks / xticks."""
    if not isinstance(meta, dict):
        return
    d = {}
    prefixes = [which, which + "_", which + "axis_", which + "axis", which + "轴"]
    cn_prefixes = ["横轴", "x轴"] if which == "x" else ["纵轴", "y轴"]
    for k, v in meta.items():
        nk = _norm(k)
        # strip a leading which-prefix
        rest = None
        for p in prefixes:
            pn = _norm(p)
            if nk.startswith(pn) and len(nk) > len(pn):
                rest = nk[len(pn):]
                break
        if rest is None:
            for p in cn_prefixes:
                if isinstance(k, str) and k.startswith(p) and len(k) > len(p):
                    rest = _norm(k[len(p):])
                    break
        if rest is None:
            continue
        for field, names in FLAT_FIELDS:
            if rest in names:
                if field not in d:
                    d[field] = v
                break
    if not d:
        return
    parsed = parse_axis_dict(d, which)
    for key in ("label", "unit", "scale", "ticks", "tick_labels", "tick_pixels",
                "range", "pixel_span", "categories", "invert"):
        val = parsed.get(key)
        if val and not axis.get(key):
            axis[key] = val
        elif key == "pixel_span" and val and not axis.get(key):
            axis[key] = val
    if axis.get("unit") and axis.get("label") and axis["unit"] not in axis["label"]:
        axis["label"] = "%s (%s)" % (axis["label"], axis["unit"])


# ---------------------------------------------------------------------------
# series / chart type
# ---------------------------------------------------------------------------

SERIES_LIST_KEYS = {
    "series", "datasets", "dataset", "curves", "lines", "bars", "traces",
    "datalines", "dataseries", "serieslist", "items", "groups", "legend",
    "plotseries", "scientistseries", "数据系列", "系列", "curveseries", "data",
}

NAME_KEYS = ["name", "label", "series", "title", "legend", "key", "id", "displayname",
             "display", "curve", "trace", "seriesname", "名称", "图例"]
COLOR_KEYS = ["color", "colour", "linecolor", "strokecolor", "hex", "rgb", "stroke",
              "fill", "c", "markercolor", "edgecolor", "seriescolor", "line_color",
              "plot_color", "colorhex", "pen", "颜色", "边框颜色"]
TYPE_KEYS = ["type", "charttype", "kind", "plottype", "style", "geometry", "form",
             "shape", "mode", "series_type", "seriestype", "chart_type", "marker_type",
             "类型", "图表类型"]


def _pick_scalar(d, keys):
    if not isinstance(d, dict):
        return None
    low = {_norm(k): v for k, v in d.items()}
    for k in keys:
        if k in low:
            v = low[k]
            if isinstance(v, (str, int, float)) and not isinstance(v, bool):
                return v
    return None


def _pick_any(d, keys):
    if not isinstance(d, dict):
        return None
    low = {_norm(k): v for k, v in d.items()}
    for k in keys:
        if k in low and low[k] is not None:
            return low[k]
    return None


def parse_series_type(value):
    if value is None:
        return None
    s = str(value).strip().lower()
    if not s:
        return None
    if any(w in s for w in ("errorbar", "error_bar", "error-bar", "whisker")):
        return "line"
    if any(w in s for w in ("stackedbar", "stacked_bar", "bar", "column", "竖棒", "柱状", "柱", "hist")):
        return "bar"
    if any(w in s for w in ("scatter", "point", "marker", "dot", "散点", "点")):
        return "scatter"
    if any(w in s for w in ("step", "stair")):
        return "step"
    if any(w in s for w in ("area", "band", "fill")):
        return "area"
    if any(w in s for w in ("line", "curve", "折线", "曲线", "线", "polygon", "path")):
        return "line"
    return None


def find_series(meta, warnings=None):
    if not isinstance(meta, dict):
        return []
    cand = None
    for k, v in meta.items():
        if _norm(k) in SERIES_LIST_KEYS and isinstance(v, list) and v \
                and all(isinstance(i, dict) for i in v[:10]):
            cand = v
            break
    if cand is None:
        for k, v in meta.items():
            if _norm(k) in SERIES_LIST_KEYS and isinstance(v, dict) and v:
                items = []
                for name, val in v.items():
                    if isinstance(val, dict):
                        it = dict(val)
                        it.setdefault("name", name)
                        items.append(it)
                    else:
                        items.append({"name": name, "color": val})
                if items:
                    cand = items
                    break
    if cand is None:
        for k, v in meta.items():
            if isinstance(v, list) and v and all(isinstance(i, dict) for i in v[:10]):
                keys = set()
                for it in v[:10]:
                    keys.update(_norm(x) for x in it)
                if (keys & {"name", "label", "series", "title"}) and \
                        (keys & {"color", "colour", "type", "charttype", "kind", "hex",
                                 "rgb", "stroke"}):
                    cand = v
                    break
    if cand is None:
        # {"series": ["A", "B"], "colors": ["#1f77b4", "#d62728"], ...}
        for k, v in meta.items():
            if _norm(k) in SERIES_LIST_KEYS and isinstance(v, list) and v \
                    and all(isinstance(x, (str, int, float)) for x in v):
                colors = None
                types = None
                for kk, vv in meta.items():
                    if _norm(kk) in {"colors", "colours", "palette", "linecolors",
                                     "seriescolors", "series_colors", "colours_list"} \
                            and isinstance(vv, list):
                        colors = vv
                    if _norm(kk) in {"types", "charttypes", "seriestypes", "series_types",
                                     "kinds"} and isinstance(vv, list):
                        types = vv
                items = []
                for i, nm in enumerate(v):
                    it = {"name": nm}
                    if colors is not None and i < len(colors):
                        it["color"] = colors[i]
                    if types is not None and i < len(types):
                        it["type"] = types[i]
                    items.append(it)
                cand = items
                break
    series = []
    for i, item in enumerate(cand or []):
        if not isinstance(item, dict):
            continue
        name = _pick_scalar(item, NAME_KEYS)
        if name is None:
            name = "series %d" % (i + 1)
        color_raw = _pick_any(item, COLOR_KEYS)
        color = _parse_color(color_raw) if color_raw is not None else None
        typ = parse_series_type(_pick_any(item, TYPE_KEYS))
        stack = _pick_any(item, ["stack", "stacked", "stack_group", "stackgroup", "stack_id"])
        rec = {"name": str(name), "color": color, "color_hex": None,
               "type": typ, "raw_color": color_raw, "stack": stack, "raw": item,
               "index": i}
        if color:
            rec["color_hex"] = "#%02x%02x%02x" % color
        series.append(rec)
    return series


def _parse_color(value):
    import imgio
    return imgio.parse_color(value)


# ---------------------------------------------------------------------------
# top level
# ---------------------------------------------------------------------------

def _find_plot_bbox(meta):
    if not isinstance(meta, dict):
        return None
    for k, v in meta.items():
        if _norm(k) in {"plotarea", "plotbox", "plotframe", "axesbox", "axesbbox",
                        "frame", "framebbox", "pixelbox", "pixel_bbox", "plot_bbox",
                        "plotpixels", "axes_pixels", "axes_pixel_bbox", "axesrect",
                        "plotrect", "绘图区", "坐标框", "坐标区域"}:
            b = _parse_box(v)
            if b:
                return b
    for k in ("plot", "axes", "figure", "layout", "chart"):
        for kk, vv in meta.items():
            if _norm(kk) == _norm(k) and isinstance(vv, dict):
                for k2, v2 in vv.items():
                    if _norm(k2) in {"area", "box", "bbox", "rect", "frame", "pixels",
                                     "pixelbox", "plotarea", "plotbox"}:
                        b = _parse_box(v2)
                        if b:
                            return b
    return None


def _find_title(meta):
    if not isinstance(meta, dict):
        return None
    for k, v in meta.items():
        if _norm(k) in {"title", "figuretitle", "charttitle", "plottitle", "caption",
                        "heading", "图题", "标题"} and isinstance(v, str):
            return v
    return None


def _find_chart_type(meta):
    if not isinstance(meta, dict):
        return None
    for k, v in meta.items():
        if _norm(k) in {"charttype", "plottype", "figuretype", "chart", "plot",
                        "plotkind", "style", "form", "图表类型", "图型", "类型"}:
            if isinstance(v, str):
                t = parse_series_type(v)
                if t:
                    return t, v
            elif isinstance(v, dict):
                t = parse_series_type(v.get("type") or v.get("kind") or v.get("name"))
                if t:
                    return t, str(v)
    return None


def _find_categories(meta):
    if not isinstance(meta, dict):
        return None
    for k, v in meta.items():
        if _norm(k) in {"categories", "categorylabels", "catlabels", "classlabels",
                        "groups", "类别", "分类"} and isinstance(v, (list, tuple)):
            if all(isinstance(x, (str, int, float)) for x in v):
                return [str(x) for x in v]
    return None


def _find_stacked(meta):
    if not isinstance(meta, dict):
        return None
    for k, v in meta.items():
        if _norm(k) in {"stacked", "isstacked", "stack", "stacking", "stackmode",
                        "bar_mode", "barmode"}:
            if isinstance(v, bool):
                return v
            if isinstance(v, str):
                return v.strip().lower() in ("stack", "stacked", "true", "yes", "1")
    return None


def _find_legend(meta):
    if not isinstance(meta, dict):
        return None
    for k, v in meta.items():
        if _norm(k) in {"legend", "legendposition", "legendlocation", "图例"}:
            if isinstance(v, dict):
                loc = v.get("location") or v.get("position") or v.get("loc")
                box = None
                for kk in ("bbox", "box", "pixelbbox", "rect"):
                    if kk in v:
                        box = _parse_box(v[kk])
                        break
                return {"location": str(loc) if loc else None, "bbox": box}
            if isinstance(v, str):
                return {"location": v, "bbox": None}
    return None


def parse_meta(meta, case=None):
    """Reduce a case meta.json (+ optional case.json) to a normalised spec."""
    if not isinstance(meta, dict):
        meta = {}
    warnings = []
    spec = {
        "case_id": "", "title": None, "chart_type": "line", "stacked": False,
        "x": empty_axis("x"), "y": empty_axis("y"), "series": [],
        "categories": None, "plot_bbox": None, "legend": {"location": None, "bbox": None},
        "output_contract": {}, "warnings": warnings, "raw_meta": meta,
        "meta_keys": sorted(str(k) for k in meta.keys()),
    }
    # case_id: case.json first, then meta
    if isinstance(case, dict):
        for k in ("case_id", "caseId", "id", "task_id", "name"):
            if case.get(k):
                spec["case_id"] = str(case[k])
                break
        oc = case.get("output_contract")
        if isinstance(oc, dict):
            spec["output_contract"] = oc
    if not spec["case_id"]:
        for k, v in meta.items():
            if _norm(k) in {"caseid", "case", "taskid", "sampleid", "id", "name",
                            "exampleid", "figureid"} and isinstance(v, (str, int)):
                spec["case_id"] = str(v)
                break
    # meta may carry the output contract itself
    for k, v in meta.items():
        if _norm(k) in {"outputcontract", "outputscontract", "contract"} and isinstance(v, dict):
            if not spec["output_contract"]:
                spec["output_contract"] = v
    spec["title"] = _find_title(meta)
    xd, yd = find_axis_dicts(meta)
    spec["x"] = parse_axis_dict(xd, "x", warnings) if xd else empty_axis("x")
    spec["y"] = parse_axis_dict(yd, "y", warnings) if yd else empty_axis("y")
    if xd is None:
        fill_axis_from_flat(spec["x"], meta, "x")
    else:
        fill_axis_from_flat(spec["x"], meta, "x")
    if yd is None:
        fill_axis_from_flat(spec["y"], meta, "y")
    else:
        fill_axis_from_flat(spec["y"], meta, "y")
    # categories may live at top level or inside x axis
    cats = _find_categories(meta)
    for axis in (spec["x"], spec["y"]):
        if axis.get("categories") and not cats:
            cats = [str(c) for c in axis["categories"]]
    spec["categories"] = cats
    # chart type
    ct = _find_chart_type(meta)
    if ct:
        spec["chart_type"] = ct[0]
    # series
    spec["series"] = find_series(meta, warnings)
    # series type fallback
    types = [s["type"] for s in spec["series"] if s.get("type")]
    if types:
        bar_count = sum(1 for t in types if t == "bar")
        if bar_count and not ct:
            spec["chart_type"] = "bar"
        for s in spec["series"]:
            if not s.get("type"):
                s["type"] = "bar" if spec["chart_type"] == "bar" else "line"
    else:
        for s in spec["series"]:
            s["type"] = "bar" if spec["chart_type"] == "bar" else "line"
    if spec["series"] and all(s["type"] == "bar" for s in spec["series"]):
        spec["chart_type"] = "bar"
    # stacked
    stacked = _find_stacked(meta)
    if stacked is None:
        raws = [str(s.get("raw", "")).lower() for s in spec["series"]]
        stacked = any(("stack" in r) for r in raws)
    spec["stacked"] = bool(stacked)
    # axis defaults for height_fraction / category
    for axis in (spec["x"], spec["y"]):
        if axis["scale"] is None:
            axis["scale"] = "linear"
        if axis["scale"] == "category" and not axis.get("categories"):
            axis["categories"] = [str(l) for l in (axis.get("tick_labels") or axis.get("ticks") or [])] or None
    # category detection: ticks given as strings that are not numeric
    for which in ("x", "y"):
        axis = spec[which]
        kind = axis.get("_tick_kind")
        if kind == "category" and axis["scale"] != "category":
            labels = [l for l in axis.get("tick_labels") or [] if l is not None]
            if labels:
                axis["scale"] = "category"
                axis["categories"] = labels
                axis["ticks"] = []
        if axis["scale"] == "category" and not axis.get("categories"):
            labs = [str(l) for l in (axis.get("tick_labels") or []) if l is not None]
            if labs:
                axis["categories"] = labs
    spec["plot_bbox"] = _find_plot_bbox(meta)
    legend = _find_legend(meta)
    if legend:
        spec["legend"] = legend
    # collect layout hints that are useful for debugging
    hints = {}
    for k, v in meta.items():
        if isinstance(v, (str, int, float)) and len(str(v)) < 200 and \
                _norm(k) in {"image", "imagefile", "filename", "dpi", "width", "height",
                             "note", "notes", "description", "source", "comment", "unit",
                             "legend", "legendtitle"}:
            hints[str(k)] = v
    spec["layout_hints"] = hints
    if not spec["series"]:
        warnings.append("meta.json has no recognisable series list; "
                        "an empty data.csv will be written")
    return spec


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:
        return None


def apply_overrides(spec, ov):
    """Merge /app/work/digitize_overrides.json into a spec (returns new spec)."""
    if not isinstance(ov, dict):
        return spec
    import copy
    spec = copy.deepcopy(spec)
    if ov.get("case_id"):
        spec["case_id"] = str(ov["case_id"])
    if ov.get("title"):
        spec["title"] = str(ov["title"])
    if ov.get("chart_type"):
        t = parse_series_type(ov["chart_type"])
        if t:
            spec["chart_type"] = t
    if "stacked" in ov:
        spec["stacked"] = bool(ov["stacked"])
    if ov.get("plot_bbox"):
        b = _parse_box(ov["plot_bbox"])
        if b:
            spec["plot_bbox"] = b
    if ov.get("categories"):
        spec["categories"] = [str(c) for c in ov["categories"]]
    for which in ("x", "y"):
        o = ov.get(which)
        if not isinstance(o, dict):
            continue
        axis = spec[which]
        for key in ("label", "unit", "scale", "range", "tick_values", "tick_labels",
                    "tick_pixels", "pixel_span", "categories", "invert"):
            if key in o:
                axis[key] = o[key]
        if "ticks" in o:
            t = _extract_ticks(o["ticks"])
            axis["ticks"] = t["values"]
            axis["tick_labels"] = t["labels"]
            if any(p is not None for p in t["pixels"]):
                axis["tick_pixels"] = t["pixels"]
        if "tick_values" in o:
            t = _extract_ticks(o["tick_values"])
            axis["ticks"] = t["values"]
            if t["labels"]:
                axis["tick_labels"] = t["labels"]
        if "min" in o and "max" in o:
            a = parse_number(o["min"])
            b = parse_number(o["max"])
            if a is not None and b is not None:
                axis["range"] = [min(a, b), max(a, b)]
        if "scale" in o:
            s = _parse_scale(o["scale"])
            if s:
                axis["scale"] = s
        if axis["unit"] and axis["label"] and axis["unit"] not in axis["label"]:
            axis["label"] = "%s (%s)" % (axis["label"], axis["unit"])
    if isinstance(ov.get("series"), list):
        new = []
        for i, item in enumerate(ov["series"]):
            if not isinstance(item, dict):
                continue
            base = spec["series"][i] if i < len(spec["series"]) else {}
            rec = dict(base)
            rec.setdefault("index", i)
            if item.get("name"):
                rec["name"] = str(item["name"])
            if item.get("color") is not None:
                c = _parse_color(item["color"])
                if c:
                    rec["color"] = c
                    rec["color_hex"] = "#%02x%02x%02x" % c
            if item.get("type"):
                t = parse_series_type(item["type"])
                if t:
                    rec["type"] = t
            new.append(rec)
        if new:
            spec["series"] = new
    if ov.get("legend_bbox"):
        b = _parse_box(ov["legend_bbox"])
        if b:
            spec["legend"]["bbox"] = b
    if ov.get("legend_location"):
        spec["legend"]["location"] = str(ov["legend_location"])
    return spec


if __name__ == "__main__":
    import sys
    for p in sys.argv[1:]:
        m = load_json(p)
        s = parse_meta(m)
        print(json.dumps({k: v for k, v in s.items() if k not in ("raw_meta",)},
                         ensure_ascii=False, indent=1, default=str)[:4000])
