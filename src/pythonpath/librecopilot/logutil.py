# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Journalisation dans le profil utilisateur LibreOffice.

Les exceptions levées dans une extension UNO sont silencieuses côté UI :
ce module est le seul moyen fiable de diagnostiquer.
"""

import os
import sys
import time
import traceback
import threading

_LOCK = threading.Lock()
_PATH = None
_ENABLED = True


def _resolve_path(ctx):
    """Retourne <profil utilisateur>/librecopilot.log, ou un repli temporaire."""
    try:
        import unohelper
        ps = ctx.ServiceManager.createInstanceWithContext(
            "com.sun.star.util.PathSubstitution", ctx)
        url = ps.substituteVariables("$(user)", True)
        return os.path.join(unohelper.fileUrlToSystemPath(url), "librecopilot.log")
    except Exception:
        import tempfile
        return os.path.join(tempfile.gettempdir(), "librecopilot.log")


def setup(ctx):
    global _PATH
    if _PATH is None:
        _PATH = _resolve_path(ctx)
    return _PATH


def path():
    return _PATH


def log(*parts):
    if not _ENABLED:
        return
    msg = " ".join(str(p) for p in parts)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    line = "[%s] %s\n" % (stamp, msg)
    with _LOCK:
        try:
            target = _PATH
            if target is None:
                import tempfile
                target = os.path.join(tempfile.gettempdir(), "librecopilot.log")
            with open(target, "a", encoding="utf-8") as fh:
                fh.write(line)
        except Exception:
            pass
    try:
        sys.stderr.write(line)
    except Exception:
        pass


def exception(context=""):
    log("ERREUR", context, "\n" + traceback.format_exc())


def guard(fn):
    """Décorateur : journalise toute exception au lieu de la laisser filer.

    Indispensable sur les méthodes appelées par LibreOffice (listeners,
    callbacks) où une exception Python casse silencieusement l'UI.
    """
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception:
            exception(getattr(fn, "__name__", "?"))
            return None
    wrapper.__name__ = getattr(fn, "__name__", "wrapper")
    return wrapper
