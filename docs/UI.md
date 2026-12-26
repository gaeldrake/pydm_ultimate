# Interface — système de design PyDM Ultimate

Ce document décrit **comment l'interface est construite** et comment la faire
évoluer sans casser l'homogénéité. Il s'adresse à qui touche à `themes.py`, à
`ui/components/` ou à `ui/views/`.

Rien ici ne concerne la logique métier : `managers/`, `engines/`, `services/`,
`config.py` et `constants.py` (hors `APP_VERSION`) ne sont jamais modifiés par
un changement d'interface. Les vues appellent les mêmes API qu'avant.

## Aperçu

| Téléchargements (Midnight) | YouTube |
|---|---|
| ![Téléchargements](screenshots/01-downloads.png) | ![YouTube](screenshots/02-youtube.png) |

| Paramètres | Historique |
|---|---|
| ![Paramètres](screenshots/03-settings.png) | ![Historique](screenshots/04-history.png) |

Thème **Light** — même structure, mêmes tokens :

![Thème Light](screenshots/05-light.png)

---

## 1. Principes

1. **Un seul accent** (indigo `#4F46E5`), des neutres, quatre couleurs d'état.
   L'accent ne sert qu'à l'action principale, à la sélection et au focus.
2. **Une seule source de style** : `themes.build_stylesheet()`. Aucun widget ne
   pose de `setStyleSheet()` — vérifiable par
   `grep -rn setStyleSheet ui/`.
3. **Une seule famille d'icônes** : glyphes vectoriels dessinés par `QPainter`
   dans `themes.icon()`. Pas d'emoji, pas de PNG, pas de police d'icônes.
4. **Une grille** : espacements 4/8/12/16/24/32/48, rayons 6/8/12/16.
5. **Tous les états existent** : survol, focus clavier, pressé, désactivé,
   chargement, vide, erreur, succès. Un état manquant est un bug.
6. **Erreur actionnable** : message clair + ce qu'il faut faire, jamais un code
   brut seul.

---

## 2. Organisation des fichiers

```
themes.py               palettes + tokens + QSS unique + icônes SVG (QPainter)
ui/components/          briques réutilisables, sans logique métier
  buttons.py            button(), icon_button()          → 8 variantes
  fields.py             UrlBar, SearchField, SelectField, PathField, form_layout()
  badges.py             StatusPill, Chip, status_color()
  header.py             PageHeader (titre, sous-titre, actions à droite)
  sidebar.py            nav_item(), service_row(), section_label(), tool_row()
  card.py               DownloadCard (une ligne dense par téléchargement)
  dropzone.py           DropZone + urls_from_mime()
  empty_state.py        EmptyState (icône + titre + texte + action)
  toast.py              Toast, ToastCenter (notifications non bloquantes)
ui/views/               écrans complets
  downloads.py youtube.py social.py history.py settings.py extension.py
  card_list.py float_window.py
ui/pages/, ui/widgets.py, ui/card_list.py, ui/float_window.py
                        modules de compatibilité (3 lignes) : les anciens
                        imports continuent de fonctionner
```

Règle : une vue ne construit jamais un bouton « à la main ». Elle appelle
`button()` / `icon_button()` et laisse le QSS décider de l'apparence.

---

## 3. Tokens

### 3.1 Palettes (`themes.THEMES`)

Trois thèmes seulement, tous avec le **même accent** :

| Thème      | Type  | Usage conseillé                        |
|------------|-------|----------------------------------------|
| `midnight` | sombre | défaut, noir bleuté                   |
| `ocean`    | sombre | surfaces bleu nuit, plus contrastées   |
| `light`    | clair | bureau lumineux, impression            |

Rôles d'une palette :

`bg0` fond de fenêtre · `bg1` surface de page · `bg2` panneau · `bg3` champ ·
`bg4` survol · `bg5` pressé · `border` / `border_strong` séparateurs ·
`text0` titres · `text1` corps · `text2` secondaire · `text3` tertiaire ·
`accent`, `accent2`, `accent_text` · `success`, `warning`, `error`, `info` ·
`video`, `audio`, `playlist` (catégories de téléchargement).

Accès : `T("text2")` ou `T("accent", "ocean")`. `T()` suit `CURRENT_THEME`.

### 3.2 Contrastes vérifiés (thème Midnight sur `bg2`)

| Élément                        | Ratio   | Seuil  |
|--------------------------------|---------|--------|
| `text0` (titres)               | 16.1:1  | 4.5:1  |
| `text1` (corps)                | 11.8:1  | 4.5:1  |
| `text2` (secondaire)           | 6.8:1   | 4.5:1  |
| `text3` (tertiaire)            | 5.0:1   | 4.5:1  |
| blanc sur `accent`             | 6.3:1   | 4.5:1  |
| `success` / `warning` / `error`| 9.1 / 10.5 / 6.3:1 | 4.5:1 |
| anneau de focus                | ≥ 3:1   | 3:1    |

L'ancienne interface tombait à 2.09:1 (`text3` sur `bg2`) et 3.34:1 (blanc sur
l'accent rouge). Toute nouvelle couleur doit être mesurée avant d'entrer dans
une palette.

### 3.3 Échelle typographique

| Token          | px | Usage                          |
|----------------|----|--------------------------------|
| `FONT_DISPLAY` | 24 | titre de page (`#page_title`)  |
| `FONT_H1`      | 18 | en-tête de section, logo       |
| `FONT_TITLE`   | 15 | nom de fichier, titre de carte |
| `FONT_BODY`    | 13 | texte courant, boutons         |
| `FONT_CAPTION` | 11 | étiquettes, métadonnées        |
| `FONT_MICRO`   | 10 | badges, chips                  |

Deux familles : `FONT_STACK` (Inter → Segoe UI → system-ui) et `MONO_STACK`
(jetons, chemins, journal).

### 3.4 Espacement, rayons, hauteurs, durées

```python
SPACE    = {"xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24, "2xl": 32, "3xl": 48}
RADIUS   = {"sm": 6, "md": 8, "lg": 12, "xl": 16, "pill": 999}
HEIGHT   = {"compact": 28, "field": 34, "button": 36, "nav": 40, "header": 64}
DURATION = {"fast": 120, "base": 180, "slow": 260}
```

Marges de page : 24 px horizontales, 20 px en haut, 16 px en bas, gouttières 12
entre blocs et 16 entre colonnes.

---

## 4. Composants

| Composant | Signature | Notes |
|-----------|-----------|-------|
| `button` | `button(text, kind="secondary", callback=None, parent=None, tip=None, icon_name=None, height=None, compact=False)` | `kind` ∈ `primary` `secondary` `ghost` `danger` `success` `card` `card_danger` |
| `icon_button` | `icon_button(icon_name, callback=None, parent=None, tip=None, size=32, color=None)` | `tip` obligatoire : c'est le libellé accessible |
| `UrlBar` | `UrlBar(placeholder)` | action principale, 42 px, vide = état « prêt » |
| `SearchField` | `SearchField(placeholder, width=260)` | icône loupe intégrée |
| `SelectField` | `SelectField(parent=None, width=None, items=None)` | flèche SVG, menu stylé |
| `PathField` | `PathField(placeholder="", parent=None, on_browse=None)` | délègue `setText/text/textChanged` |
| `PageHeader` | `PageHeader(title, subtitle="", icon_name=None)` + `add_action()` / `set_subtitle()` | hauteur naturelle (jamais étirée) |
| `StatusPill` | `StatusPill(status="idle")` + `set_status()` | pastille d'état colorée |
| `Chip` | `Chip(text)` | petit label d'information |
| `DownloadCard` | `DownloadCard(item, parent=None)` | API d'origine conservée |
| `DropZone` | `DropZone(text="…")` + signal `urls_dropped` | 44 px, pointillés au survol |
| `EmptyState` | `EmptyState(icon_name, title, text, action_text, on_action)` | expose `title_lbl`, `text_lbl`, `action_btn` |
| `nav_item` | `nav_item(icon_name, text, callback, tip)` | item de barre latérale |
| `service_row` | `service_row(text, state="off")` + `set_state("on"/"warn"/"off", text)` | expose `text_lbl` |
| `section_label` | `section_label(text)` | titre de section en capitales espacées |
| `ToastCenter` | `ToastCenter(host)` + `notify(title, text, kind)` | `kind` ∈ success/error/warning/info |

---

## 5. Feuille de style : noms d'objet

Tout passe par `objectName`, jamais par un style local.

**Surfaces** : `page`, `panel`, `hero`, `card`, `toolbar`, `sidebar`,
`logo_badge`, `logo_title`, `logo_sub`, `empty_state`, `empty_hint`,
`download_card`, `float_win`, `float_head`, `float_row`, `toast_layer`.

**Texte** : `page_title`, `page_subtitle`, `label_title`, `label_body`,
`label_meta`, `label_mono`, `hint`, `section_label`, `empty_title`,
`empty_text`, `toast_title`, `toast_text`, `shortcut_key`.

**Contrôles** : `btn_primary`, `btn_secondary`, `btn_ghost`, `btn_danger`,
`btn_success`, `btn_card`, `btn_card_danger`, `btn_icon`, `nav_item`,
`nav_item_active`, `nav_count`, `url_bar`, `chip`, `pill_*`, `progress_thin`,
`progress_info|success|warning|error|idle`, `console`, `toast_success|error|warning|info`.

**Champs** : `QLineEdit`, `QComboBox`, `QSpinBox`, `QTextEdit`, `QCheckBox`,
`QRadioButton`, `QTableWidget`, `QListWidget`, `QScrollBar`, `QTabBar`.

Sous-contrôles dessinés par assets SVG générés au démarrage dans
`<tmp>/pydm-ui-assets/` (coche, pastille radio, chevrons, flèches de compteur).
Un fichier par couleur, donc un par thème : jamais dans le dépôt Git.

Propriétés dynamiques gérées par le QSS (à re-polir après changement) :
`invalid="true"` et `valid="true"` sur les champs.

```python
champ.setProperty("invalid", True)
champ.style().unpolish(champ)
champ.style().polish(champ)
```

---

## 6. Icônes

`themes.icon(name, color, size)` renvoie une `QIcon` teintée et mise en cache
(`clear_icon_cache()` après un changement de thème).

Glyphes disponibles (28) : `alert`, `check`, `chevron-down`, `chevron-left`,
`chevron-right`, `clock`, `copy`, `download`, `external`, `film`, `filter`,
`folder`, `gear`, `globe`, `inbox`, `link`, `list`, `music`, `pause`, `play`,
`plus`, `power`, `puzzle`, `refresh`, `search`, `trash`, `window`, `x`.

Un nom inconnu ne casse pas l'interface : `icon()` retombe sur `download`.

Toute icône est accompagnée d'une infobulle (`tip`) qui sert aussi de nom
accessible au lecteur d'écran.

---

## 7. Navigation et clavier

* Barre latérale : six destinations, indicateur actif = fond `accent` à 16 % +
  bord accent 2 px.
* `Ctrl+1` … `Ctrl+6` changent de page, `Ctrl+N` colle et ajoute une URL,
  `Entrée` valide la saisie, `F5` rafraîchit, `F1` affiche les raccourcis,
  `Ctrl+Q` quitte.
* Ordre de tabulation = ordre de construction ; chaque page commence par son
  champ principal.
* Le focus est **toujours** visible : bord 2 px accent (ou `accent2` sur un
  élément actif), y compris sur les onglets et les items de navigation.
* Barre latérale repliable : 240 px ↔ 76 px. En mode replié, les libellés, les
  pastilles de service et les compteurs disparaissent (pas de résidu), et les
  infobulles reprennent le nom de la page.

---

## 8. États

| État | Où | Rendu |
|------|----|-------|
| survol | tout contrôle | `bg4` + bord `border_strong` |
| focus | tout contrôle | bord 2 px accent |
| pressé | boutons | `bg5` / accent assombri |
| désactivé | boutons, champs | `bg2` + `text3`, curseur inchangé |
| chargement | téléchargements | barre indéterminée (`range 0,0`) |
| vide | listes, historique, file YouTube | `EmptyState` ou encart pointillé |
| erreur | champ URL, carte, toast | bord `error`, pastille rouge, message court |
| succès | toast, pastille, champ validé | bord/texte `success` |

Messages : un échec affiche **quoi** et **quoi faire** (« Connexion refusée par
le serveur distant. Vérifiez l'URL puis réessayez. »), pas seulement un code.

---

## 9. Adapter l'interface

### Changer de thème

```python
self.config.set("theme", "ocean")
self._apply_theme()        # recharge le QSS, vide le cache d'icônes, reconstruit
```

### Ajouter un thème

1. Copier un bloc de `THEMES` dans `themes.py`, changer `name`, `dark` et la
   palette en gardant **le même accent**.
2. Mesurer les contrastes (texte ≥ 4.5:1, focus ≥ 3:1) avant de fusionner.
3. Rien d'autre : `build_stylesheet()` et le sélecteur des Paramètres lisent
   `THEMES`.

### Ajouter un écran

1. Créer `ui/views/mon_ecran.py` : `PageHeader` + zones (`#panel`) + composants.
2. Ajouter l'entrée dans `_NAV` (`ui/main_window.py`) et l'instance dans
   `_build_ui()` ; `Ctrl+7` si la place le permet.
3. Aucun `setStyleSheet`, aucun emoji, aucune taille codée en dur hors tokens.

### Checklist avant une Pull Request d'interface

```bash
.venv/bin/python -m pyflakes themes.py ui/**/*.py ui/*.py
grep -rn "setStyleSheet" ui/ | grep -v "QApplication"
QT_QPA_PLATFORM=offscreen LD_LIBRARY_PATH=/tmp .venv/bin/python tests/run_all.py
```

* 101 tests verts, dont `tests/test_gui.py` (12 scénarios : navigation, cartes,
  file YouTube, page sociale, historique, paramètres, extension, presse-papiers,
  cycle des thèmes, arrêt propre).
* Une capture par écran dans les trois thèmes, plus la barre repliée.
* `AUDIT.md` / `CHANGELOG.md` mis à jour si le comportement change.
