"""The two steps of a page that are the same for every viewer (types in lode.viewer.view_data).

`to_model` assembles the header of the artefact; `resolve_links` fills in the address of every
link of a page once the page is complete, because only then is known which cards it holds.
"""
from typing import List, Optional

from lode.helpers.links import Links
from lode.viewer.view_data import Model, ViewData


def to_model(metadata: dict, export_formats: list, warnings: list) -> Model:
    """Build the contract Model from the header metadata, the export formats and the warnings.

    `metadata` is the dictionary the viewer builds for the header: `uri` and `label` are the
    identity of the artefact, `_namespaces` its prefixes, and every other key a field to show.
    It is empty when the source declares no ontology or concept scheme.
    """
    fields = dict(metadata)
    uri = fields.pop("uri", None)
    label = fields.pop("label", None)
    namespaces = fields.pop("_namespaces", [])

    return {
        "iri": uri[0]["iri"] if uri else None,
        "label": label[0]["text"] if label else None,
        "href": None,
        "metadata": fields,
        "namespaces": [{"prefix": n["prefix"], "uri": n["uri"]} for n in namespaces],
        "serializations": [{"label": f["label"], "fmt": f["fmt"], "ext": f["ext"],
                            "mime": f["mime"], "href": None} for f in export_formats],
        "warnings": [{"code": w["code"], "message": w["message"]} for w in warnings],
    }

def resolve_links(view: ViewData, links: Links) -> None:
    """Fill `href` and `kind` everywhere in `view`, in place.

    A link to a resource follows the first rule that applies: its card is on this very page, so it
    is an anchor; it belongs to this documentation, so it goes where `links` says; otherwise it is
    outside and goes to its own IRI. When `links` gives no address for a page of this documentation,
    the link goes to the IRI too, as "external". A card's own `href` is the only exception: with no
    page it stays None, because a card never links to itself.

    A punned IRI (one IRI used as a relation and as an individual, say) has one card per type,
    so an anchor is found by IRI and type; a link with no type, or with a type that has no card
    here, goes to the first card of the IRI.
    """
    anchors, first = {}, {}
    for card in view["cards"]:
        anchors.setdefault((card["iri"], card["type"]), card["anchor"])
        first.setdefault(card["iri"], card["anchor"])

    def to_page(item, iri):
        href = links.resource(iri)
        item["href"], item["kind"] = href, ("page" if href else None)

    def point(item, iri, internal, type_=None):
        anchor = anchors.get((iri, type_)) or first.get(iri)
        if not iri:
            item["href"], item["kind"] = None, None
        elif anchor:
            item["href"], item["kind"] = f"#{anchor}", "anchor"
        elif internal:
            href = links.resource(iri)
            item["href"], item["kind"] = (href, "page") if href else (iri, "external")
        else:
            item["href"], item["kind"] = iri, "external"

    def value(v):
        point(v, v["iri"], v["kind"] == "page", v["type"])
        for part in v["parts"]:
            value(part)
        if v["nested"]:
            for pair in [v["nested"]["main"], *v["nested"]["siblings"]]:
                value(pair["value"])

    model = view["model"]
    model["href"] = links.home()
    for serialization in model["serializations"]:
        serialization["href"] = links.export(serialization["ext"], view["focus"])
    for values in model["metadata"].values():
        for v in values:
            value(v)
    for section in view["toc"]:
        for entry in section["entries"]:
            point(entry, entry["iri"], True, entry["type"])
    for card in view["cards"]:
        to_page(card, card["iri"])          # its own page, never an anchor to itself
        for values in (*card["relations"].values(), *card["statements"].values()):
            for v in values:
                value(v)
