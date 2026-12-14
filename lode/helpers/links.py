"""Where the things a page links to live: what a viewer cannot know by itself."""
from typing import Optional
from urllib.parse import quote

from lode.exceptions import ArtefactValidationError


class Links:
    """Tell a viewer the addresses of resources, exports and the whole artefact.

    The web service and the static site each know where these live (a query string, a relative
    path); the viewer does not. This base class answers "nowhere": every method returns None, which
    is what a library user without a site gets. A caller subclasses it and answers.
    """

    def resource(self, iri: str) -> Optional[str]:
        """Return the address of the page of a resource of this documentation, or None when it has no page here: the viewer then links to the IRI itself."""
        return None

    def export(self, ext: str, iri: Optional[str] = None) -> Optional[str]:
        """Return where to download the artefact, or the resource `iri`, in the format with extension `ext`."""
        return None

    def home(self) -> Optional[str]:
        """Return the address of the page of the whole artefact, or None."""
        return None

    def visualize(self, iri: str) -> Optional[str]:
        """Return the address that opens the documentation of another ontology, or None.

        Only the service can do it (it reads and renders on request); a static site cannot.
        """
        return None


def check_links_base(links_base: Optional[str]) -> None:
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


class QueryLinks(Links):
    """Addresses that are requests to one route of a host: the route, then a query string.

    A page of the documentation is `<base>?resource=<iri>`, a serialization
    `<base>?format=<ext>` (with `&resource=<iri>` for one resource), the whole artefact `<base>`.
    The web service uses it with its own query string (the source and options of the view);
    a library user with a host route of their own gives only `base`.
    """

    def __init__(self, base: str, query: str = ""):
        """`base` is the route of the host, such as "/docs/view"; `query` is an encoded query string every link carries.

        `base` goes through check_links_base, the one place the rule lives: it is written into
        every link, so only a site-relative path is accepted.
        """
        check_links_base(base)
        self._base = base
        self._query = query

    def _url(self, *params: str) -> str:
        """Join the base, the fixed query string and the parameters of one link."""
        query = "&".join(p for p in (self._query, *params) if p)
        return f"{self._base}?{query}" if query else self._base

    def resource(self, iri: str) -> str:
        """Return the request for the page of a resource."""
        return self._url(f"resource={quote(iri, safe='/')}")

    def export(self, ext: str, iri: Optional[str] = None) -> str:
        """Return the request that serializes the artefact, or a resource, in the format with extension `ext`."""
        resource = [f"resource={quote(iri, safe='/')}"] if iri else []
        return self._url(*resource, f"format={ext}")

    def home(self) -> str:
        """Return the request for the page of the whole artefact."""
        return self._url()

