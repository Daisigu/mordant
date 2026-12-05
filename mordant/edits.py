"""In-place edits of Alacritty, kitty, foot and editor settings files."""
from __future__ import annotations

import json
import re

from . import branding as B

# ------------------------------------------------------- config file edits
def set_json_string(text, key, value):
    """Set a top-level string key in a (possibly JSONC) settings file, keeping everything else."""
    val = json.dumps(value)
    pat = re.compile(r'("%s"\s*:\s*)"(?:[^"\\]|\\.)*"' % re.escape(key))
    if pat.search(text):
        return pat.sub(lambda m: m.group(1) + val, text, count=1)
    i = text.find("{")
    if i < 0:
        return '{\n    "%s": %s\n}\n' % (key, val)
    rest = re.sub(r"(//[^\n]*|/\*.*?\*/|\s)+", "", text[i + 1:], count=0, flags=re.S)
    comma = "" if rest.startswith("}") else ","
    return text[:i + 1] + '\n    "%s": %s%s' % (key, val, comma) + text[i + 1:]


def set_alacritty_import(text, theme_path):
    new = '"%s"' % theme_path
    m = re.search(r"^(\s*import\s*=\s*)\[(.*?)\]\s*$", text, re.M)
    if m:
        items = [i for i in re.findall(r'"([^"]*)"', m.group(2)) if "/themes/" not in i]
        items.append(theme_path)
        return text[:m.start()] + m.group(1) + "[" + ", ".join('"%s"' % i for i in items) + "]" + text[m.end():]
    g = re.search(r"^\[general\]\s*$", text, re.M)
    if g:
        return text[:g.end()] + "\nimport = [%s]" % new + text[g.end():]
    return "[general]\nimport = [%s]\n\n" % new + text


_OWN_THEME_FILE = r"(?:%s)-[^\s\"']*" % "|".join([B.FILE_PREFIX] + B.LEGACY_FILE_PREFIXES)


def set_kitty_include(text, rel):
    """Keep exactly one `include themes/<ours>` line, last, so it wins over earlier colour lines."""
    kept = [l for l in text.splitlines() if not re.match(r"^\s*include\s+themes/" + _OWN_THEME_FILE + r"\s*$", l)]
    while kept and not kept[-1].strip():
        kept.pop()
    return "\n".join(kept + (["" ] if kept else []) + ["include " + rel]) + "\n"


def set_foot_include(text, path):
    """foot wants include= in the main section, i.e. before the first [section]."""
    kept = [l for l in text.splitlines() if not re.match(r"^\s*include\s*=.*/" + _OWN_THEME_FILE + r"\s*$", l)]
    return "include=%s\n%s" % (path, "\n".join(kept) + ("\n" if kept else ""))
