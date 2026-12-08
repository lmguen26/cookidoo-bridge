"""Shared rendered shell and fixed local assets for the unified application."""
from html import escape
from pathlib import Path

from bridge_build import VERSION, LABEL, CACHE_KEY, CHANGES

ASSETS = {
    "/ui/bridge.css": ("text/css; charset=utf-8", "bridge.css"),
    "/ui/bridge.js": ("text/javascript; charset=utf-8", "bridge.js"),
}
DESTINATIONS = (
    ("/", "week", "◫", "Ma semaine"),
    ("/explorer", "recipes", "▤", "Recettes"),
    ("/shopping", "shopping", "✓", "Épicerie"),
    ("/inventory", "inventory", "▦", "Inventaire"),
    ("/plus", "more", "⋯", "Plus"),
)
DRAWER = """<dialog id="bridge-recipe-dialog" class="ui-drawer" aria-labelledby="bridge-recipe-title">
<div class="ui-drawer-header"><h2 id="bridge-recipe-title">Recette</h2>
<form method="dialog"><button class="secondary" autofocus>Fermer la fiche</button></form></div>
<div class="ui-drawer-content"></div></dialog>
<dialog id="library-plan" aria-labelledby="library-plan-title"><h2 id="library-plan-title">Ajouter au souper</h2>
<form id="library-plan-form"><label>Date <input id="library-date" type="date" required></label>
<button>Ajouter au souper</button><button class="secondary" type="button" id="library-plan-close">Annuler</button></form>
<p id="library-plan-status" role="status"></p></dialog>"""


def asset(route):
    content_type, filename = ASSETS[route]
    return content_type, Path(__file__).with_name("ui").joinpath(filename).read_text(encoding="utf-8")


def nav(active):
    links = []
    for path, key, icon, label in DESTINATIONS:
        current = ' aria-current="page"' if key == active else ""
        links.append(f'<a href="{path}"{current}><span class="ui-nav-icon" aria-hidden="true">{icon}</span>{label}</a>')
    return (
        '<a class="ui-skip" href="#bridge-main">Aller au contenu</a><header class="ui-header">'
        '<div class="ui-header-inner"><a href="/" class="ui-brand"><span class="ui-brand-mark" aria-hidden="true">CB</span>'
        f'Cookidoo Bridge <small id="bridge-version" class="ui-release-id">{escape(LABEL)}</small></a><nav class="ui-nav" aria-label="Navigation principale">'
        + "".join(links) + '</nav></div></header>'
    )


def release_notes():
    items = "".join(f"<li>{escape(change)}</li>" for change in CHANGES)
    return f'<details class="ui-release-notes"><summary>Version active : {escape(LABEL)}</summary><ul>{items}</ul><a href="/version">Diagnostic de version (JSON)</a></details>'


def page(title, active, token, content, script=""):
    return f"""<!doctype html><html lang="fr-CA"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="bridge-token" content="{escape(token,quote=True)}"><title>{escape(title)} | Cookidoo Bridge V{VERSION}</title>
<link rel="stylesheet" href="/ui/bridge.css?v={CACHE_KEY}"><script src="/ui/bridge.js?v={CACHE_KEY}"></script></head>
<body class="bridge-app">{nav(active)}<main id="bridge-main" class="ui-main">{content}{release_notes()}</main>{DRAWER}
<script>{script}</script></body></html>"""
