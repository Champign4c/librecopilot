# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Fabrique du volet latéral : com.sun.star.ui.UIElementFactory.

Appelée par le gestionnaire de volet latéral pour l'URL de ressource
private:resource/toolpanel/LibreCopilotPanelFactory/LibreCopilotPanel.
"""

import unohelper
from com.sun.star.ui import XUIElementFactory
from com.sun.star.lang import XServiceInfo

from . import logutil

IMPL_NAME = "org.librecopilot.PanelFactory"
SERVICE_NAMES = ("com.sun.star.ui.UIElementFactory",)


class PanelFactory(unohelper.Base, XUIElementFactory, XServiceInfo):

    def __init__(self, ctx):
        self.ctx = ctx
        logutil.setup(ctx)

    def createUIElement(self, resource_url, arguments):
        try:
            args = {}
            for item in arguments or ():
                args[item.Name] = item.Value
            frame = args.get("Frame")
            parent = args.get("ParentWindow")
            logutil.log("createUIElement", resource_url,
                        "parent=", parent is not None)
            if parent is None:
                return None
            from . import bootstrap
            bootstrap.ensure(self.ctx)
            from .panel import LibreCopilotPanel
            return LibreCopilotPanel(self.ctx, frame, parent, resource_url)
        except Exception:
            logutil.exception("PanelFactory.createUIElement")
            return None

    def getImplementationName(self):
        return IMPL_NAME

    def supportsService(self, name):
        return name in SERVICE_NAMES

    def getSupportedServiceNames(self):
        return SERVICE_NAMES
