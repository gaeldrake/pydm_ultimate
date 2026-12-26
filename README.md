# PyDM Ultimate v4.2

Gestionnaire de téléchargements Python/PySide6 : HTTP multi-segments, FTP, SFTP, YouTube et réseaux
sociaux (yt-dlp), extension navigateur, tableau de bord web, thèmes, fenêtre flottante.

## Lancer

```bash
python -m venv .venv && source .venv/bin/activate      # Windows : .venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

FFmpeg est recommandé (fusion vidéo+audio, conversion MP3/FLAC…). Sans lui, l'appli reste utilisable
en mode dégradé (formats uniques) et l'indique dans la barre d'état.

## Structure

```
main.py                    démarrage (logs, dépendances, verrou d'instance, signaux, thème)
constants.py  config.py    réglages (JSON), base SQLite (historique), secrets chiffrés (Fernet)
models.py  utils.py        modèles de données, noms de fichiers sûrs, formats
managers/download_manager.py   file unique, pause/reprise/annulation, retry, historique
managers/link_queue.py         analyse des liens YouTube avant téléchargement
engines/http_engine.py     HTTP multi-segments (sonde HEAD/Range, reprise, limite globale)
engines/ftp_engine.py      FTP (aioftp, REST) + SFTP (paramiko, clés d'hôte TOFU)
engines/video_engine.py    yt-dlp (qualité, formats, playlists, clips, sous-titres, SponsorBlock)
services/                  serveur d'interception navigateur, dashboard web, utilitaires
extension/generator.py     génère les extensions Chrome (MV3) et Firefox (MV2)
ui/                        fenêtre, pages, widgets, liste de cartes, fenêtre flottante
tests/                     73+ tests automatisés (voir ci-dessous)
```

## Sécurité

* Dashboard et serveur d'extension écoutent sur **127.0.0.1** ; le dashboard n'est accessible depuis le
  réseau local que si vous l'activez (Paramètres), toujours protégé par un **jeton**.
* Les sites web ne peuvent pas déclencher de téléchargements (contrôle d'`Origin` + jeton).
* Vérification TLS activée par défaut ; clés d'hôte SFTP mémorisées (refus si elles changent).
* Mots de passe FTP et en-têtes d'authentification chiffrés sur disque (paquet `cryptography`).

Après avoir changé le port ou régénéré le jeton : page **Extension → Générer** puis recharger l'extension.

## Tests

```bash
python tests/run_all.py          # toutes les suites (moteurs, manager, services, GUI hors écran, chaos)
python tests/test_http_engine.py # une suite seule
```
