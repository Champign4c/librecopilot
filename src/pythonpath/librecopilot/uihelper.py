# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Fabrication de contrôles awt UNO dans un conteneur natif.

Le volet latéral n'accepte pas un .xdl : il faut construire l'arbre de
contrôles à la main. Ce module encapsule la partie répétitive.
"""

import uno
import unohelper
from com.sun.star.awt import XActionListener, XItemListener, XTextListener
from com.sun.star.awt import XWindowListener, XMouseListener
from com.sun.star.awt.PosSize import POSSIZE

from . import logutil

PREFIX = "com.sun.star.awt.UnoControl"


def toolkit(ctx):
    return ctx.ServiceManager.createInstanceWithContext(
        "com.sun.star.awt.Toolkit", ctx)


def create_container(ctx, parent_window):
    """Conteneur enfant de la fenêtre fournie par le volet latéral."""
    smgr = ctx.ServiceManager
    container = smgr.createInstanceWithContext(PREFIX + "Container", ctx)
    model = smgr.createInstanceWithContext(PREFIX + "ContainerModel", ctx)
    container.setModel(model)
    container.createPeer(parent_window.getToolkit(), parent_window)
    return container


def set_property(model, key, value):
    """Affecte une propriété en typant explicitement les listes de chaînes.

    pyuno convertit un tuple Python en []any ; les propriétés comme
    StringItemList exigent []string, d'où le passage par uno.invoke.
    """
    if isinstance(value, (tuple, list)) and all(
            isinstance(v, str) for v in value):
        uno.invoke(model, "setPropertyValue",
                   (key, uno.Any("[]string", tuple(value))))
        return
    model.setPropertyValue(key, value)


def add(ctx, container, kind, name, props=None, listeners=None):
    """Crée un contrôle, l'ajoute au conteneur et retourne (contrôle, modèle)."""
    smgr = ctx.ServiceManager
    control = smgr.createInstanceWithContext(PREFIX + kind, ctx)
    model = smgr.createInstanceWithContext(PREFIX + kind + "Model", ctx)
    for key, value in (props or {}).items():
        try:
            set_property(model, key, value)
        except Exception:
            logutil.log("propriété ignorée", kind, key)
    control.setModel(model)
    container.addControl(name, control)
    for event, listener in (listeners or {}).items():
        try:
            getattr(control, "add" + event)(listener)
        except Exception:
            logutil.exception("add%s sur %s" % (event, name))
    return control


def place(control, x, y, width, height):
    try:
        control.setPosSize(int(x), int(y), int(max(0, width)),
                           int(max(0, height)), POSSIZE)
    except Exception:
        logutil.exception("place")


def set_visible(control, visible):
    try:
        control.setVisible(bool(visible))
    except Exception:
        pass


def set_text(control, text):
    try:
        control.setText(text or "")
    except Exception:
        try:
            control.getModel().setPropertyValue("Label", text or "")
        except Exception:
            pass


def set_label(control, text):
    try:
        control.getModel().setPropertyValue("Label", text or "")
    except Exception:
        pass


def set_enabled(control, enabled):
    try:
        control.getModel().setPropertyValue("Enabled", bool(enabled))
    except Exception:
        pass


def fill_list(control, values, selected=None):
    try:
        model = control.getModel()
        set_property(model, "StringItemList", tuple(values))
        if selected is not None and selected in values:
            control.selectItemPos(values.index(selected), True)
        elif values:
            control.selectItemPos(0, True)
    except Exception:
        logutil.exception("fill_list")


# --------------------------------------------------------------------------
# Adaptateurs d'écouteurs
# --------------------------------------------------------------------------

class _Base(unohelper.Base):
    def disposing(self, event):
        pass


class ActionListener(_Base, XActionListener):
    def __init__(self, handler, arg=None):
        self.handler = handler
        self.arg = arg

    @logutil.guard
    def actionPerformed(self, event):
        if self.arg is None:
            self.handler()
        else:
            self.handler(self.arg)


class ItemListener(_Base, XItemListener):
    def __init__(self, handler):
        self.handler = handler

    @logutil.guard
    def itemStateChanged(self, event):
        self.handler(event)


class TextListener(_Base, XTextListener):
    def __init__(self, handler):
        self.handler = handler

    @logutil.guard
    def textChanged(self, event):
        self.handler(event)


class ResizeListener(_Base, XWindowListener):
    def __init__(self, handler):
        self.handler = handler

    @logutil.guard
    def windowResized(self, event):
        self.handler(event.Width, event.Height)

    def windowMoved(self, event):
        pass

    def windowShown(self, event):
        pass

    def windowHidden(self, event):
        pass


class ClickListener(_Base, XMouseListener):
    def __init__(self, handler):
        self.handler = handler

    @logutil.guard
    def mousePressed(self, event):
        self.handler(event)

    def mouseReleased(self, event):
        pass

    def mouseEntered(self, event):
        pass

    def mouseExited(self, event):
        pass


# --------------------------------------------------------------------------
# Presse-papiers
# --------------------------------------------------------------------------

def copy_to_clipboard(ctx, text):
    try:
        from com.sun.star.datatransfer import XTransferable, DataFlavor

        class Transferable(unohelper.Base, XTransferable):
            def __init__(self, value):
                self.value = value
                flavor = DataFlavor()
                flavor.MimeType = "text/plain;charset=utf-16"
                flavor.HumanPresentableName = "Unicode text"
                flavor.DataType = uno.getTypeByName("string")
                self.flavors = (flavor,)

            def getTransferData(self, flavor):
                return self.value

            def getTransferDataFlavors(self):
                return self.flavors

            def isDataFlavorSupported(self, flavor):
                return flavor.MimeType == self.flavors[0].MimeType

        clip = ctx.ServiceManager.createInstanceWithContext(
            "com.sun.star.datatransfer.clipboard.SystemClipboard", ctx)
        clip.setContents(Transferable(text), None)
        return True
    except Exception:
        logutil.exception("copy_to_clipboard")
        return False
