# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Amorçage : branche le menu contextuel sur tous les documents Writer.

Enregistré comme com.sun.star.task.Job déclenché par onFirstVisibleTask,
puis à l'écoute du GlobalEventBroadcaster pour les documents suivants.
"""

import unohelper
from com.sun.star.task import XJob
from com.sun.star.lang import XServiceInfo
from com.sun.star.document import XDocumentEventListener

from . import config, contextmenu, logutil, strings

IMPL_NAME = "org.librecopilot.Bootstrap"
SERVICE_NAMES = ("com.sun.star.task.Job",)

VIEW_EVENTS = ("OnViewCreated", "OnLoadFinished", "OnNew", "OnLoad")

_started = False


class DocumentListener(unohelper.Base, XDocumentEventListener):

    def __init__(self, ctx):
        self.ctx = ctx

    @logutil.guard
    def documentEventOccured(self, event):
        if event.EventName not in VIEW_EVENTS:
            return
        controller = getattr(event, "ViewController", None)
        if controller is None:
            try:
                controller = event.Source.getCurrentController()
            except Exception:
                return
        contextmenu.attach(self.ctx, controller)

    def disposing(self, event):
        pass


def ensure(ctx):
    """Initialisation unique et idempotente.

    Appelée par le job onFirstVisibleTask, mais aussi par la fabrique du
    volet et le gestionnaire de protocole : si le job n'a pas pu se
    déclencher, le menu contextuel se branche quand même.
    """
    global _started
    logutil.setup(ctx)
    if _started:
        contextmenu.attach_all(ctx)
        return
    _started = True
    config.load(ctx)
    strings.init(ctx)
    logutil.log("LibreCopilot : amorçage")
    try:
        broadcaster = ctx.ServiceManager.createInstanceWithContext(
            "com.sun.star.frame.GlobalEventBroadcaster", ctx)
        broadcaster.addDocumentEventListener(DocumentListener(ctx))
    except Exception:
        logutil.exception("bootstrap: GlobalEventBroadcaster")
    attached = contextmenu.attach_all(ctx)
    logutil.log("LibreCopilot : prêt,", attached, "document(s) branché(s)")


class Bootstrap(unohelper.Base, XJob, XServiceInfo):

    def __init__(self, ctx):
        self.ctx = ctx

    @logutil.guard
    def execute(self, arguments):
        ensure(self.ctx)
        return None

    def getImplementationName(self):
        return IMPL_NAME

    def supportsService(self, name):
        return name in SERVICE_NAMES

    def getSupportedServiceNames(self):
        return SERVICE_NAMES
