# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Gestionnaire de protocole org.librecopilot:

Reçoit les commandes émises par le menu contextuel, le menu LibreCopilot et la
barre d'outils, puis délègue à runner.run ou au volet latéral s'il est
ouvert (afin de profiter de l'affichage en flux).
"""

import unohelper
from com.sun.star.frame import XDispatchProvider, XDispatch
from com.sun.star.lang import XInitialization, XServiceInfo

from . import PROTOCOL
from . import actions, config, contextmenu, dialogs, docops
from . import logutil, panel, runner, strings

IMPL_NAME = "org.librecopilot.ProtocolHandler"
SERVICE_NAMES = ("com.sun.star.frame.ProtocolHandler",)

SIDEBAR_DECK = ".uno:SidebarDeck.LibreCopilotDeck"


class ProtocolHandler(unohelper.Base, XDispatchProvider, XDispatch,
                      XInitialization, XServiceInfo):

    def __init__(self, ctx):
        self.ctx = ctx
        self.frame = None
        logutil.setup(ctx)

    # XInitialization
    def initialize(self, args):
        if args:
            self.frame = args[0]
        try:
            from . import bootstrap
            bootstrap.ensure(self.ctx)
        except Exception:
            logutil.exception("handler.initialize")

    # XDispatchProvider
    def queryDispatch(self, url, target_frame_name, search_flags):
        try:
            if url.Complete.startswith(PROTOCOL):
                return self
        except Exception:
            logutil.exception("queryDispatch")
        return None

    def queryDispatches(self, requests):
        return tuple(
            self.queryDispatch(r.FeatureURL, r.FrameName, r.SearchFlags)
            for r in requests)

    # XDispatch
    @logutil.guard
    def dispatch(self, url, arguments):
        strings.init(self.ctx)
        ident, params = contextmenu.parse_command(url.Complete)
        logutil.log("dispatch", ident, params)
        frame = self.frame or docops.current_frame(self.ctx)

        if ident == "panel":
            open_panel(self.ctx, frame)
            return
        if ident == "settings":
            from . import settings_dialog
            settings_dialog.show(self.ctx, frame)
            return
        if ident == "prompt":
            text = dialogs.ask_text(
                self.ctx, frame, strings.t("copilot"),
                strings.t("instruction_hint"))
            if not text or not text.strip():
                return
            params = dict(params)
            params["prompt"] = text.strip()
            ident = "custom"

        action = actions.get(ident)
        if action is None:
            logutil.log("commande inconnue :", ident)
            return

        target = panel.find_panel(frame)
        if target is not None:
            target.run_from_command(ident, params)
            return

        runner.run(self.ctx, frame, ident, params,
                   runner.StatusBarCallbacks(self.ctx, frame))

    def addStatusListener(self, listener, url):
        pass

    def removeStatusListener(self, listener, url):
        pass

    # XServiceInfo
    def getImplementationName(self):
        return IMPL_NAME

    def supportsService(self, name):
        return name in SERVICE_NAMES

    def getSupportedServiceNames(self):
        return SERVICE_NAMES


def open_panel(ctx, frame):
    """Déplie le volet latéral sur le deck LibreCopilot."""
    if frame is None:
        return
    try:
        helper = ctx.ServiceManager.createInstanceWithContext(
            "com.sun.star.frame.DispatchHelper", ctx)
        helper.executeDispatch(frame, SIDEBAR_DECK, "", 0, ())
    except Exception:
        logutil.exception("open_panel: deck")
        try:
            helper = ctx.ServiceManager.createInstanceWithContext(
                "com.sun.star.frame.DispatchHelper", ctx)
            helper.executeDispatch(frame, ".uno:Sidebar", "", 0, ())
        except Exception:
            logutil.exception("open_panel: sidebar")
