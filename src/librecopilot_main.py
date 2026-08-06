# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Point d'entrée UNO de l'extension LibreCopilot.

pythonloader ajoute automatiquement le dossier ./pythonpath au sys.path
avant d'exécuter ce fichier : les imports « copilot.* » fonctionnent donc
sans manipulation supplémentaire.
"""

import unohelper

from librecopilot import bootstrap, factory, handler, logutil

g_ImplementationHelper = unohelper.ImplementationHelper()

g_ImplementationHelper.addImplementation(
    factory.PanelFactory, factory.IMPL_NAME, factory.SERVICE_NAMES)

g_ImplementationHelper.addImplementation(
    handler.ProtocolHandler, handler.IMPL_NAME, handler.SERVICE_NAMES)

g_ImplementationHelper.addImplementation(
    bootstrap.Bootstrap, bootstrap.IMPL_NAME, bootstrap.SERVICE_NAMES)

logutil.log("librecopilot_main chargé")
