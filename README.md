# LibreCopilot

**Édition augmentée par IA dans LibreOffice Writer — 100 % en local.**

Un volet latéral dépliable à droite et un sous-menu au clic droit, façon
Copilot d'Office, mais l'inférence tourne sur **votre** serveur
[llama.cpp](https://github.com/ggml-org/llama.cpp). Aucun appel réseau
sortant, aucune clé d'API, aucune donnée qui quitte la machine.

*(Interface disponible en français et en anglais / UI available in French
and English — see [English summary](#english-summary) below.)*

![Le volet LibreCopilot dans Writer](docs/volet.png)

---

## Ce que ça fait

Clic droit sur une sélection :

![Le sous-menu LibreCopilot au clic droit](docs/menu-contextuel.png)

| Action | Résultat dans le document |
|---|---|
| **Reformuler** | remplace la sélection par une version plus fluide |
| **Corriger** | orthographe, grammaire, typographie — sans reformuler |
| **Résumer / Raccourcir / Développer** | ajuste la longueur en gardant le fond |
| **Traduire** | 11 langues, mise en forme des paragraphes conservée |
| **Changer le ton** | professionnel, formel, amical, commercial… |
| **En tableau** | crée un **vrai tableau Writer**, en-tête en gras et répétée |
| **En liste** | crée une **vraie liste à puces** (style de liste, pas des tirets) |
| **Mettre en forme** | applique les styles *Titre 1/2*, listes, tableaux, marges, orientation, colonnes |
| **Expliquer** | affiche une explication dans le volet, sans toucher au document |
| **Instruction libre** | votre consigne, appliquée à la sélection |

Deux principes de conception :

- **Ce sont de vrais objets Writer.** Un titre est un paragraphe de style
  *Heading 1* — celui qui alimente la table des matières —, pas du gras
  18 pt. Un tableau est un `TextTable`, pas des tabulations.
- **Un seul Ctrl+Z annule tout.** Même une transformation qui a produit
  quinze paragraphes et deux tableaux.

Le texte s'affiche **en flux** dans le volet pendant la génération, avec un
bouton *Arrêter*. L'interface de LibreOffice ne gèle jamais.

---

## Prérequis

- **LibreOffice 7.4 ou plus récent** (testé sur 25.8, Windows 11)
- **Un serveur llama.cpp** accessible localement :

```bash
llama-server -m votre-modele.gguf --host 127.0.0.1 --port 8080
```

N'importe quel serveur exposant l'API compatible OpenAI
(`/v1/chat/completions`) fonctionne : llama.cpp, Ollama, LM Studio, vLLM…
Développé et testé avec **Gemma 3n E4B** quantisé en Q4_0.

Aucune dépendance Python à installer : l'extension n'utilise que la
bibliothèque standard du Python embarqué dans LibreOffice.

---

## Installation

### Depuis une version publiée

Téléchargez `librecopilot.oxt`, puis double-cliquez dessus (ou
*Outils → Gestionnaire des extensions → Ajouter*).

### Depuis les sources

```bash
git clone https://github.com/Champign4c/librecopilot.git
cd librecopilot
powershell -ExecutionPolicy Bypass -File build.ps1
```

Le script génère les icônes, vérifie la syntaxe Python, construit le
`.oxt` et l'installe.

| Commande | Effet |
|---|---|
| `build.ps1` | construit et installe pour l'utilisateur courant |
| `build.ps1 -Shared` | installe pour **tous** les comptes de la machine (LibreOffice fermé, droits administrateur) |
| `build.ps1 -PackageOnly` | construit seulement `build/librecopilot.oxt` |
| `build.ps1 -Uninstall` | désinstalle |

> Le mode `-Shared` est celui qui permet de distribuer une installation de
> LibreOffice avec LibreCopilot déjà intégré.

---

## Configuration

Volet latéral → bouton ⚙, ou menu **LibreCopilot → Réglages du serveur IA**.

| Réglage | Défaut | Rôle |
|---|---|---|
| URL du serveur | `http://127.0.0.1:8080` | point de terminaison llama.cpp |
| Modèle | *(vide)* | vide = premier modèle exposé par `/v1/models` |
| Clé d'API | *(vide)* | facultatif, pour un serveur protégé |
| Température | `0.3` | 0 = déterministe, 1 = créatif |
| Jetons max | `2048` | longueur maximale de la réponse |
| Délai d'attente | `180` s | à augmenter sur un gros modèle en CPU |
| Contexte document | `1200` | caractères envoyés autour de la sélection |
| Prompt système | *(vide)* | remplace la consigne interne pour les actions texte |

Le bouton **Tester la connexion** interroge le serveur et affiche le nom du
modèle détecté. Les réglages sont stockés dans
`%APPDATA%\LibreOffice\4\user\librecopilot.json`.

---

## Développement

### Structure

```
src/
├── description.xml            carte d'identité de l'extension
├── META-INF/manifest.xml      sommaire du paquet
├── librecopilot_main.py       enregistrement des composants UNO
├── registry/*.xcu             déclarations (volet, menu, protocole, job)
└── pythonpath/librecopilot/
    ├── bootstrap.py           démarrage, branchement des documents
    ├── contextmenu.py         sous-menu du clic droit
    ├── handler.py             gestionnaire de protocole org.librecopilot:
    ├── factory.py / panel.py  volet latéral
    ├── runner.py              orchestration lire → générer → écrire
    ├── mainthread.py          pont entre threads
    ├── llm.py                 client llama.cpp (streaming, annulation)
    ├── actions.py             catalogue des actions et prompts
    └── docops.py              écriture réelle dans Writer
```

Le fonctionnement interne est détaillé dans
[COMMENT-CA-MARCHE.md](COMMENT-CA-MARCHE.md) — pensé pour être lu sans
connaître l'API UNO.

### Tests

**Unitaires** (39 vérifications, ~2 s, sans serveur IA) :

```bash
"C:\Program Files\LibreOffice\program\python.exe" tests/unit_test.py
```

**Intégration** (20 vérifications sur un document réel, avec le modèle) —
dans deux terminaux :

```bash
"C:\Program Files\LibreOffice\program\soffice.exe" --norestore --accept="socket,host=127.0.0.1,port=2002;urp;"
```

```bash
"C:\Program Files\LibreOffice\program\python.exe" tests/integration_test.py
```

Les tests d'intégration pilotent une vraie instance de LibreOffice :
sélection de texte, déclenchement de la commande, puis vérification du
document résultant (texte remplacé, `Ctrl+Z` unique, tableau à N colonnes
avec en-tête en gras, styles de paragraphe et de liste appliqués).

### Diagnostic

Les erreurs d'une extension sont silencieuses dans l'interface. Tout est
tracé dans :

```
%APPDATA%\LibreOffice\4\user\librecopilot.log
```

### Étendre

| Objectif | Fichier |
|---|---|
| Ajouter une action IA | `actions.py` (+ `MENU_ORDER` / `PANEL_ORDER`) |
| Modifier une consigne | `actions.py`, champ `instruction` |
| Renommer un libellé | `strings.py` |
| Réorganiser le volet | `panel.py`, méthode `_layout()` |
| Ajouter un style Writer | `docops.py`, `PARA_STYLES` / `NUMBERING_STYLES` |

Calc et Impress ne sont pas encore pris en charge : toute la mécanique est
générique, seul `docops.py` est spécifique à Writer.

---

## Licence

[MPL-2.0](LICENSE) — la même que LibreOffice.

LibreCopilot est un projet indépendant. Il n'est affilié ni à The Document
Foundation, ni à Microsoft ; « Copilot » et « LibreOffice » appartiennent à
leurs détenteurs respectifs.

---

## English summary

LibreCopilot adds AI-assisted editing to LibreOffice Writer: a collapsible
sidebar deck and a right-click submenu, backed entirely by **your own local
llama.cpp server**. Nothing leaves your machine.

Rewrite, proofread, summarize, translate (11 languages), change tone,
convert a selection into a **real Writer table or bullet list**, restructure
a document with genuine paragraph styles, page margins, orientation and
columns. Every transformation is a single undo step. Streaming output with a
Stop button; the UI never freezes.

Requires LibreOffice 7.4+ and any OpenAI-compatible local endpoint. No
Python dependencies. Build and install with
`powershell -File build.ps1`; add `-Shared` to preinstall it for every
account on the machine. Licensed under MPL-2.0.
