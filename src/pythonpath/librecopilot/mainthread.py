# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Renvoi d'exécution vers le thread principal de LibreOffice.

Toute modification de document ou de contrôle UI doit se faire dans le
thread principal. Le service com.sun.star.awt.AsyncCallback poste un
évènement utilisateur traité par la boucle principale : c'est le pont.

La donnée transportée par addCallback ne peut pas être un objet Python
arbitraire ; on passe donc une chaîne vide et on garde les callables dans
une file interne.
"""

import collections
import threading

import unohelper
from com.sun.star.awt import XCallback

from . import logutil


class Dispatcher(unohelper.Base, XCallback):

    def __init__(self, ctx):
        self.ctx = ctx
        self._queue = collections.deque()
        self._lock = threading.Lock()
        self._async = None
        try:
            self._async = ctx.ServiceManager.createInstanceWithContext(
                "com.sun.star.awt.AsyncCallback", ctx)
        except Exception:
            logutil.exception("mainthread: AsyncCallback indisponible")

    def post(self, fn):
        """Programme fn() dans le thread principal (ou l'exécute sur place)."""
        if self._async is None:
            # Repli : pas de pont disponible, on exécute immédiatement.
            try:
                fn()
            except Exception:
                logutil.exception("mainthread.post (repli)")
            return
        with self._lock:
            self._queue.append(fn)
        try:
            self._async.addCallback(self, "")
        except Exception:
            logutil.exception("mainthread.addCallback")
            self._drain()

    # XCallback
    def notify(self, data):
        self._drain()

    def _drain(self):
        while True:
            with self._lock:
                if not self._queue:
                    return
                fn = self._queue.popleft()
            try:
                fn()
            except Exception:
                logutil.exception("mainthread: callback")


_instances = {}
_lock = threading.Lock()


def get(ctx):
    """Un dispatcher par contexte de composant."""
    with _lock:
        key = id(ctx)
        inst = _instances.get(key)
        if inst is None:
            inst = Dispatcher(ctx)
            _instances[key] = inst
        return inst


def run_async(fn, *args, **kwargs):
    """Lance fn dans un thread de travail (nommé, non bloquant)."""
    thread = threading.Thread(target=_wrap, args=(fn, args, kwargs),
                              name="copilot-worker", daemon=True)
    thread.start()
    return thread


def _wrap(fn, args, kwargs):
    try:
        fn(*args, **kwargs)
    except Exception:
        logutil.exception("worker")
