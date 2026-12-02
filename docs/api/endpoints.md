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
| `links_base` | string | no | Site-relative path (e.g. `/docs/view`) that every link of the page points to, instead of `/extract`. See [Embedding in another site](../usage/embedding.md) |
| `embed` | bool | no | Return an HTML fragment to place inside another page instead of a whole document (default `false`). See [Embedding in another site](../usage/embedding.md) |

Returns HTML by default. Returns RDF when `format` is set or the `Accept` header requests a serialization MIME type.

## POST /extract

Same as `GET /extract` but accepts a file upload (`multipart/form-data`).

The response carries the token of the stored upload in the `X-LODE-Upload-Id` header. Pass it as `upload_id` to `GET /extract` and `GET /build` to reuse the upload without sending the file again. Uploads are kept on disk for `LODE_SPOOL_TTL` seconds (default 4 hours).

## GET /embed/demo

The embed mode at work: a page that plays a host site, with its own styles, and the fragment of `GET /extract?embed=true` inside it. Its links come back to `/embed/demo`, so the demo can be navigated; an export link is redirected to `/extract`. Same parameters as `GET /extract` minus `warnings`, `cache`, `links_base` and `embed`. See [Embedding in another site](../usage/embedding.md).

## GET /build

Generate a static documentation site as a ZIP archive. Same parameters as `GET /extract` minus `resource` and `format`.

## POST /build

Same as `GET /build` but accepts a file upload.
