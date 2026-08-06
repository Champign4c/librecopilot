# Comment ça marche — LibreCopilot

Ce document explique **tout ce qui a été construit**, dans l'ordre, en
langage simple. Objectif : que tu puisses modifier le projet toi-même.

---

## 1. La décision de départ : extension plutôt que fork

Le besoin de départ : « une version de LibreOffice avec le Copilot
dedans ».

Il y avait deux chemins :

| Chemin | Ce que ça implique | Verdict |
|---|---|---|
| Recompiler LibreOffice (fork C++) | ~40 Go de sources, Visual Studio + Cygwin, 4 à 8 h de compilation, à refaire à chaque mise à jour de LibreOffice | Écarté |
| Extension `.oxt` (UNO + Python) | Un fichier de 42 Ko, s'installe en 3 secondes, survit aux mises à jour | **Retenu** |

Le point important : **une extension n'est pas un « plugin de seconde
zone »**. Elle utilise exactement les mêmes points d'accroche internes que
les panneaux natifs de LibreOffice. Le deck LibreCopilot est un vrai deck,
le sous-menu est un vrai sous-menu.

Et pour obtenir littéralement « une version de LibreOffice avec ça
dedans », il suffit d'installer l'extension en mode *partagé* :

```bash
powershell -File build.ps1 -Shared
```

Elle est alors pré-installée pour **tous** les comptes de la machine. C'est
la façon dont les distributeurs de LibreOffice (mairies, écoles…)
personnalisent leur build.

---

## 2. Ce qu'est une extension LibreOffice, concrètement

Un fichier `.oxt` est **un fichier ZIP renommé**. Rien de plus.

Dedans, LibreOffice s'attend à trouver :

```
librecopilot.oxt (= un zip)
├── description.xml        ← carte d'identité (nom, version, éditeur)
├── META-INF/manifest.xml  ← sommaire : « voici mes fichiers et leur type »
├── registry/*.xcu         ← formulaires de déclaration (voir §3)
├── librecopilot_main.py      ← le code qui s'enregistre auprès de LibreOffice
├── pythonpath/librecopilot/  ← le reste du code Python
└── icons/*.png
```

Deux choses à savoir :

- **`pythonpath/` est magique.** LibreOffice ajoute automatiquement ce
  dossier au chemin d'import Python. C'est pour ça que `librecopilot_main.py`
  peut écrire `from librecopilot import handler` sans bidouille.
- **Le Python est celui de LibreOffice** (embarqué dans
  `C:\Program Files\LibreOffice\program\python.exe`). On ne peut **pas**
  faire `pip install`. D'où : zéro dépendance externe, uniquement la
  bibliothèque standard (`urllib`, `json`, `threading`).

---

## 3. UNO : la « prise électrique » de LibreOffice

UNO est le système de communication interne de LibreOffice. Deux idées
suffisent :

1. **Un service** = un composant qu'on demande par son nom.
   `ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)`
   veut dire « donne-moi le bureau ».
2. **Une interface** = un contrat. Si ma classe Python déclare
   `XContextMenuInterceptor`, LibreOffice sait qu'il peut l'appeler quand
   quelqu'un fait un clic droit.

Le code Python n'est donc pas « lancé » par nous. Il est **enregistré**,
puis LibreOffice l'appelle au bon moment. Un peu comme un standard
téléphonique : on laisse son numéro, on ne décroche que quand ça sonne.

### Les fichiers `.xcu` : les formulaires de déclaration

Un `.xcu` est un fichier XML qui dit à LibreOffice « ajoute ça à ta
configuration ». Un par point d'accroche :

| Fichier | Ce qu'il déclare |
|---|---|
| `Sidebar.xcu` | Le deck « LibreCopilot » et son panneau, visibles uniquement dans Writer |
| `Factories.xcu` | « Quand tu veux fabriquer ce panneau, appelle telle classe Python » |
| `ProtocolHandler.xcu` | « Les URL `org.librecopilot:…` sont pour moi » |
| `Jobs.xcu` | « Réveille-moi au démarrage de LibreOffice » |
| `Addons.xcu` | Le menu « LibreCopilot » et la barre d'outils |

---

## 4. Les quatre points d'entrée du code

### a. Le démarrage — `bootstrap.py`

`Jobs.xcu` demande à LibreOffice d'exécuter cette classe à l'événement
`onFirstVisibleTask` (quand la première fenêtre s'affiche).

Elle fait deux choses :
- elle s'abonne au *GlobalEventBroadcaster* (le haut-parleur qui annonce
  « un document vient d'être ouvert ») ;
- pour chaque document Writer, elle branche le menu contextuel.

La fonction `ensure()` est **idempotente** : on peut l'appeler dix fois,
elle ne s'exécute qu'une. Elle est aussi appelée depuis le panneau et le
gestionnaire de protocole — ceinture et bretelles, au cas où le job ne se
déclencherait pas.

### b. Le clic droit — `contextmenu.py`

C'est un **intercepteur**. LibreOffice construit son menu contextuel, puis
nous le passe avant de l'afficher. On insère notre sous-menu en position 0,
puis on répond `CONTINUE_MODIFIED` (« continue, mais avec ma version »).

Le menu est décrit de façon déclarative dans `menu_tree()` :

```python
items.append((tr("act_translate"), None, translate))
#              libellé              URL   sous-menu
```

Chaque entrée pointe vers une URL du genre
`org.librecopilot:translate?language=Fran%C3%A7ais`.

### c. Le clic sur une entrée — `handler.py`

Exactement comme `mailto:` ouvre ton client mail, on a créé notre propre
schéma d'URL. `ProtocolHandler.xcu` dit à LibreOffice : « tout ce qui
commence par `org.librecopilot:`, envoie-le moi ».

`handler.py` décode l'URL (`translate` + `{language: "Français"}`) et
lance l'action. Petite subtilité : **si le volet est ouvert**, il lui
délègue le travail pour que tu voies le texte se générer en direct ;
sinon il affiche une barre de progression discrète.

### d. Le volet latéral — `factory.py` + `panel.py`

Le plus délicat. LibreOffice ne sait pas afficher un fichier d'interface
tout fait dans le volet latéral : il faut **construire les boutons un par
un** en code.

- `factory.py` : LibreOffice appelle `createUIElement()` en fournissant la
  fenêtre parente. On répond avec un objet panneau.
- `panel.py` : crée un conteneur, y ajoute boutons / listes / zones de
  texte, et **recalcule leurs positions à chaque redimensionnement** (la
  méthode `_layout()`). C'est de la mise en page manuelle, en pixels.

---

## 5. Le cœur : ne jamais figer l'interface

C'est le point d'architecture le plus important.

**Le problème.** Un appel au modèle prend 10 à 30 secondes. Si on
l'exécute sur le fil principal, LibreOffice gèle complètement. Mais si on
l'exécute sur un fil secondaire, on n'a **pas le droit** de modifier le
document depuis ce fil (LibreOffice plante ou corrompt les données).

**La solution**, dans `runner.py` et `mainthread.py` :

```
Fil principal   : lit la sélection, prépare le prompt
      ↓
Fil secondaire  : appelle llama.cpp (streaming HTTP)
      ↓  (pont AsyncCallback)
Fil principal   : écrit le résultat dans le document
```

Le pont s'appelle `com.sun.star.awt.AsyncCallback` : c'est un service qui
poste un message dans la file d'événements de LibreOffice. Le fil
secondaire dépose sa fonction, le fil principal l'exécute quand il a fini
ce qu'il faisait.

Détail pratique : ce service ne sait pas transporter un objet Python
arbitraire. On garde donc les fonctions dans une file interne
(`collections.deque`) et on n'envoie qu'un signal vide.

---

## 6. La partie IA

### Le client — `llm.py`

`llama-server` expose la même API qu'OpenAI. On appelle
`POST /v1/chat/completions` avec `"stream": true`, et on lit la réponse
ligne par ligne (format SSE : chaque ligne commence par `data: `).

Un objet `CancelToken` permet au bouton « Arrêter » d'interrompre la
lecture au milieu.

### Les consignes — `actions.py`

Chaque action (reformuler, traduire, en tableau…) est un objet qui
déclare : son libellé, sa consigne, et surtout son **mode de sortie**.

| Mode | Ce que le modèle renvoie | Ce qu'on en fait |
|---|---|---|
| `text` | du texte brut | remplace la sélection |
| `insert` | du texte brut | insère au curseur |
| `table` | du JSON `{header, rows}` | construit un vrai tableau Writer |
| `blocks` | du JSON `{page, blocks[]}` | applique styles, listes, tableaux, marges |
| `show` | du texte | affiche dans le volet, ne touche pas au document |

Le prompt système est très strict (« réponds UNIQUEMENT par le texte
transformé, aucun commentaire »), parce qu'un modèle local a tendance à
bavarder. Et comme il bavarde quand même parfois, `clean_text()` et
`parse_json()` nettoient derrière : retrait des ``` ```` ``, des guillemets
d'encadrement, extraction du JSON au milieu d'une phrase.

### L'écriture dans le document — `docops.py`

C'est là que se joue la différence entre « coller du Markdown » et faire de
la **vraie édition augmentée**.

- `apply_blocks()` transforme `{"type": "heading", "level": 1}` en un
  paragraphe portant le style Writer *Heading 1*. Pas du gras 18 pt :
  le vrai style, celui qui alimente la table des matières.
- `build_table()` crée un objet `com.sun.star.text.TextTable`, met la
  première ligne en gras et active la répétition d'en-tête.
- `apply_page_settings()` change orientation, marges et colonnes sur le
  style de page.
- `insert_rich()` interprète `**gras**` et `*italique*` en vraie mise en
  forme de caractère.

Et surtout, **tout est encapsulé dans un contexte d'annulation** :

```python
with docops.undo_context(model, "LibreCopilot : Reformuler"):
    ...
```

Résultat : un seul `Ctrl+Z` annule toute la transformation, même si elle a
créé quinze paragraphes et deux tableaux. C'est ce qui rend l'outil
utilisable sans stress.

---

## 7. Les cinq pièges rencontrés (et leur solution)

Ce sont les moments où ça ne marchait pas. Les plus instructifs.

**1. `unopkg` refusait le paquet : « Zip entry has an invalid name ».**
La commande PowerShell standard pour zipper écrit les chemins avec des
antislashs (`registry\Addons.xcu`). Le format ZIP exige des slashs.
→ Archive construite à la main dans `build.ps1`, avec `.Replace('\', '/')`.

**2. Le panneau restait vide.**
Mon `Factories.xcu` déclarait la fabrique au mauvais endroit. En
inspectant le fichier de configuration de LibreOffice lui-même
(`share/registry/main.xcd`), j'ai vu qu'il fallait un niveau
supplémentaire : `Registered` → `UIElementFactories` → notre entrée.
→ Leçon : la configuration interne de LibreOffice est lisible, c'est la
documentation la plus fiable.

**3. La liste des langues restait vide.**
`StringItemList` attend un tableau *de chaînes*. Python envoie un tableau
*d'objets quelconques*. → Passage par
`uno.invoke(model, "setPropertyValue", (key, uno.Any("[]string", …)))`.

**4. Le menu contextuel s'ajoutait trois fois.**
J'identifiais les documents avec `id(controller)`. Mais UNO crée un nouvel
objet Python à chaque événement, donc un nouvel identifiant à chaque fois.
→ Comparaison directe des objets UNO (`==`), qui compare bien le document
sous-jacent.

**5. Les listes à puces ne s'appliquaient pas.**
J'utilisais le style `List Bullet`… qui n'existe pas dans LibreOffice.
Après inspection : les styles s'appellent `List 1`…`List 5`, et surtout la
puce ne vient **pas** du style de paragraphe mais d'un *style de liste*
séparé (`NumberingStyleName`).
→ `StyleResolver` interroge maintenant les styles réellement présents dans
le document et choisit le premier candidat disponible. Bonus : ça marche
aussi sur un `.docx` importé, qui a d'autres noms de styles.

---

## 8. Comment c'est testé

Deux niveaux, tous deux exécutables en une commande.

### Tests unitaires — 39 vérifications, ~2 secondes, sans IA

```bash
"C:\Program Files\LibreOffice\program\python.exe" tests/unit_test.py
```

Ils couvrent la logique pure : encodage des URL (y compris « Français » et
« 中文 »), cohérence du menu, nettoyage des réponses, extraction du JSON
même noyé dans du bavardage, lecture du flux SSE, construction des prompts.

### Tests d'intégration — 20 vérifications, avec le vrai modèle

On lance LibreOffice avec un port d'écoute, puis un script s'y connecte,
sélectionne du texte, déclenche une commande et **vérifie le document
résultant** :

```bash
"C:\Program Files\LibreOffice\program\soffice.exe" --norestore --accept="socket,host=127.0.0.1,port=2002;urp;"
"C:\Program Files\LibreOffice\program\python.exe" tests/integration_test.py
```

Ce qui est vérifié : la correction remplace bien le paragraphe, un seul
`Ctrl+Z` restaure l'original, le tableau généré est un vrai tableau à 4
colonnes avec en-tête en gras, les styles `Heading 1/2`, `List 1`,
`Quotations` sont appliqués, la traduction conserve les montants, et une
commande sans sélection ne bloque jamais l'interface.

---

## 9. Carte du projet

```
librecopilot/
├── build.ps1                    Construit le .oxt et l'installe
├── README.md                    Présentation publique du projet
├── COMMENT-CA-MARCHE.md         Ce document
├── LICENSE                      MPL-2.0
├── build/librecopilot.oxt       Le paquet final (42 Ko)
├── src/
│   ├── description.xml          Carte d'identité
│   ├── META-INF/manifest.xml    Sommaire du paquet
│   ├── librecopilot_main.py     Enregistre les 3 composants auprès d'UNO
│   ├── registry/                Les 5 formulaires de déclaration
│   ├── icons/                   Étincelles générées par script
│   └── pythonpath/librecopilot/
│       ├── bootstrap.py         Démarrage, branchement des documents
│       ├── contextmenu.py       Sous-menu du clic droit
│       ├── handler.py           Décodage des URL de commande
│       ├── factory.py           Fabrique du volet latéral
│       ├── panel.py             Interface du volet (boutons, mise en page)
│       ├── settings_dialog.py   Fenêtre de réglages
│       ├── dialogs.py           Saisie d'instruction libre
│       ├── runner.py            Chef d'orchestre : lit → génère → écrit
│       ├── mainthread.py        Pont entre les fils d'exécution
│       ├── llm.py               Client llama.cpp (streaming, annulation)
│       ├── actions.py           Catalogue des actions et des prompts
│       ├── docops.py            Écriture réelle dans Writer
│       ├── config.py            Réglages (JSON dans ton profil)
│       ├── strings.py           Libellés FR / EN
│       ├── uihelper.py          Fabrication des contrôles graphiques
│       └── logutil.py           Journal de diagnostic
├── tests/
│   ├── unit_test.py             39 vérifications sans IA
│   ├── integration_test.py      20 vérifications avec le vrai modèle
│   └── demo.fodt                Document de test
└── tools/
    ├── make_icons.ps1           Génère les PNG
    └── screenshot.ps1           Capture la fenêtre LibreOffice
```

---

## 10. Où modifier quoi

| Tu veux… | Ouvre… |
|---|---|
| Ajouter une action IA | `actions.py` — copie un objet `Action`, puis ajoute son id dans `MENU_ORDER` / `PANEL_ORDER` |
| Changer une consigne donnée au modèle | `actions.py`, champ `instruction` |
| Renommer un bouton | `strings.py` |
| Réorganiser le volet | `panel.py`, méthode `_layout()` |
| Changer l'ordre du clic droit | `contextmenu.py`, `menu_tree()` |
| Ajouter un style Writer | `docops.py`, dictionnaires `PARA_STYLES` / `NUMBERING_STYLES` |
| Changer les réglages par défaut | `config.py`, `DEFAULTS` |

Après toute modification :

```bash
powershell -File build.ps1
```

Le script vérifie la syntaxe Python **avant** de packager (ça évite de
découvrir une faute de frappe après le redémarrage de LibreOffice),
reconstruit les icônes, ferme LibreOffice et réinstalle.

### En cas de pépin

Les erreurs d'une extension sont silencieuses dans l'interface. D'où le
journal :

```
%APPDATA%\LibreOffice\4\user\librecopilot.log
```

Chaque action y laisse une trace (commande reçue, appel au serveur, taille
de la réponse, blocs interprétés, erreurs avec la pile complète).

---

## 11. Ce qui reste à faire

- **Calc et Impress.** Toute la mécanique (protocole, volet, menu) est
  générique ; seul `docops.py` est spécifique à Writer. Il faudrait un
  `docops_calc.py` pour les plages de cellules.
- **Suivi des modifications.** Appliquer les résultats en mode « révision »
  pour accepter/refuser phrase par phrase.
- **Aperçu avant application.** Aujourd'hui l'action modifie directement le
  document (annulable). Un mode « propose puis j'accepte » serait plus doux
  sur les gros blocs.
- **RAG sur le document.** Actuellement on envoie une fenêtre de texte
  autour du curseur (`context_chars`, 1200 par défaut). Sur un document de
  80 pages, un index vectoriel serait plus pertinent.
