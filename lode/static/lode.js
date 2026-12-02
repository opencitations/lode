/* LODE viewer behaviour: markdown, provenance tabs, metadata toggle, search, reader warnings.
 *
 * Everything starts from LODE.init(root), where root is the element that holds one
 * documentation: the <body> of a LODE page, or the .lode-embed fragment that a host page
 * placed in its own. No inline script is needed in the HTML: a host that inserts the
 * fragment after its page has loaded (a single-page app, where inserted <script> tags never
 * run) calls LODE.init on the fragment once it is in the document.
 *
 * Needs `marked` and `DOMPurify` loaded first, for the markdown. Every lookup starts from
 * root, so nothing of the host page is touched; init on the same root twice does nothing.
 */
(function () {
    "use strict";

    var MAX_WARNINGS = 5;   // more than this would cover the page; the rest is in the server log
    var purifyHooked = false;

    /** Turn the markdown of every .render-markdown element into sanitized HTML. */
    function renderMarkdown(root) {
        if (!window.marked || !window.DOMPurify) {
            console.warn("LODE: marked and DOMPurify must be loaded before LODE.init; markdown left as text");
            return;
        }
        // The hook is global to DOMPurify: add it once, however many roots there are.
        if (!purifyHooked) {
            DOMPurify.addHook("afterSanitizeAttributes", function (node) {
                if (node.tagName === "A") {
                    node.setAttribute("target", "_blank");
                    node.setAttribute("rel", "noopener noreferrer");
                }
                if (node.tagName === "IMG") {
                    node.setAttribute("class", "lode-img");
                }
            });
            marked.use({ gfm: true, breaks: false });
            purifyHooked = true;
        }

        root.querySelectorAll(".render-markdown").forEach(function (el) {
            try {
                var rawText = el.dataset.md != null ? el.dataset.md : el.textContent;
                // Strip only leading/trailing blank lines, keep the indentation of the others
                rawText = rawText.replace(/^([ \t]*\n)+/, "").replace(/(\n[ \t]*)+$/, "");
                // Strip any XML namespace prefix (<html:div> becomes <div>), then xmlns attributes
                var cleanText = rawText.replace(/<(\/?)[a-zA-Z0-9_-]+:([a-zA-Z0-9]+)/gi, "<$1$2");
                cleanText = cleanText.replace(/ xmlns(:[a-zA-Z0-9_-]+)?="[^"]*"/gi, "");
                // Inline elements get inline markdown, so no paragraph breaks the line
                var rawHTML = (el.tagName === "SPAN" || el.tagName === "A")
                    ? marked.parseInline(cleanText)
                    : marked.parse(cleanText);
                el.innerHTML = DOMPurify.sanitize(rawHTML, {
                    ADD_TAGS: ["img"],
                    ADD_ATTR: ["target", "src", "alt", "title", "class"]
                });
            } catch (e) {
                console.error("LODE: error rendering markdown/html:", e);
            }
        });
    }

    /** One delegated listener: the provenance tabs and the metadata toggle of every card. */
    function wireClicks(root) {
        root.addEventListener("click", function (e) {
            var tab = e.target.closest(".prov-tab");
            if (tab && root.contains(tab)) {
                var box = tab.closest(".prov-body");
                box.querySelectorAll(".prov-tab, .prov-pane").forEach(function (n) { n.classList.remove("active"); });
                tab.classList.add("active");
                var pane = box.querySelector('[id="' + tab.dataset.target + '"]');
                if (pane) pane.classList.add("active");
                return;
            }
            var toggle = e.target.closest(".metadata-accordion-toggle");
            if (toggle && root.contains(toggle)) {
                e.preventDefault();   // stop the native toggle of the summary: its bubbling is inconsistent
                var details = toggle.closest("details.metadata-accordion");
                if (details) details.open = !details.open;
            }
        });
    }

    /** Show the reader warnings carried by #warning-toasts, as toasts that close by themselves. */
    function showWarnings(root) {
        var box = root.querySelector(".lode-toasts");
        if (!box) return;
        var warnings;
        try {
            warnings = JSON.parse(box.dataset.warnings || "[]");
        } catch (e) {
            return;
        }

        function show(title, text) {
            var el = document.createElement("div");
            el.className = "lode-toast";
            el.setAttribute("role", "alert");
            el.innerHTML = '<div class="lode-toast-head"><strong></strong>' +
                '<button type="button" class="lode-toast-close" aria-label="Close">&times;</button></div>' +
                '<div class="lode-toast-body"></div>';
            // textContent: messages carry IRIs from the ontology, never inject them as HTML
            el.querySelector("strong").textContent = title;
            el.querySelector(".lode-toast-body").textContent = text;
            box.appendChild(el);
            el.querySelector(".lode-toast-close").addEventListener("click", function () { el.remove(); });
            setTimeout(function () { el.remove(); }, 8000);
        }

        warnings.slice(0, MAX_WARNINGS).forEach(function (w) { show(w.code, w.message); });
        if (warnings.length > MAX_WARNINGS) {
            show("warnings", "+" + (warnings.length - MAX_WARNINGS) + " more, see the server log");
        }
    }

    var SIDEBAR_KEY = "lode.tocSidebar";

    /** Read the remembered state of the sidebar; storage may be blocked (privacy settings). */
    function readSidebarState() {
        try { return window.localStorage.getItem(SIDEBAR_KEY); } catch (e) { return null; }
    }

    /** Remember the state of the sidebar across pages, when storage is allowed. */
    function storeSidebarState(value) {
        try { window.localStorage.setItem(SIDEBAR_KEY, value); } catch (e) { /* not remembered */ }
    }

    /** The element with this id inside root (ids come from IRIs, so they are escaped). */
    function byId(root, id) {
        return id ? root.querySelector('[id="' + CSS.escape(id) + '"]') : null;
    }

    /**
     * The side table of contents: open and close, and the entry of the section in view.
     *
     * The layout follows the sidebar through classes on root (toc-sidebar-open/closed): the
     * body of a LODE page, the fragment itself when embedded, never the body of a host page.
     */
    function wireSidebar(root) {
        var sidebar = root.querySelector(".toc-sidebar");
        if (!sidebar) return;
        var toggle = sidebar.querySelector(".toc-sidebar-toggle");

        function apply(open) {
            sidebar.classList.toggle("open", open);
            sidebar.classList.toggle("closed", !open);
            if (toggle) toggle.setAttribute("aria-expanded", open ? "true" : "false");
            root.classList.toggle("toc-sidebar-open", open);
            root.classList.toggle("toc-sidebar-closed", !open);
        }

        if (toggle) {
            apply(readSidebarState() !== "closed");   // open unless the reader closed it
            toggle.addEventListener("click", function () {
                var willOpen = !sidebar.classList.contains("open");
                apply(willOpen);
                storeSidebarState(willOpen ? "open" : "closed");
            });
        } else {
            apply(true);   // a sidebar with no toggle stays open
        }

        if (sidebar.hasAttribute("data-single-card")) wireSingleCard(root, sidebar);

        // Mark the entry of the section or entity that is in view while scrolling.
        var links = new Map();
        sidebar.querySelectorAll('a[href^="#"]').forEach(function (a) {
            links.set(a.getAttribute("href").slice(1), a);
        });
        var targets = [];
        links.forEach(function (_, id) {
            var el = byId(root, id);
            if (el) targets.push(el);
        });
        if ("IntersectionObserver" in window && targets.length) {
            var io = new IntersectionObserver(function (entries) {
                if (root.classList.contains("card-view")) return;   // one card shown: its entry stays marked
                entries.forEach(function (e) {
                    var a = links.get(e.target.id);
                    if (a) a.classList.toggle("active", e.isIntersecting);
                });
            }, { rootMargin: "-30% 0px -60% 0px", threshold: 0 });
            targets.forEach(function (t) { io.observe(t); });
        }
    }

    /**
     * A click on an entity of the sidebar shows its card alone (SKOS). The card and its
     * ancestors up to root are marked, so the style can hide what is beside them; nothing is
     * cloned, so the buttons of the card keep working. The URL hash decides, so a link and
     * Back work too.
     */
    function wireSingleCard(root, sidebar) {
        root.classList.add("toc-sidebar-wide");

        function clearCard() {
            root.querySelectorAll(".card-path, .card-selected").forEach(function (el) {
                el.classList.remove("card-path", "card-selected");
            });
            root.classList.remove("card-view");
        }

        function showCard(card) {
            clearCard();
            card.classList.add("card-selected");
            for (var p = card.parentElement; p && p !== root; p = p.parentElement) p.classList.add("card-path");
            root.classList.add("card-view");
            root.scrollIntoView({ block: "start" });
        }

        function route() {
            var id;
            try { id = decodeURIComponent(location.hash.slice(1)); } catch (e) { id = ""; }
            var target = byId(root, id);
            if (target && target.matches(".lode-card.anchor-offset")) {
                showCard(target);
            } else {
                clearCard();
                if (target) target.scrollIntoView();
            }
            sidebar.querySelectorAll("a.active").forEach(function (a) { a.classList.remove("active"); });
            var current = id ? sidebar.querySelector('a[href="#' + CSS.escape(id) + '"]') : null;
            if (current && root.classList.contains("card-view")) current.classList.add("active");
        }

        window.addEventListener("hashchange", route);
        route();
    }

    /** The floating search of the page (absent from a fragment): find cards by their label. */
    function wireSearch(root) {
        var wrap = root.querySelector("#toc-float-search");
        if (!wrap) return;
        var toggle = wrap.querySelector("#toc-float-search-toggle");
        var input = wrap.querySelector("#toc-float-search-input");
        var countEl = wrap.querySelector("#toc-float-search-count");
        var prevBtn = wrap.querySelector("#toc-float-search-prev");
        var nextBtn = wrap.querySelector("#toc-float-search-next");
        if (!toggle || !input) return;

        var cards = Array.prototype.slice.call(root.querySelectorAll(".lode-page .lode-card[id]"));
        var matches = [];
        var current = -1;

        function updateCount() {
            countEl.textContent = matches.length ? (current + 1) + "/" + matches.length : (input.value ? "0/0" : "");
        }

        function clearHighlight() {
            cards.forEach(function (c) { c.classList.remove("toc-search-current"); });
        }

        function goTo(index) {
            if (!matches.length) return;
            current = (index + matches.length) % matches.length;
            clearHighlight();
            var card = matches[current];
            card.classList.add("toc-search-current");
            card.scrollIntoView({ block: "start" });
            updateCount();
        }

        function runSearch() {
            var q = input.value.trim().toLowerCase();
            clearHighlight();

            // Sidebar: dim the entries that do not match
            var sidebar = root.querySelector("#toc-sidebar");
            if (sidebar) {
                sidebar.querySelectorAll(".toc-sidebar-section").forEach(function (section) {
                    var anyMatch = false;
                    section.querySelectorAll(".toc-sidebar-list li").forEach(function (li) {
                        var match = !q || li.textContent.toLowerCase().indexOf(q) !== -1;
                        li.classList.toggle("toc-search-dim", !match);
                        if (match) anyMatch = true;
                    });
                    section.classList.toggle("toc-search-dim", q.length > 0 && !anyMatch);
                    if (q && anyMatch) section.open = true;
                });
            }

            if (!q) {
                matches = [];
                current = -1;
                updateCount();
                return;
            }
            matches = cards.filter(function (card) {
                var h = card.querySelector(".lode-card-header h4");
                return h ? h.textContent.toLowerCase().indexOf(q) !== -1 : false;
            });
            current = -1;
            updateCount();
            if (matches.length) goTo(0);
        }

        toggle.addEventListener("click", function () {
            var open = wrap.classList.toggle("open");
            if (open) {
                input.focus();
            } else {
                input.value = "";
                runSearch();
            }
        });
        input.addEventListener("input", runSearch);
        input.addEventListener("keydown", function (e) {
            if (e.key === "Enter") {
                e.preventDefault();
                goTo(e.shiftKey ? current - 1 : current + 1);
            }
        });
        prevBtn.addEventListener("click", function () { goTo(current - 1); });
        nextBtn.addEventListener("click", function () { goTo(current + 1); });
    }

    /** Wire one documentation root; a second call on the same root does nothing. */
    function init(root) {
        if (!root || root.dataset.lodeReady) return;
        root.dataset.lodeReady = "1";
        renderMarkdown(root);
        wireClicks(root);
        showWarnings(root);
        wireSidebar(root);
        wireSearch(root);
    }

    window.LODE = { init: init };
})();
