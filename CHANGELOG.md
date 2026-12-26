# Changelog — v4.5

Application **stricte** du design system demandé. Aucune fonctionnalité
retirée, aucune ligne de logique métier modifiée (`managers/`, `engines/`,
`services/`, `config.py`). Détail : [`docs/UI.md`](docs/UI.md).

## Design system

* **Nouvelle source unique `theme.py`** (les palettes, tokens, QSS, icônes,
  ombres et animations y vivent) ; `themes.py` devient un simple chien de garde
  de compatibilité (PEP 562), donc les anciens imports continuent de marcher.
* **`style.qss` généré** par `python theme.py` — plus jamais édité à la main.
* **Accent `#6C5CE7`** (survol `#7D6FF0`, pressé `#5A4BD1`), fond `#0B0D12`,
  surfaces `#12151C` / `#181C25`, bordure `#262C38`, texte `#F2F4F8` /
  `#9AA3B2` / `#5A6272`, succès `#22C55E`, alerte `#F59E0B`, erreur `#EF4444`.
* **Typographie** : Inter via `QFontDatabase` (repli Segoe UI), échelle
  24/700 · 18/600 · 15/600 · 14/400 · 12/500 · 28/700.
* **Grille 4/8** : 4, 8, 12, 16, 24, 32, 48 ; marge de page 24, padding carte
  20/16, écart cartes 16, champs 12, label ↔ champ 6.
* **Tailles** : fenêtre 1280 × 800 (min 960 × 640), barre latérale 240 ↔ 64,
  barre du haut 64, contrôles 40, lignes de tableau 44, icônes 16/20,
  rayons 8/12/16, bordures 1 px, focus 2 px.
* **Icônes Lucide** (40 tracés officiels 24 × 24) rendues par `QSvgRenderer` :
  une seule famille, recolorée selon le rôle, cache vidé au changement de thème.
* **Contrastes vérifiés** : le survol du bouton primaire remonte à 4,6:1
  (auparavant 4,37:1) et le badge de version passe en `#A79BF5` (3,5 → 7,0:1).

## Structure

* Coquille : **barre du haut** (marque, version, actions globales) + barre
  latérale réduite à la navigation, aux services et à la progression.
* **Chiffres clés** sur Téléchargements : 4 tuiles 28/700 en grille 4 → 2
  colonnes (`KpiTile`, `CardGrid`).
* **Interrupteurs** (`Switch`, `QCheckBox` redessiné, API inchangée) dans les
  réglages, curseur animé 150 ms.
* **Repli responsive** : actions d'en-tête sur deux lignes sous 820 px,
  rangées de boutons en grille (`ActionRow`), sous-titres éli dés.
* **Ombres** `QGraphicsDropShadowEffect` (flou 24, décalage 8) sur la
  mini-fenêtre et les modales ; transitions 150–200 ms.
* Contenu centré sur 1200 px, aucun layout en position absolue, marges et
  espacements explicites sur chaque layout.

## Vérifications

* `tests/run_all.py` : **10 suites / 101 tests OK** (`test_gui` 12/12).
* `pyflakes` propre sur `theme.py`, `ui/`, `main.py`.
* Rendus contrôlés à 1280 × 800, 960 × 640 (minimum) et `QT_SCALE_FACTOR`
  1,25 / 1,5.

---

# Changelog — v4.4

Refonte complète de l'interface. **Aucune fonctionnalité retirée, aucune ligne
de logique métier modifiée** (`managers/`, `engines/`, `services/`, `config.py`).
Détail du système de design : [`docs/UI.md`](docs/UI.md).

## Design

* **Un seul accent** (indigo `#4F46E5`) + neutres + 4 couleurs d'état, à la
  place des 6 thèmes disparates dont deux doublons. Trois thèmes restent :
  **Midnight**, **Ocean**, **Light**.
* **Contrastes corrigés** : `text3` 2.09:1 → 4.98:1, blanc sur l'accent
  3.34:1 → 6.29:1, texte sur l'accent secondaire 2.74:1 → ≥ 6:1. Tous les
  textes dépassent 4.5:1 sur chaque surface.
* **Échelle typographique** unique (24/18/15/13/11/10 px), grille d'espacement
  4→48 px, rayons 6/8/12/16, hauteurs de contrôle 28/34/36/40/64.
* **Une feuille de style unique** (`themes.build_stylesheet`) : plus aucun
  `setStyleSheet` dans `ui/` (l'ancienne interface en comptait ~68, dont 21
  dans la fenêtre flottante).
* **Jeu d'icônes unique** : 28 glyphes vectoriels dessinés par `QPainter`
  (toutes les icônes emoji ont disparu, 132 occurrences).

## Architecture

* `themes.py` : palettes + tokens + QSS + icônes (une seule porte d'entrée).
* `ui/components/` : 9 modules réutilisables (boutons, champs, badges, en-tête,
  barre latérale, carte, glisser-déposer, état vide, notifications).
* `ui/views/` : les six écrans, `card_list.py`, `float_window.py`.
* `ui/pages/`, `ui/widgets.py`, `ui/card_list.py`, `ui/float_window.py` :
  ré-exports de compatibilité — les anciens imports (et `tests/test_gui.py`)
  fonctionnent sans modification.

## Interface

* **Barre latérale** de navigation (6 destinations, état actif explicite,
  repliable 240 ↔ 76 px, état des services avec pastilles colorées, progression
  globale, thème et compteurs sans emoji).
* **En-tête de page** homogène (icône, titre, sous-titre, actions à droite) sur
  les six écrans ; les actions principales sont toujours visibles.
* **Zone d'URL** en vedette sur Téléchargements, glisser-déposer 44 px, bouton
  principal accentué.
* **Tableaux** sans grille, en-têtes discrets, lignes sélectionnables, colonnes
  de statut colorées.
* **États vides actionnables** (`EmptyState`) sur Téléchargements, YouTube,
  Réseaux sociaux et Historique ; l'ancien libellé centré est remplacé partout.
* **Notifications non bloquantes** (toasts) en bas à droite avec barre latérale
  colorée, fermeture, empilement max 4 ; les échecs indiquent quoi faire.
* **Fenêtre flottante** reconstruite : en-tête, lignes compactes, boutons
  pause/retirer icônés, champ d'ajout rapide avec validation visuelle.
* **Paramètres** en cartes de section, champs alignés à gauche, compteurs
  calibrés, barre d'action fixe (Enregistrer / Valeurs par défaut).

## Corrigé (rendu)

* Champs sans flèches ni coches : les sous-contrôles (`QComboBox::down-arrow`,
  `QSpinBox` up/down, `QCheckBox::indicator:checked`) utilisent désormais des
  assets SVG générés à l'exécution — plus aucun indicateur invisible.
* En-tête de page qui s'étirait quand la liste était vide (Historique).
* Textes repliés qui se chevauchaient dans les états vides (hauteur calculée
  sur la largeur réelle).
* Toasts sans fond (sélecteurs QSS non groupés) et hauteur tronquée.
* Libellés de formulaire alignés à droite, cases à cocher décalées dans la
  colonne des valeurs.
* Barre de statut et infobulles en double avec la nouvelle barre latérale.

# Changelog — v4.2 → v4.3

Correctifs issus de l'audit (`AUDIT.md`). Aucun changement d'interface.

## Corrigé (bloquants)
* **Démarrage impossible après une installation propre** : `Pillow` manquait dans
  `requirements.txt` alors que `extension/generator.py` l'importait au chargement.
  Pillow devient une dépendance déclarée **et optionnelle** : import paresseux,
  extension générée sans icônes si absent (message explicite dans la page Extension).
* **Historique effacé qui ressuscitait** : `history.json` était ré-importé au
  redémarrage suivant, la table étant vide. Le fichier est désormais **archivé**
  (`history.json.migrated`) après migration, y compris si la base était déjà peuplée.

## Corrigé (données)
* **Export CSV incomplet** : il ne contenait que le cache mémoire (1 000 lignes).
  L'export parcourt maintenant toute la base SQLite (curseur stable) et neutralise
  les amorces de formules (`=`, `+`, `-`, `@`) pour éviter l'injection Excel.
* **Recherche/tri de l'historique** : filtres exécutés en SQL (`LIKE`, `COLLATE
  NOCASE`, index dédiés), pagination par paliers de 500 et total réel affiché
  (`n / total`). `search_history`, `count_history`, `history_stats` et
  `delete_history(entry_id=…)` sont désormais réellement utilisés.
* **Doublons de téléchargements vidéo** : `find_duplicate()` comparait les
  libellés de qualité ; « 1080p » et « 1080p (Full HD) » créaient deux entrées.
  La comparaison se fait sur la hauteur cible (`quality_height`).

## Corrigé (comportement)
* **Une seule table de qualités** (`constants.VIDEO_QUALITY_CHOICES` /
  `AUDIO_QUALITY_CHOICES`) utilisée par les pages Téléchargements, YouTube,
  Réseaux sociaux et Paramètres ; la 4K/8K est de nouveau sélectionnable.
* **Fin de téléchargement** : le futur interne est retiré **avant** la publication
  de `COMPLETED` (échec intermittent des tests, ~1/15).
* **Nom provisoire** : « (analyse en cours…) » est remplacé par un nom réel quand
  l'analyse vidéo échoue ; statut `EXTRACTING` libellé « Préparation… ».
* **Playlists** : `save_path` peut désigner un dossier ; les boutons « Ouvrir le
  fichier » / « Supprimer le fichier » ne s'affichent que pour un vrai fichier.
* **Régler les options YouTube** dans Paramètres recharge immédiatement la page.
* **Chiffrement des secrets** mémoïsé (plus de re-chiffrement toutes les 2 s) et
  avertissement explicite quand `cryptography` manque (aucun secret en clair).
* **Playlists `1-3, 5`** acceptées (espaces tolérés) ; intervalles inversés refusés.
* **Plus d'installation `pip` implicite au démarrage** : vérification + message ;
  installation seulement avec `PYDM_AUTO_INSTALL=1`.

## Ajouté
* `tests/test_regressions.py` (18 tests) verrouillant les correctifs ci-dessus.
* `requirements-dev.txt`, `pyproject.toml`, CI GitHub Actions (3.11/3.12),
  `.gitignore` (fin du versionnement des 33 `.pyc`).
* `tests/run_all.py` : résumé fiable, FFmpeg du venv dans le `PATH`, mode
  « une seule suite », indices en cas de dépendance manquante.

# Changelog — v4.1 → v4.2

## Corrigé (bugs critiques)
* Historique jamais écrit (`append_history(list)`), et plantage de la page Historique après redémarrage (taille en texte).
* Retry automatique inopérant (`_do_auto_retry` inexistant) et mal classifié (message déjà traduit) ; deux systèmes concurrents remplacés par un seul (backoff exponentiel).
* Pause/reprise : coroutines « zombies », état écrasé en `CANCELLED`, suppression des `.part` de **tous** les téléchargements.
* File d'attente : futures jamais purgées (famine), dépassement de la limite de simultanéité.
* HTTP : fichier de 1 octet « terminé » si HEAD refusé ; fichier 4× trop gros si `Range` ignoré ; écrasement silencieux de fichiers ; collisions de noms simultanés ; TLS désactivé ; `Content-Disposition` ignoré ; limite de débit par segment.
* Vidéo : playlists jamais téléchargées, « meilleure qualité » plafonnée à 1080p, notes utilisées comme extrait (ré-encodage), format/qualité YouTube ignorés, erreurs vides.
* Interface : raccourcis Ctrl+1…6, blocage de l'UI (`LinkQueue`), verrou d'instance périmé après 30 s, popup d'extension bloqué par la CSP, export CSV.

## Sécurité
* Dashboard 0.0.0.0 sans authentification → 127.0.0.1 + jeton ; XSS via nom de fichier ; CORS `*` sur le serveur d'extension ; mots de passe en clair ; SFTP sans vérification de clé d'hôte.

## Amélioré
* Moteur HTTP réécrit (reprise exacte, segments, fusion atomique, vérification de taille).
* FTP : reprise (REST), timeouts ; SFTP : reprise.
* Page YouTube/Réseaux sociaux branchées sur le gestionnaire central (pause, reprise, historique, dashboard, retry).
* Pages entièrement dynamiques (options selon le type, filtres, recherche, états des boutons) ; thème et services appliqués à chaud.
* Rendu corrigé : badges, cases à cocher, flèches, lignes de tableau ; bannière presse-papiers non bloquante.
* Fermeture propre sur SIGTERM/Ctrl+C ; fenêtre et position mémorisées.
