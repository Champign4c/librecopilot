# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Test d'intégration bout en bout du Copilot dans Writer.

À lancer avec le Python embarqué de LibreOffice, LibreOffice ayant été
démarré avec :

    soffice --norestore --accept="socket,host=127.0.0.1,port=2002;urp;"

Chaque scénario repart d'une copie propre de demo.fodt, déclenche une
commande Copilot via le gestionnaire de protocole, et vérifie l'effet réel
sur le document (texte, styles de paragraphe, tableaux).
"""

import os
import sys
import time

import uno
import unohelper
from com.sun.star.beans import PropertyValue

PORT = 2002
HERE = os.path.dirname(os.path.abspath(__file__))
DOC = os.path.join(HERE, "demo.fodt")
TIMEOUT = 240

PROTOCOL = "org.librecopilot:"


# --------------------------------------------------------------------------
# Connexion / document
# --------------------------------------------------------------------------

def connect(retries=40):
    local = uno.getComponentContext()
    resolver = local.ServiceManager.createInstanceWithContext(
        "com.sun.star.bridge.UnoUrlResolver", local)
    url = ("uno:socket,host=127.0.0.1,port=%d;urp;"
           "StarOffice.ComponentContext" % PORT)
    for _ in range(retries):
        try:
            return resolver.resolve(url)
        except Exception:
            time.sleep(1)
    raise RuntimeError("Connexion UNO impossible sur le port %d" % PORT)


def open_doc(ctx, path):
    desktop = ctx.ServiceManager.createInstanceWithContext(
        "com.sun.star.frame.Desktop", ctx)
    prop = PropertyValue()
    prop.Name = "Hidden"
    prop.Value = False
    doc = desktop.loadComponentFromURL(
        unohelper.systemPathToFileUrl(path), "_blank", 0, (prop,))
    time.sleep(2)
    return doc


def close_doc(doc):
    try:
        doc.setModified(False)
        doc.close(False)
    except Exception:
        pass


def paragraphs(doc):
    out = []
    enum = doc.getText().createEnumeration()
    while enum.hasMoreElements():
        element = enum.nextElement()
        if element.supportsService("com.sun.star.text.Paragraph"):
            out.append(element)
    return out


def para_styles(doc):
    return [p.ParaStyleName for p in paragraphs(doc)]


def index_of(doc, needle):
    for i, para in enumerate(paragraphs(doc)):
        if needle in para.getString():
            return i
    raise RuntimeError("Paragraphe introuvable : %r" % needle)


def select_paragraph(doc, index):
    para = paragraphs(doc)[index]
    cursor = doc.getText().createTextCursorByRange(para)
    doc.getCurrentController().select(cursor)
    return para.getString()


def dispatch(ctx, doc, command):
    helper = ctx.ServiceManager.createInstanceWithContext(
        "com.sun.star.frame.DispatchHelper", ctx)
    frame = doc.getCurrentController().getFrame()
    helper.executeDispatch(frame, PROTOCOL + command, "", 0, ())


def wait_for_change(getter, before, timeout=TIMEOUT):
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(1)
        try:
            now = getter()
        except Exception:
            continue
        if now != before:
            return now
    return None


def tables(doc):
    handle = doc.getTextTables()
    return [handle.getByIndex(i) for i in range(handle.getCount())]


# --------------------------------------------------------------------------
# Assertions
# --------------------------------------------------------------------------

RESULTS = []


def check(name, condition, detail=""):
    ok = bool(condition)
    RESULTS.append((name, ok))
    print("  [%s] %s%s" % ("OK   " if ok else "ECHEC", name,
                           ("  " + detail) if detail else ""))
    return ok


# --------------------------------------------------------------------------
# Scénarios
# --------------------------------------------------------------------------

def scenario_fix(ctx):
    print("\n1) Corriger (mode texte) + annulation groupée")
    doc = open_doc(ctx, DOC)
    try:
        idx = index_of(doc, "bcp")
        before = select_paragraph(doc, idx)
        print("   avant : %s" % before)
        dispatch(ctx, doc, "fix")
        after = wait_for_change(lambda: paragraphs(doc)[idx].getString(),
                                before)
        print("   après : %s" % after)
        check("le paragraphe est remplacé", bool(after))
        check("les fautes sont corrigées",
              bool(after) and "bcp" not in after and "fote" not in after)

        doc.getUndoManager().undo()
        time.sleep(1)
        restored = paragraphs(doc)[idx].getString()
        check("un seul Ctrl+Z restaure l'original",
              restored.strip() == before.strip())
    finally:
        close_doc(doc)


def scenario_table(ctx):
    print("\n2) Transformer la sélection en tableau (JSON -> TextTable)")
    doc = open_doc(ctx, DOC)
    try:
        select_paragraph(doc, index_of(doc, "Alpha propose"))
        dispatch(ctx, doc, "to_table")
        count = wait_for_change(lambda: len(tables(doc)), 0)
        ok = bool(count)
        check("un tableau Writer est créé", ok)
        if ok:
            table = tables(doc)[-1]
            names = table.getCellNames()
            header = [table.getCellByName(n).getString()
                      for n in names if n.endswith("1")]
            rows = len(set(n[1:] for n in names))
            print("   %d cellules — en-têtes : %s"
                  % (len(names), " | ".join(header)))
            check("au moins 3 colonnes", len(header) >= 3,
                  "(%d)" % len(header))
            check("au moins 3 lignes", rows >= 3, "(%d)" % rows)
            check("la ligne d'en-tête est en gras",
                  _header_is_bold(table, names))
    finally:
        close_doc(doc)


def _header_is_bold(table, names):
    from com.sun.star.awt.FontWeight import BOLD
    for name in names:
        if not name.endswith("1"):
            continue
        cursor = table.getCellByName(name).getText().createTextCursor()
        cursor.gotoStart(False)
        cursor.gotoEnd(True)
        if cursor.CharWeight == BOLD:
            return True
    return False


def select_all(doc):
    text = doc.getText()
    cursor = text.createTextCursor()
    cursor.gotoStart(False)
    cursor.gotoEnd(True)
    doc.getCurrentController().select(cursor)
    return cursor.getString()


def scenario_blocks_engine(ctx):
    """Moteur de rendu des blocs, testé sans passer par le modèle."""
    print("\n3) Moteur de mise en forme (blocs -> styles Writer)")
    sys.path.insert(0, os.path.join(os.path.dirname(HERE),
                                    "src", "pythonpath"))
    from librecopilot import docops

    doc = open_doc(ctx, DOC)
    try:
        text = doc.getText()
        cursor = text.createTextCursor()
        cursor.gotoStart(False)
        cursor.gotoEnd(True)
        blocks = [
            {"type": "heading", "level": 1, "text": "Synthèse des offres"},
            {"type": "paragraph", "text": "Trois offres **comparées**.",
             "align": "justify"},
            {"type": "list", "ordered": False,
             "items": ["Alpha : 12 400 €", "Beta : 9 800 €",
                       "Gamma : 15 200 €"]},
            {"type": "table", "header": ["Offre", "Prix"],
             "rows": [["Alpha", "12 400"], ["Beta", "9 800"]]},
            {"type": "heading", "level": 2, "text": "Recommandation"},
            {"type": "quote", "text": "Alpha offre le meilleur compromis."},
        ]
        with docops.undo_context(doc, "Test"):
            docops.apply_blocks(doc, cursor, blocks)
        time.sleep(1)

        styles = para_styles(doc)
        lists = [p.NumberingStyleName for p in paragraphs(doc)
                 if p.NumberingStyleName]
        print("   styles obtenus : %s" % ", ".join(sorted(set(styles))))
        print("   styles de liste : %s" % ", ".join(sorted(set(lists))))
        check("titre de niveau 1 appliqué", "Heading 1" in styles)
        check("titre de niveau 2 appliqué", "Heading 2" in styles)
        check("liste à puces réellement numérotée", len(lists) >= 3,
              "(%d paragraphes)" % len(lists))
        check("citation appliquée", "Quotations" in styles)
        check("tableau inséré dans le flux", len(tables(doc)) == 1)
        check("le gras **…** est interprété", _has_bold_run(doc))
        doc.getUndoManager().undo()
        time.sleep(1)
        check("le rendu des blocs s'annule en une fois",
              "Alpha propose" in doc.getText().getString())
    finally:
        close_doc(doc)


def _has_bold_run(doc):
    from com.sun.star.awt.FontWeight import BOLD
    for para in paragraphs(doc):
        runs = para.createEnumeration()
        while runs.hasMoreElements():
            run = runs.nextElement()
            try:
                if run.CharWeight == BOLD and run.getString().strip():
                    return True
            except Exception:
                continue
    return False


def scenario_format(ctx):
    print("\n4) Structurer et mettre en forme le document (IA)")
    doc = open_doc(ctx, DOC)
    try:
        select_all(doc)
        before = para_styles(doc)
        dispatch(ctx, doc, "format")
        after = wait_for_change(lambda: para_styles(doc), before)
        styles = after or para_styles(doc)
        print("   styles obtenus : %s" % ", ".join(sorted(set(styles))))
        structured = [s for s in styles
                      if s.startswith("Heading") or s.startswith("List")
                      or s == "Quotations"]
        check("l'IA produit une structure stylée",
              bool(structured) or len(tables(doc)) > 0,
              "(%s)" % ", ".join(sorted(set(structured))))
    finally:
        close_doc(doc)


def scenario_translate(ctx):
    print("\n5) Traduire la sélection")
    doc = open_doc(ctx, DOC)
    try:
        idx = index_of(doc, "Alpha propose")
        before = select_paragraph(doc, idx)
        dispatch(ctx, doc, "translate?language=English")
        after = wait_for_change(lambda: paragraphs(doc)[idx].getString(),
                                before)
        print("   après : %s" % (after or "")[:150])
        check("le paragraphe est traduit", bool(after))
        lowered = (after or "").lower()
        check("le résultat est en anglais",
              any(word in lowered for word in
                  (" the ", " weeks", " offers", " euros for", " year")))
        check("les montants sont conservés",
              "12" in (after or "") and "9" in (after or ""))
    finally:
        close_doc(doc)


def scenario_no_selection(ctx):
    print("\n6) Sans sélection : pas de blocage de l'interface")
    doc = open_doc(ctx, DOC)
    try:
        cursor = doc.getCurrentController().getViewCursor()
        cursor.gotoStart(False)
        empty = index_of(doc, "Document de démonstration") + 1
        select_paragraph(doc, empty)      # paragraphe vide
        start = time.time()
        dispatch(ctx, doc, "summarize")
        elapsed = time.time() - start
        check("le dispatch rend la main immédiatement", elapsed < 10,
              "(%.1f s)" % elapsed)
        check("le document est intact",
              "Alpha propose" in doc.getText().getString())
    finally:
        close_doc(doc)


def require_server():
    """Échoue vite si le serveur IA est absent ou charge encore son modèle.

    Sans ce contrôle, chaque scénario attendrait sa temporisation complète
    et le diagnostic serait noyé dans les échecs.
    """
    sys.path.insert(0, os.path.join(os.path.dirname(HERE),
                                    "src", "pythonpath"))
    from librecopilot import config, llm

    cfg = dict(config.DEFAULTS)
    profile = os.path.join(os.environ.get("APPDATA", ""), "LibreOffice", "4",
                           "user", "librecopilot.json")
    if os.path.exists(profile):
        try:
            import json
            with open(profile, encoding="utf-8") as fh:
                cfg.update(json.load(fh))
        except Exception:
            pass

    ok, info = llm.health(cfg)
    if not ok:
        print("Serveur IA indisponible sur %s :\n  %s"
              % (cfg["server_url"], info.split("\n")[0]))
        print("\nDémarrez-le puis relancez :")
        print("  llama-server -m modele.gguf --host 127.0.0.1 --port 8080")
        return False
    print("Serveur IA prêt — modèle : %s" % (info or "(non annoncé)"))
    return True


def main():
    if not require_server():
        return 2
    ctx = connect()
    print("Connecté à LibreOffice.")
    for scenario in (scenario_fix, scenario_table, scenario_blocks_engine,
                     scenario_format, scenario_translate,
                     scenario_no_selection):
        try:
            scenario(ctx)
        except Exception as exc:
            RESULTS.append((scenario.__name__, False))
            print("  [ECHEC] %s a levé %s" % (scenario.__name__, exc))

    passed = sum(1 for _, ok in RESULTS if ok)
    print("\n%d/%d vérifications réussies." % (passed, len(RESULTS)))
    for name, ok in RESULTS:
        if not ok:
            print("  - échec : %s" % name)
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
