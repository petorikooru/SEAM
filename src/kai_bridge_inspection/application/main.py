"""PySide6/QML desktop entry point."""

from __future__ import annotations

import ctypes
import logging
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

from PySide6.QtCore import QMessageLogContext, QTimer, QtMsgType, qInstallMessageHandler
from PySide6.QtGui import QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtWidgets import QApplication

from kai_bridge_inspection.logging.configuration import configure_logging

from .bootstrap import bootstrap_desktop
from .workstation import Workstation

PACKAGE_DIR = Path(__file__).resolve().parents[1]
QML_DIR = PACKAGE_DIR / "qml"
ASSETS_DIR = QML_DIR / "assets"

_QT_LOG_LEVELS = {
    QtMsgType.QtDebugMsg: logging.DEBUG,
    QtMsgType.QtInfoMsg: logging.INFO,
    QtMsgType.QtWarningMsg: logging.WARNING,
    QtMsgType.QtCriticalMsg: logging.ERROR,
    QtMsgType.QtFatalMsg: logging.CRITICAL,
}


def _log_qt_message(kind: QtMsgType, context: QMessageLogContext, message: str) -> None:
    logging.getLogger(f"qt.{context.category or 'default'}").log(_QT_LOG_LEVELS[kind], "%s", message)


def main() -> int:
    if os.name == "nt":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(  # type: ignore[attr-defined]
            "kai.bridgeinspection.desktop.5.2.0"
        )
    try:
        from PySide6.QtWebEngineQuick import QtWebEngineQuick
        QtWebEngineQuick.initialize()
    except ImportError:
        pass

    application = QApplication(sys.argv)
    application.setApplicationName("SEAM")
    application.setDesktopFileName("seam")
    application.setOrganizationName("KAI")
    application.setWindowIcon(QIcon(str(ASSETS_DIR / "KAI.svg")))

    engine = QQmlApplicationEngine()
    engine.addImportPath(str(PACKAGE_DIR))

    context = engine.rootContext()
    workstation = Workstation(application)
    context.setContextProperty("workstation", workstation)
    application.aboutToQuit.connect(workstation.shutdown)
    if workstation.role == "Client":
        engine.loadFromModule("qml", "RemoteClient")
        if not engine.rootObjects():
            return 1
        workstation.attach(engine.rootObjects()[0], None)
        return application.exec()

    services = bootstrap_desktop()
    debug = services.backend_controller.getDebugPrint()
    configure_logging(
        services.paths.desktop_log,
        "desktop",
        debug=debug,
        console_enabled=debug,
    )
    qInstallMessageHandler(_log_qt_message)
    context.setContextProperty("backend", services.backend_controller)
    context.setContextProperty("daemonController", services.daemon_controller)
    context.setContextProperty("applicationController", services.application_controller)
    context.setContextProperty("settingsController", services.settings_controller)
    context.setContextProperty("dashboardController", services.dashboard_controller)
    context.setContextProperty("sparkplugController", services.sparkplug_controller)

    application.aboutToQuit.connect(services.backend_controller.stopServices)
    engine.loadFromModule("qml", "Main")
    if not engine.rootObjects():
        return 1
    workstation.attach(engine.rootObjects()[0], services.backend_controller)
    QTimer.singleShot(0, services.backend_controller, services.backend_controller.startServices)
    return application.exec()
