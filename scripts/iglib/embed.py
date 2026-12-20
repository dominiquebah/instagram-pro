"""embed — lecture de la page publique d'integration Instagram (`/embed/`).

Mesures du 20/12/2026 (sous Tor, sans compte) :
  * `/embed/` d'un profil : le dictionnaire `contextJSON` contient `username`,
    `full_name`, `followers_count`, `posts_count`, `is_verified`,
    `profile_pic_url`, `profile_link`, `pronouns`, et `graphql_media`
    (6 derniers contenus : shortcode, legende, likes, commentaires, date,
    image, type) ;
  * `/p/<shortcode>/embed/` : `contextJSON` -> `context` (shortcode, type) et
    `gql_data.shortcode_media` (legende complete, auteur, likes, commentaires,
    vues, video_url, image) ;
  * le mur de connexion remplace ces reponses de facon ALEATOIRE selon le
    noeud de sortie Tor (environ 10 a 15 % des sorties servent le contexte).
    Aucun contournement n'est tente : on reessaie avec une autre sortie, puis
    on conclut `inaccessible`.

Aucun parsing HTML fragile ici : uniquement le JSON embarque.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

# ---------------------------------------------------------------- normalisation
_RE_PSEUDO = re.compile(r"^[A-Za-z0-9._]{1,40}$")
_RE_SHORTCODE = re.compile(r"^[A-Za-z0-9_-]{5,20}$")


def normaliser_pseudo(brut: str) -> str:
    """`@pseudo`, URL de profil ou pseudo nu -> pseudo nu (sans `/`, sans `?`)."""
    s = (brut or "").strip()
    if "instagram.com/" in s:
        s = s.split("instagram.com/", 1)[1]
    s = s.split("?", 1)[0].split("#", 1)[0]
    s = s.split("/", 1)[0]
    s = s.lstrip("@").strip()
    if not _RE_PSEUDO.match(s):
        raise ValueError("pseudo Instagram invalide: %r" % brut)
    return s


def extraire_shortcode(brut: str) -> str:
    """URL de publication (`/p/<code>/`, `/reel/<code>/`) ou code nu -> code."""
    s = (brut or "").strip().split("?", 1)[0].split("#", 1)[0].rstrip("/")
    if "instagram.com/" in s:
        s = s.split("instagram.com/", 1)[1]
        for marque in ("p/", "reel/", "reels/", "tv/"):
            if "/" + marque in "/" + s or s.startswith(marque):
                s = s.split(marque, 1)[1]
                break
    s = s.split("/", 1)[0].lstrip("@")
    if not _RE_SHORTCODE.match(s):
        raise ValueError("shortcode Instagram invalide: %r" % brut)
    return s


def url_embed_profil(pseudo: str) -> str:
    return "https://www.instagram.com/%s/embed/" % pseudo


def url_embed_publication(code: str) -> str:
    return "https://www.instagram.com/p/%s/embed/" % code


def url_publication(code: str) -> str:
    return "https://www.instagram.com/p/%s/" % code


def url_profil(pseudo: str) -> str:
    return "https://www.instagram.com/%s/" % pseudo


# ------------------------------------------------------------------- extraction
def extraire_contexte(html: str) -> dict | None:
    """Decode `contextJSON` (chaine JSON echappee dans un script) ; None absent."""
    marque = '"contextJSON":"'
    i = html.find(marque)
    if i < 0:
        return None
    k = i + len(marque)
    morceaux: list[str] = []
    n = len(html)
    while k < n:
        c = html[k]
        if c == "\\":
            morceaux.append(html[k:k + 2])
            k += 2
            continue
        if c == '"':
            break
        morceaux.append(c)
        k += 1
    else:
        return None
    try:
        interieur = json.loads('"' + "".join(morceaux) + '"')
        obj = json.loads(interieur)
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def est_mur(html: str) -> bool:
    """Vrai si la page servie est celle de connexion (pas un contexte d'embed)."""
    return extraire_contexte(html) is None


def _iso(ts) -> str | None:
    try:
        return datetime.fromtimestamp(int(ts), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError, OSError):
        return None


def legende_de(media: dict) -> str:
    """Texte de legende : `edge_media_to_caption.edges[0].node.text`."""
    bords = ((media.get("edge_media_to_caption") or {}).get("edges") or [])
    if bords and isinstance(bords[0], dict):
        noeud = bords[0].get("node") or {}
        if isinstance(noeud, dict) and noeud.get("text"):
            return str(noeud["text"])
    return ""


def _compte(bloc) -> int | None:
    if isinstance(bloc, dict) and isinstance(bloc.get("count"), int):
        return bloc["count"]
    return None


def media_resume(media: dict, rang: int = 0) -> dict:
    """Resume d'un contenu (forme `shortcode_media` de l'embed)."""
    code = media.get("shortcode") or ""
    dim = media.get("dimensions") or {}
    return {
        "rang": rang,
        "shortcode": code,
        "id": media.get("id"),
        "type": media.get("__typename") or ("GraphVideo" if media.get("is_video") else "GraphImage"),
        "est_video": bool(media.get("is_video")) if "is_video" in media else None,
        "product_type": media.get("product_type"),
        "date_publication": _iso(media.get("taken_at_timestamp")),
        "likes": _compte(media.get("edge_liked_by")),
        "commentaires": _compte(media.get("edge_media_to_comment")),
        "vues": media.get("video_view_count"),
        "largeur": dim.get("width") if isinstance(dim, dict) else None,
        "hauteur": dim.get("height") if isinstance(dim, dict) else None,
        "url_publication": url_publication(code) if code else None,
        "url_image": media.get("display_url"),
        "url_video": media.get("video_url"),
        "legende": legende_de(media),
    }


def profil_depuis_contexte(ctx: dict) -> dict:
    """Bloc `profil` depuis `contextJSON.context` de `/embed/` d'un profil."""
    return {
        "pseudo": ctx.get("username"),
        "nom_affiche": ctx.get("full_name"),
        "abonnes": ctx.get("followers_count"),
        "publications": ctx.get("posts_count"),
        "verifie": bool(ctx.get("is_verified", ctx.get("verified"))),
        "pronoms": ctx.get("pronouns"),
        "lien": ctx.get("profile_link"),
        "owner_id": ctx.get("owner_id"),
        "photo_profil": ctx.get("profile_pic_url"),
        "story_publique": ctx.get("has_public_story"),
    }


def medias_depuis_contexte(ctx: dict, limites: int = 0) -> list[dict]:
    """Liste de contenus depuis `graphql_media` (6 par page en embed)."""
    out: list[dict] = []
    for bloc in ctx.get("graphql_media") or []:
        if not isinstance(bloc, dict):
            continue
        media = bloc.get("shortcode_media")
        if not isinstance(media, dict) or not media.get("shortcode"):
            continue
        out.append(media_resume(media, len(out) + 1))
        if limites and len(out) >= limites:
            break
    return out


def publication_depuis_contexte(brut: dict) -> dict:
    """Resume d'une publication depuis `contextJSON` de `/p/<code>/embed/`."""
    gql = brut.get("gql_data") or {}
    media = gql.get("shortcode_media") if isinstance(gql, dict) else None
    if not isinstance(media, dict) or not media.get("shortcode"):
        return {}
    res = media_resume(media, 1)
    auteur = media.get("owner") or {}
    res["auteur"] = {
        "pseudo": auteur.get("username"),
        "id": auteur.get("id"),
        "verifie": auteur.get("is_verified"),
        "photo_profil": auteur.get("profile_pic_url"),
    }
    res["description_accessibilite"] = media.get("accessibility_caption")
    res["copyright_bloque"] = (brut.get("context") or {}).get("copyright_blocked")
    return res

