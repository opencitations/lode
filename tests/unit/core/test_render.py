"""Tests of lode.render: a page and an embed fragment produced without the web service."""
from pathlib import Path
from urllib.parse import quote

import pytest

import lode
from lode import Links
from lode.exceptions import ArtefactValidationError
from lode.helpers.links import QueryLinks

_CITO = Path(__file__).resolve().parents[2] / "data" / "cito.ttl"
_CAT = "http://example.org/o#Cat"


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


def test_query_links():
    """With no fixed query string a link is the route plus its own parameters."""
    links = QueryLinks("/docs/view")
    assert links.home() == "/docs/view"
    assert links.resource(_CAT) == "/docs/view?resource=http%3A//example.org/o%23Cat"
    assert links.export("ttl") == "/docs/view?format=ttl"
    assert links.export("xml", _CAT) == "/docs/view?resource=http%3A//example.org/o%23Cat&format=xml"


def test_links_base_routes_the_links_of_the_library():
    """links_base does for lode.render what it does for the web service."""
    html = lode.render(lode.read(str(_CITO), "owl"), embed=True, links_base="/docs/view")
    assert "/docs/view?resource=" in html
    assert "/docs/view?format=ttl" in html


def test_links_base_refuses_an_unsafe_value():
    """The same rule as the web service: a site-relative path, never a URL."""
    with pytest.raises(ArtefactValidationError):
        lode.render(lode.read(str(_CITO), "owl"), embed=True, links_base="https://evil.example/x")


def test_links_and_links_base_are_exclusive():
    """Two ways of saying where the links go would be ambiguous."""
    with pytest.raises(ArtefactValidationError):
        lode.render(lode.read(str(_CITO), "owl"), links_base="/docs/view", links=_HostLinks())


def test_export_accepts_the_extension_of_a_link():
    """A host can pass the `ext` of an export link to the viewer, as well as the format name."""
    from lode.viewer import get_viewer

    viewer = get_viewer(lode.read(str(_CITO), "owl"))
    assert viewer.export_main("ttl") == viewer.export_main("turtle")
    assert viewer.export_main("jsonld") == viewer.export_main("json-ld")
    assert not viewer.export_main("ttl").startswith("# serialization error")
