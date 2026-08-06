# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Exécution d'une action IA de bout en bout.

Séquence :
  thread principal  -> lecture de la sélection et du contexte
  thread de travail -> appel HTTP au serveur llama.cpp (streaming)
  thread principal  -> application du résultat au document (annulable)

Le passage worker -> thread principal se fait via mainthread.Dispatcher :
aucune écriture de document n'a lieu hors du thread principal.
"""

from . import actions, config, docops, llm, logutil, mainthread, strings


class Callbacks(object):
    """Points d'accroche UI, tous appelés dans le thread principal."""

    def on_start(self, action):
        pass

    def on_delta(self, fragment):
        pass

    def on_status(self, message):
        pass

    def on_done(self, action, raw_text, applied):
        pass

    def on_error(self, message):
        pass


class StatusBarCallbacks(Callbacks):
    """Retour visuel minimal quand le volet n'est pas ouvert (menu contextuel)."""

    def __init__(self, ctx, frame):
        self.ctx = ctx
        self.frame = frame
        self.indicator = None

    def on_start(self, action):
        try:
            self.indicator = self.frame.createStatusIndicator()
            self.indicator.start(
                "%s — %s" % (strings.t("copilot"), action.label), 100)
            self.indicator.setValue(10)
        except Exception:
            self.indicator = None

    def on_delta(self, fragment):
        pass

    def on_done(self, action, raw_text, applied):
        self._end()

    def on_error(self, message):
        self._end()
        show_error(self.ctx, self.frame, message)

    def _end(self):
        if self.indicator is not None:
            try:
                self.indicator.end()
            except Exception:
                pass
            self.indicator = None


INFOBAR_ID = "copilot-error"


def show_error(ctx, frame, message):
    """Barre d'information non bloquante en haut du document.

    Une boîte modale gèlerait le thread principal et bloquerait
    l'appelant : on privilégie l'infobar native, avec repli modal si
    l'API n'est pas disponible.
    """
    text = (message or "").strip()
    first, _, rest = text.partition("\n")
    try:
        controller = frame.getController()
        from com.sun.star.frame.InfobarType import WARNING
        try:
            controller.removeInfobar(INFOBAR_ID)
        except Exception:
            pass
        controller.appendInfobar(
            INFOBAR_ID, "%s — %s" % (strings.t("copilot"), first),
            rest.strip(), WARNING, (), True)
        return
    except Exception:
        logutil.log("infobar indisponible, repli sur une boîte de dialogue")
    message_box(ctx, frame, strings.t("copilot"), text)


def message_box(ctx, frame, title, text, kind="infobox"):
    try:
        toolkit = ctx.ServiceManager.createInstanceWithContext(
            "com.sun.star.awt.Toolkit", ctx)
        parent = frame.getContainerWindow() if frame else None
        from com.sun.star.awt.MessageBoxType import (
            INFOBOX, ERRORBOX, WARNINGBOX)
        from com.sun.star.awt.MessageBoxButtons import BUTTONS_OK
        mapping = {"infobox": INFOBOX, "errorbox": ERRORBOX,
                   "warningbox": WARNINGBOX}
        box = toolkit.createMessageBox(
            parent, mapping.get(kind, INFOBOX), BUTTONS_OK, title, text)
        box.execute()
        box.dispose()
    except Exception:
        logutil.exception("message_box")


class Session(object):
    """Une génération en cours ; porte le jeton d'annulation."""

    def __init__(self):
        self.token = llm.CancelToken()
        self.active = False

    def cancel(self):
        self.token.cancel()

    def start(self):
        self.token = llm.CancelToken()
        self.active = True

    def finish(self):
        self.active = False


def collect_payload(ctx, controller, action, extra=None):
    """Lecture du document (thread principal)."""
    cfg = config.load(ctx)
    payload = dict(extra or {})
    text = ""
    rng = None
    if action.needs == "selection":
        rng, text, _ = docops.working_range(controller)
    else:
        rng = docops.selected_range(controller)
        text = docops.selection_text(controller)
    payload["text"] = text
    payload["context"] = docops.document_context(
        controller, int(cfg.get("context_chars", 1200)))
    payload.setdefault("language", cfg.get("target_language"))
    payload.setdefault("tone", cfg.get("tone"))
    return payload, rng


def run(ctx, frame, action_id, extra=None, callbacks=None, session=None,
        apply_result=True):
    """Point d'entrée unique. Retourne la Session créée (ou None)."""
    strings.init(ctx)
    action = actions.get(action_id)
    if action is None:
        logutil.log("action inconnue :", action_id)
        return None

    callbacks = callbacks or Callbacks()
    session = session or Session()

    controller = frame.getController() if frame else None
    model = controller.getModel() if controller else None
    if not docops.is_writer(model):
        callbacks.on_error(strings.t("not_writer"))
        return None

    payload, rng = collect_payload(ctx, controller, action, extra)
    if action.needs == "selection" and not (payload.get("text") or "").strip():
        callbacks.on_error(strings.t("no_selection"))
        return None

    cfg = config.load(ctx)
    if action.temperature is not None:
        cfg = dict(cfg)
        cfg["temperature"] = action.temperature

    messages = actions.build_messages(action, cfg, payload)
    dispatcher = mainthread.get(ctx)

    session.start()
    callbacks.on_start(action)
    callbacks.on_status(strings.t("working"))

    def on_delta(fragment):
        dispatcher.post(lambda f=fragment: callbacks.on_delta(f))

    def work():
        try:
            raw = llm.chat(cfg, messages, on_delta=on_delta,
                           token=session.token)
        except llm.Cancelled:
            dispatcher.post(lambda: _cancelled(callbacks, session))
            return
        except llm.LLMError as exc:
            msg = str(exc)
            dispatcher.post(lambda m=msg: _failed(callbacks, session, m))
            return
        except Exception as exc:              # sécurité : rien ne doit filer
            logutil.exception("runner.work")
            msg = "%s : %s" % (strings.t("error"), exc)
            dispatcher.post(lambda m=msg: _failed(callbacks, session, m))
            return
        dispatcher.post(lambda: _finish(ctx, frame, action, rng, raw,
                                        callbacks, session, apply_result))

    mainthread.run_async(work)
    return session


def _cancelled(callbacks, session):
    session.finish()
    logutil.log("génération annulée")
    callbacks.on_status(strings.t("cancelled"))
    callbacks.on_done(None, "", False)


def _failed(callbacks, session, message):
    session.finish()
    logutil.log("échec :", message.replace("\n", " ")[:300])
    callbacks.on_status(strings.t("error"))
    callbacks.on_error(message)


def _finish(ctx, frame, action, rng, raw, callbacks, session, apply_result):
    session.finish()
    logutil.log("réponse reçue :", len(raw or ""), "caractères,",
                "action", action.id, "mode", action.mode)
    applied = False
    if apply_result and action.mode != actions.SHOW:
        try:
            applied = apply(ctx, frame, action, rng, raw)
        except Exception:
            logutil.exception("runner.apply")
            callbacks.on_error("%s : impossible d'appliquer le résultat "
                               "au document (voir librecopilot.log)."
                               % strings.t("error"))
            return
    callbacks.on_status(strings.t("done"))
    callbacks.on_done(action, raw, applied)


# --------------------------------------------------------------------------
# Application au document (thread principal)
# --------------------------------------------------------------------------

def apply(ctx, frame, action, rng, raw, mode=None):
    """Écrit le résultat dans le document. Retourne True si appliqué."""
    controller = frame.getController()
    model = controller.getModel()
    mode = mode or action.mode
    label = strings.t("undo_label") % action.label

    if mode == actions.INSERT:
        with docops.undo_context(model, label):
            docops.insert_plain(controller, actions.clean_text(raw))
        return True

    if mode == actions.TABLE:
        data = actions.parse_json(raw)
        if not isinstance(data, dict):
            # Repli : le modèle a renvoyé du texte, on l'insère tel quel.
            return apply(ctx, frame, action, rng, raw, mode=actions.TEXT)
        target = _resolve_range(controller, rng)
        if target is None:
            return False
        with docops.undo_context(model, label):
            docops.selection_to_table(model, target, data.get("header"),
                                      data.get("rows"))
        return True

    if mode == actions.BLOCKS:
        data = actions.parse_json(raw)
        if not isinstance(data, dict) or not data.get("blocks"):
            logutil.log("blocs illisibles, repli en texte brut")
            return apply(ctx, frame, action, rng, raw, mode=actions.TEXT)
        logutil.log("blocs :", ", ".join(
            str(b.get("type", "?")) for b in data["blocks"]
            if isinstance(b, dict)))
        target = _resolve_range(controller, rng)
        if target is None:
            return False
        with docops.undo_context(model, label):
            if data.get("page"):
                docops.apply_page_settings(model, controller, data["page"])
            docops.apply_blocks(model, target, data["blocks"])
        return True

    # actions.TEXT
    target = _resolve_range(controller, rng)
    if target is None:
        return False
    with docops.undo_context(model, label):
        docops.replace_plain(model, target, actions.clean_text(raw))
    return True


def _resolve_range(controller, rng):
    if rng is not None:
        return rng
    fallback, text, _ = docops.working_range(controller)
    return fallback
