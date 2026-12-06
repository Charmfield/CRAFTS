"""Report prose with explicit LaTeX math, shared by ordinary and database views."""
import re
from module10_experimental_math import _tex_escape

_MATH = re.compile(r'(?<!\\)\$\$[\s\S]*?(?<!\\)\$\$|(?<!\\)\$(?!\$)[\s\S]*?(?<!\\)\$|\\\([\s\S]*?\\\)|\\\[[\s\S]*?\\\]')


def number_tex(text):
    """A number for a text cell, set in math so that its minus is a minus sign and not a hyphen."""
    return f"${str(text).strip()}$"


def prose_tex(text):
    """Escape prose while retaining author-declared math spans, without guessing."""
    result, end = [], 0
    for match in _MATH.finditer(str(text)):
        result.extend((_tex_escape(str(text)[end:match.start()]), match.group()))
        end = match.end()
    result.append(_tex_escape(str(text)[end:]))
    return ''.join(result)


