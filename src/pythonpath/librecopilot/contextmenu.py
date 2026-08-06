# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Menu contextuel « LibreCopilot » (clic droit dans Writer).

Un XContextMenuInterceptor est enregistré sur chaque contrôleur de
document Writer ; il injecte un sous-menu en tête du menu contextuel.
"""

import urllib.parse

import unohelper
from com.sun.star.ui import XContextMenuInterceptor
from com.sun.star.ui.ContextMenuInterceptorAction import CONTINUE_MODIFIED

from . import PROTOCOL
from . import actions, docops, logutil, strings

SEPARATOR = "separator"


def command(action_id, **params):
    url = PROTOCOL + action_id
    if params:
        url += "?" + urllib.parse.urlencode(
            {k: v for k, v in params.items() if v is not None})
    return url


def parse_command(url):
    """'…copilot:translate?language=English' -> ('translate', {...})"""
    if not url:
        return None, {}
    if url.startswith(PROTOCOL):
        url = url[len(PROTOCOL):]
    if "?" in url:
        ident, _, query = url.partition("?")
        params = {}
        for key, value in urllib.parse.parse_qsl(query, keep_blank_values=True):
            params[key] = value
        return ident, params
    return url, {}


def menu_tree():
    """Description déclarative du sous-menu (texte, url, sous-menu)."""
    tr = strings.t
    translate = [(lang, command("translate", language=lang), None)
                 for lang in strings.LANGUAGES]
    tones = [(tone.capitalize(), command("tone", tone=tone), None)
             for tone in strings.TONES]

    items = []
    for ident in ("rewrite", "fix", "summarize", "shorten", "expand"):
        action = actions.get(ident)
        if action:
            items.append((action.label, command(ident), None))
    items.append((SEPARATOR, None, None))
    items.append((tr("act_translate"), None, translate))
    items.append((tr("act_tone"), None, tones))
    items.append((SEPARATOR, None, None))
    for ident in ("to_table", "to_list", "format"):
        action = actions.get(ident)
        if action:
            items.append((action.label, command(ident), None))
    items.append((SEPARATOR, None, None))
    items.append((actions.get("explain").label, command("explain"), None))
    items.append((tr("act_custom"), command("prompt"), None))
    items.append((SEPARATOR, None, None))
    items.append(("%s ▸" % tr("copilot"), command("panel"), None))
    items.append((tr("settings") + "…", command("settings"), None))
    return items


class Interceptor(unohelper.Base, XContextMenuInterceptor):

    def __init__(self, ctx):
        self.ctx = ctx

    @logutil.guard
    def notifyContextMenuExecute(self, event):
        container = event.ActionTriggerContainer
        root = container.createInstance(
            "com.sun.star.ui.ActionTriggerContainer")
        _fill(container, root, menu_tree())

        entry = container.createInstance("com.sun.star.ui.ActionTrigger")
        entry.setPropertyValue("Text", strings.t("ai_menu"))
        entry.setPropertyValue("SubContainer", root)

        separator = container.createInstance(
            "com.sun.star.ui.ActionTriggerSeparator")

        container.insertByIndex(0, entry)
        container.insertByIndex(1, separator)
        return CONTINUE_MODIFIED


def _fill(factory, container, items):
    index = 0
    for text, url, children in items:
        if text == SEPARATOR:
            node = factory.createInstance(
                "com.sun.star.ui.ActionTriggerSeparator")
        else:
            node = factory.createInstance("com.sun.star.ui.ActionTrigger")
            node.setPropertyValue("Text", text)
            if children:
                sub = factory.createInstance(
                    "com.sun.star.ui.ActionTriggerContainer")
                _fill(factory, sub, children)
                node.setPropertyValue("SubContainer", sub)
            else:
                node.setPropertyValue("CommandURL", url)
        container.insertByIndex(index, node)
        index += 1


# --------------------------------------------------------------------------
# Enregistrement sur les contrôleurs
# --------------------------------------------------------------------------

# Contrôleurs déjà équipés. On stocke les proxys UNO eux-mêmes : id() n'est
# pas utilisable, pyuno crée un proxy Python distinct à chaque événement.
_registered = []


def _already_attached(controller):
    for known in list(_registered):
        try:
            if known == controller:
                return True
        except Exception:
            continue
    return False


def attach(ctx, controller):
    """Enregistre l'intercepteur sur un contrôleur Writer (idempotent)."""
    if controller is None:
        return False
    try:
        model = controller.getModel()
    except Exception:
        return False
    if not docops.is_writer(model):
        return False
    if _already_attached(controller):
        return False
    try:
        controller.registerContextMenuInterceptor(Interceptor(ctx))
        _registered.append(controller)
        logutil.log("menu contextuel branché (", len(_registered),
                    "contrôleur(s))")
        return True
    except Exception:
        logutil.exception("contextmenu.attach")
        return False


def attach_all(ctx):
    """Parcourt les documents déjà ouverts au démarrage de l'extension."""
    count = 0
    try:
        desktop = ctx.ServiceManager.createInstanceWithContext(
            "com.sun.star.frame.Desktop", ctx)
        components = desktop.getComponents().createEnumeration()
        while components.hasMoreElements():
            component = components.nextElement()
            try:
                controller = component.getCurrentController()
            except Exception:
                continue
            if attach(ctx, controller):
                count += 1
    except Exception:
        logutil.exception("contextmenu.attach_all")
    return count
