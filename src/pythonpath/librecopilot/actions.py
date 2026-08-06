# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Catalogue des actions IA et construction des prompts.

Chaque action déclare :
  id      : identifiant utilisé dans les URL de commande (copilot:<id>)
  label   : clé de traduction (strings.py)
  mode    : text | insert | table | blocks | show
  needs   : selection | cursor
"""

import json
import re

from . import strings

# --------------------------------------------------------------------------
# Modes de sortie
# --------------------------------------------------------------------------
TEXT = "text"        # remplace la sélection par du texte
INSERT = "insert"    # insère au curseur
TABLE = "table"      # JSON -> tableau Writer
BLOCKS = "blocks"    # JSON -> paragraphes stylés / listes / tableaux / page
SHOW = "show"        # affiché dans le volet uniquement


SYSTEM_TEXT = (
    "Tu es un assistant d'édition intégré à un traitement de texte. "
    "Tu transformes le texte fourni par l'utilisateur.\n"
    "RÈGLES STRICTES :\n"
    "- Réponds UNIQUEMENT par le texte transformé, prêt à être collé.\n"
    "- Aucun commentaire, aucune introduction, aucune conclusion, "
    "aucune balise de code, aucun guillemet d'encadrement.\n"
    "- Conserve la langue du texte source sauf demande contraire explicite.\n"
    "- Conserve le sens, les noms propres, les chiffres et les unités.\n"
    "- Sépare les paragraphes par un saut de ligne simple. "
    "Tu peux utiliser **gras** et *italique*, rien d'autre."
)

SYSTEM_JSON = (
    "Tu es un assistant de mise en forme intégré à un traitement de texte. "
    "Tu réponds UNIQUEMENT par un objet JSON valide, sans texte autour et "
    "sans balise de code."
)

BLOCKS_SCHEMA = (
    "Schéma attendu :\n"
    "{\n"
    '  "page": {"orientation": "portrait|landscape",\n'
    '           "margins_mm": {"top": 20, "bottom": 20, "left": 25, '
    '"right": 25},\n'
    '           "columns": 1},\n'
    '  "blocks": [\n'
    '    {"type": "heading", "level": 1, "text": "Titre"},\n'
    '    {"type": "paragraph", "text": "Texte avec **gras**.", '
    '"align": "justify"},\n'
    '    {"type": "list", "ordered": false, "items": ["Point 1", "Point 2"]},\n'
    '    {"type": "table", "header": ["Col A", "Col B"], '
    '"rows": [["a1", "b1"]]},\n'
    '    {"type": "quote", "text": "Citation"},\n'
    '    {"type": "code", "text": "ligne1\\nligne2"}\n'
    "  ]\n"
    "}\n"
    'La clé "page" est facultative : ne l\'inclus que si la mise en page '
    "de la page doit réellement changer."
)

TABLE_SCHEMA = (
    "Schéma attendu :\n"
    '{"header": ["Colonne 1", "Colonne 2"], '
    '"rows": [["v1", "v2"], ["v3", "v4"]]}\n'
    "Toutes les lignes doivent avoir le même nombre de colonnes. "
    "N'invente pas de données absentes du texte source ; laisse une chaîne "
    "vide si l'information manque."
)


class Action(object):

    def __init__(self, ident, label_key, mode, needs="selection",
                 instruction="", system=None, schema=None, param=None,
                 menu=True, temperature=None):
        self.id = ident
        self.label_key = label_key
        self.mode = mode
        self.needs = needs
        self.instruction = instruction
        self.system = system
        self.schema = schema
        self.param = param          # "language" | "tone" | "prompt" | None
        self.menu = menu
        self.temperature = temperature

    @property
    def label(self):
        return strings.t(self.label_key)


ACTIONS = [
    Action("rewrite", "act_rewrite", TEXT,
           instruction="Réécris le texte pour qu'il soit plus clair, fluide "
                       "et naturel, sans changer le fond ni la longueur "
                       "approximative."),
    Action("fix", "act_fix", TEXT, temperature=0.1,
           instruction="Corrige l'orthographe, la grammaire, la conjugaison, "
                       "la ponctuation et la typographie. Ne reformule pas, "
                       "ne change pas le style : corrige uniquement les "
                       "fautes."),
    Action("shorten", "act_shorten", TEXT,
           instruction="Raccourcis le texte d'environ 40 %% en gardant toutes "
                       "les informations essentielles."),
    Action("expand", "act_expand", TEXT,
           instruction="Développe le texte en ajoutant des précisions utiles "
                       "et des transitions, sans inventer de faits ni de "
                       "chiffres."),
    Action("summarize", "act_summarize", TEXT,
           instruction="Résume le texte en quelques phrases denses qui en "
                       "restituent les points clés."),
    Action("translate", "act_translate", TEXT, param="language",
           temperature=0.2,
           instruction="Traduis intégralement le texte en %(language)s. "
                       "Rends uniquement la traduction, en conservant la "
                       "mise en forme des paragraphes."),
    Action("tone", "act_tone", TEXT, param="tone",
           instruction="Réécris le texte sur un ton %(tone)s, en conservant "
                       "le sens et les informations."),
    Action("to_table", "act_table", TABLE, temperature=0.1,
           system=SYSTEM_JSON, schema=TABLE_SCHEMA,
           instruction="Structure le texte suivant sous forme de tableau. "
                       "Déduis les colonnes pertinentes à partir du contenu."),
    Action("to_list", "act_list", BLOCKS,
           system=SYSTEM_JSON, schema=BLOCKS_SCHEMA,
           instruction="Transforme le texte en une liste à puces claire et "
                       "hiérarchisée. Utilise uniquement des blocs de type "
                       '"list", éventuellement précédés d\'un "heading".'),
    Action("format", "act_format", BLOCKS,
           system=SYSTEM_JSON, schema=BLOCKS_SCHEMA,
           instruction="Restructure et met en forme le texte : titres de "
                       "niveau adapté, paragraphes, listes et tableaux là où "
                       "c'est pertinent. Ne supprime aucune information et "
                       "n'en invente aucune. N'inclus pas la clé \"page\"."),
    Action("layout", "act_format", BLOCKS, menu=False,
           system=SYSTEM_JSON, schema=BLOCKS_SCHEMA,
           instruction="Applique la mise en page demandée par l'utilisateur "
                       "au texte fourni. Tu peux modifier la clé \"page\" "
                       "(orientation, marges, colonnes) et restructurer les "
                       "blocs."),
    Action("title", "act_title", INSERT, needs="selection", temperature=0.5,
           instruction="Propose un titre court et percutant pour ce texte. "
                       "Réponds uniquement par le titre."),
    Action("continue", "act_continue", INSERT, needs="cursor",
           temperature=0.6,
           instruction="Poursuis la rédaction du document à partir du "
                       "contexte fourni, dans le même style et la même "
                       "langue. Rédige un à trois paragraphes."),
    Action("explain", "act_explain", SHOW,
           system="Tu es un assistant de lecture. Tu expliques clairement, "
                  "en français, le texte fourni.",
           instruction="Explique ce texte simplement : de quoi il parle, "
                       "ce qu'il implique, et les points d'attention."),
    Action("custom", "act_custom", TEXT, param="prompt", menu=True,
           instruction="Applique cette consigne au texte : %(prompt)s"),
    Action("ask", "act_ask", SHOW, param="prompt", needs="cursor", menu=False,
           system="Tu es l'assistant d'un traitement de texte. Tu réponds de "
                  "façon concise et directement exploitable.",
           instruction="%(prompt)s"),
]

BY_ID = {a.id: a for a in ACTIONS}

# Ordre d'affichage dans le menu contextuel et le volet
MENU_ORDER = ["rewrite", "fix", "summarize", "shorten", "expand",
              "translate", "tone", "to_table", "to_list", "format",
              "explain", "custom"]

PANEL_ORDER = ["rewrite", "fix", "summarize", "translate",
               "to_table", "to_list", "format", "shorten"]


def get(ident):
    return BY_ID.get(ident)


# --------------------------------------------------------------------------
# Construction des messages
# --------------------------------------------------------------------------

def build_messages(action, cfg, payload):
    """payload : {text, context, language, tone, prompt}"""
    system = action.system or (
        SYSTEM_JSON if action.mode in (TABLE, BLOCKS) else SYSTEM_TEXT)
    override = (cfg.get("system_prompt") or "").strip()
    if override and action.mode not in (TABLE, BLOCKS):
        system = override

    values = {
        "language": payload.get("language") or cfg.get("target_language"),
        "tone": payload.get("tone") or cfg.get("tone"),
        "prompt": payload.get("prompt") or "",
    }
    try:
        instruction = action.instruction % values
    except (KeyError, ValueError):
        instruction = action.instruction

    parts = [instruction]
    if action.schema:
        parts.append("\n" + action.schema)

    context = (payload.get("context") or "").strip()
    if context:
        parts.append("\n--- CONTEXTE DU DOCUMENT (ne pas répéter) ---\n"
                     + context)

    text = (payload.get("text") or "").strip()
    if text:
        parts.append("\n--- TEXTE À TRAITER ---\n" + text)
    elif action.needs == "cursor":
        parts.append("\n(Le document est vide ou le curseur est en début de "
                     "document.)")

    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n".join(parts)},
    ]


# --------------------------------------------------------------------------
# Nettoyage des réponses
# --------------------------------------------------------------------------

_FENCE = re.compile(r"^\s*```[a-zA-Z0-9_-]*\s*\n(.*?)\n?\s*```\s*$", re.S)


def clean_text(raw):
    """Retire les balises de code et guillemets d'encadrement parasites."""
    if not raw:
        return ""
    out = raw.strip()
    match = _FENCE.match(out)
    if match:
        out = match.group(1).strip()
    # Certains modèles encadrent la réponse entière de guillemets.
    if len(out) > 2 and out[0] in "«\"'" and out[-1] in "»\"'":
        inner = out[1:-1]
        if inner.count('"') == 0 or out[0] == "«":
            out = inner.strip()
    return out


def parse_json(raw):
    """Extrait un objet JSON d'une réponse de modèle. None si impossible."""
    if not raw:
        return None
    text = raw.strip()
    match = _FENCE.match(text)
    if match:
        text = match.group(1).strip()
    try:
        return json.loads(text)
    except ValueError:
        pass
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    in_string = False
    escape = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start:index + 1])
                except ValueError:
                    return None
    return None
