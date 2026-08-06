# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Opérations d'édition sur un document Writer.

Tout passe par ce module afin que :
  * chaque transformation soit annulable en une seule fois (Ctrl+Z) ;
  * le texte structuré renvoyé par l'IA devienne du vrai formatage Writer
    (styles de paragraphe, listes, tableaux, mise en page) et non du
    Markdown collé tel quel.
"""

import re

import uno
from com.sun.star.text.ControlCharacter import PARAGRAPH_BREAK
from com.sun.star.style.ParagraphAdjust import (
    LEFT as ADJ_LEFT, RIGHT as ADJ_RIGHT, CENTER as ADJ_CENTER,
    BLOCK as ADJ_BLOCK)
from com.sun.star.awt.FontWeight import BOLD as W_BOLD, NORMAL as W_NORMAL
from com.sun.star.awt.FontSlant import ITALIC as S_ITALIC, NONE as S_NONE

from . import logutil

WRITER_SERVICE = "com.sun.star.text.TextDocument"

# Les noms de styles varient selon la version et le document (un .docx
# importé n'a pas les mêmes qu'un .odt neuf). On déclare des candidats par
# ordre de préférence et on résout contre les familles réelles du document.
PARA_STYLES = {
    "body": ("Default Paragraph Style", "Standard", "Body Text"),
    "quote": ("Quotations", "Quotation", "Standard"),
    "code": ("Preformatted Text", "Standard"),
    "bullet": ("List Bullet", "List 1", "List Contents", "Standard"),
    "number": ("List Number", "Numbering 1", "List Contents", "Standard"),
}
for _level in range(1, 7):
    PARA_STYLES["h%d" % _level] = ("Heading %d" % _level, "Heading", "Standard")

# Styles de liste (famille NumberingStyles) : c'est eux qui portent la puce
# ou le numéro. Les styles de paragraphe « List 1 » ne gèrent que le retrait.
NUMBERING_STYLES = {
    "bullet": ("List Bullet", "List 1", "List 2"),
    "number": ("List Number", "Numbering 123", "Numbering 1"),
}

BODY_STYLES = PARA_STYLES["body"]

ALIGN = {
    "left": ADJ_LEFT,
    "right": ADJ_RIGHT,
    "center": ADJ_CENTER,
    "centre": ADJ_CENTER,
    "justify": ADJ_BLOCK,
    "justifie": ADJ_BLOCK,
    "justifié": ADJ_BLOCK,
}


# --------------------------------------------------------------------------
# Document / sélection
# --------------------------------------------------------------------------

def is_writer(model):
    try:
        return bool(model) and model.supportsService(WRITER_SERVICE)
    except Exception:
        return False


def model_of(frame):
    try:
        controller = frame.getController()
        return controller.getModel() if controller else None
    except Exception:
        return None


def current_frame(ctx):
    try:
        desktop = ctx.ServiceManager.createInstanceWithContext(
            "com.sun.star.frame.Desktop", ctx)
        return desktop.getCurrentFrame()
    except Exception:
        logutil.exception("docops.current_frame")
        return None


def selected_range(controller):
    """XTextRange sélectionné, ou None."""
    try:
        sel = controller.getSelection()
    except Exception:
        return None
    if sel is None:
        return None
    try:
        if not sel.supportsService("com.sun.star.text.TextRanges"):
            return None
    except Exception:
        return None
    if sel.getCount() < 1:
        return None
    return sel.getByIndex(0)


def selection_text(controller):
    rng = selected_range(controller)
    if rng is None:
        return ""
    try:
        return rng.getString()
    except Exception:
        return ""


def paragraph_range(controller):
    """Étend un curseur vide au paragraphe courant (repli sans sélection)."""
    rng = selected_range(controller)
    if rng is None:
        return None
    try:
        text = rng.getText()
        cursor = text.createTextCursorByRange(rng)
        cursor.gotoStartOfParagraph(False)
        cursor.gotoEndOfParagraph(True)
        return cursor
    except Exception:
        logutil.exception("docops.paragraph_range")
        return None


def working_range(controller, fallback_to_paragraph=True):
    """(range, texte, provenait_d_une_selection)."""
    rng = selected_range(controller)
    if rng is not None:
        try:
            content = rng.getString()
        except Exception:
            content = ""
        if content.strip():
            return rng, content, True
    if fallback_to_paragraph:
        para = paragraph_range(controller)
        if para is not None:
            try:
                content = para.getString()
            except Exception:
                content = ""
            if content.strip():
                return para, content, False
    return rng, "", False


def document_context(controller, max_chars):
    """Extrait du document autour du curseur, pour contextualiser le modèle."""
    if max_chars <= 0:
        return ""
    try:
        model = controller.getModel()
        whole = model.getText().getString()
    except Exception:
        return ""
    if len(whole) <= max_chars:
        return whole
    try:
        marker = selection_text(controller)[:80]
        pos = whole.find(marker) if marker else -1
    except Exception:
        pos = -1
    if pos < 0:
        return whole[:max_chars]
    half = max_chars // 2
    start = max(0, pos - half)
    return whole[start:start + max_chars]


# --------------------------------------------------------------------------
# Annulation groupée
# --------------------------------------------------------------------------

class undo_context(object):
    """with undo_context(model, "Reformuler"): ... => un seul Ctrl+Z."""

    def __init__(self, model, label):
        self.manager = None
        self.label = label
        try:
            self.manager = model.getUndoManager()
        except Exception:
            self.manager = None

    def __enter__(self):
        if self.manager is not None:
            try:
                self.manager.enterUndoContext(self.label)
            except Exception:
                self.manager = None
        return self

    def __exit__(self, exc_type, exc, tb):
        if self.manager is not None:
            try:
                self.manager.leaveUndoContext()
            except Exception:
                logutil.exception("undo_context.leave")
        return False


# --------------------------------------------------------------------------
# Écriture de texte
# --------------------------------------------------------------------------

def _family_names(model, family):
    try:
        return set(model.getStyleFamilies().getByName(family).getElementNames())
    except Exception:
        return set()


class StyleResolver(object):
    """Traduit une clé logique (h1, bullet, quote…) en styles réels."""

    def __init__(self, model):
        self.paragraph = _family_names(model, "ParagraphStyles")
        self.numbering = _family_names(model, "NumberingStyles")

    def _first(self, available, candidates):
        for name in candidates:
            if name in available:
                return name
        return None

    def apply(self, cursor, key):
        name = self._first(self.paragraph, PARA_STYLES.get(key, ()))
        if name:
            try:
                cursor.ParaStyleName = name
            except Exception:
                logutil.log("style de paragraphe refusé :", name)
        else:
            logutil.log("aucun style disponible pour", key)

        list_style = self._first(self.numbering, NUMBERING_STYLES.get(key, ()))
        try:
            cursor.NumberingStyleName = list_style or ""
        except Exception:
            # Certains documents refusent la chaîne vide : on retombe sur
            # le style « aucune liste » quand il existe.
            if not list_style and "No List" in self.numbering:
                try:
                    cursor.NumberingStyleName = "No List"
                except Exception:
                    pass


def set_para_style(cursor, name):
    """Compatibilité : affectation directe d'un nom de style connu."""
    if not name:
        return
    for candidate in (name,) if name not in BODY_STYLES else BODY_STYLES:
        try:
            cursor.ParaStyleName = candidate
            return
        except Exception:
            continue
    logutil.log("style de paragraphe indisponible :", name)


_INLINE = re.compile(r"(\*\*.+?\*\*|__.+?__|\*[^*\n]+?\*|_[^_\n]+?_|`[^`\n]+?`)",
                     re.S)


def insert_rich(text, cursor, content):
    """Insère du texte en interprétant **gras**, *italique* et `code`."""
    if not content:
        return
    for part in _INLINE.split(content):
        if not part:
            continue
        bold = italic = mono = False
        body = part
        if len(part) > 4 and (part.startswith("**") and part.endswith("**")):
            bold, body = True, part[2:-2]
        elif len(part) > 4 and (part.startswith("__") and part.endswith("__")):
            bold, body = True, part[2:-2]
        elif len(part) > 2 and part.startswith("*") and part.endswith("*"):
            italic, body = True, part[1:-1]
        elif len(part) > 2 and part.startswith("_") and part.endswith("_"):
            italic, body = True, part[1:-1]
        elif len(part) > 2 and part.startswith("`") and part.endswith("`"):
            mono, body = True, part[1:-1]
        try:
            cursor.CharWeight = W_BOLD if bold else W_NORMAL
            cursor.CharPosture = S_ITALIC if italic else S_NONE
            if mono:
                cursor.CharFontName = "Liberation Mono"
        except Exception:
            pass
        text.insertString(cursor, body, False)
        if mono:
            try:
                cursor.setPropertyToDefault("CharFontName")
            except Exception:
                pass
    try:
        cursor.CharWeight = W_NORMAL
        cursor.CharPosture = S_NONE
    except Exception:
        pass


def clear_range(rng):
    """Vide un intervalle et retourne (text, cursor) prêts pour l'insertion."""
    text = rng.getText()
    try:
        rng.setString("")
    except Exception:
        logutil.exception("clear_range")
    cursor = text.createTextCursorByRange(rng)
    cursor.collapseToStart()
    return text, cursor


def replace_plain(model, rng, content):
    """Remplace un intervalle par du texte brut multi-paragraphes."""
    text, cursor = clear_range(rng)
    paragraphs = _split_paragraphs(content)
    for index, para in enumerate(paragraphs):
        if index:
            text.insertControlCharacter(cursor, PARAGRAPH_BREAK, False)
        insert_rich(text, cursor, para)
    return cursor


def insert_plain(controller, content):
    """Insère du texte à la position du curseur (sans rien supprimer)."""
    view = controller.getViewCursor()
    text = view.getText()
    cursor = text.createTextCursorByRange(view.getEnd())
    paragraphs = _split_paragraphs(content)
    for index, para in enumerate(paragraphs):
        if index:
            text.insertControlCharacter(cursor, PARAGRAPH_BREAK, False)
        insert_rich(text, cursor, para)
    return cursor


def _split_paragraphs(content):
    content = (content or "").replace("\r\n", "\n").replace("\r", "\n")
    parts = [p.strip() for p in content.split("\n")]
    # On conserve les lignes vides internes uniquement comme séparateur.
    out = [p for p in parts]
    while out and not out[0]:
        out.pop(0)
    while out and not out[-1]:
        out.pop()
    return out or [""]


# --------------------------------------------------------------------------
# Tableaux
# --------------------------------------------------------------------------

def _cell_name(col, row):
    name = ""
    col += 1
    while col:
        col, rem = divmod(col - 1, 26)
        name = chr(65 + rem) + name
    return "%s%d" % (name, row + 1)


def build_table(model, text, cursor, header, rows, table_name=None):
    """Crée un vrai tableau Writer à la position du curseur."""
    matrix = []
    if header:
        matrix.append([str(c) for c in header])
    for row in rows or []:
        matrix.append([str(c) for c in row])
    if not matrix:
        return None
    width = max(len(r) for r in matrix)
    width = max(width, 1)
    for row in matrix:
        while len(row) < width:
            row.append("")

    table = model.createInstance("com.sun.star.text.TextTable")
    table.initialize(len(matrix), width)
    text.insertTextContent(cursor, table, False)

    for r, row in enumerate(matrix):
        for c, value in enumerate(row):
            try:
                cell = table.getCellByName(_cell_name(c, r))
            except Exception:
                continue
            cell.setString(value)

    if header:
        try:
            table.RepeatHeadingLineCount = 1
        except Exception:
            pass
        for c in range(width):
            try:
                cell = table.getCellByName(_cell_name(c, 0))
                cur = cell.getText().createTextCursor()
                cur.gotoStart(False)
                cur.gotoEnd(True)
                cur.CharWeight = W_BOLD
            except Exception:
                pass
    return table


def selection_to_table(model, rng, header, rows):
    text, cursor = clear_range(rng)
    return build_table(model, text, cursor, header, rows)


# --------------------------------------------------------------------------
# Rendu de blocs structurés
# --------------------------------------------------------------------------

def apply_blocks(model, rng, blocks):
    """Réécrit un intervalle à partir de blocs structurés produits par l'IA.

    Bloc = {"type": heading|paragraph|list|table|quote|code|pagebreak, ...}
    """
    text, cursor = clear_range(rng)
    resolver = StyleResolver(model)
    first = True
    for block in blocks or []:
        if not isinstance(block, dict):
            continue
        kind = (block.get("type") or "paragraph").lower()
        if kind in ("table", "tableau"):
            if not first:
                text.insertControlCharacter(cursor, PARAGRAPH_BREAK, False)
                resolver.apply(cursor, "body")
            build_table(model, text, cursor, block.get("header"),
                        block.get("rows"))
            first = False
            continue
        if kind in ("pagebreak", "saut"):
            if not first:
                text.insertControlCharacter(cursor, PARAGRAPH_BREAK, False)
            resolver.apply(cursor, "body")
            try:
                cursor.BreakType = uno.Enum("com.sun.star.style.BreakType",
                                            "PAGE_BEFORE")
            except Exception:
                pass
            first = False
            continue

        for line, key in _block_lines(kind, block):
            if not first:
                text.insertControlCharacter(cursor, PARAGRAPH_BREAK, False)
            resolver.apply(cursor, key)
            _apply_para_props(cursor, block)
            insert_rich(text, cursor, line)
            first = False
    return cursor


def _block_lines(kind, block):
    """[(texte, clé de style)] pour un bloc donné."""
    if kind in ("heading", "titre", "title"):
        level = block.get("level", 1)
        try:
            level = max(1, min(6, int(level)))
        except Exception:
            level = 1
        return [(block.get("text", ""), "h%d" % level)]
    if kind in ("list", "liste", "bullets", "bullet_list"):
        key = "number" if block.get("ordered") else "bullet"
        return [(str(item), key) for item in block.get("items") or []]
    if kind in ("quote", "citation"):
        return [(block.get("text", ""), "quote")]
    if kind in ("code", "pre"):
        lines = (block.get("text", "") or "").split("\n")
        return [(line, "code") for line in lines]
    return [(block.get("text", ""), "body")]


def _apply_para_props(cursor, block):
    align = (block.get("align") or "").lower()
    if align in ALIGN:
        try:
            cursor.ParaAdjust = ALIGN[align]
        except Exception:
            pass


# --------------------------------------------------------------------------
# Mise en page (style de page courant)
# --------------------------------------------------------------------------

def _mm(value):
    return int(round(float(value) * 100))


def apply_page_settings(model, controller, page):
    """Applique orientation / marges / colonnes au style de page courant."""
    if not isinstance(page, dict) or not page:
        return False
    try:
        style_name = controller.getViewCursor().PageStyleName
        styles = model.getStyleFamilies().getByName("PageStyles")
        style = styles.getByName(style_name)
    except Exception:
        logutil.exception("apply_page_settings: style introuvable")
        return False

    changed = False
    orientation = (page.get("orientation") or "").lower()
    if orientation in ("landscape", "paysage", "portrait"):
        want_landscape = orientation in ("landscape", "paysage")
        try:
            if bool(style.IsLandscape) != want_landscape:
                width, height = style.Width, style.Height
                style.IsLandscape = want_landscape
                style.Width, style.Height = height, width
                changed = True
        except Exception:
            logutil.exception("apply_page_settings: orientation")

    margins = page.get("margins_mm") or {}
    for key, prop in (("top", "TopMargin"), ("bottom", "BottomMargin"),
                      ("left", "LeftMargin"), ("right", "RightMargin")):
        if key in margins:
            try:
                setattr(style, prop, _mm(margins[key]))
                changed = True
            except Exception:
                logutil.exception("apply_page_settings: marge " + key)

    columns = page.get("columns")
    if columns:
        try:
            count = max(1, min(6, int(columns)))
            cols = model.createInstance("com.sun.star.text.TextColumns")
            cols.setColumnCount(count)
            style.TextColumns = cols
            changed = True
        except Exception:
            logutil.exception("apply_page_settings: colonnes")
    return changed
