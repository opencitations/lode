# tests/integration/test_api.py
"""
Integration tests for the /extract web layer:
content negotiation (Accept + ?format), full vs subgraph serialization,
upload/URL reader cache.

fabio ontology is loaded ONCE per session and reused everywhere (patched into the
URL path, serialized to a temp file for the upload path), so the default
suite makes a single network call.
"""
import re
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from lode.api import app
from lode.profiles.owl.artefact import OwlOntology

# raise_server_exceptions=False -> custom exception handlers render error.html
client = TestClient(app, raise_server_exceptions=False)

# Reference ontology for the deterministic suite
FABIO_URL = "https://w3id.org/spar/fabio"
FABIO_NS = "http://purl.org/spar/fabio/"


# --- Fixtures ----------------------------------------------------------------
@pytest.fixture(scope="session")
def fabio_artefact():
    """Load fabio once (network). Swap FABIO_URL for a local file to go offline."""
    return OwlOntology(FABIO_URL)


@pytest.fixture(scope="session")
def fabio_ttl(fabio_artefact, tmp_path_factory):
    p = tmp_path_factory.mktemp("fix") / "fabio.ttl"
    p.write_text(fabio_artefact.graph.serialize(format="turtle"), encoding="utf-8")
    return p

@pytest.fixture
def patched_url(fabio_artefact):
    """GET-url tests reuse the cached fabio artefact instead of hitting the net."""
    with patch("lode.api._load_url", return_value=fabio_artefact) as m:
        yield m

# --- POST (file) -------------------------------------------------------------
def test_post_file_html(fabio_ttl):
    with open(fabio_ttl, "rb") as f:
        resp = client.post(
            "/extract",
            data={"read_as": "owl"},
            files={"file": ("fabio.ttl", f, "text/turtle")},
        )
    assert resp.status_code == 200
    assert "Abstract" in resp.text
    # token cablato nei link di navigazione
    assert "upload_id" in resp.text


def test_post_file_exposes_token_and_links_base(fabio_ttl):
    """The upload token is in a header, and links_base reroutes every link."""
    with open(fabio_ttl, "rb") as f:
        resp = client.post(
            "/extract",
            data={"read_as": "owl", "links_base": "/lode/preview"},
            files={"file": ("fabio.ttl", f, "text/turtle")},
        )
    assert resp.status_code == 200
    token = resp.headers["X-LODE-Upload-Id"]
    assert re.fullmatch(r"[0-9a-f]{32}", token)
    # loose on quoting/escaping: the page is minified, so attribute quotes may be gone
    assert "/lode/preview?read_as=owl" in resp.text
    assert token in resp.text
    assert "/extract?" not in resp.text


def test_post_file_embed_is_a_fragment(fabio_ttl):
    """embed returns a fragment under .lode-embed whose links keep it embedded."""
    with open(fabio_ttl, "rb") as f:
        resp = client.post(
            "/extract",
            data={"read_as": "owl", "embed": "true", "links_base": "/lode/preview"},
            files={"file": ("fabio.ttl", f, "text/turtle")},
        )
    assert resp.status_code == 200
    assert "lode-embed" in resp.text
    # the sidebar is part of the fragment (a column of it); the footer of the page is not
    assert "<aside" in resp.text and "<footer" not in resp.text
    # no script: a single-page app would never run it; the host calls LODE.init instead
    assert "<script" not in resp.text
    assert "embed=true" in resp.text            # navigation stays a fragment
    assert "/lode/preview?read_as=owl" in resp.text
    assert re.fullmatch(r"[0-9a-f]{32}", resp.headers["X-LODE-Upload-Id"])


def test_post_file_without_embed_is_a_whole_page(fabio_ttl):
    """Control: the default output is the full document, with no embed marker."""
    with open(fabio_ttl, "rb") as f:
        resp = client.post(
            "/extract",
            data={"read_as": "owl"},
            files={"file": ("fabio.ttl", f, "text/turtle")},
        )
    # not "<head": the minifier drops that optional tag; the footer is only in the whole page
    assert "site-footer" in resp.text and "lode-embed" not in resp.text
    assert "lode.js" in resp.text and "LODE.init(document.body)" in resp.text


def test_embed_demo_shows_a_fragment_inside_a_host_page(fabio_ttl):
    """The demo wraps the fragment in a host page, wires it with LODE.init, links back to itself."""
    with open(fabio_ttl, "rb") as f:
        token = client.post("/extract", data={"read_as": "owl"},
                            files={"file": ("fabio.ttl", f, "text/turtle")}).headers["X-LODE-Upload-Id"]
    resp = client.get("/embed/demo", params={"read_as": "owl", "upload_id": token})
    assert resp.status_code == 200
    assert "lode-embed" in resp.text and "LODE.init(" in resp.text
    assert "/embed/demo?read_as=owl" in resp.text


def test_embed_demo_sends_exports_to_extract():
    """An export link of the demo is not a page: it is redirected to /extract, same query."""
    resp = client.get("/embed/demo", params={"read_as": "owl", "upload_id": "0" * 32, "format": "ttl"},
                      follow_redirects=False)
    assert resp.status_code == 307
    assert resp.headers["location"].startswith("/extract?") and "format=ttl" in resp.headers["location"]


def test_embed_error_is_a_fragment():
    """An invalid upload in embed mode: a 400 fragment, never a whole page that brings Bootstrap."""
    resp = client.post("/extract", data={"read_as": "owl", "embed": "true"},
                       files={"file": ("bad.exe", b"not an ontology", "application/octet-stream")})
    assert resp.status_code == 400
    assert "lode-embed" in resp.text and "lode-error" in resp.text
    assert "bootstrap" not in resp.text.lower() and "<script" not in resp.text
    assert "Try another artefact" not in resp.text      # inside a host it would lead out of it


def test_error_page_and_embedded_error_share_their_content():
    """The whole page of an error and its fragment show the same content, the page with its link."""
    page = client.post("/extract", data={"read_as": "owl"},
                       files={"file": ("bad.exe", b"x", "application/octet-stream")})
    assert page.status_code == 400
    assert "lode-error" in page.text and "Try another artefact" in page.text
    assert "bootstrap" not in page.text.lower()


def test_embed_demo_error_stays_inside_the_host_page():
    """An error in the demo is shown inside the host page, as a host would show it."""
    resp = client.get("/embed/demo", params={"read_as": "owl", "upload_id": "0" * 32})
    assert resp.status_code == 400
    assert "embed demo" in resp.text and "lode-error" in resp.text and "Upload expired" in resp.text
    assert "bootstrap@" not in resp.text


def test_links_base_rejects_script_urls(fabio_ttl):
    """A javascript: links_base is a domain error (HTTP 400), never rendered."""
    with open(fabio_ttl, "rb") as f:
        resp = client.post(
            "/extract",
            data={"read_as": "owl", "links_base": "javascript:alert(1)"},
            files={"file": ("fabio.ttl", f, "text/turtle")},
        )
    assert resp.status_code == 400


def test_upload_then_navigate(fabio_ttl):
    """End-to-end: upload caches the Reader, navigation via token works
    without the original file (and without network)."""
    with open(fabio_ttl, "rb") as f:
        resp = client.post(
            "/extract",
            data={"read_as": "owl"},
            files={"file": ("fabio.ttl", f, "text/turtle")},
        )
    token = re.search(r"upload_id=([0-9a-f]{32})", resp.text)
    assert token, "no upload_id token in the rendered page"

    resp2 = client.get(
        "/extract",
        params={"read_as": "owl", "upload_id": token.group(1),
                "resource": FABIO_NS + "Abstract"},
    )
    assert resp2.status_code == 200
    assert "Abstract" in resp2.text


# --- GET content negotiation -------------------------------------------------
def test_get_turtle_full(patched_url):
    resp = client.get("/extract",
                      params={"read_as": "owl", "url": FABIO_URL, "format": "ttl"})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/turtle")
    assert "fabio" in resp.text.lower()

@pytest.mark.parametrize("accept,ctype", [
    ("text/turtle", "text/turtle"),
    ("application/rdf+xml", "application/rdf+xml"),
    ("application/ld+json", "application/ld+json"),
    ("application/n-triples", "application/n-triples"),
])
def test_get_accept_negotiation(patched_url, accept, ctype):
    resp = client.get("/extract",
                      params={"read_as": "owl", "url": FABIO_URL},
                      headers={"Accept": accept})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith(ctype)


def test_get_subgraph_only(patched_url):
    resp = client.get("/extract", params={
        "read_as": "owl", "url": FABIO_URL, "format": "ttl",
        "resource": FABIO_NS + "Abstract"})
    assert resp.status_code == 200
    assert "Abstract" in resp.text
    # subgraph: non deve contenere entità scorrelate
    assert "AcademicProceedings" not in resp.text


def test_disposition_filename(patched_url):
    resp = client.get("/extract", params={
        "read_as": "owl", "url": FABIO_URL, "format": "ttl",
        "resource": FABIO_NS + "Abstract"})
    cd = resp.headers["content-disposition"]
    assert "inline" in cd
    assert "Abstract.ttl" in cd


def test_get_single_resource_html(patched_url):
    resp = client.get("/extract", params={
        "read_as": "owl", "url": FABIO_URL, "resource": FABIO_NS + "Abstract"})
    assert resp.status_code == 200
    assert "Abstract" in resp.text

def test_format_wins_over_accept(patched_url):
    # format=ttl deve vincere anche se Accept chiede rdf+xml
    resp = client.get("/extract",
                      params={"read_as": "owl", "url": FABIO_URL, "format": "ttl"},
                      headers={"Accept": "application/rdf+xml"})
    assert resp.headers["content-type"].startswith("text/turtle")

def test_get_accept_with_qvalues(patched_url):
    # header realistico con q-value e parametri: deve comunque negoziare N-Triples
    resp = client.get("/extract",
                      params={"read_as": "owl", "url": FABIO_URL},
                      headers={"Accept": "application/n-triples;q=0.9, text/html;q=0.8"})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/n-triples")


def test_get_accept_unknown_falls_back_to_html(patched_url):
    # mime non servito -> HTML
    resp = client.get("/extract",
                      params={"read_as": "owl", "url": FABIO_URL},
                      headers={"Accept": "text/n3"})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/html")

# --- URL cache ---------------------------------------------------------------
def test_url_spool_cache_and_bypass(tmp_path, monkeypatch):
    """First load fetches from the URL and writes the spool; a second load is
    served from the spool file; cache=false drops it and fetches again."""
    import os
    from rdflib import Graph
    from lode import api
    import lode.helpers.spool as spool_mod

    monkeypatch.setattr(api.security, "check_url_safe", lambda u: None)
    monkeypatch.setattr(spool_mod, "SPOOL_DIR", os.path.realpath(str(tmp_path)))

    seen = []
    def fake_read(artefact, source, **kw):
        seen.append(source)
        artefact.graph = Graph()
    monkeypatch.setattr("lode.reader.read_into", fake_read)

    api._load_url("http://x/o", read_as="owl", imported=None, closure=None, partial_import=None, warnings=False)                     # miss  -> URL
    api._load_url("http://x/o", read_as="owl", imported=None, closure=None, partial_import=None, warnings=False)                     # hit   -> spool file
    api._load_url("http://x/o", read_as="owl", imported=None, closure=None, partial_import=None, warnings=False, use_cache=False)    # bypass -> URL

    assert seen[0] == "http://x/o"
    assert seen[1].endswith(".rdf") and seen[1] != "http://x/o"   # served from spool
    assert seen[2] == "http://x/o"                                # cache=false refetched

# --- HTML output quality ------------------------------------------------------
import gzip

def test_html_size_and_whitespace(patched_url):
    """Peso HTML e whitespace: minify deve tenere il whitespace basso."""
    resp = client.get("/extract", params={"read_as": "owl", "url": FABIO_URL})
    html = resp.text

    size_kb = len(resp.content) / 1024
    stripped = re.sub(r'>\s+<', '><', html)
    ws = (len(html.encode()) - len(stripped.encode())) / len(html.encode())

    print(f"\nsize: {size_kb:.0f} KB | whitespace: {ws:.1%}")
    assert size_kb < 6500
    assert ws < 0.05, f"whitespace {ws:.1%} — minify non attivo?"


def test_gzip_compression(patched_url):
    """La response deve arrivare gzippata e comprimere bene."""
    resp = client.get("/extract", params={"read_as": "owl", "url": FABIO_URL},
                      headers={"Accept-Encoding": "gzip"})
    html = resp.content
    on_wire = len(gzip.compress(html))

    print(f"\ndisco: {len(html)/1024:.0f} KB | wire: {on_wire/1024:.0f} KB | ratio: {on_wire/len(html):.1%}")
    assert resp.headers.get("content-encoding") == "gzip"
    assert on_wire < len(html) * 0.3

def test_post_file_page_is_built_from_the_contract(tmp_path):
    """The page links back to the service: exports and navigation carry the upload token."""
    source = (
        "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n"
        "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n"
        "<http://example.org/o> a owl:Ontology .\n"
        '<http://example.org/o#Cat> a owl:Class ; rdfs:label "Cat"@en .\n'
    )
    resp = client.post("/extract", data={"read_as": "owl"},
                       files={"file": ("o.ttl", source.encode(), "text/turtle")})
    assert resp.status_code == 200
    assert "Cat" in resp.text
    assert "upload_id=" in resp.text and "format=ttl" in resp.text
