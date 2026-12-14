# Embedding LODE

:::{note} Beta version
LODE 2 is under development and in beta: anything described in this documentation may change.
:::

## Summary

LODE can be embedded in external services. It gives the documentation in two forms. Live
documentation is rendered on request, by the live service or by the Python library; static
documentation is built once, as files.

- [**Live documentation**](#embedding-live-documentation) is an HTML fragment to place in a page of the host. The host:
  - [gets LODE documentation for embedding](#embedding-get), from the live service or from the Python library;
  - [loads LODE in the host page](#embedding-load), with its stylesheet and script;
  - [routes the links](#embedding-route) of the HTML fragment to a route of the host.
- [**Static documentation**](#embedding-static-documentation) is a set of whole HTML pages that
  the host serves as files.

(embedding-live-documentation)=
## Live documentation

The HTML fragment is one `<div class="lode-root lode-embed">` with no `<html>`, `<head>`, footer
or script, which holds the side table of contents, the page and the search of the cards:

```html
<div class="lode-root lode-embed">
  <aside class="toc-sidebar">… the side table of contents …</aside>
  <div class="lode-page">… title, metadata, export buttons, table of contents, cards …</div>
  <div class="toc-float-search">… the search of the cards …</div>
</div>
```

The site (the **host**) asks LODE for the HTML fragment from its server, puts it in its page, and
loads one stylesheet and one script. Every style of the HTML fragment is scoped to `.lode-root`,
so the rest of the host page keeps its own look.

(embedding-get)=
### Get LODE documentation for embedding

There are two ways to get it:

- **From the live service**: LODE served over HTTP, run with Docker or `lode serve`.
- **From the Python library**, without the service.

[Load LODE in the host page](#embedding-load) is the same for both; [Route the links](#embedding-route)
has one case for each.

#### From the live service

The endpoint is the usual [`/extract`](../api/endpoints.md#get-extract); embedding adds two
parameters: `embed=true`, which returns an HTML fragment instead of a whole page, and
`links_base`, the route of the host that every link of the HTML fragment points to (see
[Route the links](#embedding-route)).

```bash
# HTML fragment from the URL of a semantic artefact
curl "http://localhost:8000/extract?read_as=owl&url=https://w3id.org/spar/cito&embed=true&links_base=/docs/view"

# HTML fragment from a semantic artefact in a local file: the response header
# X-LODE-Upload-Id carries the token of the upload
curl -i -F read_as=owl -F embed=true -F links_base=/docs/view \
     -F file=@cito.ttl http://localhost:8000/extract
```

The token of an upload is reused instead of the file, for the other pages of the same
artefact:

```bash
curl "http://localhost:8000/extract?read_as=owl&upload_id=<token>&embed=true&links_base=/docs/view"
```

The uploaded file is kept for `LODE_SPOOL_TTL` seconds (4 hours by default, see
[environment variables](docker.md#environment-variables)): after that, the token of the
upload answers "Upload expired" and the file must be sent again.

#### From the Python library

`lode.render` returns the HTML fragment as a string:

```python
import lode

fragment = lode.render(lode.read("cito.ttl", "owl"), embed=True)
```

(embedding-load)=
### Load LODE in the host page

The host page loads, once, LODE's stylesheet, two external libraries (`marked` and DOMPurify,
in the versions LODE uses) and, last, `lode.js`:

```html
<!-- LODE's stylesheet: every rule is under .lode-root -->
<link rel="stylesheet" href="/static/style.css">

<!-- marked turns the comments of the entities from markdown into HTML -->
<script src="https://cdn.jsdelivr.net/npm/marked@15.0.12/marked.min.js"
        integrity="sha384-948ahk4ZmxYVYOc+rxN1H2gM1EJ2Duhp7uHtZ4WSLkV4Vtx5MUqnV+l7u9B+jFv+"
        crossorigin="anonymous"></script>

<!-- DOMPurify sanitizes that HTML -->
<script src="https://cdn.jsdelivr.net/npm/dompurify@3.5.0/dist/purify.min.js"
        integrity="sha384-DOUwTXbuiiQxlONuue5N42674XXDfjIJ/LTPtJMZ2ZV1Ir4NRQ3OnM/yM505YQAc"
        crossorigin="anonymous"></script>

<!-- LODE's script, after the two libraries: it provides LODE.init -->
<script src="/static/lode.js"></script>
```

`/static/style.css` and `/static/lode.js` are served by the live service; with the Python
library they are in the `static` folder of the package. If the live service is reachable from
the Internet, use its address in the tags (`https://<lode>/static/style.css`). If it is on a
private network, or with the Python library, the host serves `/static/` itself: from the live
service, by forwarding the requests to LODE's `/static/`, or from the folder of the package.

`LODE.init` activates an HTML fragment once it is in the document: it renders the markdown of the
comments and makes the provenance tabs, the search and the reader warnings work. Calling it
twice on the same element has no effect.

```html
<div id="doc"><!-- the HTML fragment --></div>
<script>LODE.init(document.querySelector("#doc .lode-embed"));</script>
```

In a single-page app the HTML fragment is inserted after the page has loaded, and the browser does
not run a `<script>` inserted that way. The host calls `LODE.init` itself once the HTML fragment is
in the page:

```js
container.innerHTML = fragment;
LODE.init(container.querySelector(".lode-embed"));
```

Insert only HTML that comes from LODE: the HTML fragment escapes every value of the
artefact, and the markdown is sanitized with DOMPurify when `LODE.init` renders it.

(embedding-route)=
### Route the links

The HTML fragment contains links to other resources, to exports and to other ontologies. Where
they lead depends on where it comes from (i.e., from the live service or from the Python
library).

**With the live service** ([`/extract`](../api/endpoints.md#get-extract) with `embed=true` and
`links_base`, see [Get LODE documentation for embedding](#embedding-get)), a click on a link of the HTML fragment is a
request to `links_base`, the route of the host. The host serves that route by forwarding the
request to LODE:

1. read the query string of the request;
2. send the same parameters to LODE's `/extract`, as in [Get LODE documentation for embedding](#embedding-get);
3. return the response of LODE: the HTML fragment, inserted in the page as in [Load LODE in the host page](#embedding-load).

Every link of the HTML fragment (another resource, an export, another ontology) is `links_base`
followed by a query string. `links_base` and `embed=true` are repeated
in it, so the page that a link opens is again an HTML fragment for the same route:

```text
# the page of one resource
/docs/view?read_as=owl&lang=en&upload_id=<token>&links_base=%2Fdocs%2Fview&embed=true&resource=http%3A//purl.org/spar/cito/cites

# the artefact in Turtle
/docs/view?read_as=owl&lang=en&upload_id=<token>&links_base=%2Fdocs%2Fview&embed=true&format=ttl

# one resource in RDF/XML
/docs/view?read_as=owl&lang=en&upload_id=<token>&links_base=%2Fdocs%2Fview&embed=true&resource=http%3A//purl.org/spar/cito/cites&format=xml
```

For a link with `format`, the response of LODE is the serialization file: the host returns it
as it is. For instance, with FastAPI:

```python
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response

LODE_URL = "http://localhost:8080"
ALLOWED = {"resource", "lang", "format", "upload_id"}   # never forward the rest of the query
app = FastAPI()

@app.get("/docs/view")
def view(request: Request):
    params = {k: v for k, v in request.query_params.items() if k in ALLOWED}
    params.update(read_as="owl", embed="true", links_base="/docs/view")
    r = httpx.get(f"{LODE_URL}/extract", params=params, timeout=180)
    if "format" in params:                               # an export: the file itself
        return Response(r.content, r.status_code, media_type=r.headers["content-type"])
    return HTMLResponse(PAGE.format(fragment=r.text), status_code=r.status_code)   # PAGE: as in Load LODE in the host page
```

**With the Python library** (`lode.render` with `embed=True` and `links_base`, see
[Get LODE documentation for embedding](#embedding-get)), `links_base` is the route of the
host, as in the live service. A link is the route followed by a query string with one or two
parameters:

```python
fragment = lode.render(lode.read("cito.ttl", "owl"), embed=True, links_base="/docs/view")
```

```text
# the page of one resource
/docs/view?resource=http%3A//purl.org/spar/cito/cites

# the artefact in Turtle
/docs/view?format=ttl

# one resource in RDF/XML
/docs/view?resource=http%3A//purl.org/spar/cito/cites&format=xml
```

The host serves that route in the same process: `resource` selects the page of a resource and
`format` a serialization, which comes from the viewer (see [Python library](python_library.md);
it accepts the extensions of the links). For instance, with FastAPI:

```python
import lode
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, Response
from lode.viewer import get_viewer

artefact = lode.read("cito.ttl", "owl")   # read once, at startup
viewer = get_viewer(artefact)
app = FastAPI()

@app.get("/docs/view")
def view(resource: str = None, format: str = None):
    if format:
        text = viewer.export_resource(resource, format) if resource else viewer.export_main(format)
        return Response(text, media_type="text/plain")
    fragment = lode.render(artefact, resource=resource, embed=True, links_base="/docs/view")
    return HTMLResponse(PAGE.format(fragment=fragment))   # PAGE: the host page of the previous section
```

Addresses that do not fit this form are given with a
`lode.Links` subclass as `links`, instead of `links_base`: `resource(iri)` returns the address
of the page of a resource and `export(ext, iri)` the address of a serialization.

:::{warning} Valid values of links_base
`links_base` must be a site-relative path: it starts with `/`, and it has no spaces, `?`, `#`
or backslashes. Absolute URLs (`https://…`), `javascript:` and protocol-relative values
(`//host`) are refused: with an error page (HTTP 400) by the live service, with
`ArtefactValidationError` by the Python library. The value is written into every link of the
page: accepting a URL would let anyone craft a LODE link whose page sends readers to another
site.
:::

(embedding-static-documentation)=
## Static documentation

[`/build`](../api/endpoints.md#get-build) returns a ZIP with the static documentation of the
artefact: whole HTML pages, one per resource, that link to each other and to the serializations
with relative paths, and the `static/` folder with `style.css` and `lode.js`. The pages carry
their own stylesheet and script. The host unzips the ZIP and serves the files as they are.

```bash
# from the URL of a semantic artefact
curl -o site.zip "http://localhost:8000/build?read_as=owl&url=https://w3id.org/spar/cito"

# from the token of an upload
curl -o site.zip "http://localhost:8000/build?read_as=owl&upload_id=<token>"
```

The same documentation is built from the command line with [`lode build`](cli.md).
