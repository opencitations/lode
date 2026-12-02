# lode/api.py
"""LODE 2.0 — HTTP API.

Endpoints:
    GET  /               web form
    GET  /health         liveness probe
    GET  /extract        render an artefact (HTML, or RDF via content negotiation)
    POST /extract        same, from an uploaded file
    GET  /build          static documentation site, as a ZIP archive
    POST /build          same, from an uploaded file
    GET  /embed/demo     the embed mode at work: a fragment inside a host page
"""

# ==========================================================================
# 1. IMPORTS
# ==========================================================================
from pathlib import Path
from typing import Optional, Dict, Tuple
from urllib.parse import urlencode
import hashlib
import logging
import os
import shutil
import traceback
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.middleware.gzip import GZipMiddleware
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

# Internal modules
from lode import profiles
from lode.helpers.formats import SERIALIZATION_FORMATS
from lode.helpers.html_utils import minify as _minify
import lode.helpers.spool as spool
import lode.core as core
from lode import security
from lode.exceptions import ArtefactValidationError, BuildCapacityError, LODEError
from lode.helpers.site_zip import build_zip, slugify
from lode.helpers.rdf import iri_local_name
from urllib.parse import quote, urlencode
from lode.helpers.links import Links

# ==========================================================================
# 2. APP SETUP
# ==========================================================================
LOG_LEVEL = os.getenv("LODE_LOG_LEVEL", "WARNING").strip().upper()

logging.basicConfig(
    level=LOG_LEVEL,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
# Third-party loggers: silence per-request HTTP noise and URI warnings.
logging.getLogger("urllib3").setLevel(logging.WARNING)
logging.getLogger("rdflib").setLevel(logging.ERROR)
logger = logging.getLogger(__name__)

# When enabled, error pages include the full traceback (development only).
DEBUG = os.getenv("LODE_DEBUG", "").strip().lower() in ("1", "true", "yes", "on")

TAGS_METADATA = [
    {"name": "extract", "description": "Render a semantic artefact as HTML or serialized RDF."},
    {"name": "build", "description": "Generate a full static documentation site, delivered as a ZIP."},
    {"name": "ops", "description": "Operational endpoints: web form and health probe."},
]

app = FastAPI(
    title="LODE 2.0 API",
    version="0.3.12",
    description="Live OWL Documentation Environment — extract and document "
                "RDF/OWL/SKOS semantic artefacts as browsable HTML.",
    license_info={"name": "ISC"},
    contact={"name": "OpenCitations", "url": "https://github.com/opencitations/lode"},
    openapi_tags=TAGS_METADATA,
)

# Compress HTML responses on the wire.
app.add_middleware(GZipMiddleware, minimum_size=1000)
# Fix "blocked loading mixed active content" on style.css behind a proxy.
app.add_middleware(ProxyHeadersMiddleware, trusted_hosts="*")

_PKG_DIR = Path(__file__).resolve().parent
app.mount("/static", StaticFiles(directory=str(_PKG_DIR / "static")), name="static")


def _jinja_templates(template_dirs) -> Jinja2Templates:
    """Build a Jinja environment over a search path of template folders; the first match wins.

    The produced HTML is beautified (trim_blocks, lstrip_blocks) before it is minified.
    """
    built = Jinja2Templates(directory=[str(d) for d in template_dirs])
    built.env.trim_blocks = True
    built.env.lstrip_blocks = True
    return built

# The base templates: they also hold index.html and error.html, which no format replaces.
templates = _jinja_templates([_PKG_DIR / "templates"])

# One environment per search path (that is, per format), built on first use: compiling the
# templates on every request would be slow. Two threads may build the same one; harmless.
_format_templates: Dict[Tuple[str, ...], Jinja2Templates] = {}

def _templates_for(template_dirs) -> Jinja2Templates:
    """Return the Jinja environment of a search path, built on first use and then reused."""
    key = tuple(str(d) for d in template_dirs)
    if key not in _format_templates:
        _format_templates[key] = _jinja_templates(template_dirs)
    return _format_templates[key]

class _WebLinks(Links):
    """The addresses of the web service: every page is a request to /extract that keeps the view parameters."""

    def __init__(self, nav_qs: str, read_as: Optional[str] = None, lang: Optional[str] = None,
                 links_base: Optional[str] = None, embed: bool = False):
        """`nav_qs` is the query string of the current view (see _nav_qs); `read_as` and `lang` its format and language.

        `links_base` replaces "/extract" as the address every link points to. A host that embeds
        the page and proxies it to this service (Lumis) sets it to its own route: the user's
        browser never talks to LODE directly, so links must lead back to the host. `embed` is
        kept in the links to another ontology, so the reader stays in the embedded view.
        """
        self._qs = nav_qs
        self._read_as = read_as
        self._lang = lang
        self._links_base = links_base
        self._embed = embed
        self._base = links_base or "/extract"

    def visualize(self, iri: str) -> Optional[str]:
        """Return the request that documents another ontology, read as the same format."""
        if not self._read_as:
            return None
        params = {"read_as": self._read_as, "url": iri, "lang": self._lang or "en"}
        if self._links_base:
            # the other ontology must stay behind the same host route
            params["links_base"] = self._links_base
        if self._embed:
            params["embed"] = "true"
        return f"{self._base}?" + urlencode(params)


    def resource(self, iri: str) -> str:
        """Return the request for the page of a resource."""
        return f"{self._base}?{self._qs}&resource={quote(iri, safe='/')}"

    def export(self, ext: str, iri: Optional[str] = None) -> str:
        """Return the request that serializes the artefact, or a resource, in the format with extension `ext`."""
        resource = f"&resource={quote(iri, safe='/')}" if iri else ""
        return f"{self._base}?{self._qs}{resource}&format={ext}"

    def home(self) -> str:
        """Return the request for the page of the whole artefact."""
        return f"{self._base}?{self._qs}"


# ==========================================================================
# 6. HTML HELPERS
# ==========================================================================

def _check_links_base(links_base: Optional[str]) -> None:
    """Reject a links_base that could turn the page's links into script or open redirects.

    The value is written into every href of the page, so only a site-relative path
    ("/lode/preview") is accepted. Absolute URLs are refused on purpose: anyone could craft
    a link to this service whose page sends the reader to another site (phishing under a
    trusted domain). "javascript:", protocol-relative ("//host") and backslash forms
    ("/\\host", read by browsers as "//host") are refused too.
    """
    if not links_base:
        return
    if (not links_base.startswith("/") or links_base.startswith("//")
            or any(c.isspace() or c in "?#\\" for c in links_base)):
        raise ArtefactValidationError("Invalid links_base", context={"links_base": links_base})


def _nav_qs(read_as: str, url, upload_id, lang, imported, closure, partial_import,
            links_base=None, embed=False) -> str:
    """Build the query string that keeps the current view parameters in navigation links.

    Exactly one of `upload_id` and `url` is emitted, so a link never mixes the two
    sources. Boolean options are included only when enabled. `links_base` and `embed` are
    carried along so that every page reached through a link keeps pointing to the same host
    route, and stays a fragment.
    """
    p = {"read_as": read_as, "lang": lang or ""}
    p["upload_id" if upload_id else "url"] = upload_id or (url or "")
    if imported:
        p["imported"] = "true"
    if closure:
        p["closure"] = "true"
    if partial_import:
        p["partial_import"] = "true"
    if links_base:
        p["links_base"] = links_base
    if embed:
        p["embed"] = "true"

    return urlencode(p)

def _render_view(request, artefact, *, resource, lang, source_url, upload_id, read_as,
                 imported=None, closure=None, partial_import=None, links_base=None, embed=False):
    """Render one resource (or the whole artefact) as the minified viewer page.

    The page is rendered from the viewer contract alone: every address in it comes from
    _WebLinks, which keeps the current source and options in the query string.
    `links_base` is validated here, the one place both /extract routes go through.
    With `embed` the output is a fragment (embed.html) instead of a whole document.
    The body is minified after rendering, so Content-Length is recomputed:
    keeping the old value would truncate the response.
    """
    _check_links_base(links_base)
    links = _WebLinks(_nav_qs(read_as, source_url, upload_id, lang, imported, closure, partial_import,
                              links_base, embed),
                      read_as, lang, links_base, embed)
    data = artefact.viewer.view(resource_uri=resource, language=lang, links=links)
    resp = _templates_for(artefact.viewer.template_dirs()).TemplateResponse(
        request, "embed.html" if embed else "page.html", dict(data))
    resp.body = _minify(resp.body.decode("utf-8")).encode("utf-8")
    resp.headers["content-length"] = str(len(resp.body))
    return resp


# ==========================================================================
# 7. READER RESOLUTION
# ==========================================================================
def _url_token(url, read_as, imported, closure, partial_import) -> str:
    """Return the stable cache key for a URL and its load options.

    Every option that changes the loaded graph is part of the key, so two
    requests share a cached copy only if they would produce the same result.
    """
    key =f"{url}|{read_as}|{imported}|{closure}|{partial_import}".encode()
    return "url_" + hashlib.sha256(key).hexdigest()[:32]


def _load_url(url, read_as, imported, closure, partial_import, warnings, use_cache=True):
    """Load an artefact from a URL, through the disk cache when allowed.

    The URL is validated first (SSRF protection). Only the main document is
    cached: modules (imports, closure) are re-applied on every hit, so the cache
    never goes stale on remote ontologies. Blocking: network and disk I/O.
    """
    # Enforce http(s)://host up front: a non-URL value (local path, file://, ...)
    # must never reach the loader and be opened as a local file.
    security.check_url_safe(url)
    spool.prune()
    token = _url_token(url, read_as, imported, closure,  partial_import)
    path = spool.get_path(token)
    if use_cache and os.path.exists(path):
        # cache hit: rebuild from the saved Turtle
        return core.read(path, read_as, imported=imported, closure=closure,
                         partial_import=partial_import, warnings=warnings, source_name=url)
    if not use_cache:
        # cache=false: drop the stale copy so the fresh fetch replaces it
        try:
            os.unlink(path)
        except OSError:
            pass
    # cache miss (or forced refresh): fetch and process the URL
    artefact = core.read(url, read_as, imported=imported, closure=closure,
                         partial_import=partial_import, warnings=warnings)
    # persist ONLY the main document: modules are re-applied on every hit.
    try:
        main = artefact.main_graph()
        with open(path, "wb") as f:
            f.write(main.serialize(format="turtle").encode("utf-8"))
    except OSError:
        pass
    return artefact

def _resolve_artefact(read_as: str, url, upload_id, imported, closure, partial_import, warnings,
                    use_cache=True):
    """Read an artefact from an uploaded file or from a URL.

    Raises ArtefactValidationError when the upload has expired or when neither
    source is given. Uploads win over URLs and are never re-fetched.
    """
    if upload_id:
        # Uploads are not re-fetched, so the cache flag does not apply to them.
        path = spool.get_path(upload_id)
        if not os.path.exists(path):
            raise ArtefactValidationError("Upload expired, please re-upload",
                                          context={"upload_id": upload_id})
        return core.read(path, read_as, imported=imported, closure=closure,
                         partial_import=partial_import, warnings=warnings)
    if url:
        return _load_url(url, read_as, imported, closure, partial_import, warnings, use_cache=use_cache)
    raise ArtefactValidationError("Missing 'url' or 'upload_id'")


async def _read_validated_upload(file: UploadFile) -> bytes:
    """Run every upload check in one place, then return the raw bytes."""
    security.check_extension(file.filename)
    content = await security.read_upload_capped(file)
    security.check_is_text(content)
    security.check_safe_xml(content.decode("utf-8-sig"))
    return content


# ==========================================================================
# 8. ZIP RESPONSE
# ==========================================================================
def _zip_response(artefact, slug: str, lang: Optional[str] = None) -> FileResponse:
    """Build the static site as a ZIP and return it as a download.

    Blocking and disk-heavy: callers must keep it off the event loop. The build
    directory is removed once the response has been sent. A service at capacity
    becomes a 503 with Retry-After, so clients know when to come back.
    """
    try:
        zip_path, workdir = build_zip(artefact, slug, lang)
    except BuildCapacityError as exc:
        raise HTTPException(503, str(exc), headers={"Retry-After": str(exc.retry_after)})
    return FileResponse(
        zip_path,
        media_type="application/zip",
        filename=f"{slug}-lode.zip",
        background=BackgroundTask(shutil.rmtree, workdir, True),
    )


# ==========================================================================
# 9. ERROR RENDERING
# ==========================================================================
def _error_payload(exc: Exception) -> dict:
    """Build the dict used by error.html for any exception.

    The traceback is included only for non-LODE errors and only when LODE_DEBUG
    is set: it is always logged server-side and never shown to users otherwise.
    """
    is_lode = isinstance(exc, LODEError)
    return {
        "type": type(exc).__name__,
        "message": str(exc),
        "context": exc.context if is_lode else {},
        "request_id": exc.request_id if is_lode else None,
        # Never leak the traceback to the user in production: it is always logged
        # server-side; it is only surfaced in the page when LODE_DEBUG is set.
        "traceback": traceback.format_exc() if (not is_lode and DEBUG) else None,
    }


_TRUE = {"1", "true", "yes", "on"}


def _error_response(request: Request, exc: Exception, status: int) -> HTMLResponse:
    """Render an error as the page the request asked for: a whole page, or a fragment.

    A request in embed mode gets the error as a fragment (error_embed.html), because a host
    puts the response inside its own page: a whole error page would bring its stylesheets into
    the host. The routes record the mode in request.state as soon as they start; a request
    stopped before a route (the upload size check) is in embed mode when its query says so.
    The demo puts the fragment back into its host page. The status code stays the error's.
    """
    error = _error_payload(exc)
    embed = (getattr(request.state, "embed", False)
             or request.query_params.get("embed", "").lower() in _TRUE)
    if not embed:
        return templates.TemplateResponse(request, "error.html", {"error": error}, status_code=status)
    fragment = templates.get_template("error_embed.html").render(error=error, embed=True)
    if getattr(request.state, "embed_demo", False):
        return templates.TemplateResponse(request, "embed_demo.html", {"fragment": fragment},
                                          status_code=status)
    return HTMLResponse(fragment, status_code=status)


@app.exception_handler(LODEError)
async def lode_error_handler(request: Request, exc: LODEError):
    """Show a domain error (LODEError) with HTTP 400, as a page or a fragment (see _error_response)."""
    logger.error(f"{type(exc).__name__}: {exc}")
    return _error_response(request, exc, 400)


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception):
    """Show an unhandled exception with HTTP 500, as a page or a fragment (see _error_response).

    The full traceback goes to the server log; the page shows it only in debug mode.
    """
    logger.exception("Unexpected error")
    return _error_response(request, exc, 500)


# ==========================================================================
# 10. MIDDLEWARE
# ==========================================================================
@app.middleware("http")
async def limit_upload_size(request: Request, call_next):
    """Reject oversized POST bodies early, before reading them, when the client
    declares a Content-Length. (Chunked bodies omit it: those are still capped
    in read_upload_capped; the hard limit belongs at the reverse proxy.)"""
    if request.method == "POST":
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > security.MAX_BYTES:
            exc = ArtefactValidationError(
                "File too large",
                context={"bytes": int(declared), "max": security.MAX_BYTES},
            )
            return _error_response(request, exc, 400)
    return await call_next(request)


# ==========================================================================
# 11. ROUTES — pages
# ==========================================================================
@app.get("/", response_class=HTMLResponse, tags=["ops"], summary="Web input form")
async def input_web_interface(request: Request):
    """Serve the HTML input form, the entry point of the web interface."""
    return templates.TemplateResponse(request, "index.html", {
        "formats": profiles.names(),
        "enabled_formats": profiles.names(enabled_only=True),
    })


@app.get("/health", tags=["ops"], summary="Liveness probe")
async def health_check():
    """Return 200 with a fixed body. Used by Docker/K8s readiness checks."""
    return {"status": "ok"}


# ==========================================================================
# 12. ROUTES — /extract
# ==========================================================================
@app.get("/extract", tags=["extract"], summary="Render an artefact as HTML or RDF")
def extract_get(
    request: Request,
    read_as: str = Query(description="Artefact type: the name of a registered format, e.g. 'owl' or 'skos'"),
    url: Optional[str] = Query(None, description="Public http(s) URL of the artefact"),
    upload_id: Optional[str] = Query(None, description="Token of a previously uploaded file"),
    resource: Optional[str] = Query(None, description="IRI of a single resource; omit for the whole ontology"),
    lang: Optional[str] = Query(None, description="Language tag for labels, e.g. 'en', 'it'"),
    imported: Optional[bool] = Query(None, description="Also load owl:imports (depth 1)"),
    closure: Optional[bool] = Query(None, description="Load the full owl:imports closure"),
    partial_import: Optional[bool] =  Query(None, description="Additionally load only explicitly mentioned entities from other ontologies"),
    format: Optional[str] = Query(None, description="Force a serialization (ttl, rdf, jsonld…) instead of HTML"),
    warnings: bool = Query(False, description="Collect and show reader warnings"),
    cache: bool = Query(True, description="Use the disk cache for fetched URLs"),
    links_base: Optional[str] = Query(None, description="Site-relative path (e.g. /lode/preview) the page's links point to instead of /extract, for a host that embeds the page and proxies it to this service"),
    embed: bool = Query(False, description="Return an HTML fragment to place inside another page, instead of a whole document"),
):
    """Render an artefact. Returns HTML by default, or RDF when a serialization
    is requested via the `format` query or the `Accept` header."""
    request.state.embed = embed   # read by _error_response: an error must be a fragment too
    artefact = _resolve_artefact(read_as, url, upload_id, imported, closure, partial_import,
                                 warnings, use_cache=cache)

    # Content negotiation: triples of the loaded artefact only, quads are never negotiable
    accept = request.headers.get("accept", "text/html")
    available = SERIALIZATION_FORMATS
    serial = None

    if format:
        fmt_l = format.lower()
        serial = next((f for f in available if f["ext"] == fmt_l), None)
        if serial is None:
            raise HTTPException(406, f"Format '{format}' not available for this request")
    else:
        for part in accept.split(","):
            mime = part.split(";", 1)[0].strip()
            serial = next((f for f in available if f["mime"] == mime), None)
            if serial:
                break

    if serial:
        serialized = core.export(artefact, serial["fmt"], resource)
        if resource:
            filename = iri_local_name(resource) or "resource"
        else:
            filename = (iri_local_name(url) if url else "") or "graph"

        return Response(content=serialized, media_type=serial["mime"],
                        headers={"Content-Disposition": f'inline; filename="{filename}.{serial["ext"]}"'})
    
    logger.info("=== REQUEST SUCCESS ===")
    return _render_view(request, artefact, resource=resource, lang=lang,
                        source_url=url, upload_id=upload_id, read_as=read_as,
                        imported=imported, closure=closure, partial_import=partial_import,
                        links_base=links_base, embed=embed)


@app.post("/extract", response_class=HTMLResponse, tags=["extract"],
          summary="Render an uploaded artefact as HTML")
async def extract_post(
    request: Request,
    read_as: str = Form(..., description="Artefact type of the uploaded file: a registered format, e.g. 'owl' or 'skos'"),
    file: UploadFile = File(..., description="The artefact file (ttl, rdf, owl…)"),
    resource: Optional[str] = Form(None, description="IRI of a single resource; omit for the whole ontology"),
    lang: Optional[str] = Form(None, description="Language tag for labels, e.g. 'en', 'it'"),
    imported: Optional[bool] = Form(None, description="Also load owl:imports (depth 1)"),
    partial_import: Optional[bool] =  Form(None, description="Additionally load only explicitly mentioned entities from other ontologies"),
    closure: Optional[bool] = Form(None, description="Load the full owl:imports closure"),
    warnings: bool = Form(False, description="Collect and show reader warnings"),
    links_base: Optional[str] = Form(None, description="Site-relative path (e.g. /lode/preview) the page's links point to instead of /extract, for a host that embeds the page and proxies it to this service"),
    embed: bool = Form(False, description="Return an HTML fragment to place inside another page, instead of a whole document"),
):
    """Render an artefact from an uploaded file instead of a URL.

    The response carries the spool token in the X-LODE-Upload-Id header, so a calling
    service can reuse the upload (GET /extract, GET /build) without parsing the HTML.
    """
    request.state.embed = embed   # read by _error_response: an invalid upload must be a fragment too
    logger.info("=== FILE UPLOAD START ===")
    logger.info(f"Filename: {file.filename}")
    logger.info(f"Format: {read_as}")

    content = await _read_validated_upload(file)
    token = spool.save(content)

    artefact = await run_in_threadpool(
        core.read, spool.get_path(token), read_as,
        imported=imported, closure=closure, partial_import=partial_import, warnings=warnings,
    )
    resp = _render_view(request, artefact, resource=resource, lang=lang,
                        source_url=None, upload_id=token, read_as=read_as,
                        imported=imported, closure=closure, partial_import=partial_import,
                        links_base=links_base, embed=embed)
    resp.headers["X-LODE-Upload-Id"] = token
    return resp


# ==========================================================================
# 13. ROUTES — /build
# ==========================================================================
@app.get("/build", tags=["build"], summary="Build a static site (ZIP) from a URL")
def build_get(
    read_as: str = Query(description="Artefact type: the name of a registered format, e.g. 'owl' or 'skos'"),
    url: Optional[str] = Query(None, description="Public http(s) URL of the artefact"),
    upload_id: Optional[str] = Query(None, description="Token of a previously uploaded file"),
    lang: Optional[str] = Query(None, description="Language tag for labels, e.g. 'en', 'it'"),
    imported: Optional[bool] = Query(None, description="Also load owl:imports (depth 1)"),
    closure: Optional[bool] = Query(None, description="Load the full owl:imports closure"),
    partial_import: Optional[bool] =  Query(None, description="Additionally load only explicitly mentioned entities from other ontologies"),
    warnings: bool = Query(False, description="Collect and show reader warnings"),
    cache: bool = Query(True, description="Use the disk cache for fetched URLs"),
):
    """Static documentation site as a ZIP. Sync on purpose: FastAPI runs
    non-async endpoints in the threadpool, keeping the event loop free."""
    artefact = _resolve_artefact(read_as, url, upload_id, imported, closure, partial_import,
                                 warnings, use_cache=cache)
    return _zip_response(artefact, slugify(url), lang)


@app.post("/build", tags=["build"], summary="Build a static site (ZIP) from an upload")
async def build_post(
    read_as: str = Form(..., description="Artefact type of the uploaded file: a registered format, e.g. 'owl' or 'skos'"),
    file: UploadFile = File(..., description="The artefact file (ttl, rdf, owl…)"),
    lang: Optional[str] = Form(None, description="Language tag for labels, e.g. 'en', 'it'"),
    imported: Optional[bool] = Form(None, description="Also load owl:imports (depth 1)"),
    closure: Optional[bool] = Form(None, description="Load the full owl:imports closure"),
    partial_import: Optional[bool] =  Form(None, description="Additionally load only explicitly mentioned entities from other ontologies"),
    warnings: bool = Form(False, description="Collect and show reader warnings"),
):
    """Build the static site from an uploaded file instead of a URL."""
    content = await _read_validated_upload(file)
    token = spool.save(content)

    artefact = await run_in_threadpool(
        core.read, spool.get_path(token), read_as,
        imported=imported, closure=closure, partial_import=partial_import, warnings=warnings,
    )
    return await run_in_threadpool(_zip_response, artefact, slugify(file.filename), lang)


# ==========================================================================
# 13b. ROUTES — /embed/demo
# ==========================================================================
_DEMO_ROUTE = "/embed/demo"


@app.get(_DEMO_ROUTE, response_class=HTMLResponse, tags=["extract"],
         summary="Demo: an artefact embedded in a host page")
def embed_demo(
    request: Request,
    read_as: str = Query(description="Artefact type: the name of a registered format, e.g. 'owl' or 'skos'"),
    url: Optional[str] = Query(None, description="Public http(s) URL of the artefact"),
    upload_id: Optional[str] = Query(None, description="Token of a previously uploaded file"),
    resource: Optional[str] = Query(None, description="IRI of a single resource; omit for the whole ontology"),
    lang: Optional[str] = Query(None, description="Language tag for labels, e.g. 'en', 'it'"),
    imported: Optional[bool] = Query(None, description="Also load owl:imports (depth 1)"),
    closure: Optional[bool] = Query(None, description="Load the full owl:imports closure"),
    partial_import: Optional[bool] = Query(None, description="Additionally load only explicitly mentioned entities from other ontologies"),
    format: Optional[str] = Query(None, description="Serialization asked by an export link: the request goes on to /extract"),
):
    """Show the embed mode at work: a page that is not LODE's, with a LODE fragment inside.

    The route plays the host that a site such as Lumis is: it renders the fragment with
    links_base pointing back here, so the demo can be navigated without a separate proxy,
    and it loads the assets and calls LODE.init the way a host does. An export link is not
    a page, so it is redirected to /extract with the same query. Sync on purpose: reading
    the artefact blocks, and FastAPI runs sync endpoints in the threadpool.
    """
    if format:
        return RedirectResponse(f"/extract?{request.url.query}")
    # read by _error_response: an error is shown inside the host page, as a host would show it
    request.state.embed = True
    request.state.embed_demo = True
    artefact = _resolve_artefact(read_as, url, upload_id, imported, closure, partial_import, False)
    fragment = _render_view(request, artefact, resource=resource, lang=lang,
                            source_url=url, upload_id=upload_id, read_as=read_as,
                            imported=imported, closure=closure, partial_import=partial_import,
                            links_base=_DEMO_ROUTE, embed=True)
    return templates.TemplateResponse(request, "embed_demo.html",
                                      {"fragment": fragment.body.decode("utf-8")})


# ==========================================================================
# 14. ENTRY POINT
# ==========================================================================
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)