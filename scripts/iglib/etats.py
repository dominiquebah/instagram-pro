"""etats — taxonomie normalisee des etats (celle du pack osint-anon).

Copie autonome : cette brique n'importe rien d'une autre brique.

REGLE CARDINALE : `aucun_resultat` n'est JAMAIS l'inexistence. Sur Instagram,
elle est encore plus faible qu'ailleurs : l'embed peut ne rien rendre parce que
le compte est prive, renomme, supprime, ou parce que la sortie Tor est tombee
sur le mur de connexion. Un `inaccessible` (mur) n'est pas un `aucun_resultat`.
"""
from __future__ import annotations

# code -> (libelle, famille, definition)
ETATS = {
    "confirme": ("Confirmé", "etabli",
                 "élément constaté directement à la source (embed ou balise og:*)"),
    "corrobore": ("Corroboré", "etabli",
                  "élément confirmé par deux sources indépendantes (ex. embed + moteur)"),
    "probable": ("Probable", "indice",
                 "plusieurs éléments concordants, sans preuve primaire directe"),
    "possible": ("Possible", "indice",
                 "indice unique ou indirect, insuffisant pour conclure"),
    "contradictoire": ("Contradictoire", "contradiction",
                       "deux sources se contredisent sur le même point"),
    "non_attribuable": ("Non attribuable", "indice",
                        "l'élément existe mais son rattachement à la cible n'est pas démontré"),
    "aucun_resultat": ("Aucun résultat", "negatif",
                       "source interrogée, réponse négative datée — n'implique pas l'inexistence"),
    "non_consulte": ("Non consulté", "non_fait",
                     "voie hors périmètre ou non tentée (jamais comptée comme absence)"),
    "inaccessible": ("Inaccessible", "bloque",
                     "mur de connexion, proxy, délai dépassé, réseau, TLS, 5xx"),
    "acces_refuse": ("Accès refusé", "bloque",
                     "requête explicitement rejetée (401, 403, 451)"),
    "limite_debit": ("Limite de débit", "bloque",
                     "quota ou cadence imposés par la source (429)"),
    "vide": ("Réponse vide", "bloque",
             "réponse techniquement valide (HTTP 200) mais sans contenu exploitable"),
    "erreur_technique": ("Erreur technique", "technique",
                         "réponse illisible, tronquée ou non parsable"),
    "obsolete": ("Obsolète", "perime", "information datée, probablement dépassée depuis"),
    "indetermine": ("Indéterminé", "indetermine",
                    "conclusion impossible en l'état, cause non classable"),
}

FAMILLES = {
    "etabli": "Établi", "indice": "Indice", "contradiction": "Contradiction",
    "negatif": "Sans résultat", "non_fait": "Non recherché",
    "bloque": "Bloqué (Tor ou source)", "technique": "Échec technique",
    "perime": "Obsolète", "indetermine": "Indéterminé",
}
FAMILLES_ECHEC = ("bloque", "technique", "indetermine")
FAMILLES_ETABLI = ("etabli",)


def libelle(code: str) -> str:
    return ETATS.get(code, ETATS["indetermine"])[0]


def famille(code: str) -> str:
    return ETATS.get(code, ETATS["indetermine"])[1]


def est_echec(code: str) -> bool:
    return famille(code) in FAMILLES_ECHEC


def est_etabli(code: str) -> bool:
    return famille(code) in FAMILLES_ETABLI


def resumer(etats_blocs: list[dict]) -> dict:
    """Compteurs par etat et par famille a partir des blocs `etats` d'un document."""
    par_etat: dict[str, int] = {}
    par_famille: dict[str, int] = {}
    for bloc in etats_blocs or []:
        for code in (bloc or {}).values():
            if not code:
                continue
            par_etat[code] = par_etat.get(code, 0) + 1
            fam = famille(code)
            par_famille[fam] = par_famille.get(fam, 0) + 1
    total = sum(par_etat.values())
    echecs = sum(v for k, v in par_etat.items() if est_echec(k))
    return {
        "total": total,
        "par_etat": dict(sorted(par_etat.items(), key=lambda kv: (-kv[1], kv[0]))),
        "par_famille": dict(sorted(par_famille.items(), key=lambda kv: (-kv[1], kv[0]))),
        "etablis": sum(v for k, v in par_etat.items() if est_etabli(k)),
        "echecs": echecs,
        "negatifs": par_etat.get("aucun_resultat", 0),
        "part_echecs": round(echecs / total, 3) if total else 0.0,
    }
