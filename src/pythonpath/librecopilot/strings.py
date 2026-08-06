# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Libellés de l'interface (français par défaut, anglais en repli)."""

from . import config

FR = {
    "copilot": "LibreCopilot",
    "ai_menu": "LibreCopilot",
    "connected": "Connecté",
    "disconnected": "Hors ligne",
    "checking": "Connexion…",
    "settings": "Réglages",
    "open_panel": "Ouvrir le volet",
    "settings_title": "LibreCopilot — réglages du serveur local",
    "server_url": "URL du serveur llama.cpp",
    "api_key": "Clé d'API (facultatif)",
    "model": "Modèle (vide = auto)",
    "temperature": "Température",
    "max_tokens": "Jetons max",
    "timeout": "Délai d'attente (s)",
    "system_prompt": "Prompt système (vide = défaut)",
    "context_chars": "Contexte document (caractères)",
    "test": "Tester la connexion",
    "ok": "Valider",
    "cancel": "Annuler",
    "language": "Langue",
    "tone": "Ton",
    "instruction": "Votre instruction",
    "instruction_hint": "Ex. : reformule ce paragraphe en trois puces claires…",
    "result": "Résultat",
    "send": "Envoyer",
    "stop": "Arrêter",
    "apply": "Remplacer la sélection",
    "insert": "Insérer au curseur",
    "copy": "Copier",
    "no_selection": "Sélectionnez du texte dans le document, ou saisissez une instruction.",
    "working": "Génération en cours…",
    "done": "Terminé",
    "cancelled": "Annulé",
    "no_result": "Aucun résultat à appliquer.",
    "not_writer": "LibreCopilot fonctionne pour l'instant dans Writer.",
    "error": "Erreur",
    "quick_actions": "Actions rapides",
    # actions
    "act_rewrite": "Reformuler",
    "act_summarize": "Résumer",
    "act_fix": "Corriger",
    "act_translate": "Traduire",
    "act_table": "En tableau",
    "act_list": "En liste",
    "act_format": "Mettre en forme",
    "act_expand": "Développer",
    "act_shorten": "Raccourcir",
    "act_tone": "Changer le ton",
    "act_continue": "Poursuivre la rédaction",
    "act_title": "Proposer un titre",
    "act_explain": "Expliquer",
    "act_custom": "Instruction libre…",
    "act_ask": "Demander à LibreCopilot…",
    "undo_label": "LibreCopilot : %s",
}

EN = {
    "copilot": "LibreCopilot",
    "ai_menu": "LibreCopilot",
    "connected": "Connected",
    "disconnected": "Offline",
    "checking": "Connecting…",
    "settings": "Settings",
    "open_panel": "Open the panel",
    "settings_title": "LibreCopilot — local server settings",
    "server_url": "llama.cpp server URL",
    "api_key": "API key (optional)",
    "model": "Model (empty = auto)",
    "temperature": "Temperature",
    "max_tokens": "Max tokens",
    "timeout": "Timeout (s)",
    "system_prompt": "System prompt (empty = default)",
    "context_chars": "Document context (characters)",
    "test": "Test connection",
    "ok": "OK",
    "cancel": "Cancel",
    "language": "Language",
    "tone": "Tone",
    "instruction": "Your instruction",
    "instruction_hint": "e.g. rewrite this paragraph as three clear bullets…",
    "result": "Result",
    "send": "Send",
    "stop": "Stop",
    "apply": "Replace selection",
    "insert": "Insert at cursor",
    "copy": "Copy",
    "no_selection": "Select text in the document, or type an instruction.",
    "working": "Generating…",
    "done": "Done",
    "cancelled": "Cancelled",
    "no_result": "Nothing to apply.",
    "not_writer": "LibreCopilot currently works in Writer.",
    "error": "Error",
    "quick_actions": "Quick actions",
    "act_rewrite": "Rewrite",
    "act_summarize": "Summarize",
    "act_fix": "Proofread",
    "act_translate": "Translate",
    "act_table": "To table",
    "act_list": "To list",
    "act_format": "Format",
    "act_expand": "Expand",
    "act_shorten": "Shorten",
    "act_tone": "Change tone",
    "act_continue": "Continue writing",
    "act_title": "Suggest a title",
    "act_explain": "Explain",
    "act_custom": "Custom instruction…",
    "act_ask": "Ask LibreCopilot…",
    "undo_label": "LibreCopilot: %s",
}

LANGUAGES = ["Français", "English", "Español", "Deutsch", "Italiano",
             "Português", "Nederlands", "Polski", "العربية", "中文", "日本語"]

TONES = ["professionnel", "formel", "amical", "direct", "commercial",
         "académique", "pédagogique", "enthousiaste", "neutre"]

_table = None


def _detect(ctx):
    ui = config.load(ctx).get("ui_language", "auto")
    if ui == "fr":
        return FR
    if ui == "en":
        return EN
    try:
        loc = ctx.ServiceManager.createInstanceWithContext(
            "com.sun.star.configuration.ConfigurationProvider", ctx)
        # repli simple : on se base sur la locale du process
        import locale
        code = (locale.getdefaultlocale()[0] or "")
        return FR if code.lower().startswith("fr") else EN
    except Exception:
        return FR


def init(ctx):
    global _table
    if _table is None:
        _table = _detect(ctx)
    return _table


def t(key):
    table = _table or FR
    return table.get(key, FR.get(key, key))
