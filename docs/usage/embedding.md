# Embedding in another site

:::{note} Beta version
LODE 2 is under development and in beta: anything described in this documentation may change.
:::

A site can show LODE documentation inside its own pages, with its own header, menus and
layout around it. LODE gives it the documentation as an HTML **fragment**: no `<html>`,
`<head>`, footer or script, only the content, under one element:

```html
<div class="lode-root lode-embed">
  <aside class="toc-sidebar">… the side table of contents …</aside>
  <div class="lode-page">… title, metadata, export buttons, table of contents, cards …</div>
  <div class="toc-float-search">… the search of the cards …</div>
</div>
```

The side table of contents and the search are part of the fragment, not panels fixed to the
window: they stay inside the space the host gives to the fragment. The sidebar sticks to the
top while the fragment scrolls, the search button to its right edge. On narrow screens the
sidebar is hidden and the table of contents at the top of the page remains.

The site (the **host**) asks LODE for the fragment from its server, puts it in its page, and
loads one stylesheet and one script. Every style of the fragment is scoped to `.lode-root`,
so the rest of the host page keeps its own look.

## See it working

LODE serves a demo of the whole thing at `/embed/demo`: a page that plays the host, with its
own styles, and a LODE fragment inside it. The links of the fragment come back to the demo,
so it can be navigated like a real integration.

```text
http://localhost:8000/embed/demo?read_as=owl&url=https://w3id.org/spar/cito
```

Use port `8080` with Docker. The demo takes the same parameters as
[`GET /extract`](../api/endpoints.md#get-extract), `upload_id` included.

To see a file of your own, upload it first: the response header `X-LODE-Upload-Id` carries
its token, and the demo takes the token instead of the URL.

```bash
token=$(curl -s -D - -o /dev/null -F read_as=owl -F file=@my-ontology.ttl \
        http://localhost:8000/extract | grep -i x-lode-upload-id | tr -d '\r' | cut -d' ' -f2)
echo "http://localhost:8000/embed/demo?read_as=owl&upload_id=$token"
```

In Windows PowerShell (`curl.exe`, since `curl` there is another command):

```powershell
$token = ((curl.exe -s -D - -o NUL -F read_as=owl -F file=@my-ontology.ttl http://localhost:8000/extract |
          Select-String 'X-LODE-Upload-Id:\s*(\w+)').Matches[0].Groups[1].Value)
start "http://localhost:8000/embed/demo?read_as=owl&upload_id=$token"
```

The token lasts `LODE_SPOOL_TTL` seconds (4 hours by default); after that the demo answers
"Upload expired" and the file must be uploaded again.

## 1. Ask for a fragment

Add `embed=true` to [`/extract`](../api/endpoints.md#get-extract), together with
`links_base` (see [step 3](#3-route-the-links)):

```bash
# from a URL
curl "http://localhost:8000/extract?read_as=owl&url=https://w3id.org/spar/cito&embed=true&links_base=/docs/view"

# from a file: the response header X-LODE-Upload-Id carries the token of the upload
curl -i -F read_as=owl -F embed=true -F links_base=/docs/view \
     -F file=@cito.ttl http://localhost:8000/extract
```

The token of an upload is reused instead of the file, for the other pages of the same
artefact and for the static site:

```bash
curl "http://localhost:8000/extract?read_as=owl&upload_id=<token>&embed=true&links_base=/docs/view"
curl -o site.zip "http://localhost:8000/build?read_as=owl&upload_id=<token>"
```

An upload is kept for `LODE_SPOOL_TTL` seconds (4 hours by default, see [Docker](docker.md)):
after that, the token answers "Upload expired" and the file must be sent again.

## 2. Put it in the page

The host page loads, once, LODE's stylesheet and script, and the two libraries that render
the comments of the entities as markdown, before `lode.js`:

```html
<link rel="stylesheet" href="/static/style.css">
<script src="https://cdn.jsdelivr.net/npm/marked@15.0.12/marked.min.js"
        integrity="sha384-948ahk4ZmxYVYOc+rxN1H2gM1EJ2Duhp7uHtZ4WSLkV4Vtx5MUqnV+l7u9B+jFv+"
        crossorigin="anonymous"></script>
<script src="https://cdn.jsdelivr.net/npm/dompurify@3.5.0/dist/purify.min.js"
        integrity="sha384-DOUwTXbuiiQxlONuue5N42674XXDfjIJ/LTPtJMZ2ZV1Ir4NRQ3OnM/yM505YQAc"
        crossorigin="anonymous"></script>
<script src="/static/lode.js"></script>
```

These are the versions LODE uses itself (`lode/templates/_scripts.html`); `integrity` makes the
browser refuse a file from the CDN that is not the expected one.

After the fragment is in the document, the host calls `LODE.init` on it. That renders the
markdown and wires the provenance tabs and the reader warnings; without it the fragment is
readable but the comments stay plain text. A second call on the same element does nothing.

```html
<div id="doc"><!-- the fragment --></div>
<script>LODE.init(document.querySelector("#doc .lode-embed"));</script>
```

The fragment carries no script on purpose: a single-page app inserts HTML after the page has
loaded, and a `<script>` inserted that way never runs. In React:

```jsx
import { useEffect, useRef } from "react";

function LodeDocumentation({ html }) {
  const ref = useRef(null);
  useEffect(() => {
    const root = ref.current?.querySelector(".lode-embed");
    if (root) window.LODE.init(root);
  }, [html]);
  return <div ref={ref} dangerouslySetInnerHTML={{ __html: html }} />;
}
```

Insert only HTML that comes from your LODE service: the fragment escapes every value of the
artefact, and the markdown is sanitized with DOMPurify when `LODE.init` renders it.

## 3. Route the links

The links of the fragment (another resource, an export, another ontology) point to
`links_base` instead of `/extract`, and repeat `links_base` and `embed=true`, so every page
reached from a link is again a fragment for the same route:

```text
/docs/view?read_as=owl&upload_id=…&embed=true&links_base=%2Fdocs%2Fview&resource=…
```

The host serves that route by sending the same query string to LODE's `/extract` and
showing the fragment it gets back. In a server-rendered site the route is a proxy; in a
single-page app it is one of the app's routes, which reads the query string, asks the app's
backend for the fragment (the backend calls LODE), and shows it. Export links
(`format=ttl`, `format=rdf`, …) return the serialization itself, not a fragment.

When the browser does not reach LODE directly, the host forwards `/static/` to LODE too, for
`style.css` and `lode.js`.

`links_base` must be a site-relative path: it starts with `/`, and it has no spaces, `?`, `#`
or backslashes. Absolute URLs (`https://…`), `javascript:` and protocol-relative values
(`//host`) are refused with an error page (HTTP 400). The value is written into every link of
the page: accepting a URL would let anyone craft a LODE link whose page sends readers to
another site.

## Styling

Every rule of `style.css` is under `.lode-root`, the reset included, so:

- the fragment does not change anything outside itself;
- a global reset of the host, such as Tailwind's preflight, does not take away the numbered
  lists, the inline icons, the link colours or the heading sizes of the fragment.

The colours of LODE are CSS variables on `.lode-root`. A host changes them in its own
stylesheet, without touching LODE:

```css
.lode-embed {
  --lode-blue: #1d4ed8;        /* links, buttons, borders of the cards */
  --lode-blue-dark: #1e3a8a;   /* card borders, hover */
  --lode-heading: #111827;     /* h1, h2, h3 */
  --lode-text: #111827;        /* body text */
}
```

The other variables are listed at the top of `lode/static/style.css` (section 0, design
tokens): neutrals (`--lode-muted`, `--lode-border`, `--lode-surface`, …) and the colours of
the entity types (`--lode-type-concept`, `--lode-type-relation`, …).

A host with a fixed header sets its height, so the sticky sidebar stops below it:

```css
.lode-embed { --lode-sticky-top: 64px; }
```

## Security

The route of the host forwards requests to LODE, so what it lets through is what the readers
of the host can ask LODE. A host keeps it narrow:

- **Forward a closed list of parameters.** Set `embed=true` and `links_base` on the host's side,
  instead of taking them from the request, and pass on only the parameters the host needs
  (`read_as`, `upload_id`, `resource`, `lang`, `format`, …). Drop `url` unless the readers must be
  able to document any public URL: with it, anyone who reaches the route can make LODE fetch
  and read any URL. LODE refuses private and local addresses itself.
- **Check the reader before forwarding.** An `upload_id` works for anyone who has it, for
  `LODE_SPOOL_TTL` seconds: it is in the links of the page, so it ends up in browser
  histories and logs. When the documented artefacts are not public, the host forwards only the
  tokens it created, to the readers allowed to see them, and LODE is not reachable from the
  Internet: otherwise `…/extract?upload_id=<token>` (or `/build`, the whole site as a ZIP)
  opened directly on LODE skips the host's checks.
- **Never take the address of LODE from the request.** The host inserts the HTML that LODE
  returns into its own page, where it runs with the reader's session. The address of LODE
  comes from the host's configuration only (for instance `LODE_URL=http://lode:8080`): a
  route that took it from a parameter could be pointed at another server, whose HTML would then
  run inside the host.

## Things to keep in mind

- **Errors.** When the artefact cannot be read (a file that is not RDF, a URL that answers with
  an HTML page, an expired upload), a request with `embed=true` gets the error as a fragment,
  `<div class="lode-root lode-embed">` with the message, and the status code of the error (400,
  or 500 for an unexpected one). The host checks the status, and shows the fragment in place of
  the documentation. The only exception is a file over the size limit, refused before the
  request is read: it gets the fragment only when `embed=true` is in the query string, not just
  in the form.

- **Ids.** The fragment uses ids for its anchors: `toc`, `namespaces` and one per entity. They
  must not be used elsewhere in the host page.
- **Scripts.** The host page must allow `lode.js`, and `marked` and `dompurify` from
  `cdn.jsdelivr.net`.
- **Warnings.** With `warnings=true` the reader warnings appear as toasts at the top right of
  the window, as on a LODE page.
