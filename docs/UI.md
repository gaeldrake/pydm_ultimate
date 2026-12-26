# Interface — système de design PyDM Ultimate

Ce document décrit **comment l'interface est construite** et comment la faire
évoluer sans casser l'homogénéité. Il s'adresse à qui touche à `theme.py`, à
`style.qss`, à `ui/components/` ou à `ui/views/`.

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

| Réseaux sociaux | Extension |
|---|---|
| ![Réseaux sociaux](screenshots/06-social.png) | ![Extension](screenshots/07-extension.png) |

Thème **Light** — même structure, mêmes tokens :

![Thème Light](screenshots/05-light.png)

---

## 1. Principes

1. **Un seul accent** (`#6C5CE7`), des neutres, trois couleurs d'état. L'accent
   ne sert qu'à l'action principale, à la sélection et au focus.
2. **Une seule source de style** : `theme.build_stylesheet()`, qui écrit aussi
   `style.qss`. Aucun widget ne pose de `setStyleSheet()` — vérifiable par
   `grep -rn setStyleSheet ui/`.
3. **Aucune valeur en dur dans les écrans** : couleurs, tailles, espacements,
   rayons, durées et ombres viennent des tokens de `theme.py`.
4. **Une seule famille d'icônes** : tracés Lucide (24 × 24, contour 2 px)
   rendus par `QSvgRenderer` dans `theme.icon()`. Pas d'emoji, pas de PNG,
   pas de police d'icônes.
5. **Une grille 4/8** : 4, 8, 12, 16, 24, 32, 48. Tout écart hors échelle est un
   bug.
6. **Tous les états existent** : survol, focus clavier, pressé, désactivé,
   chargement, vide, erreur, succès. Un état manquant est un bug.
7. **Layouts uniquement** : `QHBoxLayout`, `QVBoxLayout`, `QGridLayout`, avec
   marges et espacements explicites, facteurs de stretch et `addStretch()`.
   Aucune position absolue.
8. **Erreur actionnable** : message clair + ce qu'il faut faire, jamais un code
   brut seul.

---

## 2. Fichiers

| Fichier | Rôle |
|---|---|
| `theme.py` | **Source unique** : palettes, tokens, polices, feuille de style, icônes, ombres, animations. |
| `style.qss` | **Généré** par `python theme.py` (thème courant). Ne jamais éditer à la main. |
| `themes.py` | Chien de garde de compatibilité (PEP 562) : relaie l'ancienne API vers `theme`. |
| `ui/components/` | Briques réutilisables (boutons, champs, cartes, badges, interrupteurs, chiffres clés, en-têtes, toasts…). |
| `ui/views/` | Les six écrans + la mini-fenêtre de suivi. Aucun style, uniquement de la composition. |

```bash
python theme.py            # régénère style.qss
python tests/run_all.py    # 10 suites / 101 tests
```

---

## 3. Couleurs

| Rôle | Token | Valeur (Midnight) |
|---|---|---|
| Fond de fenêtre | `bg0` | `#0B0D12` |
| Surface (barres) | `bg1` | `#12151C` |
| Carte | `bg2` | `#181C25` |
| Champ | `bg3` | `#12151C` |
| Survolement | `bg4` | `#202531` |
| Bordure | `border` | `#262C38` |
| Bordure active | `accent` | `#6C5CE7` |
| Texte | `text0` | `#F2F4F8` |
| Texte secondaire | `text2` | `#9AA3B2` |
| Texte désactivé | `text3` | `#5A6272` |
| Accent | `accent` | `#6C5CE7` |
| Accent survol | `accent2` | `#7D6FF0` |
| Accent pressé | `accent3` | `#5A4BD1` |
| Succès | `success` | `#22C55E` |
| Alerte | `warning` | `#F59E0B` |
| Erreur | `error` | `#EF4444` |

Trois palettes complètes : `midnight` (défaut), `ocean`, `light`. `T("accent")`
lit toujours la palette courante (`theme.CURRENT_THEME`), donc un changement de
thème est appliqué à chaud, sans redémarrage.

### Contraste (WCAG 2.1, thème Midnight)

| Paire | Ratio | Usage |
|---|---|---|
| `text0` / carte | 15,5:1 | titres, valeurs |
| `text2` / carte | 6,7:1 | texte secondaire |
| `info` / carte | 7,0:1 | liens, sous-titres d'accent |
| blanc / `accent` | 4,9:1 | libellés de bouton primaire |
| blanc / `accent` survolé (70 %) | 4,6:1 | survol du bouton primaire |
| `text3` / carte | 2,8:1 | **désactivé uniquement** |

Règles qui en découlent :

* l'accent pur ne porte **jamais** de texte (3,5:1) — il sert de fond, de
  bordure ou d'icône ;
* `accent2` (`#7D6FF0`) est réservé aux bordures et aux survols : avec du texte
  blanc il ne donne que 3,9:1 ;
* le survol du bouton primaire mélange accent et accent2 à 70 % (4,6:1).

---

## 4. Typographie

Inter chargée via `QFontDatabase` (`theme.load_fonts()`), repli `Segoe UI` puis
police système si `assets/fonts/Inter*.ttf` est absent.

| Rôle | Taille / graisse | Token |
|---|---|---|
| Titre de page | 24 / 700 | `FONT_TITLE` |
| Section | 18 / 600 | `FONT_H1` |
| Carte | 15 / 600 | `FONT_H2` |
| Texte | 14 / 400 | `FONT_BODY` |
| Légende | 12 / 500 | `FONT_CAPTION` |
| Chiffre clé | 28 / 700 | `FONT_KPI` |

---

## 5. Espacements, tailles, rayons

```python
SPACE  = {"xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24, "2xl": 32, "3xl": 48}
RADIUS = {"sm": 8, "md": 12, "lg": 16}      # champs/boutons, cartes, modales
HEIGHT = {"control": 40, "button": 40, "field": 40, "nav": 40,
          "row": 44, "topbar": 64, "header": 64, "compact": 28,
          "icon_sm": 16, "icon": 20, "icon_lg": 24, "icon_xl": 32}
LAYOUT = {"page": 24, "max_width": 1200, "gap": 16, "field_gap": 12,
          "label_gap": 6, "card_pad": 20, "card_pad_sm": 16,
          "sidebar": 240, "sidebar_collapsed": 64,
          "window_w": 1280, "window_h": 800, "min_w": 960, "min_h": 640,
          "grid_cols": 4, "grid_cols_narrow": 2,
          "header_wrap": 820, "grid_breakpoint": 620, "grid_breakpoint_1": 380}
```

* Fenêtre 1280 × 800, minimum 960 × 640.
* Barre latérale 240 px, repliée 64 px (largeur animée, libellés masqués).
* Barre du haut 64 px : marque, version, actions globales.
* Contenu centré, largeur maximale 1200 px ; marges de page 24 px.
* Lignes de tableau 44 px, boutons et champs 40 px, padding horizontal 16 px.

---

## 6. Mise en page responsive

| Élément | Comportement |
|---|---|
| `CardGrid` (chiffres clés) | 4 colonnes, puis 2 sous 620 px de contenu, 1 sous 380 px. |
| `PageHeader` | Sous 820 px, les actions passent sur une seconde ligne ; le sous-titre est élidé (`ElidedLabel`). |
| `ActionRow` | Les rangées de boutons se replient en grille au lieu de couper les libellés. |
| Barre latérale | 240 ↔ 64 px, animée en 150 ms ; sections masquées en mode replié. |
| Colonne de contenu | Plafonnée à 1200 px puis centrée par deux `addStretch()` symétriques. |

Ces trois composants replanifient leur grille dans une **minuterie zéro-délai
fille du widget** : modifier un `QGridLayout` pendant la passe de layout
laisserait les widgets à leur ancienne taille (chevauchements), et un rappel sur
un widget détruit lors d'un changement de thème lèverait une `RuntimeError`.

---

## 7. Composants

| Composant | Fichier | Notes |
|---|---|---|
| `button(text, kind)` | `buttons.py` | `primary`, `secondary`, `ghost`, `danger`, `success`, `card`. |
| `icon_button(glyph)` | `buttons.py` | Toujours avec infobulle + `accessibleName`. |
| `UrlBar`, `SearchField`, `SelectField`, `PathField` | `fields.py` | Hauteur de champ, icône de recherche, `form_layout()` (label ↔ champ 6 px). |
| `Chip`, `Badge`, `StatusBadge` | `badges.py` | Étiquettes d'état colorées. |
| `Switch` | `controls.py` | `QCheckBox` dessiné en interrupteur, curseur animé 150 ms, API inchangée. |
| `KpiTile`, `kpi_row()` | `controls.py` | Chiffre clé 28/700 + libellé + précision ; `set_accent("success")` pour teinter. |
| `CardGrid`, `ActionRow` | `controls.py` | Grilles responsives (voir § 6). |
| `Card`, `DownloadCard` | `card.py` | Carte de téléchargement : progression, actions, menu contextuel. |
| `DropZone` | `dropzone.py` | Zone de dépôt en pointillés, état actif. |
| `EmptyState` | `empty_state.py` | Icône, titre, explication, action. |
| `PageHeader` | `header.py` | Titre + sous-titre + actions, repli responsive. |
| `ToastCenter`, `Toast` | `toast.py` | Notifications flottantes, apparition en fondu. |

Chaque composant possède ses états `normal / survol / pressé / focus /
désactivé` dans la feuille de style, jamais dans le code du widget.

---

## 8. Effets

* **Ombres** : `QGraphicsDropShadowEffect` uniquement (le QSS n'a pas de
  `box-shadow`), flou 24, décalage vertical 8, opacité 0,35 — appliquées avec
  parcimonie : mini-fenêtre flottante, modales. `theme.shadow(widget)`.
* **Transitions** : 150–200 ms via `QPropertyAnimation` (`theme.animate()`) —
  largeur de la barre latérale, curseur des interrupteurs, fondu des toasts,
  barres de progression.
* **Icônes** : tracés Lucide recolorés selon le rôle de texte ; cache vidé à
  chaque changement de thème (`clear_icon_cache()`).

---

## 9. Vérifications

```bash
python tests/run_all.py                       # 10 suites / 101 tests
.venv/bin/python -m pyflakes theme.py ui/     # aucun avertissement
grep -rn "setStyleSheet" ui/                  # doit ne rien renvoyer
QT_SCALE_FACTOR=1.25 python main.py           # Windows 125 %
QT_SCALE_FACTOR=1.5  python main.py           # Windows 150 %
```

Contrôles effectués à chaque refonte : alignements, espacements hors échelle,
textes coupés, contrastes, redimensionnement (960 × 640 → 1280 × 800), mise à
l'échelle 125 % et 150 %.
