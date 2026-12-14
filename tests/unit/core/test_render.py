"""Tests of lode.render: a page and an embed fragment produced without the web service."""
from pathlib import Path
from urllib.parse import quote

import lode
from lode import Links

_CITO = Path(__file__).resolve().parents[2] / "data" / "cito.ttl"


class _HostLinks(Links):
    """Links of a host that serves every resource under its own route."""

    def resource(self, iri: str) -> str:
        """Return the host route of the page of a resource."""
        return f"/docs/view?r={quote(iri, safe='')}"


def test_embed_is_a_fragment():
    """An embed render has the LODE root and neither a document shell nor a script."""
    html = lode.render(lode.read(str(_CITO), "owl"), embed=True)
    assert html.startswith('<div class="lode-root lode-embed"')
    assert "<html" not in html and "<script" not in html
    assert "style.css" not in html


def test_page_is_a_document():
    """Without embed the render is a whole page that links the stylesheet."""
    html = lode.render(lode.read(str(_CITO), "owl"))
    assert "<html" in html and "static/style.css" in html


def test_links_are_routed_to_the_host():
    """The resource links of the fragment come from the Links the host passes."""
    html = lode.render(lode.read(str(_CITO), "owl"), embed=True, links=_HostLinks())
    assert "/docs/view?r=" in html
