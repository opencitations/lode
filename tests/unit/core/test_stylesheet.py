"""The stylesheet stays inside .lode-root, so a host page that embeds the viewer keeps its own styles."""
import re
from pathlib import Path

import lode

_CSS = Path(lode.__file__).parent / "static" / "style.css"


def _selectors(css: str):
    """Yield every selector of a stylesheet, the ones inside @media included.

    Comments are dropped first; a selector list is split on the commas that are not
    inside parentheses, so `:is(h1, h2)` stays one selector.
    """
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    for prelude in re.findall(r"([^{}]+)\{", css):
        prelude = prelude.strip()
        if prelude.startswith("@"):
            continue
        for part in re.split(r",(?![^(]*\))", prelude):
            yield part.strip()


def test_every_selector_is_under_the_root():
    """A rule outside .lode-root would restyle the page that embeds the viewer."""
    loose = [s for s in _selectors(_CSS.read_text(encoding="utf-8"))
             if not s.startswith((".lode-root", ":where(.lode-root)"))]
    assert loose == []
