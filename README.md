# PyDM Ultimate v4.5

Gestionnaire de téléchargements Python/PySide6 : HTTP multi-segments, FTP, SFTP, YouTube et réseaux
sociaux (yt-dlp), extension navigateur, tableau de bord web, thèmes, fenêtre flottante.

## Lancer

```bash
python -m venv .venv && source .venv/bin/activate      # Windows : .venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

L'application **n'installe rien toute seule** : au démarrage elle vérifie ses
dépendances et, si l'une manque, affiche la commande à lancer. L'installation
automatique reste disponible mais doit être demandée explicitement :
`PYDM_AUTO_INSTALL=1 python main.py`.

`Pillow` est optionnel : sans lui l'application démarre quand même et génère
l'extension navigateur sans icônes (la page Extension l'indique).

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
theme.py                   design system : palettes, tokens, QSS générée, icônes Lucide
style.qss                  feuille de style générée (python theme.py)
ui/components/             briques d'interface réutilisables (9 modules)
ui/views/                  les six écrans + liste de cartes + fenêtre flottante
ui/pages/, ui/widgets.py   ré-exports de compatibilité (anciens imports)
tests/                     101 tests automatisés (voir ci-dessous)
```

## Interface

Trois thèmes (Midnight, Ocean, Light), accent `#6C5CE7`, une seule feuille de
style et un seul jeu d'icônes vectorielles : voir [`docs/UI.md`](docs/UI.md).

* Barre du haut (marque, version, actions) + barre latérale repliable
  (240 ↔ 64 px) avec état des services et progression.
* Chiffres clés en grille 4 → 2 colonnes, interrupteurs animés, ombres
  discrètes, transitions 150–200 ms.
* Raccourcis : `Ctrl+1…6` pages, `Ctrl+N` coller une URL, `F5` rafraîchir,
  `F1` raccourcis, `Ctrl+Q` quitter.
* Notifications non bloquantes, états vides actionnables, focus clavier visible
  partout.

## Sécurité

* Dashboard et serveur d'extension écoutent sur **127.0.0.1** ; le dashboard n'est accessible depuis le
  réseau local que si vous l'activez (Paramètres), toujours protégé par un **jeton**.
* Les sites web ne peuvent pas déclencher de téléchargements (contrôle d'`Origin` + jeton).
* Vérification TLS activée par défaut ; clés d'hôte SFTP mémorisées (refus si elles changent).
* Mots de passe FTP et en-têtes d'authentification chiffrés sur disque (paquet `cryptography`).

Après avoir changé le port ou régénéré le jeton : page **Extension → Générer** puis recharger l'extension.

## Tests

```bash
python -m pip install -r requirements-dev.txt   # + pyftpdlib, asyncssh, pytest (optionnel)
python tests/run_all.py          # 10 suites : moteurs, manager, services, GUI hors écran, chaos
python tests/run_all.py manager  # seulement les suites dont le nom contient « manager »
```

FFmpeg doit être présent dans le `PATH`. Sans écran (CI, serveur) :
`QT_QPA_PLATFORM=offscreen`, plus `libEGL`/`libGL`/`libxkbcommon-x11` côté système.
La suite `tests/test_regressions.py` verrouille les correctifs de l'audit.

## Licence

Aucune licence n'est encore déclarée : ce dépôt n'accorde pour l'instant aucun
droit d'utilisation, de modification ou de redistribution au-delà de ce que
permet la loi. Choisissez et ajoutez un fichier `LICENSE` (MIT, GPL-3.0…)
avant toute diffusion.
