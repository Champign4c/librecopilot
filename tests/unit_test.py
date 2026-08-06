# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Tests unitaires du Copilot (analyse des commandes, prompts, réponses).

Ne nécessite pas de serveur IA ni de document ouvert, mais s'exécute avec
le Python de LibreOffice (les modules importent `uno`) :

    "C:\\Program Files\\LibreOffice\\program\\python.exe" tests/unit_test.py
"""

import io
import os
import sys

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "src", "pythonpath"))

from librecopilot import actions, contextmenu, llm, strings  # noqa: E402

RESULTS = []


def check(name, condition, detail=""):
    ok = bool(condition)
    RESULTS.append((name, ok))
    print("  [%s] %s%s" % ("OK   " if ok else "ECHEC", name,
                           ("  " + detail) if detail else ""))


# --------------------------------------------------------------------------

def test_commands():
    print("\nURL de commandes")
    url = contextmenu.command("translate", language="Français")
    ident, params = contextmenu.parse_command(url)
    check("aller-retour avec accents", ident == "translate" and
          params.get("language") == "Français", repr(url))

    url = contextmenu.command("translate", language="中文")
    ident, params = contextmenu.parse_command(url)
    check("aller-retour avec idéogrammes",
          params.get("language") == "中文")

    ident, params = contextmenu.parse_command("org.librecopilot:fix")
    check("commande sans paramètre", ident == "fix" and params == {})

    ident, params = contextmenu.parse_command(
        contextmenu.command("tone", tone="professionnel"))
    check("paramètre de ton", params.get("tone") == "professionnel")


def test_menu():
    print("\nArborescence du menu contextuel")
    strings._table = strings.FR
    tree = contextmenu.menu_tree()
    leaves, submenus = [], []

    def walk(items):
        for text, url, children in items:
            if text == contextmenu.SEPARATOR:
                continue
            if children:
                submenus.append(text)
                walk(children)
            else:
                leaves.append((text, url))

    walk(tree)
    check("le menu contient des entrées", len(leaves) >= 12,
          "(%d entrées)" % len(leaves))
    check("chaque entrée a une URL",
          all(url and url.startswith("org.librecopilot:")
              for _, url in leaves))
    check("sous-menus Traduire et Ton", len(submenus) == 2,
          "(%s)" % ", ".join(submenus))
    check("toutes les langues sont proposées",
          sum(1 for text, _ in leaves if text in strings.LANGUAGES)
          == len(strings.LANGUAGES))

    unknown = [url for _, url in leaves
               if contextmenu.parse_command(url)[0] not in actions.BY_ID
               and contextmenu.parse_command(url)[0]
               not in ("panel", "settings", "prompt")]
    check("aucune commande orpheline", not unknown, str(unknown))


def test_clean_text():
    print("\nNettoyage des réponses texte")
    check("bloc de code retiré",
          actions.clean_text("```\nBonjour\n```") == "Bonjour")
    check("bloc de code typé retiré",
          actions.clean_text("```markdown\nBonjour\n```") == "Bonjour")
    check("guillemets français retirés",
          actions.clean_text("« Bonjour »") == "Bonjour")
    check("texte simple préservé",
          actions.clean_text("Bonjour le monde") == "Bonjour le monde")
    check("apostrophes internes préservées",
          actions.clean_text("L'offre d'Alpha") == "L'offre d'Alpha")


def test_parse_json():
    print("\nExtraction du JSON des réponses")
    check("JSON nu",
          actions.parse_json('{"a": 1}') == {"a": 1})
    check("JSON en bloc de code",
          actions.parse_json('```json\n{"a": 1}\n```') == {"a": 1})
    check("JSON précédé de bavardage",
          actions.parse_json('Voici le résultat :\n{"a": 1}\nVoilà.')
          == {"a": 1})
    check("accolade dans une chaîne",
          actions.parse_json('{"a": "} pas la fin", "b": 2}')
          == {"a": "} pas la fin", "b": 2})
    check("JSON invalide -> None",
          actions.parse_json("pas de json ici") is None)
    nested = actions.parse_json(
        '{"blocks": [{"type": "list", "items": ["a", "b"]}]}')
    check("structure imbriquée",
          nested and nested["blocks"][0]["items"] == ["a", "b"])


def test_prompts():
    print("\nConstruction des prompts")
    cfg = {"target_language": "Français", "tone": "professionnel",
           "system_prompt": ""}
    payload = {"text": "Bonjour", "context": "Contexte du document",
               "language": "English"}

    msgs = actions.build_messages(actions.get("translate"), cfg, payload)
    check("deux messages (system + user)", len(msgs) == 2)
    check("la langue cible est injectée", "English" in msgs[1]["content"])
    check("le texte source est inclus", "Bonjour" in msgs[1]["content"])
    check("le contexte est inclus",
          "Contexte du document" in msgs[1]["content"])

    msgs = actions.build_messages(actions.get("to_table"), cfg, payload)
    check("le mode tableau impose un schéma JSON",
          '"header"' in msgs[1]["content"]
          and msgs[0]["content"] == actions.SYSTEM_JSON)

    msgs = actions.build_messages(actions.get("shorten"), cfg, payload)
    check("le pourcentage littéral est préservé",
          "40 %" in msgs[1]["content"])

    msgs = actions.build_messages(actions.get("custom"), cfg,
                                  dict(payload, prompt="Mets au passé"))
    check("l'instruction libre est injectée",
          "Mets au passé" in msgs[1]["content"])

    cfg2 = dict(cfg, system_prompt="Tu es un correcteur.")
    msgs = actions.build_messages(actions.get("rewrite"), cfg2, payload)
    check("le prompt système personnalisé est pris en compte",
          msgs[0]["content"] == "Tu es un correcteur.")
    msgs = actions.build_messages(actions.get("format"), cfg2, payload)
    check("il ne s'applique pas aux modes JSON",
          msgs[0]["content"] == actions.SYSTEM_JSON)


class _FakeResponse(object):
    """Simule la réponse SSE de llama-server."""

    def __init__(self, lines):
        self._lines = [l.encode("utf-8") for l in lines]

    def __iter__(self):
        return iter(self._lines)


def test_stream():
    print("\nLecture du flux SSE")
    lines = [
        'data: {"choices":[{"delta":{"content":"Bon"}}]}\n',
        "\n",
        'data: {"choices":[{"delta":{"content":"jour"}}]}\n',
        ": commentaire ignoré\n",
        'data: {"choices":[{"delta":{}}]}\n',
        "data: [DONE]\n",
    ]
    seen = []
    out = llm._read_stream(_FakeResponse(lines), seen.append, None)
    check("texte reconstitué", out == "Bonjour", repr(out))
    check("fragments transmis au fil de l'eau", seen == ["Bon", "jour"])

    token = llm.CancelToken()
    token.cancel()
    try:
        llm._read_stream(_FakeResponse(lines), seen.append, token)
        check("annulation honorée", False)
    except llm.Cancelled:
        check("annulation honorée", True)

    try:
        llm._read_stream(_FakeResponse(
            ['data: {"error":{"message":"modèle absent"}}\n']), None, None)
        check("erreur serveur remontée", False)
    except llm.LLMError as exc:
        check("erreur serveur remontée", "modèle absent" in str(exc))


def test_actions_catalogue():
    print("\nCohérence du catalogue d'actions")
    check("identifiants uniques",
          len(actions.BY_ID) == len(actions.ACTIONS))
    check("modes valides",
          all(a.mode in (actions.TEXT, actions.INSERT, actions.TABLE,
                         actions.BLOCKS, actions.SHOW)
              for a in actions.ACTIONS))
    check("le volet ne référence que des actions connues",
          all(i in actions.BY_ID for i in actions.PANEL_ORDER))
    check("le menu ne référence que des actions connues",
          all(i in actions.BY_ID for i in actions.MENU_ORDER))
    check("chaque action a un libellé traduit",
          all(a.label_key in strings.FR and a.label_key in strings.EN
              for a in actions.ACTIONS))
    check("les modes JSON portent un schéma",
          all(a.schema for a in actions.ACTIONS
              if a.mode in (actions.TABLE, actions.BLOCKS)))


def main():
    for test in (test_commands, test_menu, test_clean_text, test_parse_json,
                 test_prompts, test_stream, test_actions_catalogue):
        test()
    passed = sum(1 for _, ok in RESULTS if ok)
    print("\n%d/%d vérifications réussies." % (passed, len(RESULTS)))
    for name, ok in RESULTS:
        if not ok:
            print("  - échec : %s" % name)
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
