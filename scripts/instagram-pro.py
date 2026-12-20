#!/usr/bin/env python3
"""instagram-pro — brique autonome : donnees publiques Instagram via Tor.

Aucun compte, aucun cookie par defaut, aucun contournement. Deux voies publiques
seulement :

  * la page publique d'integration Instagram (`/embed/`) : profil (identite,
    compteurs, derniers contenus) et publication (legende complete, auteur,
    compteurs, media) ;
  * le moteur DuckDuckGo (version HTML) pour decouvrir des URL publiques.

Toutes les requetes sortent par le proxy SOCKS5 local (Tor local,
127.0.0.1:9052) ; aucun nom n'est resolu localement. Fail-closed : sans sortie
Tor verifiee (`check.torproject.org`, `IsTor=true`), aucun module reseau ne
s'execute.

Usage :
  instagram-pro.py verifier
  instagram-pro.py etats
  instagram-pro.py profil <pseudo|url>      --finalite "..." [--avec-medias]
  instagram-pro.py publication <shortcode|url> --finalite "..." [--avec-medias]
  instagram-pro.py recherche "<requete>"    --finalite "..."
  instagram-pro.py liens "<mots-cles>"      --finalite "..."
  instagram-pro.py pseudo <pseudo>          --finalite "..."
  instagram-pro.py bilan <dossier>

Options communes : --finalite (obligatoire), --mandat, --out DIR,
--format md,csv, --max-sorties N, --delai S, --timeout S, --cookies FICHIER,
--json, --compact.

Codes retour : 0 rapport produit, 2 sortie Tor non verifiee, 3 cadre
(--finalite manquante), 4 cible invalide, 5 echec reseau fatal.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from iglib import VERSION, collecte, embed, etats, rapport, reseau  # noqa: E402

CODES = {"ok": 0, "tor": 2, "cadre": 3, "cible": 4, "reseau": 5}
FORMATS_DEFAUT = ("md", "csv")
PREFIXE = "[instagram-pro]"


def _erreur(msg: str) -> None:
    print("%s ERREUR: %s" % (PREFIXE, msg), file=sys.stderr)


def _slug(txt: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", txt or "").strip("_")[:40] or "cible"


def _formats(args) -> tuple:
    brut = getattr(args, "format", None) or ",".join(FORMATS_DEFAUT)
    return tuple(x.strip().lower() for x in re.split(r"[,\s]+", brut) if x.strip())


def preparer(args):
    """Garde loopback + cadre (--finalite) + sortie Tor verifiee (fail-closed)."""
    reseau.enable_guard()
    if not (getattr(args, "finalite", "") or "").strip():
        _erreur("--finalite \"...\" est obligatoire (but declare de la collecte)")
        raise SystemExit(CODES["cadre"])
    chemin = getattr(args, "cookies", None)
    if chemin:
        if not os.path.isfile(chemin):
            _erreur("fichier de cookies introuvable: %s" % chemin)
            raise SystemExit(CODES["cible"])
        args._cookies = reseau.charger_cookies(chemin)
        if not args._cookies:
            _erreur("aucun cookie exploitable dans %s" % chemin)
            raise SystemExit(CODES["cible"])
    else:
        args._cookies = []
    etat = reseau.verifier_tor()
    if not etat.get("tor"):
        _erreur("sortie Tor NON verifiee (IsTor=%r, %s) — arret fail-closed"
                % (etat.get("tor"), etat.get("erreur") or etat.get("ip")))
        raise SystemExit(CODES["tor"])
    return etat


def _cible_valide(module: str, brut: str) -> str:
    brut = (brut or "").strip()
    if module == "publication":
        try:
            code = embed.extraire_shortcode(brut)
        except ValueError as e:
            _erreur("%s" % e)
            raise SystemExit(CODES["cible"])
        if not code:
            _erreur("cible invalide (shortcode ou URL de publication attendu): %r" % brut[:80])
            raise SystemExit(CODES["cible"])
        return code
    if module in ("profil", "pseudo"):
        try:
            pseudo = embed.normaliser_pseudo(brut)
        except ValueError as e:
            _erreur("%s" % e)
            raise SystemExit(CODES["cible"])
        if not pseudo:
            _erreur("cible invalide (pseudo ou URL de profil attendu): %r" % brut[:80])
            raise SystemExit(CODES["cible"])
        return pseudo
    if not brut:
        _erreur("cible vide")
        raise SystemExit(CODES["cible"])
    return brut


def _ecrire(doc: dict, args) -> int:
    stamp = re.sub(r"[^0-9TZ]", "", doc.get("horodatage") or "") or "sansdate"
    out = getattr(args, "out", None) or ("instagram-%s-%s-%s" % (
        doc.get("module"), _slug(doc.get("cible")), stamp))
    faits = rapport.ecrire(doc, out, _formats(args))
    doc["fichiers"] = faits
    # le document final garde la trace des fichiers ecrits
    with open(faits["json"], "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2, default=str)
    if getattr(args, "json", False):
        print(json.dumps(doc, ensure_ascii=False, indent=2, default=str))
    elif getattr(args, "compact", False):
        print(rapport.compact(doc))
    else:
        print(rapport.markdown(doc))
    print("\n[dossier: %s — fichiers: %s]" % (out, ", ".join(sorted(faits))))
    return CODES["ok"]


def _reseau(args, module: str, cible: str, collecte_fn) -> int:
    preparer(args)
    # le dossier de sortie est fixe AVANT la collecte : les medias y sont ecrits
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    out = getattr(args, "out", None) or ("instagram-%s-%s-%s" % (
        module, _slug(cible), stamp))
    os.makedirs(out, exist_ok=True)
    args.out = out
    try:
        doc = collecte_fn(args, out)
    except (reseau.ProxyError, OSError) as e:
        _erreur("echec reseau: %s: %s" % (type(e).__name__, str(e)[:160]))
        return CODES["reseau"]
    return _ecrire(doc, args)


# ------------------------------------------------------------------- commandes
def cmd_profil(args):
    cible = _cible_valide("profil", args.cible)
    args.cible = cible
    return _reseau(args, "profil", cible,
                   lambda a, c: collecte.collecter_profil(a, c))


def cmd_publication(args):
    cible = _cible_valide("publication", args.cible)
    args.cible = cible
    return _reseau(args, "publication", cible,
                   lambda a, c: collecte.collecter_publication(a, c))


def cmd_recherche(args):
    requete = (args.requete or args.cible or "").strip()
    if not requete:
        _erreur("requete vide")
        raise SystemExit(CODES["cible"])
    args.cible = requete
    args.requete = requete

    def collecte_fn(a, c):
        rech = collecte.collecter_recherche(a, c)
        d = collecte.base_document(a, "recherche", c, rech["url"])
        d["essais_tor"] = rech["essais"]
        d["journal"] = rech["journal"]
        d["identite_retenue"] = rech["identite_retenue"]
        d["resultats"] = rech["resultats"]
        d["etat"] = "confirme" if rech["resultats"] else (
            "aucun_resultat" if rech["classement"] == "vide" else "inaccessible")
        d["etats"] = {"moteur": d["etat"]}
        if not rech["resultats"]:
            d["avertissements"].append(
                "Aucun resultat rendu par le moteur : ni preuve d'existence, "
                "ni preuve d'absence (resultats variables selon la sortie Tor).")
        return d

    return _reseau(args, "recherche", requete, collecte_fn)


def cmd_liens(args):
    brut = (args.requete or args.cible or "").strip()
    if not brut:
        _erreur("mots-cles vides")
        raise SystemExit(CODES["cible"])
    args.cible = brut
    return _reseau(args, "liens", brut,
                   lambda a, c: collecte.collecter_liens(a, c))


def cmd_pseudo(args):
    cible = _cible_valide("pseudo", args.cible)
    args.cible = cible
    return _reseau(args, "pseudo", cible,
                   lambda a, c: collecte.collecter_pseudo(a, c))


def cmd_etats(args):
    print("# Etats normalises de la brique %s %s" % (rapport.NOM_BRIQUE, VERSION))
    print("")
    print("| Code | Libelle | Famille | Signification |")
    print("|---|---|---|---|")
    for code, (lib, fam, defn) in etats.ETATS.items():
        print("| `%s` | %s | %s | %s |" % (code, lib, etats.FAMILLES.get(fam, fam), defn))
    print("")
    print("Regle : `aucun_resultat` n'est jamais l'inexistence ; `inaccessible` (mur de")
    print("connexion, proxy, delai) n'est pas une absence.")
    return CODES["ok"]


def cmd_verifier(args):
    import selftest
    return selftest.run()


def cmd_bilan(args):
    chemin = args.dossier
    if not chemin.endswith(".json"):
        chemin = os.path.join(chemin, "donnees.json")
    if not os.path.isfile(chemin):
        _erreur("donnees.json introuvable: %s" % chemin)
        return 1
    try:
        with open(chemin, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        _erreur("donnees.json illisible: %s" % e)
        return 1
    ev = etats.resumer([doc.get("etats") or {}])
    print("# Bilan — %s %s — %s" % (doc.get("module"), doc.get("cible"),
                                    doc.get("horodatage")))
    print("")
    print("Etat global : %s (`%s`)" % (etats.libelle(doc.get("etat")), doc.get("etat")))
    print("Etats : " + ", ".join("%s %d" % (etats.libelle(k), v)
                                 for k, v in ev["par_etat"].items()))
    essais = doc.get("essais_tor") or []
    classes: dict = {}
    for e in essais:
        classes[e.get("classe") or "?"] = classes.get(e.get("classe") or "?", 0) + 1
    print("Sorties Tor : %d | classes : %s | identite retenue : %s"
          % (len(essais), classes or "—", doc.get("identite_retenue") or "—"))
    print("")
    print(rapport.compact(doc))
    return CODES["ok"]


# ---------------------------------------------------------------------- parser
def build_parser():
    p = argparse.ArgumentParser(
        prog="instagram-pro.py",
        description="Collecte publique Instagram via Tor (brique autonome).")
    p.add_argument("--version", action="version", version="instagram-pro %s" % VERSION)
    sub = p.add_subparsers(dest="commande")

    commun = argparse.ArgumentParser(add_help=False)
    commun.add_argument("--finalite", default="", help="but declare de la collecte (obligatoire)")
    commun.add_argument("--mandat", default="", help="autorisation ou mandat ecrit (optionnel)")
    commun.add_argument("--out", default=None, help="dossier de sortie")
    commun.add_argument("--format", default="md,csv",
                        help="formats de rendu : md,csv (defaut md,csv ; json toujours ecrit)")
    commun.add_argument("--max-sorties", dest="max_sorties", type=int, default=24,
                        help="nombre maximal de sorties Tor essayees (defaut 24)")
    commun.add_argument("--delai", type=float, default=1.5,
                        help="delai moyen entre deux sorties Tor (s, defaut 1.5)")
    commun.add_argument("--timeout", type=float, default=25.0, help="timeout par requete (s)")
    commun.add_argument("--identite", default="ig", help="prefixe d'identite SOCKS5")
    commun.add_argument("--cookies", default=None,
                        help="fichier de cookies Netscape (mode compte de collecte, opt-in)")
    commun.add_argument("--json", action="store_true", help="afficher le JSON complet")
    commun.add_argument("--compact", action="store_true", help="sortie courte (agent)")

    for nom, aide, fn in (("verifier", "auto-test local (sans reseau)", cmd_verifier),
                          ("etats", "taxonomie des etats normalises", cmd_etats)):
        sp = sub.add_parser(nom, help=aide)
        sp.set_defaults(func=fn)

    sp = sub.add_parser("profil", parents=[commun], help="profil public (embed)")
    sp.add_argument("cible")
    sp.add_argument("--max-contenus", dest="max_contenus", type=int, default=0,
                    help="limite de contenus retournes (0 = tous ceux de l'embed)")
    sp.add_argument("--avec-medias", dest="avec_medias", action="store_true",
                    help="telecharger photo de profil et vignettes (empreinte SHA-256)")
    sp.add_argument("--max-fichiers", dest="max_fichiers", type=int, default=6)
    sp.set_defaults(func=cmd_profil)

    sp = sub.add_parser("publication", parents=[commun], help="publication publique (embed)")
    sp.add_argument("cible")
    sp.add_argument("--avec-medias", dest="avec_medias", action="store_true",
                    help="telecharger l'image de la publication")
    sp.set_defaults(func=cmd_publication)

    sp = sub.add_parser("recherche", parents=[commun], help="moteur DuckDuckGo (HTML)")
    sp.add_argument("cible", nargs="?", default=None)
    sp.add_argument("--requete", default=None)
    sp.set_defaults(func=cmd_recherche)

    sp = sub.add_parser("liens", parents=[commun], help="URL Instagram citees par le moteur")
    sp.add_argument("cible", nargs="?", default=None)
    sp.add_argument("--requete", default=None)
    sp.set_defaults(func=cmd_liens)

    sp = sub.add_parser("pseudo", parents=[commun], help="recherche de compte par variantes")
    sp.add_argument("cible")
    sp.add_argument("--sans-variantes", dest="sans_variantes", action="store_true",
                    help="n'essayer que le pseudo tel quel")
    sp.add_argument("--max-sorties-variante", dest="max_sorties_variante", type=int,
                    default=8, help="sorties Tor par variante (defaut 8)")
    sp.set_defaults(func=cmd_pseudo)

    sp = sub.add_parser("bilan", help="bilan d'un rapport (donnees.json d'un dossier)")
    sp.add_argument("dossier")
    sp.set_defaults(func=cmd_bilan)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return CODES["cadre"]
    try:
        return args.func(args)
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 1
    except (reseau.ProxyError, OSError) as e:
        _erreur("proxy/Tor: %s" % e)
        return CODES["reseau"]


if __name__ == "__main__":
    sys.exit(main())

