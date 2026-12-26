# Audit technique — PyDM Ultimate v4.2

| | |
|---|---|
| **Dépôt** | `gaeldrake/pydm_ultimate` |
| **Branche auditée** | `arena/a6b81b88-pydm-ultimate` (base `0be13f1`, 1 commit : « first commit ») |
| **Date** | 2026-12-26 |
| **Périmètre** | 100 % du code versionné : 48 fichiers, 9 119 lignes de Python (7 803 applicatif + 1 316 tests) |
| **Méthode** | lecture intégrale, analyse statique (pyflakes), **suite de tests réellement exécutée (83/83)**, tests d'hypothèses ciblés (import à froid, migration, limites d'historique, raccourcis, assainissement de noms de fichiers) |
| **Modifications apportées** | ce rapport (`AUDIT.md`), un `.gitignore`, puis les correctifs listés au § 0 (branche `arena/a6b81b88-pydm-ultimate`). |

---

## 0. Correctifs appliqués (v4.3) — état après la demande « corrige toutes les erreurs »

Les défauts ci-dessous sont **corrigés dans le code**, pas seulement documentés. Chaque
correction est verrouillée par un test de `tests/test_regressions.py` (18 tests) ; la suite
complète passe de 83 à **101 tests, 10/10 suites**.

| Réf. | Correction apportée | Où |
|---|---|---|
| **B1** | `Pillow` déclaré dans `requirements.txt` **et** chargé paresseusement ; l'extension se génère sans icônes si Pillow manque (message dans la page Extension). Plus aucun crash à l'installation neuve. | `extension/generator.py`, `main.py`, `ui/pages/extension_page.py`, `requirements.txt` |
| **M1** | `history.json` archivé (`history.json.migrated`) après migration **et** quand la base est déjà peuplée : un historique effacé ne revient plus. | `config.py` (`_migrate_from_json`, `_archive_legacy_json`) |
| **M2** | Historique complet via SQL : `search_history` (LIKE + COLLATE NOCASE, index `*_nocase`), `count_history`, `iter_history` (curseur stable), pagination « Afficher plus » (500), total réel affiché, export CSV de **toute** la base. Suppression par `id`. | `config.py`, `managers/download_manager.py`, `ui/pages/history_page.py` |
| **M3** | **Une seule** table de qualités/formats (`constants.VIDEO_QUALITY_CHOICES`, `AUDIO_QUALITY_CHOICES`, `VIDEO_FORMATS`, `AUDIO_FORMATS`) consommée par les 4 pages ; 4K/8K sélectionnables ; `find_duplicate()` compare la hauteur (`quality_height`), donc « 1080p » ≡ « 1080p (Full HD) ». | `constants.py`, pages, `managers/download_manager.py` |
| **M4** | Harnais reproductible : résumé fiable et code de sortie, FFmpeg du venv ajouté au `PATH`, mode « une suite », messages si dépendance manquante, `requirements-dev.txt`, CI GitHub Actions. | `tests/run_all.py`, `requirements-dev.txt`, `.github/workflows/ci.yml` |
| **M5** | Plus de `pip install -U` implicite au démarrage : vérification + message ; installation uniquement avec `PYDM_AUTO_INSTALL=1`. | `main.py` |
| **M6** | `.gitignore`, fin du suivi des 33 `.pyc`, `pyproject.toml` (métadonnées + entrée `pydm-ultimate`), CI. Licence **non** ajoutée : choix juridique laissé à l'auteur (README). | racine |
| m1 | Le futur est retiré **avant** la publication de `COMPLETED` (fin de la course, test intermittent). | `managers/download_manager.py` |
| m2 | Statut `EXTRACTING` libellé « Préparation… ». | `models.py` |
| m3 | « (analyse en cours…) » remplacé par un nom réel en cas d'échec. | `managers/download_manager.py` |
| m4 | Playlist : `save_path` peut être un dossier ; les actions « Ouvrir/Supprimer le fichier » n'apparaissent que pour un vrai fichier. | `ui/widgets.py` |
| m5 | `1-3, 5` accepté (`normalize_playlist_items`), intervalles inversés/`0` refusés. | `services/youtube_utils.py`, `engines/video_engine.py` |
| m6 | Modifier une option YouTube dans les Paramètres recharge la page immédiatement. | `ui/main_window.py`, `ui/pages/youtube_page.py` |
| m7 | Secrets chiffrés **mémoïsés** (plus de re-chiffrement toutes les 2 s) ; avertissement explicite si `cryptography` manque (jamais de clair sur disque). La clé reste à côté des données : c'est de l'obfuscation, documenté comme tel. | `config.py` |
| m8 | Export CSV : cellules neutralisées (préfixe `'`), y compris `=`, `+`, `-`, `@`. | `managers/download_manager.py`, `utils.py` |
| m9 | Voir m7 (cache de jetons, plus de ré-écriture CPU inutile). | `config.py` |
| m11 | Proxy SOCKS : avertissement explicite une fois (au lieu d'un silence). | `engines/http_engine.py` |
| m12 | `clean_filename` supprime les caractères invisibles/bidi (`‮`…) : fin du spoofing d'extension. | `utils.py` |
| m13 | `delete_history(entry_id=…)` supprime **une** ligne. | `config.py` |
| m14 | Filtres SQL par `COLLATE NOCASE` (plus de `UPPER()` non indexable), index dédiés. | `config.py` |
| m15 | `_notified_fail` purgé à la suppression. | `ui/main_window.py` |

**Non traités (assumés, hors « bug »)** : m10 (deux frameworks web : refonte, pas correction),
m16 (`deno` n'est qu'un diagnostic, utilisé indirectement par yt-dlp), m17 (aucun checksum
fourni par les serveurs : vérifier la taille reste la seule preuve disponible), jeton du
dashboard dans l'URL (contrainte de l'API navigateur ; `Referrer-Policy: no-referrer` posé).

---

## 1. Verdict

Le projet est **nettement au-dessus de la moyenne** des gestionnaires de téléchargements « maison » : architecture en couches
propre, moteurs réellement robustes (segments HTTP vérifiés, reprise exacte, fusion atomique, TOFU SFTP), services locaux
correctement verrouillés (jeton + `Origin` + contrôle de `Host`), et une suite de 83 tests qui passent tous, y compris des
tests de chaos et des serveurs réels (FTP, SFTP, TLS auto-signé, XSS, DNS-rebinding).

Trois choses l'empêchent d'être « livrable » en l'état :

1. 🔴 **L'installation documentée plante au démarrage** : `requirements.txt` n'installe pas **Pillow**, alors que
   `extension/generator.py` l'importe au niveau module, et que ce module est importé par `ui/pages/extension_page.py`,
   lui-même importé par `ui/main_window.py`. Sur une machine neuve : `ImportError: No module named 'PIL'` → boîte
   « Erreur inattendue ». **Reproduit.**
2. 🟠 **L'historique n'est pas fiable** : l'ancien `history.json` n'est jamais archivé → **un historique effacé réapparaît au
   redémarrage** ; et la base peut contenir 1 200 lignes alors que l'UI et l'export CSV n'en voient que 1 000.
   **Reproduit deux fois.**
3. 🟠 **La « source unique de vérité » annoncée n'existe pas** : 5 listes de qualités divergentes cohabitent → mêmes URLs
   traitées comme différentes par la détection de doublons, réglages de la page YouTube impossibles à saisir dans Paramètres.

Le reste est de la dette et des finitions : hygiène Git (33 `.pyc` versionnés, aucun `.gitignore`, donc un `git add -A`
embarquerait le venv), installation automatique de paquets par `pip` au démarrage, `except Exception: pass` à 11 endroits,
absence de CI/packaging/licence, dépendances de test non documentées.

---

## 2. Ce que j'ai réellement exécuté

Environnement : Python 3.11.2, PySide6 6.12.1, aiohttp 3.14.5, aioftp 0.28.3, paramiko 5.1.0, Flask 3.1.3,
FastAPI 0.168.5, yt-dlp, Pillow 13.0.0.

```
test_http_engine     OK   15/15 OK
test_ftp_engine      OK   9/9 OK
test_video_engine    OK   11/11 OK
test_manager         OK   13/13 OK
test_extra           OK   6/6 OK
test_links           OK   4/4 OK
test_services        OK   12/12 OK
test_stress          OK   1/1 OK     (chaos 30 téléchargements, 26 s)
test_gui             OK   12/12 OK
```

**Total : 83/83.** C'est un très bon signal : reprise après coupure, pause sans zombie, non-écrasement de fichiers,
`Content-Disposition`, TLS auto-signé refusé puis accepté, clé d'hôte SSH changée refusée, XSS dans le dashboard,
`Host` étranger rejeté, limite de concurrence, nettoyage des temporaires — tout cela est vérifié par du code.

Deux réserves de méthode, à assumer :

* `tests/run_all.py` **échoue sur une machine nue** : les suites FTP/SFTP/vidéo dépendent de `pyftpdlib`, `asyncssh` et
  `ffmpeg`, qui ne figurent ni dans `requirements.txt` ni dans un fichier de dev. J'ai dû les installer pour obtenir le
  résultat ci-dessus.
* Ce conteneur n'a ni `libGL`, ni `libxkbcommon`, ni `libdbus` : `test_gui`/`test_links` ne démarrent pas. J'ai construit
  des **stubs locaux** (hors dépôt, dans `/tmp`) pour lancer les 12 tests GUI et les 4 tests de file de liens. Cela valide
  la logique Qt, **pas** le rendu réel écran (polices, DPI, Wayland, tray).

Un test s'est montré **intermittent** : `test_pause_resume_cycle_no_zombie` a échoué 1 fois sur ~15 exécutions, sur
`assert not m._futures`. Analyse en §7.3.

---

## 3. Architecture

```
main.py  (bootstrap 0→10 : logs, deps, crash handler, verrou d'instance, thème, MainWindow)
│
├── constants.py      chemins ~/.pydm_ultimate, catégories, patterns, DEFAULT_SETTINGS
├── config.py         ConfigManager (settings.json atomique) + DownloadDatabase
│                       ├── downloads.json  (file/état, secrets Fernet)
│                       └── history.sqlite  (WAL, index, migration depuis history.json)
├── models.py         DownloadItem / SegmentInfo / LinkItem (+enums)
├── utils.py          noms sûrs, formats, URLs, disque, re-export des erreurs
│
├── managers/
│   ├── download_manager.py   file UNIQUE, 1 seul retry (backoff), pause/reprise, historique, CSV
│   └── link_queue.py         analyse YouTube (3 threads, watchdog 90 s, cache d'infos)
│
├── engines/
│   ├── http_engine.py   sonde HEAD→GET Range, N segments, fusion atomique, vérif. de taille
│   ├── ftp_engine.py    aioftp (REST) + paramiko (seek, TOFU)
│   ├── video_engine.py  yt-dlp (qualité, playlists, clips, sous-titres, SponsorBlock)
│   └── common.py        Throttle global, SpeedMeter
│
├── services/    intercept Flask 127.0.0.1:9876 (jeton + Origin), dashboard FastAPI:8080 (jeton+Host+CSP)
├── extension/   génération Chrome MV3 / Firefox MV2 (jeton intégré, JS externe — CSP-safe)
└── ui/          MainWindow (6 pages, thèmes à chaud), pages, widgets, CardList, FloatWindow
```

**Flux d'un téléchargement.** UI → `DownloadManager.add_download_ex()` (validation, doublons, extraction des identifiants
d'URL, catégorisation) → `_process_queue()` (plafond de concurrence, FIFO) → moteur adéquat (asyncio pour HTTP/FTP,
pool de threads pour SFTP/vidéo) → callbacks `progress/status/completed` → `ui_event` (signal Qt, thread-safe) →
cartes UI + `history.sqlite` + `downloads.json` (écriture différée ≤ 2 s).

**Choix qui paient** : un seul `asyncio` loop partagé au lieu d'une boucle par téléchargement ; `_pre` pour mémoriser un
arrêt reçu *avant* le démarrage ; `claim_unique_path()` en `O_EXCL` pour réserver un nom sans course ; `_finalize()` qui
écrit dans `<final>.<id>.pydm-part` puis `os.replace` (atomicité + jamais d'écrasement) ; vérification de la taille finale
avant `COMPLETED` ; `meta.json` (taille/ETag/Last-Modified) pour invalider des segments périmés ; contrôle de
`Content-Range` à chaque réponse 206.

---

## 4. Anomalies — bloquant

### 🔴 B1. Installation neuve : crash au démarrage (Pillow manquant)

* **Preuve** (venv avec `requirements.txt`, sans Pillow) :
  ```
  $ python -c "import extension.generator"
  ModuleNotFoundError: No module named 'PIL'
  ```
  Chaîne d'import : `main.py` → `ui.main_window` → `ui.pages.extension_page` → `extension.generator`.
* **Cause** : `extension/generator.py:9` `from PIL import Image, ImageDraw` + `requirements.txt` qui ne liste pas
  `Pillow` + `main.py:118 _REQUIRED_DEPS` qui ne le liste pas non plus (l'auto-installation ne le rattrape donc pas).
* **Impact** : l'utilisateur qui suit le README (`pip install -r requirements.txt && python main.py`) obtient la boîte
  « Erreur inattendue » du `excepthook`, sans explication utile. C'est le premier contact avec l'application.
* **Correctif** (2 minutes) :
  ```diff
  requirements.txt
  +Pillow>=10
  main.py:118
  -    "flask": "flask", "fastapi": "fastapi", "uvicorn": "uvicorn", "yt_dlp": "yt-dlp[default]",
  +    "flask": "flask", "fastapi": "fastapi", "uvicorn": "uvicorn", "yt_dlp": "yt-dlp[default]",
  +    "PIL": "Pillow",
  ```
  Mieux encore : rendre l'import paresseux dans `extension_page._generate()` (l'extension n'est pas nécessaire pour
  démarrer) et dégrader proprement (« installez Pillow pour générer les icônes »). Ajouter un test
  `import ui.main_window` dans la suite (aujourd'hui **aucun** test ne couvre le démarrage).

---

## 5. Anomalies — majeures

### 🟠 M1. Un historique effacé ressuscite au redémarrage

* **Preuve** :
  ```
  after migration: 1
  after clear  : 0
  after restart: 1   <-- l'historique effacé revient
  ```
* **Cause** : `config.py:221 _migrate_from_json()` ré-importe `history.json` dès que la table est vide ; `clear_history()`
  (`config.py:388`) ne supprime que SQLite ; `history.json` n'est jamais archivé/supprimé.
* **Correctif** : après migration réussie, renommer `history.json` en `history.json.migrated` (et ne migrer que si la
  colonne `meta(schema_version)` est absente). Test de non-régression : migration → clear → réouverture → 0 ligne.

### 🟠 M2. L'historique visible est plafonné à 1 000 lignes, sans pagination, et la recherche SQL est morte

* **Preuve** : 1 200 entrées insérées → `load_history()` renvoie **1 000** ; `history_stats()` voit 1 200.
* **Cause** : `config.py:319 load_history(limit=1000)` (appelé par `DownloadManager.__init__`), `self.history` tronqué à
  2 000 (`download_manager.py:146`), `HistoryPage` filtre **en Python** sur cette liste, `export_history_csv` exporte
  cette liste. `search_history()` (`config.py:337`) et `history_stats()` (`config.py:363`) ne sont appelés **nulle part**
  (vérifié : 1 occurrence = la définition), alors que le README/CHANGELOG annoncent « recherche SQL, plus de scan Python ».
* **Impact** : entrées invisibles et non exportables, mémoire inutilement chargée, promesse documentaire non tenue.
* **Correctif** : `HistoryPage.refresh()` → `db.search_history(query, type, status, limit, offset)` + pagination (ou
  `fetchmore`) ; export CSV → `SELECT` complet ; garder `self.history` comme simple cache des N dernières.

### 🟠 M3. Cinq listes de qualités divergentes — la détection de doublons se contourne

| Emplacement | Contenu |
|---|---|
| `constants.py:148-160` (`VIDEO_QUALITIES`…) | 8K→144p + Best — **jamais utilisé** (1 seule occurrence) |
| `ui/pages/youtube_page.py:22-27` | 2160p/1440p/1080p (Full HD)…, audio 320→96 |
| `ui/pages/downloads_page.py:26` | `1080p`, `720p`, `480p` **sans suffixe** |
| `ui/pages/social_page.py:21` | idem |
| `ui/pages/settings_page.py:21` | 5 valeurs seulement (pas de 4K/2K) |

* **Conséquence concrète** : `DownloadManager.find_duplicate()` (`download_manager.py:218`) compare `d.video_quality != quality`
  en **chaîne exacte**. Ajouter `…/watch?v=X` depuis Téléchargements (`"1080p"`) puis depuis YouTube (`"1080p (Full HD)"`)
  crée **deux téléchargements** du même fichier. Vérifié par lecture + cohérence avec `_QUALITY`/`_VIDEO_QUALITIES`.
* **Conséquence UX** : impossible de choisir 4K/2K dans Paramètres alors que la page YouTube le permet, et la valeur
  enregistrée par YouTube n'est pas relue par Paramètres (index 0).
* **Correctif** : une seule table `(label, hauteur, valeur)` dans `constants.py`, consommée par les 4 pages ; comparer les
  doublons sur une **clé normalisée** (hauteur + audio + URL canonique), pas sur le libellé.

### 🟠 M4. Le harnais de tests n'est pas reproductible ni exploitable

* `python tests/run_all.py` échoue sur machine nue (`pyftpdlib`, `asyncssh`, `ffmpeg` absents) — **le README le présente
  comme la commande de référence**.
* `tests/test_links.py:68` termine par `os._exit(rc)` : la sortie bufferisée est perdue → `run_all` affiche
  `(pas de résumé)` pour `test_links` et `test_gui` (constaté : `test_links OK (pas de résumé)`).
* **Correctif** : `requirements-dev.txt` (`pyftpdlib`, `asyncssh`, `imageio-ffmpeg`, `pytest`), `flush()` avant `_exit`
  (ou `sys.exit`), et un `Makefile`/`scripts/test.sh` documentant `ffmpeg`.

### 🟠 M5. `pip install` exécuté par l'application au démarrage

`main.py:90 _ensure_pyside6()` et `main.py:127 _ensure_ytdlp()` lancent `pip install -U` **pendant le boot**, avec un
`QProgressDialog`. Conséquences : réseau requis au premier lancement, échec sur PEP 668 (« externally-managed »), mises à
jour silencieuses de versions non maîtrisées (yt-dlp, PySide6), reproductibilité nulle, surface d'attaque (dépendances
téléchargées à l'exécution). C'est redondant avec `requirements.txt`.
**Correctif** : transformer ces étapes en **diagnostic** (« PySide6/yt-dlp manquant : pip install -r requirements.txt »),
ou les réserver à un mode « portable » explicite.

### 🟠 M6. Hygiène Git : artefacts versionnés, aucun `.gitignore`

* **33 fichiers `__pycache__/*.pyc` sont suivis** (`git ls-files | grep -c __pycache__` → 33 sur 81 fichiers).
* Pas de `.gitignore` : après un simple lancement, `git status` propose `?? .venv/` (le venv pèse l'essentiel du 1,2 Go du
  dossier de travail). Un `git add -A` embarque tout.
* Pas de `LICENSE`, pas de `pyproject.toml`/packaging, pas de `.github/` (aucune CI), pas de config de linter.
* **Correctif** : `.gitignore` (ajouté), `git rm -r --cached **/__pycache__`, `pyproject.toml`, workflow CI.

---

## 6. Anomalies — mineures (par ordre d'impact)

| # | Anomalie | Preuve / emplacement | Effet |
|---|---|---|---|
| m1 | Course `COMPLETED` ↔ `_futures` | `download_manager.py:132` (`_on_completed`) émet avant la fin de la coroutine ; `_on_future_done:378` nettoie après | test intermittent ; `_busy()` reste vrai ~ms après « Terminé » (bouton Retirer → `engine.cancel()` sur un transfert fini, sans effet) |
| m2 | `EXTRACTING` = « Extraction… » pour une **analyse** de métadonnées | `video_engine.py:279`, `models.py:29` | libellé trompeur au démarrage d'une vidéo |
| m3 | Nom de fichier factice persisté | `download_manager.py:159` (`"(analyse en cours…)"`) | si l'analyse échoue, l'historique/la carte gardent ce libellé |
| m4 | Playlist : `save_path` = **dossier** | `video_engine.py:387` | historique pointe un dossier ; « Supprimer le fichier » ne supprime pas le dossier ; « Ouvrir le fichier » désactivé |
| m5 | `validate_playlist_items("1-3, 5")` → **faux** | `services/youtube_utils.py:78` (regex sans espaces) | l'utilisateur saisit un espace et perd son clic |
| m6 | Réinitialisation des Paramètres ne rafraîchit pas les autres pages | `settings_page._reset` + `main_window._on_settings_changed` (seule la page Extension est rafraîchie) | la page YouTube garde les anciennes valeurs jusqu'au redémarrage |
| m7 | `_SECRET` silencieusement vidé si `cryptography` absent | `config.py:124-135` (`d[k] = ""` si Fernet absent) | mot de passe FTP perdu sans avertissement ; de plus la clé Fernet est rangée **à côté** des données (obfuscation, pas protection contre un accès local) |
| m8 | Injection CSV possible | `download_manager.export_history_csv` + `clean_filename` conserve `=cmd_calc.xls` | un nom fourni par un serveur (`Content-Disposition`) peut devenir une formule Excel |
| m9 | Ré-écriture + **re-chiffrement** de tout `downloads.json` toutes les 2 s | `download_manager.save_state` + `protect_item_dict` | CPU inutile avec beaucoup d'items ; disque sollicité |
| m10 | Deux frameworks web (Flask + FastAPI/uvicorn) | `services/` | ~40 Mo de dépendances et deux modèles de sécurité à maintenir pour une dizaine de routes |
| m11 | Proxy SOCKS ignoré en HTTP | `http_engine._prepare` (proxy non http(s) → `None`) | réglage silencieusement inopérant (le placeholder le dit, le code non) |
| m12 | `clean_filename` ne neutralise pas les noms en `.`/`..` Unicode confusables | testé : `..` → `fichier` (OK), mais `…`, `٫`, RTL non traités | risque cosmétique/Windows |
| m13 | `delete_history(url,timestamp)` peut supprimer plusieurs lignes | `config.py:380` | deux entrées de même URL/timestamp (rare) disparaissent ensemble |
| m14 | Recherche d'historique par type compare `UPPER(type) = ?` sans index utilisable | `config.py:348` (index sur `type` mais `UPPER()` l'invalide) | inutile aujourd'hui (code mort), piège pour la suite |
| m15 | `_notified_fail` n'est jamais purgé à la suppression | `main_window.py:424` | fuite mémoire négligeable |
| m16 | `deno` détecté mais jamais utilisé | `main.py:225` vs aucune référence | message de diagnostic sans effet (utile à yt-dlp seulement) |
| m17 | Aucune vérification d'intégrité (checksum) des fichiers téléchargés | — | un fichier tronqué **et** de bonne taille passe (rare) |

---

## 7. Concurrence et cycle de vie (le point le plus délicat du projet)

### 7.1 Ce qui est correct
* Une seule boucle asyncio + `run_in_executor` pour le bloquant (SFTP, yt-dlp) : pas de boucle par téléchargement,
  pas de fuite de threads.
* `_process_queue()` calcule `free = max_conc - active` **sous verrou**, et `_start_download()` y fixe le statut : le
  plafond est réellement respecté (vérifié par `test_stress` : `active <= 5` en permanence pendant 25 s de chaos).
* `_futures[did] is fut` dans `_on_future_done` empêche un ancien callback de corrompre un nouveau run — bonne pratique
  souvent absente ailleurs.
* `stop()` avant démarrage mémorisé dans `_pre` puis consommé par `reset()`/`execute_download` : pas de « pause perdue ».
* `shutdown()` idempotent, borné (4 s), pause les actifs, sauvegarde, arrête la boucle, ferme SQLite.
* SQLite en WAL + verrou applicatif ; écritures JSON atomiques (`os.replace`).

### 7.2 Points de contention
`ui_event` est émis **pendant** que le verrou du gestionnaire est tenu (`_start_download` ← `_process_queue`). Les slots
UI appellent `get_download()` qui reprend le même `RLock` : le thread UI peut donc attendre le thread planificateur. En
pratique court (pas d'I/O sous verrou), mais c'est un couplage inutile : émettre les signaux **après** la sortie du
verrou supprimerait tout risque d'inversion.

### 7.3 La course `COMPLETED` / `_futures` (m1)
Le moteur émet `status_change(COMPLETED)` + `download_completed` **avant** que la coroutine ne rende la main ; le futur
n'est retiré de `_futures` que dans `add_done_callback`. Un observateur (test, ou l'utilisateur qui clique « Retirer »
immédiatement) voit donc « Terminé » alors que `_busy()` est encore vrai. C'est exactement le point d'assertion qui a
échoué 1 fois sur ~15. Correctif : retirer le futur (ou exposer `is_finished`) **avant** d'émettre `download_completed`,
ou faire porter `_busy()` sur `fut.done()`.

### 7.4 Robustesse aux arrêts brutaux
Statuts actifs rechargés en `PAUSED` (`config.py:281`), segments restaurés depuis `meta.json` + taille des `.part`,
vidéos reprises par yt-dlp (`continuedl`), FTP/SFTP par `REST`/`seek`. C'est cohérent et testé. Seule réserve : si le
processus meurt pendant `_finalize()` (entre `claim_unique_path()` et `os.replace`), un fichier vide de réservation peut
rester ; il est écrasé au prochain essai, mais un nettoyage au démarrage (`*.pydm-part`, `*.json.tmp`) serait utile.

---

## 8. Revue de sécurité

| Surface | État | Commentaire |
|---|---|---|
| Interception navigateur (9876) | **Bon** | jeton `X-PyDM-Token` (`compare_digest`), `Origin` restreint aux extensions, `OPTIONS` géré, aucun CORS `*`, écoute 127.0.0.1 |
| Dashboard (8080) | **Bon** | jeton obligatoire sur l'API, contrôle de `Host` (anti-DNS-rebinding), `CSP`, `nosniff`, `no-store`, pas de docs OpenAPI, échappement HTML côté client (`esc()`), `<div>` + `textContent` pour les toasts |
| Sites web malveillants | **Bon** | un POST cross-origin déclenche un préflight (en-tête custom) → refusé ; un POST « simple » porte un `Origin` non-extension → 403 |
| Secrets stockés | **Moyen** | Fernet si `cryptography` présent, mais la clé est dans `~/.pydm_ultimate/.secret.key` à côté des données, et les identifiants sont **supprimés** si la lib manque |
| Jeton | **Moyen** | intégré en clair dans `config.js` de l'extension ; transmis en **query string** au dashboard (`web_dashboard.url()`, ligne 41) → visible dans l'historique du navigateur, les journaux de proxy, `Referer` (atténué par `CSP default-src 'self'`) |
| SFTP | **Bon** | TOFU + refus si la clé change (testé) ; `known_hosts` global, non par port (mineur) |
| TLS | **Bon** | vérification par défaut ; `verify_ssl=False` explicite et documenté (testé) |
| Chemins | **Bon** | `clean_filename` (traversal, caractères, noms réservés Windows, longueur), `claim_unique_path` atomique, écriture `.part` + `os.replace` |
| FTP/SFTP anonymes | **Acceptable** | anonymat implicite seulement en FTP sans identifiants |
| Dashboard en mode LAN | **Moyen** | jeton toujours requis pour l'API, mais la page HTML est servie sans jeton ; token en query string ; pas de limitation de tentatives (32 octets, donc brute force irréaliste) |
| Téléchargeur générique | **À documenter** | HTTP/FTP/SFTP vers **n'importe quelle** cible, y compris `127.0.0.1` et métadonnées cloud : si le dashboard est exposé au LAN, c'est un SSRF « offert » à un porteur du jeton. C'est la nature du produit, mais mérite un avertissement |
| CSV | **Faible** | injection de formule possible via `=`, `+`, `-`, `@` en début de nom |
| Dépendances | **Moyen** | `pip install -U` au runtime (main.py), bornes basses non testées (`PySide6>=6.6`, `yt-dlp>=2024.12.1`), pas de lock, pas d'audit automatisé |

Aucun secret en dur, aucune clé d'API, aucun `eval`/`exec`, pas de `subprocess` avec entrée utilisateur (seul `pip`
avec des noms de paquets constants, et `aria2c`/`ffmpeg` via `PATH`).

---

## 9. Qualité du code

**Points forts** : docstrings de module qui expliquent *pourquoi* (rare et précieux), typage léger mais présent, séparation
nette moteurs/UI/services, aucun `TODO/FIXME` (0), noms cohérents, français homogène dans l'UI, commentaires de correctifs
(`# FIX:`) reliés au CHANGELOG.

**Dette mesurée**

| Indicateur | Valeur | Commentaire |
|---|---|---|
| `except Exception` | **63** | dont **11** suivis de `pass` → échecs silencieux (config, nettoyage, host keys, `_emit`) |
| pyflakes | 20 avertissements | 3 imports inutilisés dans `utils.py` (re-export volontaire, marqué `noqa`), 1 variable inutilisée dans `main.py`, reste = tests |
| Code mort | `unique_path`, `check_disk_space`, `search_history`, `history_stats`, `save_history`, `validate_url`, `flatten_entries`, `compress_indices_to_playlist_items`, `get_available_audio_languages`, `COMMON_SUBTITLE_LANGS`, `VIDEO_QUALITIES/AUDIO_QUALITIES/VIDEO_FORMATS/AUDIO_FORMATS` | ≈ 120 lignes jamais exécutées, dont des API « promises » par le README |
| Duplication | 5 listes de qualités (M3), 2 listes de formats, 4 listes de plateformes (`_VIDEO_PLATFORMS` dans `download_manager.py` **et** `downloads_page.py`), 3 implémentations de « nom affichable » de carte | chaque ajout de plateforme/qualité demande 3-5 éditions |
| Styles inline | 50 `setStyleSheet(...)` dans l'UI | le thème à chaud reconstruit l'UI (`_apply_theme` + `shiboken6.delete`) au lieu de re-polir : efficace mais fragile (cf. test 11 heureusement vert) |
| i18n | français codé en dur dans les modèles/erreurs | `classify_error` produit du texte affichable : couplage logique/présentation |

**Fichiers les plus « lourds »** : `managers/download_manager.py` (594 l.) et `engines/http_engine.py` (502 l.) concentrent
chacun plusieurs responsabilités (orchestration + persistance + statistiques + exports + arrêt). Un découpage
(`queue.py` / `history.py` / `lifecycle.py`) rendrait les tests unitaires possibles sans serveur HTTP réel.

---

## 10. Couverture de tests : ce qui est vérifié, ce qui ne l'est pas

**Bien couvert** : segmentation/reprise/coupure, `Range` ignoré, `HEAD` refusé, chunked, redirections, auth d'URL,
`Content-Disposition`, non-écrasement, limite de débit globale, 404 non réessayé / 503 réessayé, pause/reprise sans
zombie, concurrence, CSV, chiffrement des identifiants, migration v4.1, noms Unicode, FTP (REST, anonyme, mauvais mot de
passe), SFTP (TOFU, reprise, pause), yt-dlp (formats, clips, playlists, ffmpeg absent), services (jeton/Origin/Host/XSS),
chaos, GUI (12 tests, tous les boutons, 6 thèmes).

**Non couvert — et c'est là que se cachent B1/M1/M2** :

* démarrage complet (`main.py`, chaîne d'import) : `test_gui` **construit** `MainWindow`, donc il couvrirait **B1** — mais il
  exige une plateforme graphique (`xvfb`), n'est pas en CI, et n'est pas un test de fumée (il lance un serveur, `ffmpeg`,
  12 scénarios). Aucun test court ne vérifie « l'application démarre » ;
* migration + effacement + redémarrage de l'historique → **M1** ;
* plafond d'historique et cohérence UI/DB/export → **M2** ;
* génération d'extension sans Pillow, port/jeton modifiés, contenu du `manifest.json` ;
* reprise **après redémarrage** d'un HTTP/FTP interrompu (seule la reprise intra-session est testée) ;
* `verify_ssl`, proxy, `speed_limit` avec vidéo, mode LAN du dashboard, régénération du jeton ;
* `settings_page._validate` (cas limites), `_reset` et propagation aux autres pages (m6) ;
* fichiers de plus de 2 Go (arithmétique d'octets, FAT32), disque plein, permissions refusées ;
* packaging/exécution sur Windows/macOS.

**Recommandations tests** : `pytest` + `pytest-qt` (fixtures, marqueurs `slow/network`), test de fumée « import &
construct MainWindow », test de redémarrage (relancer un `DownloadManager` sur le même `HOME`) et **CI GitHub Actions**
matrice `{ubuntu, windows, macos} × Python 3.11/3.12` avec `ffmpeg` installé.

---

## 11. Distribution et exploitation

* **Aucune licence** : juridiquement, personne ne peut réutiliser le code (le README ne suffit pas).
* **Aucun packaging** : pas de `pyproject.toml`, pas d'entrée console (`pydm = main:main`), pas de PyInstaller/AppImage/`.exe`,
  pas d'icône applicative (icône tray dessinée à la volée ; l'app n'a pas d'`icon` de fenêtre).
* **Pas de mises à jour** ni de versionnement du schéma (le CHANGELOG est manuel ; `APP_VERSION` en dur dans `constants.py`,
  dupliqué dans les manifestes d'extension régénérés).
* **Support Linux** : dépendances système implicites (`libGL`, `libxkbcommon`, `libdbus`) non documentées ; Wayland non
  mentionné (tray et fenêtre flottante `WindowStaysOnTopHint` y sont capricieux).
* **Observabilité** : journalisation correcte (rotation 5 Mo × 3, `excepthook`), mais les 11 `pass` masquent des anomalies ;
  pas de mode `--debug` ni de fichier de diagnostic exportable.
* **Accessibilité/ergonomie** : raccourcis OK (vérifié : ils survivent au GC car le parent Qt les possède — j'ai testé les
  deux variantes), mais thème clair avec textes `text2/text3` très clairs, aucune navigation clavier dans les tableaux,
  icônes PNG générées en 16 px → floues en HiDPI.

---

## 12. Plan d'action priorisé

**P0 — avant toute diffusion (≈ 1 h)**
1. Ajouter `Pillow` à `requirements.txt` **et** `_REQUIRED_DEPS`, + rendre l'import paresseux (B1).
2. Archiver `history.json` après migration (M1).
3. Test de fumée minimal (`import ui.main_window`, construction de `MainWindow`) exécutable sans `ffmpeg`, et CI qui
   installe **uniquement** `requirements.txt` (c'est ce qui aurait révélé B1).
4. `.gitignore` + `git rm -r --cached **/__pycache__` (M6).

**P1 — cette semaine (≈ 1 jour)**
5. `requirements-dev.txt` (pyftpdlib, asyncssh, imageio-ffmpeg, pytest), `flush()` avant `os._exit` (M4).
6. Historique : `search_history` + pagination + export SQL (M2).
7. Table unique des qualités + clé de doublon normalisée (M3).
8. Découpler l'émission `ui_event` du verrou ; retirer le futur avant `COMPLETED` (m1, §7.2).
9. Remplacer `pip install` au boot par un diagnostic (M5).

**P2 — dans le mois**
10. CI matrice OS/Python + `ruff`/`flake8` + `pip-audit` ; `pyproject.toml` ; licence.
11. Journaliser les 11 `except: pass` (`logger.debug(exc_info=True)`).
12. Nettoyage au démarrage (`*.pydm-part`, `*.json.tmp`), purge `_notified_fail`.
13. Playlist : `save_path` cohérent (dossier distinct de « fichier ») ; libellé `EXTRACTING` → « Analyse… ».
14. CSV : préfixer `'` les cellules commençant par `= + - @`.
15. Fusionner Flask et FastAPI (un seul serveur, un seul middleware de sécurité).

**P3 — refonte progressive**
16. Découper `download_manager.py` ; index `id → item` (`dict`) au lieu de `next(...)` linéaire.
17. Packaging PyInstaller + icône + `--debug` + export de diagnostic.
18. Rendu de thème sans destruction d'UI (re-polish), icônes SVG/HiDPI.
19. Séparation logique/présentation des erreurs (codes + table de libellés, i18n).

---

## 13. Annexe — commandes de reproduction

```bash
# B1 : crash d'import sur une installation conforme au README
python -m venv /tmp/v && /tmp/v/bin/pip install -r requirements.txt
/tmp/v/bin/python -c "import extension.generator"     # ModuleNotFoundError: No module named 'PIL'

# M1 : résurrection de l'historique
HOME=$(mktemp -d) python - <<'PY'
import os, sys, json, tempfile; sys.path.insert(0, ".")
from constants import HISTORY_FILE; from config import DownloadDatabase
HISTORY_FILE.write_text(json.dumps([{"timestamp":"t","filename":"old.mp4","url":"http://x/old","size":1,"status":"completed"}]))
DownloadDatabase().close()                                  # migration
db = DownloadDatabase(); db.clear_history(); db.close()     # effacement
print(len(DownloadDatabase().load_history()))               # 1  → devrait être 0
PY

# M2 : plafond d'historique
HOME=$(mktemp -d) python - <<'PY'
import sys; sys.path.insert(0, ".")
from config import DownloadDatabase
db = DownloadDatabase()
for i in range(1200): db.append_history({"timestamp":str(i),"filename":f"f{i}","url":f"http://x/{i}","size":i})
print(db._conn.execute("select count(*) from history").fetchone()[0], len(db.load_history()))  # 1200 1000
PY

# Suite complète (nécessite ffmpeg + pyftpdlib + asyncssh)
python tests/run_all.py
```

### Reproduire les 83 tests dans un conteneur sans serveur graphique
Sur une machine sans `libGL`/`libxkbcommon`/`libdbus`, `test_gui` et `test_links` ne démarrent pas. J'ai utilisé des
stubs partagés **hors dépôt** (`/tmp/{libGL,libEGL,libxkbcommon,libdbus-1}.so*`, symboles vides, `LD_LIBRARY_PATH=/tmp`,
`QT_QPA_PLATFORM=offscreen`) uniquement pour valider la logique Qt ; cela ne remplace **pas** un test sur écran réel.
La solution propre reste `xvfb-run` + `libgl1 libxkbcommon0 libdbus-1-3` en CI.

---

## 14. Conclusion

Le cœur du produit — moteurs de téléchargement et gestion de file — est **solide, testé et bien pensé** ; c'est la partie
la plus difficile et elle est réussie. Ce qui manque relève de l'**industrialisation** : une dépendance oubliée qui casse
le premier lancement, une migration de données non finalisée, un historique à moitié branché sur SQLite, des constantes
dupliquées, et l'absence totale de CI/packaging/licence. Les correctifs P0+P1 représentent environ une journée et
changeraient radicalement la première impression laissée par l'application.
