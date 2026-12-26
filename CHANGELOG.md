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
