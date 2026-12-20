# instagram-pro — collecte publique Instagram sous Tor

Brique **autonome** en Python 3 (bibliothèque standard uniquement, aucun paquet à
installer), pensée pour lire des données **publiques** Instagram à travers un
proxy SOCKS5 local (Tor), sans compte ni cookie, et pour produire des rapports
**honnêtes** : chaque résultat porte un état normalisé, un échec technique n'est
jamais une absence de résultat.

Version 1.0.0 — décembre 2026. Licence MIT.

## Ce que ça fait

Deux voies publiques seulement :

| Voie | Ce qu'elle donne |
|---|---|
| `https://www.instagram.com/embed/` (page publique d'intégration) | **profil** : pseudo, nom, abonnés, publications, vérification, pronoms, lien, photo et les 6 derniers contenus (shortcode, date, type, likes, commentaires, vues, légende, média) ; **publication** unitaire : légende complète, auteur, compteurs, vues, média |
| `https://html.duckduckgo.com/html/` (moteur DuckDuckGo HTML) | découverte d'URL publiques : résultats, liens filtrés sur `instagram.com`, pseudos cités |

Aucune API privée, aucune connexion, aucun mot de passe, aucun faux compte.

## Ce qui distingue cette brique

- **Garde d'anonymat fail-closed** : toutes les requêtes sortent par le proxy
  SOCKS5 local, avec résolution distante (SOCKS5h, ATYP=3). `enable_guard()` fait
  lever `BlockedByPolicy` à tout `connect()` hors du proxy. Sans Tor vérifié
  (`check.torproject.org` → `IsTor=true`), **aucun module réseau ne s'exécute**
  (code retour 2).
- **Le mur de connexion est aléatoire** : mesuré à environ 10 à 15 % des sorties
  Tor qui servent réellement le contexte. La brique essaie donc plusieurs sorties
  Tor successives (une identité SOCKS5 = un circuit distinct, `IsolateSOCKSAuth`),
  `--max-sorties 24` par défaut, et s'arrête dès que la sortie est exploitable.
- **États normalisés** : `confirme`, `aucun_resultat`, `inaccessible`, `vide`,
  `non_consulte` (taxonomie complète de 15 états affichée par `etats`). Un mur de
  connexion ou un délai n'est **jamais** un `aucun_resultat`, et un
  `aucun_resultat` n'est **jamais** l'inexistence.
- **Traçabilité** : chaque essai Tor (rang, identité, classe, code, octets, ms)
  est enregistré dans `essais_tor`, chaque requête dans `journal.jsonl`.
- **Preuves par empreinte** : les médias téléchargés sont nommés par leur
  **SHA-256** — l'URL `scontent`/`cdninstagram` peut expirer, l'empreinte reste.
- **Deux formats de sortie** : `--compact` (une dizaine de lignes pour un agent),
  ou les fichiers `donnees.json`, `rapport.md`, `resultats.csv`, `journal.jsonl`
  dans `--out`.

## Installation

Prérequis : Python ≥ 3.10 (développé et testé sur 3.13/3.14) et un proxy SOCKS5
joignable — une instance Tor locale par défaut sur `127.0.0.1:9052`,
configurable par la variable d'environnement `SOCIAL_SOCKS` au format `hôte:port`
(par exemple `SOCIAL_SOCKS=127.0.0.1:9050` pour un Tor standard).

```bash
git clone https://github.com/dominiquebah/instagram-pro.git
cd instagram-pro
python3 scripts/instagram-pro.py verifier
```

`verifier` est l'auto-test **hors réseau** (50 contrôles : décodage du
`contextJSON` de l'embed, parsing du moteur, états, rendus). Code retour 0 =
conforme.

## Commandes

```bash
python3 scripts/instagram-pro.py verifier
python3 scripts/instagram-pro.py etats
python3 scripts/instagram-pro.py profil <pseudo|url> --finalite "..." [--avec-medias] [--compact]
python3 scripts/instagram-pro.py publication <shortcode|url> --finalite "..." [--avec-medias]
python3 scripts/instagram-pro.py recherche "<requete>" --finalite "..." [--compact]
python3 scripts/instagram-pro.py liens "<mots-cles>" --finalite "..." [--compact]
python3 scripts/instagram-pro.py pseudo <pseudo> --finalite "..." [--sans-variantes]
python3 scripts/instagram-pro.py bilan <dossier>
```

- `etats` : taxonomie des 15 états normalisés (à lire avant d'interpréter).
- `profil` : `/embed/` du profil → identité, compteurs, 6 derniers contenus ;
  `--max-contenus N` limite, `--avec-medias` télécharge la photo de profil et
  les vignettes (`--max-fichiers`, défaut 6).
- `publication` : `/p/<shortcode>/embed/` → légende complète, auteur,
  compteurs, vues, image/vidéo.
- `recherche` / `liens` : résultats DuckDuckGo HTML ; `liens` filtre sur
  `instagram.com`, type chaque URL (profil / publication / page) et liste les
  pseudos cités.
- `pseudo` : essaie le pseudo et ses variantes usuelles (`pseudo`, `pseudo1`,
  `pseudo.officiel`…) sur l'embed, puis interroge le moteur.
- `bilan <dossier>` : relit un `donnees.json` sans aucune requête.

Options communes : `--finalite` (obligatoire), `--mandat`, `--out DIR`,
`--format md,csv`, `--max-sorties N` (24), `--delai S` (1.5), `--timeout S` (25),
`--identite` (préfixe d'identité SOCKS5, `ig`), `--cookies FICHIER` (opt-in
explicite, compte de collecte déclaré), `--json`, `--compact`.

Codes retour : **0** rapport produit, **2** sortie Tor non vérifiée, **3** cadre
(`--finalite` manquante), **4** cible invalide, **5** échec réseau fatal.

Exemples :

```bash
python3 scripts/instagram-pro.py profil exemple_compte --finalite "audit de presence publique" --compact
python3 scripts/instagram-pro.py publication https://www.instagram.com/p/ABCdef123/ --finalite "verification d'une publication publique"
python3 scripts/instagram-pro.py liens "exemple association" --finalite "cartographie de presence publique" --compact
python3 scripts/instagram-pro.py pseudo exemplecompte --finalite "recherche de compte public" --compact
```

## Lecture des résultats

| État | Sens |
|---|---|
| `confirme` | élément constaté directement dans le `contextJSON` de l'embed |
| `aucun_resultat` | embed servi mais **sans contenu** (compte privé, vide, supprimé) — **jamais l'inexistence** |
| `inaccessible` | mur de connexion sur toutes les sorties Tor essayées, proxy, délai |
| `vide` | réponse techniquement valide mais sans contexte exploitable |
| `non_consulte` | voie non tentée (par exemple `medias` sans `--avec-medias`) |

Ne jamais écrire « n'existe pas » : écrire « aucun résultat à la date X ». Un
`inaccessible` se rejoue plus tard avec un `--max-sorties` plus grand.

## Cadre d'usage

- **Uniquement des données publiques** : pages publiques, profils publics,
  publications publiques, résultats de moteur.
- **Finalité obligatoire** : chaque exécution réseau exige `--finalite "..."`,
  enregistrée dans le rapport et dans `donnees.json` ; `--mandat "..."` quand une
  autorisation existe (client, ayant droit).
- **Aucun contournement** : pas de connexion, pas de mot de passe, pas de
  scraping d'API privée, pas de faux compte. Le mur de connexion n'est jamais
  forcé : on change seulement de sortie Tor, puis on conclut `inaccessible`.
- **Interdit** : doxing, harcèlement, données de personnes privées sans mandat,
  données de mineurs, accès à un espace privé, messages privés.
- `--cookies` (fichier Netscape, opt-in explicite) est réservé à un **compte de
  collecte déclaré** ; par défaut la brique travaille en mode anonyme, sans
  compte ni cookie.
- L'agent **ne substitue pas** un `curl` ou un autre outil à la brique : cela
  sortirait du tunnel Tor et du cadre.
- L'utilisateur reste responsable de l'usage qu'il fait des résultats et du
  respect du droit applicable (RGPD et équivalents, conditions d'utilisation du
  site interrogé).

## Utilisation comme skill d'agent

Le fichier `SKILL.md` suit la convention **Agent Skills** (frontmatter YAML
`name` + `description`, consignes en Markdown) : le dossier peut être déposé tel
quel dans le répertoire de skills d'un runtime d'agent qui lit ce format — par
exemple **ARTEX**, qui charge chaque skill depuis `<skills>/<nom>/SKILL.md` et
expose ses scripts à l'agent.

Ce qu'un runtime doit fournir :

| Exigence | Détail |
|---|---|
| Python 3 | ≥ 3.10, bibliothèque standard seule (aucun `pip install`) |
| Réseau | un proxy SOCKS5 local joignable (Tor) ; `SOCIAL_SOCKS=hôte:port` pour changer de port |
| Droits | aucun : ni root, ni port privilégié, ni écriture hors du dossier `--out` |
| Écriture | un dossier inscriptible pour `--out` (par défaut : dossier courant) |

Dans `SKILL.md`, `${SKILL_DIR}` désigne la racine du dossier du pack (celui qui
contient `SKILL.md` et `scripts/`). L'agent appelle simplement :

```bash
python3 ${SKILL_DIR}/scripts/instagram-pro.py verifier
```

puis suit les consignes du fichier : `--finalite` obligatoire, `--compact` pour
la sortie lue par le modèle, états normalisés à lire avant d'interpréter, aucun
`curl` en remplacement (cela sortirait du tunnel Tor).

Limite à connaître : un runtime **hébergé** qui n'offre pas de proxy SOCKS5 local
joignable ne peut pas exécuter les modules réseau — la brique échoue alors
proprement (fail-closed, code retour 2) au lieu de fuiter en direct.

## Structure du dépôt

```
SKILL.md                          consignes d'utilisation (cadre, états, économie de jetons)
scripts/instagram-pro.py          CLI (verifier, etats, profil, publication, recherche, liens, pseudo, bilan)
scripts/selftest.py               50 contrôles hors réseau (fixtures, rendus, états)
scripts/iglib/__init__.py         VERSION
scripts/iglib/reseau.py           SOCKS5h, TLS, HTTP/1.1, garde loopback, journal, vérification Tor
scripts/iglib/embed.py            URL embed, normalisation pseudo/shortcode, contextJSON
scripts/iglib/recherche.py        moteur DuckDuckGo HTML (URL réelles, filtrage instagram.com)
scripts/iglib/collecte.py         multi-sorties Tor, profil, publication, recherche, liens, pseudo
scripts/iglib/etats.py            taxonomie des états normalisés
scripts/iglib/rapport.py          rendus md, csv, json, compact, bilan
```

## Tests

```bash
python3 scripts/instagram-pro.py verifier    # 50 contrôles hors réseau
```

Attendu : `50 controles, 0 echecs`.

## Limites connues

- **`aucun_resultat` n'est jamais l'inexistence** : l'embed a été servi mais sans
  contenu (compte privé, vide, supprimé). Écrire « aucun résultat à la date X ».
- **`inaccessible` n'est pas une absence** : mur de connexion sur toutes les
  sorties Tor essayées, proxy, délai. À rejouer avec `--max-sorties` plus grand
  ou plus tard.
- Le contenu rendu par l'embed est **limité aux 6 derniers contenus** et les
  compteurs peuvent être arrondis par Instagram (`1,2 k`).
- Les URL `scontent`/`cdninstagram` peuvent expirer : l'empreinte SHA-256 du
  média téléchargé fait foi, pas l'URL.
- `/embed/captioned/` a été mesuré inutilisable (mur de connexion sur tous les
  essais) : la brique ne l'utilise pas.
- Le journal réseau est une trace applicative ; la preuve d'absence de fuite
  directe reste côté système (connexions sortantes observées hors du tunnel).

## Licence

MIT — voir `LICENSE`.

---

## À propos de l'auteur

**Dominique BAH** — technicien polyvalent informatique & électricité, Bourg-en-Bresse (Ain, France).
Systèmes, réseaux, maintenance, cybersécurité et installations électriques : comprendre le besoin, chercher la cause réelle, livrer une solution durable et vérifiable.

- Site : <https://dominiquebah.fr>
- Courriel : dominiquebah@orange.fr
- Profil et autres dépôts : [github.com/dominiquebah](https://github.com/dominiquebah) — [osint-anon](https://github.com/dominiquebah/osint-anon) · [facebook-pro](https://github.com/dominiquebah/facebook-pro) · [scraping-pro](https://github.com/dominiquebah/scraping-pro)
