"""An example host for the LODE embed mode: a small site that shows LODE documentation in its pages.

It does what a host such as Lumis does (docs/usage/embedding.md):

- it asks LODE for a fragment from its server (embed=true, with links_base set to its route);
- it puts the fragment in its own page (embed_host.html, next to this file);
- it forwards the links of the fragment (its route /docs/view) and LODE's /static/ to LODE,
  so the browser never talks to LODE directly.

The route is kept narrow, as the security notes of the guide ask: only a closed list of
parameters goes on to LODE, embed and links_base are always set here, and the address of
LODE comes from the command line, never from a request.

Run LODE, then, from the root of the repository:

    python docs/examples/embed_host.py --file tests/data/cito.ttl
    python docs/examples/embed_host.py --url https://w3id.org/spar/cito

and open http://localhost:9090. Standard library only.
"""
import argparse
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROUTE = "/docs/view"   # the host's route for a page of documentation: the links_base sent to LODE

# What a reader may ask for; embed and links_base are the host's, never the reader's.
ALLOWED = ("read_as", "url", "upload_id", "resource", "lang",
           "imported", "closure", "partial_import", "format")

PAGE = Path(__file__).with_name("embed_host.html").read_text(encoding="utf-8")
PLACEHOLDER = "<!--LODE-FRAGMENT-->"


def upload(lode: str, path: Path, read_as: str) -> str:
    """Upload an ontology file to LODE and return the token of the upload.

    The token comes back in the X-LODE-Upload-Id header; the pages of the host then ask for
    the upload by its token, so the file is sent only once.
    """
    boundary = uuid.uuid4().hex
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="read_as"\r\n\r\n'
            f"{read_as}\r\n"
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{path.name}"\r\n'
            f"Content-Type: application/octet-stream\r\n\r\n").encode()
    body += path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    request = urllib.request.Request(f"{lode}/extract", data=body, method="POST",
                                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(request) as response:
        return response.headers["X-LODE-Upload-Id"]


class Host(BaseHTTPRequestHandler):
    """The routes of the example host: its home, its documentation route, LODE's assets."""

    lode = "http://localhost:8000"   # set from the command line
    start = ""                       # the query of the first page

    def do_GET(self):
        """Send "/" to the first page; forward the documentation route and /static/ to LODE."""
        path, _, query = self.path.partition("?")
        if path == "/":
            return self._redirect(f"{ROUTE}?{self.start}")
        if path == ROUTE:
            return self._documentation(query)
        if path.startswith("/static/"):
            return self._send(*self._fetch(path))
        self._send(404, "text/plain; charset=utf-8", b"Not found")

    def _documentation(self, query: str):
        """Ask LODE for the fragment of a page and show it inside the host page.

        Only the allowed parameters go on, and embed and links_base are set here. An HTML
        answer is a fragment: the documentation, or an error (status 4xx/5xx) shown in its
        place. Anything else is an export (format=ttl, …) and is passed on as it is.
        """
        params = [(k, v) for k, v in urllib.parse.parse_qsl(query) if k in ALLOWED]
        params += [("embed", "true"), ("links_base", ROUTE)]
        status, ctype, body, disposition = self._fetch("/extract?" + urllib.parse.urlencode(params))
        if ctype.startswith("text/html"):
            body = PAGE.replace(PLACEHOLDER, body.decode("utf-8")).encode("utf-8")
        self._send(status, ctype, body, disposition)

    def _fetch(self, path: str):
        """GET a path of LODE; return its status, content type, body and Content-Disposition.

        An error status still carries a body (the error fragment), so it is returned too.
        """
        try:
            response = urllib.request.urlopen(self.lode + path)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            return (response.getcode(),
                    response.headers.get("Content-Type", "application/octet-stream"),
                    response.read(),
                    response.headers.get("Content-Disposition"))

    def _redirect(self, location: str):
        """Send the browser to another address of the host."""
        self.send_response(302)
        self.send_header("Location", location)
        self.end_headers()

    def _send(self, status: int, ctype: str, body: bytes, disposition=None):
        """Write one complete response."""
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        if disposition:
            self.send_header("Content-Disposition", disposition)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    """Read the options, upload the file if one is given, and serve the example host."""
    parser = argparse.ArgumentParser(description="An example host for the LODE embed mode.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--file", type=Path, help="an ontology file, uploaded to LODE")
    source.add_argument("--url", help="the URL of an ontology")
    parser.add_argument("--read-as", default="owl", help="the format: owl (default) or skos")
    parser.add_argument("--lode", default="http://localhost:8000", help="the address of LODE")
    parser.add_argument("--port", type=int, default=9090, help="the port of this host (default 9090)")
    args = parser.parse_args()

    Host.lode = args.lode.rstrip("/")
    first = {"read_as": args.read_as}
    if args.file:
        first["upload_id"] = upload(Host.lode, args.file, args.read_as)
    else:
        first["url"] = args.url
    Host.start = urllib.parse.urlencode(first)

    print(f"Example host on http://localhost:{args.port} (Ctrl+C to stop)")
    ThreadingHTTPServer(("localhost", args.port), Host).serve_forever()


if __name__ == "__main__":
    main()
