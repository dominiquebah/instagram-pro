"""rapport — rendus d'un run `instagram-pro` (md, csv, json, journal).

Quatre fichiers par dossier de sortie :
  * `donnees.json`  : le document complet (rejouable, relu par `bilan`) ;
  * `rapport.md`    : lecture humaine ;
  * `resultats.csv` : lignes exploitables (contenus, variantes, resultats) ;
  * `journal.jsonl` : une ligne par requete Tor (hote, chemin, code, ms).
"""
from __future__ import annotations

import csv
import io
import json
import os

from . import etats

NOM_BRIQUE = "instagram-pro"


def _txt(v, maxlen: int = 240) -> str:
    if v is None:
        return "—"
    if isinstance(v, (dict, list)):
        v = json.dumps(v, ensure_ascii=False)
    s = str(v).replace("\n", " ")
    return s if len(s) <= maxlen else s[:maxlen - 1] + "…"


def _cell(v) -> str:
    return _txt(v, 300).replace("|", "\\|")


def _etats_markdown(doc: dict) -> list[str]:
    L = ["## Etats", "", "| Element | Etat | Famille |", "|---|---|---|"]
    for cle, code in (doc.get("etats") or {}).items():
        L.append("| `%s` | %s (`%s`) | %s |" % (cle, etats.libelle(code), code,
                                               etats.FAMILLES.get(etats.famille(code), "?")))
    L.append("")
    return L


def _tor_markdown(doc: dict) -> list[str]:
    essais = doc.get("essais_tor") or []
    classes: dict[str, int] = {}
    for e in essais:
        classes[e.get("classe") or "?"] = classes.get(e.get("classe") or "?", 0) + 1
    ms = sum(int(e.get("ms") or 0) for e in essais)
    return ["## Bilan Tor", "", "| Mesure | Valeur |", "|---|---|",
            "| Sorties essayees | %d |" % len(essais),
            "| Identite retenue | %s |" % _txt(doc.get("identite_retenue")),
            "| Classes de reponse | %s |" % _txt(classes),
            "| Duree cumulee des requetes | %.1f s |" % (ms / 1000.0),
            "", "Chaque essai utilise une identite SOCKS5 neuve (circuit Tor distinct). "
            "Aucune authentification, aucun contournement du mur de connexion.", ""]


def _profil_markdown(doc: dict) -> list[str]:
    p = doc.get("profil")
    if not isinstance(p, dict):
        return []
    L = ["## Profil", "", "| Champ | Valeur |", "|---|---|"]
    for cle, lib in (("pseudo", "Pseudo"), ("nom_affiche", "Nom affiche"),
                     ("abonnes", "Abonnes"), ("publications", "Publications"),
                     ("verifie", "Verifie"), ("pronoms", "Pronoms"), ("lien", "Lien"),
                     ("owner_id", "Identifiant interne"), ("story_publique", "Story publique"),
                     ("photo_profil", "Photo de profil (URL)")):
        L.append("| %s | %s |" % (lib, _cell(p.get(cle))))
    L.append("")
    medias = doc.get("medias") or []
    if medias:
        L += ["## Contenus publics (%d)" % len(medias), "",
              "| # | Shortcode | Date | Type | Likes | Commentaires | Vues | Legende |",
              "|---|---|---|---|---|---|---|---|"]
        for m in medias:
            L.append("| %s | `%s` | %s | %s | %s | %s | %s | %s |" % (
                m.get("rang"), m.get("shortcode"), m.get("date_publication"),
                m.get("type"), m.get("likes"), m.get("commentaires"), m.get("vues"),
                _cell(m.get("legende"))))
        L.append("")
    elif doc.get("etat") == "confirme":
        L += ["## Contenus publics", "",
              "Aucun contenu rendu par l'embed (compte prive, vide, ou contenus masques).", ""]
    return L


def _publication_markdown(doc: dict) -> list[str]:
    pub = doc.get("publication")
    if not isinstance(pub, dict):
        return []
    L = ["## Publication", "", "| Champ | Valeur |", "|---|---|"]
    for cle in ("shortcode", "date_publication", "type", "product_type", "likes",
                "commentaires", "vues", "url_publication", "url_image"):
        L.append("| %s | %s |" % (cle, _cell(pub.get(cle))))
    auteur = pub.get("auteur") or {}
    L.append("| auteur | %s |" % _cell(auteur.get("pseudo")))
    L.append("| auteur — identifiant | %s |" % _cell(auteur.get("id")))
    L.append("| copyright bloque | %s |" % _cell(pub.get("copyright_bloque")))
    L.append("")
    if pub.get("legende"):
        L += ["### Legende", "", "```text", str(pub["legende"]), "```", ""]
    return L


def _variantes_markdown(doc: dict) -> list[str]:
    variantes = doc.get("variantes")
    if not isinstance(variantes, list) or not variantes:
        return []
    L = ["## Variantes de pseudo essayees", "",
         "| Pseudo | Etat | Essais | Retour | Abonnes |", "|---|---|---|---|---|"]
    for v in variantes:
        L.append("| `%s` | %s (`%s`) | %s | %s | %s |" % (
            v.get("pseudo"), etats.libelle(v.get("etat")), v.get("etat"),
            v.get("essais"), _cell(v.get("pseudo_retourne") or v.get("classe")),
            v.get("abonnes")))
    L.append("")
    return L


def _moteur_markdown(doc: dict) -> list[str]:
    L: list[str] = []
    if doc.get("pseudos_moteur"):
        L += ["## Pseudos cites par le moteur", ""]
        for c in doc["pseudos_moteur"]:
            L.append("- `%s` — %s" % (c.get("pseudo"), _txt(c.get("url"))))
        L.append("")
    r = doc.get("recherche")
    if isinstance(r, dict) and r.get("requete"):
        L += ["## Recherche moteur (DuckDuckGo HTML)", "",
              "- Requete : `%s`" % r["requete"],
              "- Resultats : %d (essais Tor : %s)" % (len(r.get("resultats") or []),
                                                      r.get("essais")), ""]
        for it in (r.get("resultats") or [])[:10]:
            L.append("- [%s] %s — %s" % (it.get("rang"), _txt(it.get("titre"), 90),
                                         _txt(it.get("url"), 160)))
        L.append("")
    if isinstance(doc.get("resultats"), list):
        L += ["## Resultats du moteur", ""]
        for it in doc["resultats"][:10]:
            L.append("- %s — %s" % (_txt(it.get("titre"), 90), _txt(it.get("url"), 160)))
        L.append("")
    if doc.get("instagram"):
        L += ["## URL Instagram retenues", ""]
        for it in doc["instagram"][:20]:
            L.append("- (%s) %s" % (it.get("type"), it.get("url")))
        L.append("")
    return L


def _preuves_markdown(doc: dict) -> list[str]:
    preuves = doc.get("preuves") or []
    if not preuves:
        return []
    L = ["## Medias telecharges (empreinte SHA-256)", "",
         "| Cle | Fichier | Octets | Type |", "|---|---|---|---|"]
    for p in preuves:
        if p.get("erreur"):
            L.append("| %s | — | — | echec : %s |" % (p.get("cle"), _cell(p.get("erreur"))))
        else:
            L.append("| %s | `%s` | %s | %s |" % (p.get("cle"), p.get("fichier"),
                                                  p.get("octets"), p.get("type")))
    L.append("")
    return L


def markdown(doc: dict) -> str:
    L = ["# %s — %s — %s" % (NOM_BRIQUE, doc.get("module"), doc.get("cible")), ""]
    L.append("- Brique : `%s` (%s)" % (NOM_BRIQUE, doc.get("version")))
    L.append("- Module : `%s`" % doc.get("module"))
    L.append("- Cible : `%s`" % doc.get("cible"))
    L.append("- Horodatage (UTC) : %s" % doc.get("horodatage"))
    L.append("- Finalite declaree : %s" % doc.get("finalite"))
    if doc.get("mandat"):
        L.append("- Mandat : %s" % doc.get("mandat"))
    L.append("- Mode : %s" % ("compte de collecte (--cookies)" if doc.get("mode") == "compte"
                              else "anonyme (Tor, sans compte, sans cookie)"))
    L.append("- Source : %s" % doc.get("url_source"))
    L.append("- Etat global : **%s** (`%s`)" % (etats.libelle(doc.get("etat")), doc.get("etat")))
    L.append("")
    L += _etats_markdown(doc)
    L += _tor_markdown(doc)
    L += _profil_markdown(doc)
    L += _publication_markdown(doc)
    L += _variantes_markdown(doc)
    L += _moteur_markdown(doc)
    L += _preuves_markdown(doc)
    if doc.get("avertissements"):
        L += ["## Avertissements", ""]
        for a in doc["avertissements"]:
            L.append("- %s" % a)
        L.append("")
    L += ["## Portee", "",
          "- Donnees strictement **publiques**, lues sur la page publique d'integration "
          "Instagram ou les balises `og:*` de la page mobile.",
          "- `aucun_resultat` n'est **jamais** une preuve d'inexistence : compte prive, "
          "renomme, supprime, ou mur de connexion aleatoire sous Tor.",
          "- Rapport date : il decrit l'etat observe a l'horodatage ci-dessus.", ""]
    return "\n".join(L) + "\n"


def lignes_csv(doc: dict) -> tuple[list[str], list[dict]]:
    """Colonnes et lignes exploitables, selon ce que le document contient."""
    medias = doc.get("medias")
    if isinstance(medias, list) and medias:
        cols = ["rang", "shortcode", "date_publication", "type", "likes", "commentaires",
                "vues", "legende", "url_publication", "url_image"]
        return cols, [{c: m.get(c) for c in cols} for m in medias]
    pub = doc.get("publication")
    if isinstance(pub, dict) and pub:
        auteur = pub.get("auteur") or {}
        row = {c: pub.get(c) for c in ("shortcode", "date_publication", "type",
                                       "product_type", "likes", "commentaires", "vues",
                                       "legende", "url_publication", "url_image")}
        row["auteur_pseudo"] = auteur.get("pseudo")
        row["auteur_id"] = auteur.get("id")
        return list(row), [row]
    variantes = doc.get("variantes")
    if isinstance(variantes, list) and variantes:
        cols = ["pseudo", "etat", "essais", "classe", "pseudo_retourne", "abonnes",
                "publications", "nom_affiche", "identite"]
        return cols, [{c: v.get(c) for c in cols} for v in variantes]
    for cle in ("resultats", "instagram"):
        items = doc.get(cle)
        if isinstance(items, list) and items:
            cols = list({k for it in items for k in it})
            ordre = ["rang", "type", "pseudo", "shortcode", "titre", "url", "extrait"]
            cols = [c for c in ordre if c in cols] + [c for c in cols if c not in ordre]
            return cols, [{c: it.get(c) for c in cols} for it in items]
    row = {"cible": doc.get("cible"), "etat": doc.get("etat"),
           "url_source": doc.get("url_source"), "horodatage": doc.get("horodatage")}
    return list(row), [row]


def csv_texte(doc: dict) -> str:
    cols, lignes = lignes_csv(doc)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in lignes:
        w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in cols})
    return buf.getvalue()


def ecrire(doc: dict, dossier: str, formats=("md", "csv")) -> dict:
    """Ecrit les rendus dans `dossier` ; retourne les chemins produits."""
    os.makedirs(dossier, exist_ok=True)
    formats = [f.lower().lstrip(".") for f in (formats or [])]
    ecrits: dict[str, str] = {}
    p = os.path.join(dossier, "donnees.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2, default=str)
    ecrits["json"] = p
    if "md" in formats:
        p = os.path.join(dossier, "rapport.md")
        with open(p, "w", encoding="utf-8") as f:
            f.write(markdown(doc))
        ecrits["md"] = p
    if "csv" in formats:
        p = os.path.join(dossier, "resultats.csv")
        with open(p, "w", encoding="utf-8") as f:
            f.write(csv_texte(doc))
        ecrits["csv"] = p
    journal = doc.get("journal") or []
    if journal:
        p = os.path.join(dossier, "journal.jsonl")
        with open(p, "w", encoding="utf-8") as f:
            for rec in journal:
                f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        ecrits["journal"] = p
    return ecrits


def compact(doc: dict) -> str:
    """Resume court pour la sortie standard."""
    L = ["[%s] %s -- %s" % (NOM_BRIQUE, doc.get("module"), doc.get("cible")),
         "etat: %s (%s)" % (doc.get("etat"), etats.libelle(doc.get("etat"))),
         "essais Tor: %s | identite retenue: %s" % (len(doc.get("essais_tor") or []),
                                                   doc.get("identite_retenue") or "—")]
    p = doc.get("profil")
    if isinstance(p, dict) and p:
        L.append("profil: @%s | %s abonnes | %s publications | %s" % (
            p.get("pseudo"), p.get("abonnes"), p.get("publications"), p.get("nom_affiche")))
    pub = doc.get("publication")
    if isinstance(pub, dict) and pub:
        L.append("publication: %s par @%s | %s likes | %s commentaires" % (
            pub.get("shortcode"), (pub.get("auteur") or {}).get("pseudo"),
            pub.get("likes"), pub.get("commentaires")))
    if doc.get("medias"):
        L.append("contenus: %d" % len(doc["medias"]))
    if doc.get("variantes"):
        L.append("variantes: %d essayees | %d confirmees" % (
            len(doc["variantes"]),
            sum(1 for v in doc["variantes"] if v.get("etat") == "confirme")))
    if isinstance(doc.get("resultats"), list):
        L.append("resultats moteur: %d" % len(doc["resultats"]))
    if doc.get("pseudos_moteur"):
        L.append("pseudos cites par le moteur: %s" % ", ".join(
            c.get("pseudo", "") for c in doc["pseudos_moteur"][:8]))
    if doc.get("preuves"):
        L.append("medias telecharges: %d" % sum(1 for x in doc["preuves"]
                                                if not x.get("erreur")))
    for a in (doc.get("avertissements") or [])[:3]:
        L.append("avertissement: %s" % a)
    L.append("sorties: %s" % ", ".join(sorted(doc.get("fichiers") or {})))
    return "\n".join(L)


