# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Volet latéral « LibreCopilot » (deck dépliable à droite, façon Office).

Construit un conteneur awt natif attaché à la fenêtre fournie par le
gestionnaire de volet latéral de LibreOffice, et implémente les interfaces
attendues : XUIElement, XToolPanel, XSidebarPanel.
"""

import uno
import unohelper
from com.sun.star.ui import XUIElement, XToolPanel, XSidebarPanel
from com.sun.star.ui.UIElementType import TOOLPANEL
from com.sun.star.lang import XComponent

from . import actions, config, docops, llm, logutil, mainthread
from . import runner, settings_dialog, strings, uihelper

MARGIN = 6
GAP = 4
ROW = 24
LINE = 8
LABEL_H = 15
MIN_WIDTH = 220

# Volets ouverts, par cadre : permet au menu contextuel d'afficher la
# génération en flux plutôt qu'un simple indicateur de progression.
_PANELS = []


def find_panel(frame):
    if frame is None:
        return None
    for entry_frame, entry_panel in list(_PANELS):
        try:
            if entry_frame == frame and not entry_panel._disposed:
                return entry_panel
        except Exception:
            continue
    return None


class LibreCopilotPanel(unohelper.Base, XUIElement, XToolPanel, XSidebarPanel,
                   XComponent):

    def __init__(self, ctx, frame, parent_window, resource_url):
        self.ctx = ctx
        self.frame = frame
        self.parent = parent_window
        # Attributs de XUIElement (lus directement par le pont pyuno)
        self.Frame = frame
        self.ResourceURL = resource_url
        self.Type = TOOLPANEL

        strings.init(ctx)
        config.load(ctx)

        self.session = None
        self.server_label = ""
        self.last_raw = ""
        self.last_action = None
        self.buffer = []
        self.action_buttons = {}
        self._disposed = False
        self._listeners = []

        self.container = uihelper.create_container(ctx, parent_window)
        self._build()
        try:
            self.container.addWindowListener(
                uihelper.ResizeListener(self._on_resize))
        except Exception:
            logutil.exception("panel: addWindowListener")
        size = self.container.getPosSize()
        self._layout(size.Width or 260, size.Height or 600)
        self.container.setVisible(True)
        _PANELS.append((frame, self))
        mainthread.run_async(self._probe_server)

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------
    def _build(self):
        ctx = self.ctx
        add = uihelper.add
        c = self.container

        self.status = add(ctx, c, "FixedText", "status", {
            "Label": strings.t("checking"), "NoLabel": True})
        self.settings_btn = add(ctx, c, "Button", "settings", {
            "Label": "⚙", "Tabstop": True,
            "HelpText": strings.t("settings")},
            {"ActionListener": uihelper.ActionListener(self._open_settings)})

        self.line1 = add(ctx, c, "FixedLine", "line1", {})

        for ident in actions.PANEL_ORDER:
            action = actions.get(ident)
            if action is None:
                continue
            btn = add(ctx, c, "Button", "act_" + ident, {
                "Label": action.label, "Tabstop": True,
                "HelpText": action.instruction[:120]},
                {"ActionListener": uihelper.ActionListener(
                    self._run_action, ident)})
            self.action_buttons[ident] = btn

        self.lang_label = add(ctx, c, "FixedText", "lang_label", {
            "Label": strings.t("language")})
        self.lang_box = add(ctx, c, "ListBox", "lang_box", {
            "Dropdown": True, "Tabstop": True})
        uihelper.fill_list(self.lang_box, strings.LANGUAGES,
                           config.load().get("target_language"))
        try:
            self.lang_box.addItemListener(
                uihelper.ItemListener(self._on_language))
        except Exception:
            logutil.exception("panel: lang listener")

        self.line2 = add(ctx, c, "FixedLine", "line2", {})

        self.prompt_label = add(ctx, c, "FixedText", "prompt_label", {
            "Label": strings.t("instruction")})
        self.prompt = add(ctx, c, "Edit", "prompt", {
            "MultiLine": True, "VScroll": True, "Tabstop": True,
            "HelpText": strings.t("instruction_hint")})

        self.send_btn = add(ctx, c, "Button", "send", {
            "Label": strings.t("send"), "Tabstop": True, "DefaultButton": True},
            {"ActionListener": uihelper.ActionListener(self._on_send)})
        self.stop_btn = add(ctx, c, "Button", "stop", {
            "Label": strings.t("stop"), "Enabled": False},
            {"ActionListener": uihelper.ActionListener(self._on_stop)})

        self.line3 = add(ctx, c, "FixedLine", "line3", {})

        self.result_label = add(ctx, c, "FixedText", "result_label", {
            "Label": strings.t("result")})
        self.result = add(ctx, c, "Edit", "result", {
            "MultiLine": True, "VScroll": True, "ReadOnly": True})

        self.apply_btn = add(ctx, c, "Button", "apply", {
            "Label": strings.t("apply"), "Enabled": False},
            {"ActionListener": uihelper.ActionListener(self._on_apply)})
        self.insert_btn = add(ctx, c, "Button", "insert", {
            "Label": strings.t("insert"), "Enabled": False},
            {"ActionListener": uihelper.ActionListener(self._on_insert)})
        self.copy_btn = add(ctx, c, "Button", "copy", {
            "Label": strings.t("copy"), "Enabled": False},
            {"ActionListener": uihelper.ActionListener(self._on_copy)})

    # ------------------------------------------------------------------
    # Disposition
    # ------------------------------------------------------------------
    def _on_resize(self, width, height):
        self._layout(width, height)

    def _layout(self, width, height):
        if self._disposed:
            return
        w = max(MIN_WIDTH, int(width))
        inner = w - 2 * MARGIN
        y = MARGIN
        place = uihelper.place

        place(self.status, MARGIN, y + 3, inner - 28, LABEL_H)
        place(self.settings_btn, MARGIN + inner - 24, y, 24, 22)
        y += 22 + GAP

        place(self.line1, MARGIN, y, inner, LINE)
        y += LINE + GAP

        col_w = (inner - GAP) // 2
        column = 0
        for ident in actions.PANEL_ORDER:
            btn = self.action_buttons.get(ident)
            if btn is None:
                continue
            x = MARGIN + column * (col_w + GAP)
            place(btn, x, y, col_w, ROW)
            column += 1
            if column == 2:
                column = 0
                y += ROW + GAP
        if column:
            y += ROW + GAP

        place(self.lang_label, MARGIN, y + 3, 52, LABEL_H)
        place(self.lang_box, MARGIN + 56, y, inner - 56, 22)
        y += 22 + GAP

        place(self.line2, MARGIN, y, inner, LINE)
        y += LINE + GAP

        place(self.prompt_label, MARGIN, y, inner, LABEL_H)
        y += LABEL_H + 2
        prompt_h = 56
        place(self.prompt, MARGIN, y, inner, prompt_h)
        y += prompt_h + GAP

        btn_w = (inner - GAP) // 2
        place(self.send_btn, MARGIN, y, btn_w, ROW)
        place(self.stop_btn, MARGIN + btn_w + GAP, y, inner - btn_w - GAP, ROW)
        y += ROW + GAP

        place(self.line3, MARGIN, y, inner, LINE)
        y += LINE + GAP

        place(self.result_label, MARGIN, y, inner, LABEL_H)
        y += LABEL_H + 2

        footer = ROW + GAP + ROW + MARGIN
        result_h = max(90, int(height) - y - footer)
        place(self.result, MARGIN, y, inner, result_h)
        y += result_h + GAP

        place(self.apply_btn, MARGIN, y, inner, ROW)
        y += ROW + GAP
        third = (inner - GAP) // 2
        place(self.insert_btn, MARGIN, y, third, ROW)
        place(self.copy_btn, MARGIN + third + GAP, y, inner - third - GAP, ROW)
        y += ROW + MARGIN

        self._content_height = y

    # ------------------------------------------------------------------
    # Serveur
    # ------------------------------------------------------------------
    def _probe_server(self):
        cfg = config.load(self.ctx)
        ok, info = llm.health(cfg)
        if ok:
            name = info or cfg.get("model") or "?"
            text = "● %s — %s" % (strings.t("connected"), _short(name))
        else:
            text = "○ %s" % strings.t("disconnected")
        self.server_label = text
        dispatcher = mainthread.get(self.ctx)
        dispatcher.post(lambda: uihelper.set_label(self.status, text))

    def _restore_status(self):
        """Réaffiche l'état du serveur une fois la génération terminée.

        Laisser « Terminé » masquerait en permanence le modèle utilisé,
        alors que le résultat est déjà visible dans sa propre zone.
        """
        uihelper.set_label(self.status, self.server_label
                           or strings.t("checking"))

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _selected_language(self):
        try:
            item = self.lang_box.getSelectedItem()
            if item:
                return item
        except Exception:
            pass
        return config.load().get("target_language")

    def _on_language(self, event):
        lang = self._selected_language()
        if lang:
            config.save({"target_language": lang}, self.ctx)

    def _prompt_text(self):
        try:
            return (self.prompt.getText() or "").strip()
        except Exception:
            return ""

    def _run_action(self, ident, extra=None):
        if self.session is not None and self.session.active:
            return
        payload = {"language": self._selected_language()}
        payload.update(extra or {})
        prompt = self._prompt_text()
        if prompt and not payload.get("prompt"):
            payload["prompt"] = prompt
        self.buffer = []
        uihelper.set_text(self.result, "")
        self.session = runner.run(self.ctx, self.frame, ident, payload,
                                  PanelCallbacks(self))

    def run_from_command(self, ident, params):
        """Appelé par le menu contextuel quand ce volet est ouvert."""
        extra = dict(params or {})
        if extra.get("language"):
            uihelper.fill_list(self.lang_box, strings.LANGUAGES,
                               extra["language"])
        self._run_action(ident, extra)

    def _on_send(self):
        prompt = self._prompt_text()
        if not prompt:
            self._run_action("rewrite")
            return
        has_selection = bool(docops.selection_text(
            self.frame.getController()).strip())
        self._run_action("custom" if has_selection else "ask")

    def _on_stop(self):
        if self.session is not None:
            self.session.cancel()

    def _on_apply(self):
        self._apply_last(actions.TEXT)

    def _on_insert(self):
        self._apply_last(actions.INSERT)

    def _apply_last(self, mode):
        if not self.last_raw:
            self._status(strings.t("no_result"))
            return
        action = self.last_action or actions.get("custom")
        target = None if mode == actions.INSERT else None
        try:
            runner.apply(self.ctx, self.frame, action, target,
                         self.last_raw, mode=mode)
            self._status(strings.t("done"))
        except Exception:
            logutil.exception("panel._apply_last")
            self._status(strings.t("error"))

    def _on_copy(self):
        if self.last_raw:
            uihelper.copy_to_clipboard(self.ctx,
                                       actions.clean_text(self.last_raw))
            self._status(strings.t("copy"))

    # ------------------------------------------------------------------
    # Retours UI (thread principal)
    # ------------------------------------------------------------------
    def _status(self, text):
        uihelper.set_label(self.status, text)

    def set_busy(self, busy):
        for btn in self.action_buttons.values():
            uihelper.set_enabled(btn, not busy)
        uihelper.set_enabled(self.send_btn, not busy)
        uihelper.set_enabled(self.stop_btn, busy)

    def append(self, fragment):
        self.buffer.append(fragment)
        text = "".join(self.buffer)
        uihelper.set_text(self.result, text)
        try:
            sel = uno.createUnoStruct("com.sun.star.awt.Selection")
            sel.Min = sel.Max = len(text)
            self.result.setSelection(sel)
        except Exception:
            pass

    def finished(self, action, raw, applied):
        self.last_raw = raw or "".join(self.buffer)
        self.last_action = action
        if self.last_raw and not self.buffer:
            uihelper.set_text(self.result, self.last_raw)
        has = bool(self.last_raw)
        uihelper.set_enabled(self.apply_btn, has)
        uihelper.set_enabled(self.insert_btn, has)
        uihelper.set_enabled(self.copy_btn, has)

    def failed(self, message):
        uihelper.set_text(self.result, message)
        self._status("○ " + strings.t("error"))

    def _open_settings(self):
        try:
            if settings_dialog.show(self.ctx, self.frame):
                config.reset()
                config.load(self.ctx)
                uihelper.fill_list(self.lang_box, strings.LANGUAGES,
                                   config.load().get("target_language"))
                self._status(strings.t("checking"))
                mainthread.run_async(self._probe_server)
        except Exception:
            logutil.exception("panel._open_settings")

    # ------------------------------------------------------------------
    # XUIElement
    # ------------------------------------------------------------------
    def getFrame(self):
        return self.frame

    def getResourceURL(self):
        return self.ResourceURL

    def getType(self):
        return TOOLPANEL

    def getRealInterface(self):
        return self

    # XToolPanel
    def createAccessible(self, parent):
        return self.container.getAccessibleContext()

    def getWindow(self):
        return self.container

    # XSidebarPanel
    def getHeightForWidth(self, width):
        height = getattr(self, "_content_height", 520)
        return uno.createUnoStruct("com.sun.star.ui.LayoutSize",
                                   height, -1, height)

    def getMinimalWidth(self):
        return MIN_WIDTH

    # XComponent
    def dispose(self):
        if self._disposed:
            return
        self._disposed = True
        if self.session is not None:
            self.session.cancel()
        for entry in list(_PANELS):
            if entry[1] is self:
                try:
                    _PANELS.remove(entry)
                except ValueError:
                    pass
        try:
            self.container.dispose()
        except Exception:
            pass

    def addEventListener(self, listener):
        self._listeners.append(listener)

    def removeEventListener(self, listener):
        try:
            self._listeners.remove(listener)
        except ValueError:
            pass


class PanelCallbacks(runner.Callbacks):

    def __init__(self, panel):
        self.panel = panel

    def on_start(self, action):
        self.panel.set_busy(True)

    def on_delta(self, fragment):
        self.panel.append(fragment)

    def on_status(self, message):
        self.panel._status(message)

    def on_done(self, action, raw_text, applied):
        self.panel.set_busy(False)
        self.panel.finished(action, raw_text, applied)
        self.panel._restore_status()

    def on_error(self, message):
        self.panel.set_busy(False)
        self.panel.failed(message)


def _short(name, limit=22):
    name = str(name)
    base = name.replace("\\", "/").split("/")[-1]
    if len(base) > limit:
        base = base[:limit - 1] + "…"
    return base
