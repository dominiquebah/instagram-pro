#!/usr/bin/env python3
"""selftest — auto-test local de la brique `instagram-pro` (aucun reseau).

Verifie le parsing de l'embed (contextJSON), le parsing du moteur, la
classification des reponses, la taxonomie des etats et les rendus.
Sortie : une ligne par controle, code retour 0 si tout passe, 1 sinon.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from iglib import VERSION, collecte, embed, etats, rapport, recherche  # noqa: E402

CTX_PROFIL = {
    "context": {
        "username": "exemple_compte",
        "full_name": "Exemple Compte",
        "followers_count": 1234,
        "posts_count": 57,
        "is_verified": True,
        "profile_pic_url": "https://scontent.cdninstagram.com/v/pic.jpg",
        "profile_link": "https://exemple.test/",
        "pronouns": ["il"],
        "owner_id": "12345678",
        "has_public_story": False,
        "graphql_media": [
            {"shortcode_media": {
                "shortcode": "ABCdef123",
                "id": "999",
                "__typename": "GraphImage",
                "taken_at_timestamp": 1730000000,
                "edge_liked_by": {"count": 42},
                "edge_media_to_comment": {"count": 3},
                "dimensions": {"width": 1080, "height": 1080},
                "display_url": "https://scontent.cdninstagram.com/v/m1.jpg",
                "edge_media_to_caption": {"edges": [{"node": {"text": "Legende 1"}}]},
            }},
            {"shortcode_media": {
                "shortcode": "XYZ789abc",
                "is_video": True,
                "taken_at_timestamp": 1730000500,
                "edge_liked_by": {"count": 7},
                "edge_media_to_comment": {"count": 0},
                "video_view_count": 1200,
                "display_url": "https://scontent.cdninstagram.com/v/m2.jpg",
                "video_url": "https://scontent.cdninstagram.com/v/m2.mp4",
                "edge_media_to_caption": {"edges": []},
            }},
        ],
    }
}

CTX_PUBLICATION = {
    "context": {"copyright_blocked": False},
    "gql_data": {"shortcode_media": {
        "shortcode": "ABCdef123",
        "id": "999",
        "__typename": "GraphVideo",
        "product_type": "clips",
        "taken_at_timestamp": 1730000000,
        "edge_liked_by": {"count": 42},
        "edge_media_to_comment": {"count": 3},
        "video_view_count": 1200,
        "display_url": "https://scontent.cdninstagram.com/v/m1.jpg",
        "video_url": "https://scontent.cdninstagram.com/v/m1.mp4",
        "accessibility_caption": "Video sans description",
        "owner": {"id": "12345678", "username": "exemple_compte", "is_verified": True},
        "edge_media_to_caption": {"edges": [{"node": {"text": "Legende complete"}}]},
    }},
}


def page_avec_contexte(ctx: dict) -> str:
    """Page synthetique portant `contextJSON` comme Instagram l'echappe."""
    interieur = json.dumps(ctx, ensure_ascii=False)
    return ('<html><head><script>window.__d={"contextJSON":%s,"autre":1}</script>'
            '</head><body>%s</body></html>') % (json.dumps(interieur), "x" * 3000)


PAGE_MUR = "<html><body>" + ("<div>login</div>" * 400) + "</body></html>"
PAGE_INDISPO = "<html><body>Sorry, this page isn&#039;t available.</body></html>"
PAGE_RECHERCHE = (
    '<html><body>'
    '<a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg='
    'https%3A%2F%2Fwww.instagram.com%2Fexemple_compte%2F&amp;rut=abc">Exemple <b>Compte</b></a>'
    '<a class="result__snippet" href="//duckduckgo.com/l/?uddg=x">Profil public &amp; photos</a>'
    '<a rel="nofollow" class="result__a" href="https://autre.test/page">Autre <b>site</b></a>'
    '<a class="result__snippet" href="https://autre.test/page">Hors domaine</a>'
    '</body></html>')


def _run():
    resultats = []

    def controle(nom, condition, detail=""):
        resultats.append((nom, bool(condition), detail))

    # 1. normalisation des cibles
    controle("pseudo @nu", embed.normaliser_pseudo("@Exemple.Com") == "Exemple.Com")
    controle("pseudo URL",
             embed.normaliser_pseudo("https://www.instagram.com/exemple_compte/?hl=fr")
             == "exemple_compte")
    try:
        embed.normaliser_pseudo("pas valide!")
        controle("pseudo invalide refuse", False)
    except ValueError:
        controle("pseudo invalide refuse", True)
    controle("shortcode URL",
             embed.extraire_shortcode("https://www.instagram.com/reel/ABCdef123/?x=1")
             == "ABCdef123")
    try:
        embed.extraire_shortcode("x")
        controle("shortcode invalide refuse", False)
    except ValueError:
        controle("shortcode invalide refuse", True)

    # 2. lecture du contexte embarque
    page = page_avec_contexte(CTX_PROFIL)
    ctx = embed.extraire_contexte(page)
    controle("contextJSON decode", isinstance(ctx, dict) and "context" in ctx)
    controle("pas de faux mur", embed.est_mur(page) is False)
    controle("mur detecte", embed.est_mur(PAGE_MUR) is True)
    controle("classification contexte", collecte.classer_reponse(page) == "contexte")
    controle("classification indisponible",
             collecte.classer_reponse(PAGE_INDISPO) == "indisponible")
    controle("classification mur", collecte.classer_reponse(PAGE_MUR) == "mur")
    controle("classification vide", collecte.classer_reponse("<html>x</html>") == "vide")

    # 3. profil et contenus
    ctx_profil = ctx["context"]
    p = embed.profil_depuis_contexte(ctx_profil)
    controle("profil: pseudo", p["pseudo"] == "exemple_compte")
    controle("profil: abonnes", p["abonnes"] == 1234)
    controle("profil: verifie", p["verifie"] is True)
    medias = embed.medias_depuis_contexte(ctx_profil)
    controle("contenus: nombre", len(medias) == 2)
    controle("contenu: legende", medias[0]["legende"] == "Legende 1")
    controle("contenu: likes", medias[0]["likes"] == 42)
    controle("contenu: date ISO",
             medias[0]["date_publication"] == "2024-10-27T03:33:20Z")
    controle("contenu: video", medias[1]["est_video"] is True)
    controle("contenu: vues", medias[1]["vues"] == 1200)
    controle("contenus: limite", len(embed.medias_depuis_contexte(ctx_profil, 1)) == 1)

    # 4. publication
    page_pub = page_avec_contexte(CTX_PUBLICATION)
    pub = embed.publication_depuis_contexte(embed.extraire_contexte(page_pub) or {})
    controle("publication: shortcode", pub.get("shortcode") == "ABCdef123")
    controle("publication: auteur", (pub.get("auteur") or {}).get("pseudo") == "exemple_compte")
    controle("publication: legende", pub.get("legende") == "Legende complete")
    controle("publication: type", pub.get("type") == "GraphVideo")
    controle("publication: copyright", pub.get("copyright_bloque") is False)

    # 5. moteur
    res = recherche.analyser_page(PAGE_RECHERCHE)
    controle("moteur: 2 resultats", len(res) == 2)
    controle("moteur: uddg deballe",
             bool(res) and res[0]["url"] == "https://www.instagram.com/exemple_compte/")
    controle("moteur: titre nettoye", bool(res) and res[0]["titre"] == "Exemple Compte")
    controle("moteur: extrait nettoye",
             bool(res) and res[0]["extrait"] == "Profil public & photos")
    controle("moteur: filtre domaine",
             len(recherche.filtre_domaine(res, "instagram.com")) == 1)

    # 6. variantes de pseudo
    variantes = collecte.variantes_pseudo("exemple_compte")
    controle("variantes: pseudo nu en tete", bool(variantes) and variantes[0] == "exemple_compte")
    controle("variantes: uniques", len(variantes) == len(set(variantes)))
    controle("variantes: motifs usuels",
             "exemplecompte" in variantes or "exemple.compte" in variantes)

    # 7. etats
    controle("etats: aucun_resultat present", "aucun_resultat" in etats.ETATS)
    controle("etats: inaccessible est un echec", etats.est_echec("inaccessible") is True)
    controle("etats: confirme est etabli", etats.est_etabli("confirme") is True)
    controle("etats: aucun_resultat non etabli", etats.est_etabli("aucun_resultat") is False)
    controle("etats: aucun_resultat non echec", etats.est_echec("aucun_resultat") is False)
    resume = etats.resumer([{"profil": "confirme", "medias": "inaccessible"}])
    controle("etats: resume", resume["total"] == 2 and resume["echecs"] == 1)

    # 8. rendus
    class Args:
        finalite = "auto-test local"
        mandat = ""
        _cookies = []

    doc = collecte.base_document(Args(), "profil", "exemple_compte",
                                 embed.url_embed_profil("exemple_compte"))
    doc["profil"] = p
    doc["medias"] = medias
    doc["etat"] = "confirme"
    doc["etats"] = {"profil": "confirme", "contenus": "confirme"}
    doc["essais_tor"] = [{"rang": 1, "identite": "ig-0001", "classe": "contexte",
                          "code": 200, "octets": 4000, "ms": 1200}]
    doc["identite_retenue"] = "ig-0001"
    doc["journal"] = [{"hote": "www.instagram.com", "chemin": "/exemple_compte/embed/",
                       "code": 200, "ms": 1200}]
    md = rapport.markdown(doc)
    controle("rendu: md titre", md.startswith("# instagram-pro — profil — exemple_compte"))
    controle("rendu: md abonnes", "| Abonnes | 1234 |" in md)
    controle("rendu: md portee", "n'est **jamais** une preuve d'inexistence" in md)
    controle("rendu: md bilan tor", "| Sorties essayees | 1 |" in md)
    csv_txt = rapport.csv_texte(doc)
    controle("rendu: csv entete",
             csv_txt.splitlines()[0].startswith("rang,shortcode,date_publication"))
    controle("rendu: csv 2 lignes de donnees", len(csv_txt.strip().splitlines()) == 3)
    with tempfile.TemporaryDirectory() as d:
        doc["fichiers"] = rapport.ecrire(doc, d, ("md", "csv"))
        controle("rendu: fichiers ecrits",
                 all(os.path.isfile(x) for x in doc["fichiers"].values())
                 and "journal" in doc["fichiers"])
        with open(doc["fichiers"]["json"], encoding="utf-8") as f:
            recharge = json.load(f)
        controle("rendu: json relisible", recharge.get("cible") == "exemple_compte")
    controle("rendu: compact", "contenus: 2" in rapport.compact(doc))
    return resultats


def run() -> int:
    resultats = _run()
    echecs = [r for r in resultats if not r[1]]
    print("selftest instagram-pro %s — %d controles, %d echecs"
          % (VERSION, len(resultats), len(echecs)))
    for nom, ok, detail in resultats:
        if not ok:
            print("ECHEC  %s %s" % (nom, ("— " + detail) if detail else ""))
    if echecs:
        return 1
    print("OK — parsing embed, moteur, etats, rendus")
    return 0


if __name__ == "__main__":
    sys.exit(run())
