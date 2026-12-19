#!/usr/bin/env python3
import os, sys
sys.path.insert(0, os.environ.get('XRD_SKILL_SCRIPTS', ''))
from render_preview import render_svg_to_png
inp, out = sys.argv[1], sys.argv[2]
res = render_svg_to_png(inp, out)
print(res or 'failed')
sys.exit(0 if res else 1)
