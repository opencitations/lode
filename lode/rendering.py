"""Render the data of a viewer as HTML: a whole page or an embeddable fragment.

The one place where a viewer's `view()` data meets the Jinja templates. The web service,
the static builder and library users all go through it, so a page looks the same
wherever it is produced.
"""
# ==========================================================================
# 1. IMPORTS
# ==========================================================================
from pathlib import Path
from typing import Dict, Sequence, Tuple

from jinja2 import Environment, FileSystemLoader, pass_context, select_autoescape

from lode.helpers.html_utils import minify

# ==========================================================================
# 2. TEMPLATE ENVIRONMENTS
# ==========================================================================
# One environment per search path (that is, per format), built on first use: compiling
# the templates on every call would be slow. Two threads may build the same one; harmless.
_ENVS: Dict[Tuple[str, ...], Environment] = {}


@pass_context
def _url_for(context, name: str, path: str = "") -> str:
    """Resolve `url_for('static', path=...)` from the `static_url` of the render call.

    Read from the context and not baked into the environment, so the cache does not
    grow with every host name a client may send. Any other route goes to the root.
    """
    if name == "static":
        return f"{context['static_url']}/{path}"
    return "/"


def _template_env(template_dirs: Sequence[Path]) -> Environment:
    """Return the Jinja environment of a search path, built on first use and then reused."""
    key = tuple(str(d) for d in template_dirs)
    if key not in _ENVS:
        env = Environment(
            loader=FileSystemLoader(list(key)),
            autoescape=select_autoescape(["html"]),
            trim_blocks=True,
            lstrip_blocks=True,
        )
        env.globals["url_for"] = _url_for
        _ENVS[key] = env
    return _ENVS[key]


# ==========================================================================
# 3. RENDERING
# ==========================================================================
def render_view(viewer, data: dict, *, embed: bool = False, static_url: str = "static") -> str:
    """Render the `data` of `viewer.view()` as minified HTML and return it.

    With `embed` the output is a fragment (embed.html: no <html>, no script) to place in
    another page; otherwise a whole document (page.html). `static_url` is where the
    stylesheet and script are served from, as the page must write it in its links.
    """
    env = _template_env(viewer.template_dirs())
    template = env.get_template("embed.html" if embed else "page.html")
    return minify(template.render({**data, "static_url": static_url}))
