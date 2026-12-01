# API endpoints

:::{note} Beta version
LODE 2 is under development and in beta: anything described in this documentation may change.
:::

The API is part of the web service and needs the `[server]` extra
(`pip install "oc-lode[server]"`, see [Getting started](../getting_started.md#which-install-do-i-need)).

Interactive docs available at `/docs` (Swagger) and `/redoc` (ReDoc) when the server is running.

## GET /

Web input form.

## GET /health

Liveness probe. Returns `{"status": "ok"}`. Used by Docker and Kubernetes health checks.

## GET /extract

Render an artefact as HTML or RDF.

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `read_as` | string | yes | The name of an enabled format: `owl` or `skos`. Formats added by plugins are accepted too. An unknown name returns an error page (HTTP 400) |
| `url` | string | one of | Public http(s) URL |
| `upload_id` | string | one of | Token from a previous upload |
| `resource` | string | no | IRI of a single resource |
| `lang` | string | no | Language tag, e.g. `en` |
| `imported` | bool | no | Load `owl:imports` depth 1 |
| `closure` | bool | no | Load full `owl:imports` closure |
| `format` | string | no | Force serialization: `ttl`, `rdf`, `jsonld`, `nt` |
| `warnings` | bool | no | Include reader warnings |
| `cache` | bool | no | Use URL cache (default `true`) |
| `links_base` | string | no | Site-relative path (e.g. `/lode/preview`) that every link of the page points to, instead of `/extract`. See [Embedding the page](#embedding-the-page) |
| `embed` | bool | no | Return an HTML fragment to place inside another page instead of a whole document (default `false`). See [Embedding the page](#embedding-the-page) |

Returns HTML by default. Returns RDF when `format` is set or the `Accept` header requests a serialization MIME type.

## POST /extract

Same as `GET /extract` but accepts a file upload (`multipart/form-data`).

The response carries the token of the stored upload in the `X-LODE-Upload-Id` header. Pass it as `upload_id` to `GET /extract` and `GET /build` to reuse the upload without sending the file again. Uploads are kept on disk for `LODE_SPOOL_TTL` seconds (default 4 hours).

## Embedding the page

A service that shows the page inside its own pages, and forwards the browser's requests to LODE (a proxy), sets `embed=true` and `links_base` to the route it forwards from:

- `embed=true` returns a fragment, `<div class="lode-root lode-embed">…</div>`, with no `<html>`, `<head>`, sidebar, footer or script.
- Every link of the fragment (resources, exports, other ontologies) points to `links_base`. Both parameters are repeated in each link, so the next page is a fragment behind the same route.

The host page must:

- load, once, the stylesheet `/static/style.css` and the script `/static/lode.js` of the LODE service, plus `marked` and `dompurify` (before `lode.js`). Every rule of the stylesheet is under `.lode-root`, so it does not change the rest of the host page, and it holds against a global reset such as Tailwind's preflight;
- after inserting the fragment into the document, call `LODE.init(element)` on the `.lode-embed` element. It renders the comments as markdown, and wires the provenance tabs and the reader warnings. A second call on the same element does nothing. In a React app: insert the HTML with `dangerouslySetInnerHTML`, then call `LODE.init` in a `useEffect` that depends on that HTML;
- forward `/static/` and the `links_base` route to LODE, when the browser does not reach LODE directly. In a single-page app the `links_base` route is one of the app's own routes: it reads the query string, asks LODE for that fragment and shows it.

```html
<link rel="stylesheet" href="/static/style.css">
<script src="https://cdn.jsdelivr.net/npm/marked/marked.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/dompurify/dist/purify.min.js"></script>
<script src="/static/lode.js"></script>
<!-- … the fragment is inserted into #doc, then: -->
<script>LODE.init(document.querySelector("#doc .lode-embed"));</script>
```

The ids of the fragment (`toc`, `namespaces`, the anchors of the entities) must not be used elsewhere in the host page.

For security, `links_base` must be a site-relative path: it starts with `/`, and it has no spaces, `?`, `#` or backslashes. Absolute URLs (`https://…`), `javascript:` and protocol-relative values (`//host`) are refused with an error page (HTTP 400). The value is written into every link of the page: accepting a URL would let anyone craft a LODE link whose page sends readers to another site.

Left empty, as in the web form, the links point to `/extract` and nothing changes.

## GET /build

Generate a static documentation site as a ZIP archive. Same parameters as `GET /extract` minus `resource` and `format`.

## POST /build

Same as `GET /build` but accepts a file upload.
