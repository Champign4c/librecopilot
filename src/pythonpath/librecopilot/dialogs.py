# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Petits dialogues utilitaires (saisie d'instruction libre)."""

from . import logutil, strings, uihelper
from com.sun.star.awt.PushButtonType import OK as BTN_OK, CANCEL as BTN_CANCEL

DLG = "com.sun.star.awt.UnoControlDialogModel"


def ask_text(ctx, frame, title, message, default=""):
    """Retourne le texte saisi, ou None si annulé."""
    try:
        smgr = ctx.ServiceManager
        model = smgr.createInstanceWithContext(DLG, ctx)
        model.Title = title
        model.Width, model.Height = 240, 92
        model.PositionX, model.PositionY = 140, 100

        label = model.createInstance("com.sun.star.awt.UnoControlFixedTextModel")
        label.PositionX, label.PositionY = 8, 8
        label.Width, label.Height = 224, 10
        label.Label = message
        label.Name = "msg"
        model.insertByName("msg", label)

        edit = model.createInstance("com.sun.star.awt.UnoControlEditModel")
        edit.PositionX, edit.PositionY = 8, 22
        edit.Width, edit.Height = 224, 44
        edit.MultiLine = True
        edit.VScroll = True
        edit.Text = default or ""
        edit.Name = "value"
        model.insertByName("value", edit)

        ok = model.createInstance("com.sun.star.awt.UnoControlButtonModel")
        ok.PositionX, ok.PositionY = 122, 72
        ok.Width, ok.Height = 54, 14
        ok.Label = strings.t("ok")
        ok.PushButtonType = BTN_OK
        ok.DefaultButton = True
        ok.Name = "ok"
        model.insertByName("ok", ok)

        cancel = model.createInstance("com.sun.star.awt.UnoControlButtonModel")
        cancel.PositionX, cancel.PositionY = 180, 72
        cancel.Width, cancel.Height = 54, 14
        cancel.Label = strings.t("cancel")
        cancel.PushButtonType = BTN_CANCEL
        cancel.Name = "cancel"
        model.insertByName("cancel", cancel)

        dialog = smgr.createInstanceWithContext(
            "com.sun.star.awt.UnoControlDialog", ctx)
        dialog.setModel(model)
        parent = frame.getContainerWindow() if frame else None
        dialog.createPeer(uihelper.toolkit(ctx), parent)
        result = dialog.execute()
        value = dialog.getControl("value").getText()
        dialog.dispose()
        return value if result == 1 else None
    except Exception:
        logutil.exception("dialogs.ask_text")
        return None
