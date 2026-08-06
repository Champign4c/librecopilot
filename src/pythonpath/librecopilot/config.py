# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Configuration persistée dans le profil utilisateur (JSON).

On évite volontairement un schéma .xcs/.xcu : un simple fichier JSON dans
$(user) est lisible, éditable à la main et ne casse pas à la mise à jour
de l'extension.
"""

import json
import os
import threading

from . import logutil

FILENAME = "librecopilot.json"

DEFAULTS = {
    # --- serveur llama.cpp ---
    "server_url": "http://127.0.0.1:8080",
    "api_key": "",
    "model": "",              # vide => premier modèle exposé par /v1/models
    "timeout": 180,
    "stream": True,
    # --- inférence ---
    "temperature": 0.3,
    "top_p": 0.95,
    "max_tokens": 2048,
    "system_prompt": "",      # vide => prompt système par défaut de actions.py
    # --- comportement ---
    "target_language": "Français",
    "tone": "professionnel",
    "context_chars": 1200,    # contexte du document envoyé autour de la sélection
    "auto_apply": True,       # appliquer directement au document en fin de flux
    "ui_language": "auto",    # auto | fr | en
}

_lock = threading.Lock()
_cache = None
_path = None


def _resolve_path(ctx):
    try:
        import unohelper
        ps = ctx.ServiceManager.createInstanceWithContext(
            "com.sun.star.util.PathSubstitution", ctx)
        url = ps.substituteVariables("$(user)", True)
        return os.path.join(unohelper.fileUrlToSystemPath(url), FILENAME)
    except Exception:
        logutil.exception("config._resolve_path")
        import tempfile
        return os.path.join(tempfile.gettempdir(), FILENAME)


def path(ctx=None):
    global _path
    if _path is None and ctx is not None:
        _path = _resolve_path(ctx)
    return _path


def load(ctx=None):
    """Retourne le dictionnaire de configuration (fusionné avec les défauts)."""
    global _cache
    with _lock:
        if _cache is not None:
            return dict(_cache)
        target = path(ctx)
        data = dict(DEFAULTS)
        if target and os.path.exists(target):
            try:
                with open(target, "r", encoding="utf-8") as fh:
                    stored = json.load(fh)
                if isinstance(stored, dict):
                    data.update({k: v for k, v in stored.items() if k in DEFAULTS})
            except Exception:
                logutil.exception("config.load")
        _cache = data
        return dict(data)


def save(values, ctx=None):
    """Met à jour puis persiste la configuration. Retourne la config complète."""
    global _cache
    with _lock:
        data = dict(_cache) if _cache is not None else dict(DEFAULTS)
        data.update({k: v for k, v in values.items() if k in DEFAULTS})
        _cache = data
        target = path(ctx)
        try:
            with open(target, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, ensure_ascii=False)
        except Exception:
            logutil.exception("config.save")
        return dict(data)


def reset():
    """Vide le cache mémoire (rechargement au prochain load)."""
    global _cache
    with _lock:
        _cache = None
