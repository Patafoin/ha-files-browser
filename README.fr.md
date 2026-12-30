# Files Browser pour Home Assistant

🇬🇧 [Read in English](https://github.com/Patafoin/ha-files-browser/blob/main/README.md) · 🇩🇪 [Auf Deutsch lesen](https://github.com/Patafoin/ha-files-browser/blob/main/README.de.md)

[![Marketplace (HACS)](https://img.shields.io/badge/Marketplace%20%28HACS%29-default-41BDF5.svg)](https://hacs.xyz/)
[![GitHub release](https://img.shields.io/github/v/release/Patafoin/ha-files-browser)](https://github.com/Patafoin/ha-files-browser/releases)
[![Validate](https://github.com/Patafoin/ha-files-browser/actions/workflows/validate.yml/badge.svg)](https://github.com/Patafoin/ha-files-browser/actions/workflows/validate.yml)
[![Tests](https://github.com/Patafoin/ha-files-browser/actions/workflows/tests.yml/badge.svg)](https://github.com/Patafoin/ha-files-browser/actions/workflows/tests.yml)

Parcourez un dossier depuis la barre latérale de Home Assistant : l'arborescence à gauche, le contenu au centre, **en liste ou en vignettes**. Les photos et vidéos s'ouvrent dans une visionneuse plein écran. Tout autre fichier est listé mais ne peut **jamais** être ouvert. Chaque fichier peut être téléchargé si vous l'autorisez.

![Vignettes](https://raw.githubusercontent.com/Patafoin/ha-files-browser/main/docs/images/fr/grid.png)

## Fonctionnalités

- Une **entrée de barre latérale par dossier** (ajoutez l'intégration plusieurs fois pour plusieurs dossiers), avec son titre et son icône.
- **Arborescence** des dossiers, chargée au fil de l'ouverture (adaptée aux grosses photothèques).
- **Deux affichages** : vignettes ou liste (nom, date, taille), avec tri par nom, date, taille ou type et un filtre. Le choix est mémorisé.
- **Vignettes** des images faites par le serveur (petites et rapides, même pour des photos de plusieurs Mo, orientation EXIF respectée) ; première image des vidéos affichée par le navigateur.
- **Visionneuse** : photo en grand, vidéo avec lecture et déplacement ; flèches du clavier ou glissement pour passer à la suivante, Échap pour fermer.
- **Téléchargement** de n'importe quel fichier (photos et vidéos en original compris) par un bouton sur les vignettes, les lignes et dans la visionneuse, si l'option *Autoriser le téléchargement* est cochée.
- L'adresse suit le dossier ouvert : bouton retour et favoris fonctionnent.
- Utilisable sur téléphone : l'arborescence devient un volet.

Types ouverts : images `jpg`, `jpeg`, `png`, `gif`, `webp`, `avif`, `bmp` ; vidéos `mp4`, `m4v`, `mov`, `webm`, `mkv`, `ogv` (la lecture dépend des codecs du navigateur).

## Sécurité

Un dossier partagé peut contenir n'importe quoi, y compris des scripts ou des pages web piégées. L'intégration est conçue pour qu'**aucun** de ces fichiers ne puisse être exécuté ni affiché, ni par Home Assistant ni dans votre navigateur.

- **Seules les images et vidéos sont ouvertes**, d'après une liste fixe d'extensions. Leurs **premiers octets doivent correspondre au type** : une page HTML ou un script renommé `photo.jpg` est refusé. Un lien nommé `photo.jpg` qui pointe vers un autre type de fichier aussi. Les autres fichiers sont listés par leur nom, leur taille et leur date ; leur contenu n'est jamais affiché, seulement envoyé en téléchargement (voir plus bas).
- **Pas de SVG** : c'est un document qui peut contenir des scripts. Il est listé comme fichier bloqué.
- **Rien n'est exécuté** : l'intégration ne lance aucun programme. Les vignettes sont faites par Pillow (déjà présent dans Home Assistant), avec **le seul décodeur correspondant à l'extension** (jamais de format deviné, donc ni EPS ni PSD), une limite de taille et de pixels contre les « bombes de décompression ». Le navigateur ne reçoit que l'image réencodée.
- **Fichiers servis inertes** : `Content-Type` fixé par la liste, jamais deviné ; `X-Content-Type-Options: nosniff` ; `Content-Security-Policy` avec `sandbox` (un fichier ouvert seul dans un onglet ne peut exécuter aucun script).
- **Aucun nom de fichier n'est interprété comme du HTML** : le panneau construit la page uniquement avec `textContent`.
- **Confinée au dossier.** Le navigateur n'envoie jamais qu'un chemin relatif au dossier. `..`, chemins absolus, lettres de lecteur, antislashs, fichiers et dossiers cachés (`.git`, `.env`, `.ssh`…) sont refusés. Les liens symboliques sont résolus, et ignorés s'ils mènent hors du dossier. Sous Linux et macOS, le fichier réellement ouvert est revérifié après l'ouverture.
- **Jetons d'accès dédiés.** Une balise `<img>` ou `<video>` ne peut pas envoyer votre jeton de connexion : les URL portent un jeton aléatoire propre au dossier et à votre session, valable 4 heures, gardé en mémoire uniquement. À chaque requête, le serveur revérifie que la session existe encore et que l'utilisateur a toujours le droit de lire le dossier. Tout refus répond **404, jamais 401** : un lien expiré ne peut pas faire bannir votre adresse IP par Home Assistant.
- **Téléchargement sans lien réutilisable.** Le panneau demande, par la connexion authentifiée, un ticket pour *un* fichier ; le serveur revérifie le chemin et les droits. L'URL ne contient que ce ticket, valable **une minute** et **trois fois** au plus, lié à votre session : rien à partager ni à rejouer. Le fichier part en `application/octet-stream`, `Content-Disposition: attachment`, `nosniff`, isolé par CSP et non mis en cache : le navigateur l'enregistre, ne l'affiche ni ne l'exécute jamais. Chaque téléchargement est journalisé. Option désactivable par dossier, vérifiée côté serveur.
- **Liens vers des fichiers cachés refusés** : un lien `notes.txt` qui pointe vers `.env` dans le dossier n'est ni listé, ni affiché, ni téléchargeable.
- **Administrateurs uniquement par défaut.** L'option masque l'entrée de la barre latérale aux autres utilisateurs **et** refuse leurs requêtes côté serveur. Décochez-la pour ouvrir un dossier à tous.
- Le dossier de configuration de Home Assistant (ou un dossier qui le contient) et le disque entier ne peuvent pas être choisis.
- Les requêtes refusées sont journalisées en avertissement, avec le nom de l'utilisateur.

Conseil : montez le dossier **en lecture seule** dans le container de Home Assistant (`:ro`). L'intégration n'écrit jamais, mais c'est une protection de plus.

## Installation

[![HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Patafoin&repository=ha-files-browser&category=integration)

1. Paramètres → **Marketplace** → cherchez **Files Browser**, puis installez-la. Avant Home Assistant 2026.11, faites de même dans **HACS**.
2. Redémarrez Home Assistant s'il le demande.
3. **Paramètres → Appareils et services → Ajouter une intégration → Files Browser**.

[![Config flow](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=files_browser)

## Configuration

| Champ | |
|---|---|
| Dossier | Chemin absolu **tel que Home Assistant le voit**. Docker : le chemin dans le container (montez un volume). Home Assistant OS : `/media/…`, `/share/…` ou un stockage réseau. Windows/macOS (Core) : un chemin complet comme `C:\Photos` ou `/Users/moi/Images`. |
| Titre, icône | Modifiables ensuite dans les options. L'adresse de la page (`/files-browser-<titre>`) est fixée à la création. |
| Administrateurs uniquement | Coché par défaut. |
| Autoriser le téléchargement | Coché par défaut : bouton de téléchargement sur chaque fichier. |

Pour changer le dossier d'une entrée : ⋮ → *Reconfigurer*.

## Limites

- Lecture seule : pas d'envoi, de renommage ni de suppression.
- Les photos HEIC (iPhone) et les formats RAW sont listés mais pas affichés (les navigateurs ne savent pas les lire).
- Images de plus de 100 Mo non affichées ; dossiers de plus de 20 000 éléments listés en partie.
- Les vignettes sont gardées en mémoire (64 Mo au plus) et refaites après un redémarrage.

![Liste](https://raw.githubusercontent.com/Patafoin/ha-files-browser/main/docs/images/fr/list.png)

## Licence

MIT
