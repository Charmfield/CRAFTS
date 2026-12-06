"""Mechanical original HTML/JATS delivery; no measurement interpretation."""
from dataclasses import dataclass
import re
from urllib.parse import urljoin
from lxml import etree, html


@dataclass(frozen=True)
class MarkupTextConversion:
    segments: tuple[dict, ...]
    outcome: str
    format: str
    stderr_excerpt: str | None = None

    def diagnostic(self):
        return {"outcome": self.outcome, "format": self.format,
                "segment_count": len(self.segments),
                "text_character_count": sum(len(row["text"]) for row in self.segments),
                "stderr_excerpt": self.stderr_excerpt}


_BLOCKS = {"p", "div", "section", "article", "figure", "figcaption", "table",
           "thead", "tbody", "tr", "li", "ul", "ol", "h1", "h2", "h3", "h4",
           "h5", "h6", "title", "sec", "body", "abstract", "ref", "ref-list",
           "disp-formula", "table-wrap", "caption"}


def _local(node):
    return etree.QName(node).localname if isinstance(node.tag, str) else ""


def _math(node):
    tag = _local(node)
    parts = [_math(child) for child in node]
    if any(part is None for part in parts):
        return None
    if tag in {"mi", "mn", "mo"}:
        return "".join(node.itertext())
    if tag == "mtext":
        return r"\text{" + "".join(node.itertext()) + "}"
    if tag in {"math", "mrow", "mstyle", "mpadded"}:
        return "".join(parts)
    if tag == "mspace":
        return " "
    if tag in {"msub", "msup"} and len(parts) == 2:
        return "{" + parts[0] + "}" + ("_" if tag == "msub" else "^") + "{" + parts[1] + "}"
    if tag == "msubsup" and len(parts) == 3:
        return "{" + parts[0] + "}_{" + parts[1] + "}^{" + parts[2] + "}"
    if tag == "mfrac" and len(parts) == 2:
        return r"\frac{" + parts[0] + "}{" + parts[1] + "}"
    if tag == "msqrt":
        return r"\sqrt{" + "".join(parts) + "}"
    if tag in {"mover", "munder"} and len(parts) == 2:
        return (r"\overset{" if tag == "mover" else r"\underset{") + parts[1] + "}{" + parts[0] + "}"
    return None


def convert_markup(body, format, body_xpath=None):
    """Convert the original article subtree, keeping native positions and math."""
    try:
        tree = (html.fromstring(body) if format == "html" else
                etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True)))
        if format == "html":
            roots = tree.xpath(body_xpath or '//article')
            if len(roots) != 1 or not isinstance(roots[0], etree._Element):
                raise ValueError("Identify the complete article body with its observed XPath; a landing page is not full text.")
            root = roots[0]
        elif format == "xml":
            root = tree
            if _local(root) != "article" or not root.xpath('.//*[local-name()="body"]/*'):
                raise ValueError("Expected an original article XML with a complete body.")
        else:
            raise ValueError("Unsupported original format")
        references = []

        def render(node):
            tag = _local(node)
            if not tag or tag in {"script", "style", "nav", "noscript"}:
                return ""
            marker = ""
            if tag in _BLOCKS or node is root:
                ident = node.get("id") or next((parent.get("id") for parent in node.iterancestors() if parent.get("id")), None)
                xpath = node.getroottree().getpath(node)
                references.append({"source_position": f"{format.upper()} " + (f"#{ident}; " if ident else "") + xpath,
                                   "fragment": ident if format == "html" else None})
                marker = f"\n[[source:{len(references)}]]\n"
            if tag == "math":
                tex = node.get("alttext") or next(iter(node.xpath('.//*[local-name()="annotation" and @encoding="application/x-tex"]/text()')), None)
                tex = tex or _math(node)
                return "$" + tex + "$" if tex is not None else etree.tostring(node, encoding="unicode", with_tail=False)
            if tag in {"img", "graphic", "inline-graphic"}:
                source = node.get("src") or node.get("{http://www.w3.org/1999/xlink}href") or ""
                return f"[original asset: {source}; alt: {node.get('alt') or ''}]"
            inside = node.text or ""
            for child in node:
                inside += render(child) + (child.tail or "")
            if tag in {"table", "th", "td", "tr", "sup", "sub"}:
                attrs = "".join(f' {key}="{node.get(key)}"' for key in ["rowspan", "colspan"] if node.get(key))
                return marker + f"<{tag}{attrs}>" + inside + f"</{tag}>\n"
            if tag == "a" and node.get("href"):
                return f"[{inside}]({node.get('href')})"
            return marker + inside + ("\n" if tag in _BLOCKS or tag == "br" else "")

        rendered = render(root)
        pieces = re.split(r'\n\[\[source:(\d+)\]\]\n', rendered)
        segments = tuple({**references[int(pieces[i])-1], "text": pieces[i+1].strip()}
                         for i in range(1, len(pieces), 2) if pieces[i+1].strip())
        if not segments:
            raise ValueError("Article body has no readable content")
        return MarkupTextConversion(segments, "success", format)
    except (ValueError, etree.Error) as error:
        return MarkupTextConversion((), "unusable_markup", format, str(error)[:2000])


def markup_segments(conversion, locator, route):
    from module10_documentary import _DocumentSegment
    return tuple(_DocumentSegment(
        locator + ("#" + row["fragment"] if row["fragment"] else ""),
        row["text"], route, row["source_position"])
        for row in conversion.segments)


def original_assets(path, format, locator):
    """Expose observed visual references; do not invent repository asset URLs."""
    raw = open(path, "rb").read()
    root = html.fromstring(raw) if format == "html" else etree.fromstring(
        raw, etree.XMLParser(resolve_entities=False, no_network=True))
    result = []
    for node in root.iter():
        if _local(node) not in {"img", "graphic", "inline-graphic"}:
            continue
        source = node.get("src") or node.get("{http://www.w3.org/1999/xlink}href")
        if source:
            result.append({"reference": source, "url": urljoin(locator, source) if format == "html" else
                           source if source.startswith(("https://", "http://")) else None,
                           "alt": node.get("alt")})
    return result
