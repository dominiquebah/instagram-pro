"""collecte — orchestration de la brique `instagram-pro`.

Deux idees structurent ce module :

1. **Le mur de connexion est aleatoire selon la sortie Tor.** La page publique
   d'integration (`/embed/`) est servie normalement sur environ 10 a 15 % des
   sorties mesurees le 20/12/2026. On essaie donc plusieurs identites SOCKS5
   (= plusieurs circuits Tor, un seul GET chacune, delai + jitter), jusqu'a
   `--max-sorties`. Aucune authentification, aucun cookie par defaut, aucun
   contournement : si le mur persiste, l'etat conclut `inaccessible`.

2. **L'identite gagnante est gardee** pour les requetes suivantes (telechargement
   des images), car le meme nom d'identite redonne le meme circuit Tor.
"""
from __future__ import annotations

import hashlib
import os
import random
import secrets
import time
from urllib.parse import urlsplit

from . import VERSION, embed, recherche, reseau

MARQUEURS_INDISPO = (
    "Sorry, this page isn't available",
    "Désolé, cette page n’est pas disponible",
    "Desole, cette page n'est pas disponible",
    "The link you followed may be broken",
    "Le lien que vous avez suivi est peut-être rompu",
    "page isn&#039;t available",
)


# ------------------------------------------------------------------ utilitaires
def horodatage() -> str:
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())


def date_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def nouvelle_identite(args) -> str:
    base = (getattr(args, "identite", None) or "ig").strip().replace(" ", "-")[:40]
    return "%s-%s" % (base, secrets.token_hex(4))


def dormir(args) -> None:
    delai = float(getattr(args, "delai", 1.5) or 0)
    if delai > 0:
        time.sleep(delai * (0.7 + 0.6 * random.random()))


def session_pour(args, identite: str) -> reseau.Session:
    cookies = getattr(args, "_cookies", None) or []
    return reseau.Session(identite, cookies=cookies,
                          timeout=float(getattr(args, "timeout", 25.0) or 25.0))


def base_document(args, module: str, cible: str, url_source: str) -> dict:
    return {
        "brique": "instagram-pro",
        "version": VERSION,
        "module": module,
        "cible": cible,
        "finalite": getattr(args, "finalite", ""),
        "mandat": getattr(args, "mandat", None),
        "horodatage": date_iso(),
        "url_source": url_source,
        "mode": "compte" if getattr(args, "_cookies", None) else "anonyme",
        "etat": "non_consulte",
        "etats": {},
        "essais_tor": [],
        "identite_retenue": None,
        "journal": [],
        "medias": [],
        "preuves": [],
        "avertissements": [],
    }


def classer_reponse(html: str) -> str:
    """Classe une reponse de `/embed/` : contexte, indisponible, vide, mur."""
    if embed.extraire_contexte(html) is not None:
        return "contexte"
    if any(m in html for m in MARQUEURS_INDISPO):
        return "indisponible"
    if len(html) < 2000:
        return "vide"
    return "mur"


def collecter_avec_sorties(args, url: str, extrait) -> dict:
    """Essaie des sorties Tor jusqu'a ce que `extrait(rep)` renvoie un objet.

    `extrait(rep)` renvoie (objet | None, classe) ; classe vaut 'contexte',
    'indisponible', 'vide' ou 'mur'.
    Renvoie {"objet", "session", "identite", "essais", "journal", "classement"}.
    """
    max_sorties = max(1, int(getattr(args, "max_sorties", 24) or 24))
    essais: list[dict] = []
    journal: list[dict] = []
    dernier = "inaccessible"
    for rang in range(1, max_sorties + 1):
        ident = nouvelle_identite(args)
        sess = session_pour(args, ident)
        t0 = time.monotonic()
        try:
            rep = sess.get(url)
        except (reseau.ProxyError, OSError) as e:
            essais.append({"rang": rang, "identite": ident, "classe": "erreur",
                           "detail": "%s: %s" % (type(e).__name__, str(e)[:140]),
                           "ms": int((time.monotonic() - t0) * 1000)})
            journal += sess.journal
            dernier = "inaccessible"
            dormir(args)
            continue
        objet, classe = extrait(rep)
        essais.append({"rang": rang, "identite": ident, "classe": classe,
                       "code": rep.status, "octets": len(rep.body),
                       "ms": int((time.monotonic() - t0) * 1000)})
        journal += sess.journal
        if objet is not None:
            return {"objet": objet, "session": sess, "identite": ident,
                    "essais": essais, "journal": journal, "classement": classe}
        dernier = classe
        if classe == "indisponible":
            break                      # conclusion ferme : inutile d'insister
        dormir(args)
    return {"objet": None, "session": None, "identite": None,
            "essais": essais, "journal": journal, "classement": dernier}


def extrait_contexte(rep):
    """Extracteur generique : (contextJSON | None, classe)."""
    html = rep.text()
    classe = classer_reponse(html)
    if classe != "contexte":
        return None, classe
    return embed.extraire_contexte(html), "contexte"


# ---------------------------------------------------------------- telechargement
def telecharger(args, session, url: str, dossier_medias: str,
                plafond_octets: int = 25_000_000) -> dict:
    """Telecharge une URL de media via la session (Tor) ; nom = SHA-256."""
    try:
        rep = session.get(url, max_bytes=plafond_octets)
    except (reseau.ProxyError, OSError) as e:
        return {"url_source": url, "erreur": "%s: %s" % (type(e).__name__, str(e)[:140])}
    if rep.status != 200 or not rep.body:
        return {"url_source": url, "erreur": "HTTP %s, %d octets" % (rep.status, len(rep.body))}
    empreinte = hashlib.sha256(rep.body).hexdigest()
    type_mime = (rep.headers.get("content-type") or "").split(";")[0].strip().lower()
    extension = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
                 "video/mp4": ".mp4"}.get(type_mime, ".bin")
    os.makedirs(dossier_medias, exist_ok=True)
    chemin = os.path.join(dossier_medias, empreinte + extension)
    with open(chemin, "wb") as f:
        f.write(rep.body)
    return {"fichier": os.path.basename(chemin), "octets": len(rep.body),
            "sha256": empreinte, "type": type_mime or None, "url_source": url}


def _avec(args, **kw):
    """Copie de `args` avec quelques champs modifies."""
    copie = type(args)(**vars(args))
    for k, v in kw.items():
        setattr(copie, k, v)
    return copie


# ---------------------------------------------------------------------- profil
def collecter_profil(args, dossier: str) -> dict:
    """Profil public : identite, compteurs, 6 derniers contenus, medias."""
    pseudo = embed.normaliser_pseudo(args.cible)
    url = embed.url_embed_profil(pseudo)
    d = base_document(args, "profil", pseudo, url)
    res = collecter_avec_sorties(args, url, extrait_contexte)
    d["essais_tor"] = res["essais"]
    d["journal"] = res["journal"]
    d["identite_retenue"] = res["identite"]
    d["etats"] = {"profil": "inaccessible"}
    if res["objet"] is None:
        classe = res["classement"]
        if classe == "indisponible":
            d["etat"] = "aucun_resultat"
            d["avertissements"].append(
                "Page d'integration sans contenu : compte inexistant, prive ou supprime. "
                "`aucun_resultat` n'est pas une preuve d'inexistence.")
        elif classe == "vide":
            d["etat"] = "vide"
        else:
            d["etat"] = "inaccessible"
            d["avertissements"].append(
                "Mur de connexion sur les %d sorties Tor essayees : aucune donnee collectee."
                % len(res["essais"]))
        d["etats"] = {"profil": d["etat"]}
        return d

    ctx = (res["objet"] or {}).get("context") or {}
    if not ctx.get("username"):
        d["etat"] = "vide"
        d["etats"] = {"profil": "vide"}
        return d

    d["profil"] = embed.profil_depuis_contexte(ctx)
    d["medias"] = embed.medias_depuis_contexte(
        ctx, int(getattr(args, "max_contenus", 0) or 0))
    d["etat"] = "confirme"
    d["etats"] = {"profil": "confirme",
                  "contenus": "confirme" if d["medias"] else "aucun_resultat",
                  "medias": "non_consulte"}
    if str(ctx.get("username") or "").lower() != pseudo.lower():
        d["avertissements"].append(
            "Pseudo retourne (%s) different du pseudo demande (%s)."
            % (ctx.get("username"), pseudo))
    if not d["medias"]:
        d["avertissements"].append(
            "Aucun contenu public dans l'embed : compte prive, vide, ou contenus masques.")

    if getattr(args, "avec_medias", False) and res["session"] is not None:
        cibles = []
        if d["profil"].get("photo_profil"):
            cibles.append(("photo_profil", d["profil"]["photo_profil"]))
        plafond = int(getattr(args, "max_fichiers", 6) or 6)
        for m in d["medias"][:plafond]:
            if m.get("url_image"):
                cibles.append(("contenu-%s" % m["shortcode"], m["url_image"]))
        doss_medias = os.path.join(dossier or ".", "medias")
        for cle, u in cibles:
            r = telecharger(args, res["session"], u, doss_medias)
            r["cle"] = cle
            d["preuves"].append(r)
            dormir(args)
        d["etats"]["medias"] = ("confirme" if any(p.get("sha256") for p in d["preuves"])
                                else "inaccessible")
    return d


# ------------------------------------------------------------------ publication
def collecter_publication(args, dossier: str) -> dict:
    """Publication unitaire : legende complete, auteur, compteurs, media."""
    code = embed.extraire_shortcode(args.cible)
    url = embed.url_embed_publication(code)
    d = base_document(args, "publication", code, url)

    def extrait(rep):
        html = rep.text()
        classe = classer_reponse(html)
        if classe != "contexte":
            return None, classe
        pub = embed.publication_depuis_contexte(embed.extraire_contexte(html) or {})
        if not pub:
            return None, "vide"
        return pub, "contexte"

    res = collecter_avec_sorties(args, url, extrait)
    d["essais_tor"] = res["essais"]
    d["journal"] = res["journal"]
    d["identite_retenue"] = res["identite"]
    if res["objet"] is None:
        classe = res["classement"]
        d["etat"] = {"indisponible": "aucun_resultat", "vide": "vide"}.get(
            classe, "inaccessible")
        d["etats"] = {"publication": d["etat"]}
        if d["etat"] == "inaccessible":
            d["avertissements"].append(
                "Mur de connexion sur les %d sorties Tor essayees : aucune donnee collectee."
                % len(res["essais"]))
        return d

    d["publication"] = res["objet"]
    d["etat"] = "confirme"
    d["etats"] = {"publication": "confirme", "media": "non_consulte"}
    if str(res["objet"].get("shortcode") or "") != code:
        d["avertissements"].append(
            "Shortcode retourne (%s) different du shortcode demande (%s)."
            % (res["objet"].get("shortcode"), code))
    if getattr(args, "avec_medias", False) and res["session"] is not None:
        u = res["objet"].get("url_image")
        if u:
            r = telecharger(args, res["session"], u, os.path.join(dossier or ".", "medias"))
            r["cle"] = "contenu-%s" % code
            d["preuves"].append(r)
            d["etats"]["media"] = "confirme" if r.get("sha256") else "inaccessible"
    return d


# ------------------------------------------------------------------- recherche
def collecter_recherche(args, requete: str) -> dict:
    """Resultats DuckDuckGo (version HTML) pour une requete donnee."""

    def extrait(rep):
        resultats = recherche.analyser_page(rep.text())
        if not resultats:
            return None, "vide"
        return resultats, "contexte"

    r = collecter_avec_sorties(args, recherche.url_recherche(requete), extrait)
    return {"requete": requete, "url": recherche.url_recherche(requete),
            "resultats": r["objet"] or [], "essais": r["essais"],
            "journal": r["journal"], "identite_retenue": r["identite"],
            "classement": r["classement"]}


SEGMENTS_NON_PSEUDO = ("p", "reel", "reels", "tv", "explore", "accounts", "stories",
                       "direct", "about", "developer", "legal", "privacy", "emails")


def collecter_liens(args, dossier: str) -> dict:
    """Recherche par mots-cles : URL Instagram publiques citees par le moteur."""
    requete = getattr(args, "requete", None) or args.cible
    if "site:" not in requete:
        requete = "site:instagram.com " + requete
    d = base_document(args, "recherche", requete, recherche.url_recherche(requete))
    rech = collecter_recherche(args, requete)
    d["essais_tor"] = rech["essais"]
    d["journal"] = rech["journal"]
    d["identite_retenue"] = rech["identite_retenue"]
    urls_ig = []
    for r in rech["resultats"]:
        u = r["url"]
        hote = (urlsplit(u).hostname or "").lower()
        if hote != "instagram.com" and not hote.endswith(".instagram.com"):
            continue
        chemin = (urlsplit(u).path or "/").strip("/").split("/")
        premier = chemin[0] if chemin and chemin[0] else ""
        entree = {"url": u, "titre": r["titre"], "extrait": r["extrait"], "rang": r["rang"]}
        if premier in SEGMENTS_NON_PSEUDO:
            entree["type"] = "publication" if premier in ("p", "reel", "reels", "tv") else "page"
        else:
            entree["type"] = "profil"
            entree["pseudo"] = premier
        urls_ig.append(entree)
    d["resultats"] = rech["resultats"]
    d["instagram"] = urls_ig
    d["pseudos"] = sorted({e["pseudo"] for e in urls_ig if e.get("pseudo")})
    d["etat"] = "confirme" if urls_ig else ("inaccessible" if rech["classement"] != "vide"
                                           else "aucun_resultat")
    d["etats"] = {"recherche": "confirme" if rech["resultats"] else "aucun_resultat",
                  "instagram": d["etat"]}
    if not rech["resultats"]:
        d["avertissements"].append("Aucun resultat rendu par le moteur : ni preuve d'existence,"
                                   " ni preuve d'absence.")
    return d


# ---------------------------------------------------------------- pseudo/variantes
def variantes_pseudo(pseudo: str) -> list[str]:
    """Variantes usuelles d'un pseudo (recherche d'un compte public apparente)."""
    base = pseudo.lstrip("@")
    candidats = [base, base.lower(), base.replace(".", ""), base.replace("_", "."),
                 base.replace(".", "_"), base + "1", base + "_1", base + "_officiel",
                 base + "_off", base + "_pro", base + "_contact", base + ".contact"]
    out: list[str] = []
    for c in candidats:
        if c and c not in out and embed._RE_PSEUDO.match(c):
            out.append(c)
    return out[:12]


def collecter_pseudo(args, dossier: str) -> dict:
    """Cherche un compte public pour un pseudo : variantes embed + moteur."""
    pseudo = embed.normaliser_pseudo(args.cible)
    variantes = [pseudo] if getattr(args, "sans_variantes", False) else variantes_pseudo(pseudo)
    plafond = max(2, int(getattr(args, "max_sorties_variante", 8) or 8))
    args_v = _avec(args, max_sorties=plafond)
    d = base_document(args, "pseudo", pseudo, embed.url_profil(pseudo))
    d["variantes"] = []
    d["recherche"] = None
    trouves = 0
    murs = 0
    for v in variantes:
        url = embed.url_embed_profil(v)
        res = collecter_avec_sorties(args_v, url, extrait_contexte)
        d["journal"] += res["journal"]
        ctx = ((res["objet"] or {}).get("context") or {}) if res["objet"] else {}
        entree = {"pseudo": v, "url": url, "essais": len(res["essais"]),
                  "classe": res["classement"], "etat": "inaccessible"}
        if ctx.get("username"):
            entree["etat"] = "confirme"
            entree["pseudo_retourne"] = ctx.get("username")
            entree["nom_affiche"] = ctx.get("full_name")
            entree["abonnes"] = ctx.get("followers_count")
            entree["publications"] = ctx.get("posts_count")
            entree["verifie"] = bool(ctx.get("is_verified", ctx.get("verified")))
            entree["identite_retenue"] = res["identite"]
            trouves += 1
        elif res["classement"] == "indisponible":
            entree["etat"] = "aucun_resultat"
        elif res["classement"] == "vide":
            entree["etat"] = "vide"
        else:
            murs += 1
        d["variantes"].append(entree)
        if trouves:
            break
        dormir(args)

    requete = "site:instagram.com \"%s\"" % pseudo
    rech = collecter_recherche(_avec(args, max_sorties=min(4, plafond)), requete)
    d["journal"] += rech["journal"]
    d["recherche"] = {"requete": requete, "resultats": rech["resultats"],
                      "essais": len(rech["essais"]), "classement": rech["classement"]}
    candidats = []
    for r in recherche.filtre_domaine(rech["resultats"], "instagram.com"):
        chemin = (urlsplit(r["url"]).path or "/").strip("/").split("/")[0]
        if chemin and chemin not in SEGMENTS_NON_PSEUDO:
            candidats.append({"pseudo": chemin, "url": r["url"], "titre": r["titre"]})
    d["pseudos_moteur"] = candidats

    if trouves:
        d["etat"] = "confirme"
        d["etats"] = {"pseudo": "confirme"}
    elif murs and murs >= len(d["variantes"]):
        d["etat"] = "inaccessible"
        d["etats"] = {"pseudo": "inaccessible"}
        d["avertissements"].append(
            "Mur de connexion sur toutes les variantes : aucune conclusion possible.")
    else:
        d["etat"] = "aucun_resultat"
        d["etats"] = {"pseudo": "aucun_resultat"}
        d["avertissements"].append(
            "Aucun compte public trouve parmi les variantes essayees. `aucun_resultat` "
            "n'est PAS une preuve d'inexistence (compte prive, renomme, ou mur aleatoire).")
    return d




