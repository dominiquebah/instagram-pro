---
name: instagram-pro
description: "Collecte de donnees PUBLIQUES Instagram via Tor (brique autonome, sans compte et sans cookie) : profil public (identite, compteurs, 6 derniers contenus), publication unitaire (legende complete, auteur, likes, commentaires, vues, media), decouverte d'URL par moteur DuckDuckGo HTML, recherche de compte par variantes de pseudo. Source unique : la page publique d'integration Instagram (/embed/) ; le mur de connexion est aleatoire selon la sortie Tor, donc plusieurs sorties sont essayees jusqu'a --max-sorties. Etats normalises (confirme, aucun_resultat, inaccessible, vide) : aucun_resultat n'est jamais l'inexistence, inaccessible n'est pas une absence. Toutes les requetes sortent par le SOCKS5 local 127.0.0.1:9052, fail-closed sans Tor verifie. A invoquer pour toute collecte Instagram publique licite."
---

# Instagram public via Tor (`instagram-pro`, v1.0.0)

Brique **autonome** (Python 3, bibliotheque standard uniquement, aucun paquet pip,
aucun import d'une autre brique). Deux voies publiques seulement :

- la **page publique d'integration** Instagram (`/embed/`) : seule source de
  contenu (identite, compteurs, contenus, medias) ;
- le **moteur DuckDuckGo** (version HTML) : decouverte d'URL publiques
  (`recherche`, `liens`).

Toutes les requetes sortent par le proxy SOCKS5 local **127.0.0.1:9052** (Tor
local ; `SOCIAL_SOCKS=hote:port` pour un autre port), resolution distante (socks5h). **Fail-closed** : sans sortie Tor
verifiee (`check.torproject.org` -> `IsTor=true`), aucun module reseau ne
s'execute (code retour 2).

## Cadre d'usage (obligatoire)

- **Uniquement des donnees publiques** : pages publiques, profils publics,
  publications publiques, resultats de moteur.
- **Finalite obligatoire** : chaque execution reseau exige `--finalite "..."`,
  enregistree dans le rapport et dans `donnees.json`. `--mandat "..."` quand une
  autorisation existe (client, ayant droit).
- **Aucun contournement** : pas de connexion, pas de mot de passe, pas de
  scraping d'API privee, pas de faux compte. Le mur de connexion n'est jamais
  force : on change seulement de sortie Tor, puis on conclut `inaccessible`.
- **Interdit** : doxing, harcelement, donnees de personnes privees sans mandat,
  donnees de mineurs, acces a un espace prive, messages prives.
- `--cookies` (fichier Netscape, opt-in explicite) est reserve a un **compte de
  collecte declare** ; par defaut la brique travaille en mode anonyme, sans
  compte ni cookie.
- L'agent **ne substitue pas** un `curl` ou un autre outil a la brique : cela
  sortirait du tunnel Tor et du cadre.

## Economie de jetons — regles de l'agent

1. **Script pour la collecte, agent pour decider.** Une commande = un objectif.
2. **Utiliser `--compact`** pour la sortie lue par le modele (une dizaine de
   lignes : etat, essais Tor, compteurs). Les fichiers `rapport.md`,
   `resultats.csv`, `donnees.json`, `journal.jsonl` sont ecrits dans `--out`
   pour l'humain.
3. Ne pas demander `--json` (sortie volumineuse) sauf besoin machine precis.
4. Ne pas relancer `bilan` sur un dossier qui vient d'etre produit : le rapport
   contient deja tout.
5. Le mur de connexion etant aleatoire, un `inaccessible` se **rejoue plus tard**
   avec `--max-sorties` plus grand plutot que d'etre interprete comme une absence.

## Commandes

```
python3 ${SKILL_DIR}/scripts/instagram-pro.py verifier
python3 ${SKILL_DIR}/scripts/instagram-pro.py etats
python3 ${SKILL_DIR}/scripts/instagram-pro.py profil <pseudo|url> --finalite "..." [--avec-medias] [--compact]
python3 ${SKILL_DIR}/scripts/instagram-pro.py publication <shortcode|url> --finalite "..." [--avec-medias]
python3 ${SKILL_DIR}/scripts/instagram-pro.py recherche "<requete>" --finalite "..." [--compact]
python3 ${SKILL_DIR}/scripts/instagram-pro.py liens "<mots-cles>" --finalite "..." [--compact]
python3 ${SKILL_DIR}/scripts/instagram-pro.py pseudo <pseudo> --finalite "..." [--sans-variantes]
python3 ${SKILL_DIR}/scripts/instagram-pro.py bilan <dossier>
```

- `verifier` : auto-test local (parsing embed, moteur, etats, rendus), **sans
  reseau**. Code retour 0 = conforme.
- `etats` : taxonomie des 15 etats normalises (a lire avant d'interpreter).
- `profil` : `/embed/` du profil -> `profil` (pseudo, nom, abonnes, publications,
  verifie, pronoms, lien, photo) et `medias` (6 derniers contenus : shortcode,
  date, type, likes, commentaires, vues, legende, URL image/video).
  `--max-contenus N` limite, `--avec-medias` telecharge photo de profil et
  vignettes (`--max-fichiers`, defaut 6).
- `publication` : `/p/<shortcode>/embed/` -> legende complete, auteur, compteurs,
  vues, image/video, `copyright_bloque`.
- `recherche` : resultats DuckDuckGo HTML (titre, URL reelle, extrait).
- `liens` : meme recherche, filtree sur `instagram.com`, avec typage des URL
  (profil / publication / page) et liste des pseudos cites.
- `pseudo` : essaie le pseudo et ses variantes usuelles (`pseudo`, `pseudo1`,
  `pseudo.officiel`...) sur l'embed, puis interroge le moteur. `--sans-variantes`
  n'essaie que le pseudo tel quel ; `--max-sorties-variante` (defaut 8) borne les
  essais par variante.
- `bilan <dossier>` : relit un `donnees.json` (etats, bilan Tor, compact) sans
  aucune requete.

Options communes : `--finalite` (obligatoire), `--mandat`, `--out DIR`,
`--format md,csv` (json et journal toujours ecrits), `--max-sorties N`
(defaut 24), `--delai S` (defaut 1.5), `--timeout S` (defaut 25), `--identite`
(prefixe d'identite SOCKS5, defaut `ig`), `--cookies FICHIER`, `--json`,
`--compact`.

Codes retour : **0** rapport produit, **2** sortie Tor non verifiee, **3** cadre
(`--finalite` manquante), **4** cible invalide, **5** echec reseau fatal.

## Lecture des resultats

| Etat | Sens ici |
|---|---|
| `confirme` | element constate directement dans le `contextJSON` de l'embed |
| `aucun_resultat` | embed servi mais **sans contenu** (compte prive, vide, supprime) — **jamais l'inexistence** |
| `inaccessible` | mur de connexion sur toutes les sorties Tor essayees, proxy, delai |
| `vide` | reponse techniquement valide mais sans contexte exploitable |
| `non_consulte` | voie non tentee (ex. `medias` sans `--avec-medias`) |

- **Le mur de connexion est aleatoire** : 10 a 15 % des sorties Tor servent le
  contexte (mesure du 20/12/2026). `inaccessible` signifie « pas de chance sur
  les N sorties », pas « compte absent ».
- Ne jamais ecrire « n'existe pas » : ecrire « aucun resultat a la date X ».
- Chaque essai Tor est trace dans `essais_tor` (identite, classe, code, octets,
  ms) et chaque requete dans `journal.jsonl`.
- Les medias telecharges portent leur empreinte **SHA-256** (nom de fichier =
  SHA-256) dans `preuves`.

## Exemples

```
python3 ${SKILL_DIR}/scripts/instagram-pro.py profil exemple_compte --finalite "audit de presence publique" --compact
python3 ${SKILL_DIR}/scripts/instagram-pro.py publication https://www.instagram.com/p/ABCdef123/ --finalite "verification d'une publication publique" --avec-medias
python3 ${SKILL_DIR}/scripts/instagram-pro.py liens "exemple association" --finalite "cartographie de presence publique" --compact
python3 ${SKILL_DIR}/scripts/instagram-pro.py pseudo exemplecompte --finalite "recherche de compte public" --compact
python3 ${SKILL_DIR}/scripts/instagram-pro.py bilan instagram-profil-exemple_compte-20261220T153000Z
```

## Structure du document produit (`donnees.json`)

- `brique`, `version`, `module`, `cible`, `finalite`, `mandat`, `horodatage`,
  `url_source`, `mode` (anonyme / compte), `etat`, `etats`.
- `essais_tor[]` : un enregistrement par sortie Tor (rang, identite, classe,
  code, octets, ms) ; `identite_retenue`, `journal[]`.
- `profil`, `medias[]`, `publication`, `variantes[]`, `resultats[]`,
  `instagram[]`, `pseudos`, `pseudos_moteur[]`, `recherche`.
- `preuves[]` : medias telecharges (cle, fichier, octets, sha256, type).
- `avertissements[]`, `fichiers` (chemins des rendus).

## Maintenance

- CLI : `${SKILL_DIR}/scripts/instagram-pro.py` ; auto-test :
  `${SKILL_DIR}/scripts/selftest.py` (appele par `verifier`).
- Coeur : `iglib/embed.py` (embed, normalisation des cibles, `contextJSON`),
  `iglib/collecte.py` (multi-sorties Tor, profils, publications, variantes),
  `iglib/recherche.py` (DuckDuckGo HTML), `iglib/reseau.py` (SOCKS5h, garde
  loopback, journal), `iglib/etats.py` (taxonomie), `iglib/rapport.py` (rendus).
- Apres modification : `python3 -m py_compile` puis
  `python3 instagram-pro.py verifier`.
- Le module `rapport.py` ecrit toujours `donnees.json` ; `md`/`csv` selon
  `--format` ; `journal.jsonl` s'il y a eu des requetes.
- Pieges mesures : `/embed/captioned/` est inutilisable (mur 10/10) ; les URL
  `scontent` peuvent expirer (l'URL n'est pas perenne, l'empreinte SHA-256 fait
  foi) ; ne jamais confondre `inaccessible` et `aucun_resultat`.
