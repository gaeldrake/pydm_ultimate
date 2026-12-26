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
