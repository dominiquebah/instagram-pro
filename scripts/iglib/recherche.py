"""recherche — decouverte de pages publiques via DuckDuckGo (version HTML).

Mesure du 20/12/2026 : `https://html.duckduckgo.com/html/?q=...` repond sous
Tor sans JavaScript et sans compte ; les liens de resultat passent par une
redirection `duckduckgo.com/l/?uddg=<url encodee>`, que l'on deballe.

Sert uniquement a **decouvrir des URL publiques** (pages, permaliens) ; le
contenu lui-meme est toujours relu a la source (embed Instagram, og:* mobile).
"""
from __future__ import annotations

import html as _html
import re
from urllib.parse import parse_qs, quote_plus, unquote, urlsplit

_RE_RESULTAT = re.compile(
    r'<a[^>]+class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.S)
_RE_EXTRAIT = re.compile(
    r'<a[^>]+class="result__snippet"[^>]*>(.*?)</a>', re.S)
_RE_BALISE = re.compile(r"<[^>]+>")
_ENTITES = {"&nbsp;": " ", "&amp;": "&", "&quot;": '"', "&#x27;": "'", "&#39;": "'"}


def _nettoyer(fragment: str) -> str:
    texte = _RE_BALISE.sub(" ", fragment or "")
    for k, v in _ENTITES.items():
        texte = texte.replace(k, v)
    return re.sub(r"\s+", " ", _html.unescape(texte)).strip()


def url_reelle(href: str) -> str:
    """Deballe une redirection `duckduckgo.com/l/?uddg=...`."""
    if not href:
        return ""
    if href.startswith("//"):
        href = "https:" + href
    sp = urlsplit(href)
    if "duckduckgo.com" in (sp.hostname or "") and "uddg" in (sp.query or ""):
        q = parse_qs(sp.query).get("uddg")
        if q:
            return unquote(q[0])
    return href


def analyser_page(html: str) -> list[dict]:
    """Extrait les resultats (titre, url, extrait) d'une page HTML DDG."""
    titres = _RE_RESULTAT.findall(html or "")
    extraits = [_nettoyer(x) for x in _RE_EXTRAIT.findall(html or "")]
    out: list[dict] = []
    for i, (href, titre) in enumerate(titres):
        url = url_reelle(href)
        if not url:
            continue
        out.append({
            "rang": len(out) + 1,
            "titre": _nettoyer(titre),
            "url": url,
            "extrait": extraits[i] if i < len(extraits) else "",
        })
    return out


def url_recherche(requete: str) -> str:
    return "https://html.duckduckgo.com/html/?q=" + quote_plus(requete)


def filtre_domaine(resultats: list[dict], domaine: str) -> list[dict]:
    """Ne garde que les resultats dont l'hote appartient au domaine demande."""
    garde = []
    for r in resultats:
        hote = (urlsplit(r.get("url") or "").hostname or "").lower()
        if hote == domaine or hote.endswith("." + domaine):
            garde.append(r)
    return garde
