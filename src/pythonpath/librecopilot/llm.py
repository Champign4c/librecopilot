# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Client HTTP pour un serveur llama.cpp local (llama-server).

Uniquement la bibliothèque standard : l'extension ne peut rien installer
dans le Python embarqué de LibreOffice.

Compatible avec l'API OpenAI exposée par llama-server :
  POST /v1/chat/completions   (streaming SSE ou réponse unique)
  GET  /v1/models
  GET  /health
"""

import json
import socket
import threading
import urllib.error
import urllib.request

from . import logutil


class Cancelled(Exception):
    """Levée quand l'utilisateur interrompt la génération."""


class LLMError(Exception):
    """Erreur réseau ou serveur, message déjà lisible par l'utilisateur."""


class CancelToken:
    """Jeton d'annulation partagé entre le thread UI et le thread réseau."""

    def __init__(self):
        self._event = threading.Event()

    def cancel(self):
        self._event.set()

    def reset(self):
        self._event.clear()

    @property
    def cancelled(self):
        return self._event.is_set()

    def check(self):
        if self._event.is_set():
            raise Cancelled()


def _base(cfg):
    url = (cfg.get("server_url") or "").strip().rstrip("/")
    if not url:
        raise LLMError("Aucune URL de serveur configurée.")
    if "://" not in url:
        url = "http://" + url
    return url


def _headers(cfg):
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "LibreCopilot/0.1",
    }
    key = (cfg.get("api_key") or "").strip()
    if key:
        headers["Authorization"] = "Bearer " + key
    return headers


def _friendly(exc, url):
    if isinstance(exc, urllib.error.HTTPError):
        try:
            body = exc.read().decode("utf-8", "replace")[:500]
        except Exception:
            body = ""
        return LLMError("Le serveur a répondu %s.\n%s" % (exc.code, body))
    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, socket.timeout):
            return LLMError("Délai d'attente dépassé. Le modèle est peut-être "
                            "trop lent : augmentez le délai dans les réglages.")
        return LLMError(
            "Impossible de joindre %s.\nVérifiez que llama-server tourne "
            "(llama-server -m modele.gguf --host 127.0.0.1 --port 8080)."
            % url)
    if isinstance(exc, socket.timeout):
        return LLMError("Délai d'attente dépassé.")
    return LLMError(str(exc))


# --------------------------------------------------------------------------
# Diagnostic
# --------------------------------------------------------------------------

def list_models(cfg):
    """Retourne la liste des identifiants de modèles exposés par le serveur."""
    url = _base(cfg) + "/v1/models"
    req = urllib.request.Request(url, headers=_headers(cfg), method="GET")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            payload = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception as exc:
        raise _friendly(exc, url)
    out = []
    for item in payload.get("data") or []:
        ident = item.get("id")
        if ident:
            out.append(ident)
    return out


def health(cfg):
    """(ok, message) — test de disponibilité rapide du serveur."""
    try:
        models = list_models(cfg)
    except LLMError as exc:
        return False, str(exc)
    if models:
        return True, models[0]
    return True, ""


def resolve_model(cfg):
    """Nom de modèle à envoyer : celui configuré, sinon le premier disponible."""
    name = (cfg.get("model") or "").strip()
    if name:
        return name
    try:
        models = list_models(cfg)
        if models:
            return models[0]
    except LLMError:
        pass
    return "local-model"


# --------------------------------------------------------------------------
# Génération
# --------------------------------------------------------------------------

def chat(cfg, messages, on_delta=None, token=None):
    """Appelle /v1/chat/completions et retourne le texte complet.

    on_delta(fragment) est appelé au fil de l'eau en mode streaming.
    token : CancelToken permettant d'interrompre la génération.
    """
    url = _base(cfg) + "/v1/chat/completions"
    stream = bool(cfg.get("stream", True)) and on_delta is not None
    body = {
        "model": resolve_model(cfg),
        "messages": messages,
        "temperature": float(cfg.get("temperature", 0.3)),
        "top_p": float(cfg.get("top_p", 0.95)),
        "max_tokens": int(cfg.get("max_tokens", 2048)),
        "stream": stream,
    }
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=_headers(cfg),
                                 method="POST")
    timeout = float(cfg.get("timeout", 180))
    logutil.log("llm.chat ->", url, "modele=", body["model"],
                "stream=", stream, "msgs=", len(messages))

    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
    except Exception as exc:
        raise _friendly(exc, url)

    try:
        if not stream:
            payload = json.loads(resp.read().decode("utf-8", "replace"))
            return _extract_message(payload)
        return _read_stream(resp, on_delta, token)
    finally:
        try:
            resp.close()
        except Exception:
            pass


def _extract_message(payload):
    choices = payload.get("choices") or []
    if not choices:
        raise LLMError("Réponse vide du serveur.")
    message = choices[0].get("message") or {}
    return message.get("content") or ""


def _read_stream(resp, on_delta, token):
    chunks = []
    for raw in resp:
        if token is not None and token.cancelled:
            raise Cancelled()
        line = raw.decode("utf-8", "replace").strip()
        if not line or not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload == "[DONE]":
            break
        try:
            event = json.loads(payload)
        except ValueError:
            continue
        if "error" in event and event["error"]:
            raise LLMError(str(event["error"]))
        for choice in event.get("choices") or []:
            delta = choice.get("delta") or {}
            piece = delta.get("content")
            if piece:
                chunks.append(piece)
                if on_delta is not None:
                    on_delta(piece)
    return "".join(chunks)
