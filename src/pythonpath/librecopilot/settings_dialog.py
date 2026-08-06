# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Boîte de dialogue de réglages (serveur llama.cpp et paramètres d'inférence).

Construite par programme : pas de .xdl à maintenir, et le dialogue suit
automatiquement le thème et la taille de police de LibreOffice.
"""

import uno
import unohelper
from com.sun.star.awt.PushButtonType import OK as BTN_OK, CANCEL as BTN_CANCEL

from . import config, llm, logutil, mainthread, strings, uihelper

DLG = "com.sun.star.awt.UnoControlDialogModel"
W = 260
LABEL_W = 96
FIELD_X = 100
FIELD_W = W - FIELD_X - 8
ROW_H = 12
STEP = 16


class _Fields(object):
    pass


def _add(model, kind, name, x, y, w, h, props):
    ctrl = model.createInstance("com.sun.star.awt.UnoControl%sModel" % kind)
    ctrl.PositionX, ctrl.PositionY = x, y
    ctrl.Width, ctrl.Height = w, h
    ctrl.Name = name
    for key, value in props.items():
        try:
            uihelper.set_property(ctrl, key, value)
        except Exception:
            logutil.log("réglages : propriété ignorée", kind, key)
    model.insertByName(name, ctrl)
    return ctrl


def _row(model, y, label, name, value, kind="Edit", props=None):
    _add(model, "FixedText", name + "_l", 8, y + 1, LABEL_W, ROW_H,
         {"Label": label})
    merged = {"Text": str(value)}
    merged.update(props or {})
    _add(model, kind, name, FIELD_X, y, FIELD_W, ROW_H, merged)
    return y + STEP


def show(ctx, frame):
    """Affiche le dialogue. Retourne True si la configuration a été modifiée."""
    strings.init(ctx)
    cfg = config.load(ctx)
    smgr = ctx.ServiceManager
    model = smgr.createInstanceWithContext(DLG, ctx)
    model.Title = strings.t("settings_title")
    model.PositionX, model.PositionY = 120, 80
    model.Width = W

    y = 8
    y = _row(model, y, strings.t("server_url"), "server_url",
             cfg["server_url"])
    y = _row(model, y, strings.t("model"), "model", cfg["model"])
    y = _row(model, y, strings.t("api_key"), "api_key", cfg["api_key"],
             props={"EchoChar": ord("*")})
    y = _row(model, y, strings.t("temperature"), "temperature",
             cfg["temperature"])
    y = _row(model, y, strings.t("max_tokens"), "max_tokens",
             cfg["max_tokens"])
    y = _row(model, y, strings.t("timeout"), "timeout", cfg["timeout"])
    y = _row(model, y, strings.t("context_chars"), "context_chars",
             cfg["context_chars"])
    y = _row(model, y, strings.t("tone"), "tone", cfg["tone"],
             kind="ComboBox",
             props={"Dropdown": True,
                    "StringItemList": tuple(strings.TONES)})
    y = _row(model, y, strings.t("language"), "target_language",
             cfg["target_language"], kind="ComboBox",
             props={"Dropdown": True,
                    "StringItemList": tuple(strings.LANGUAGES)})

    _add(model, "FixedText", "sys_l", 8, y + 1, LABEL_W, ROW_H,
         {"Label": strings.t("system_prompt")})
    _add(model, "Edit", "system_prompt", FIELD_X, y, FIELD_W, 34,
         {"Text": cfg["system_prompt"], "MultiLine": True, "VScroll": True})
    y += 38

    _add(model, "Button", "test", 8, y, 74, 14,
         {"Label": strings.t("test")})
    _add(model, "FixedText", "test_result", 88, y + 2, W - 96, ROW_H,
         {"Label": ""})
    y += 20

    _add(model, "Button", "ok", W - 118, y, 54, 14,
         {"Label": strings.t("ok"), "PushButtonType": BTN_OK,
          "DefaultButton": True})
    _add(model, "Button", "cancel", W - 60, y, 54, 14,
         {"Label": strings.t("cancel"), "PushButtonType": BTN_CANCEL})
    y += 22
    model.Height = y

    dialog = smgr.createInstanceWithContext(
        "com.sun.star.awt.UnoControlDialog", ctx)
    dialog.setModel(model)
    parent = frame.getContainerWindow() if frame else None
    dialog.createPeer(uihelper.toolkit(ctx), parent)

    test_label = dialog.getControl("test_result")
    dialog.getControl("test").addActionListener(
        uihelper.ActionListener(
            lambda: _test(ctx, dialog, test_label)))

    try:
        result = dialog.execute()
    finally:
        pass

    changed = False
    if result == 1:
        values = _read(dialog)
        config.save(values, ctx)
        changed = True
    try:
        dialog.dispose()
    except Exception:
        pass
    return changed


def _text(dialog, name):
    try:
        return dialog.getControl(name).getText()
    except Exception:
        return ""


def _read(dialog):
    values = {
        "server_url": _text(dialog, "server_url").strip(),
        "model": _text(dialog, "model").strip(),
        "api_key": _text(dialog, "api_key"),
        "system_prompt": _text(dialog, "system_prompt"),
        "tone": _text(dialog, "tone").strip() or "professionnel",
        "target_language": _text(dialog, "target_language").strip() or
                           "Français",
    }
    for key, cast, default in (("temperature", float, 0.3),
                               ("max_tokens", int, 2048),
                               ("timeout", float, 180),
                               ("context_chars", int, 1200)):
        raw = _text(dialog, key).strip().replace(",", ".")
        try:
            values[key] = cast(raw)
        except (TypeError, ValueError):
            values[key] = default
    return values


def _test(ctx, dialog, label):
    cfg = dict(config.load(ctx))
    cfg.update(_read(dialog))
    uihelper.set_label(label, strings.t("checking"))
    dispatcher = mainthread.get(ctx)

    def work():
        ok, info = llm.health(cfg)
        if ok:
            text = "✔ %s %s" % (strings.t("connected"), info or "")
        else:
            text = "✖ " + info.split("\n")[0][:80]
        dispatcher.post(lambda: uihelper.set_label(label, text))

    mainthread.run_async(work)
