from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest


def test_telemetry_path_picker_preserves_local_urls_and_cancellation(tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QUrl
    from PySide6.QtWidgets import QFileDialog

    from kai_bridge_inspection.controllers.backend_controller import BackendController

    controller = SimpleNamespace(
        getDbPath=lambda: str(tmp_path),
        _history_archive_path="",
        tr=lambda text: text,
    )
    archive = tmp_path / "archive #%.sqlite3"
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(archive), "")) as choose_file:
        picked = BackendController.chooseTelemetryPath(controller, "Archive", False)
        assert QUrl(picked).toLocalFile() == str(archive)
        assert choose_file.call_args.args[2] == str(tmp_path)
        assert "*.sqlite3" in choose_file.call_args.args[3]

    with patch.object(QFileDialog, "getExistingDirectory", return_value=str(tmp_path)) as choose_folder:
        picked = BackendController.chooseTelemetryPath(controller, "Data folder", True)
        assert QUrl(picked).toLocalFile() == str(tmp_path)
        choose_folder.assert_called_once_with(None, "Data folder", str(tmp_path))

    with patch.object(QFileDialog, "getOpenFileName", return_value=("", "")):
        assert BackendController.chooseTelemetryPath(controller, "Archive", False) == ""


def test_motion_chart_hover_selects_a_visible_sample_and_clears() -> None:
    pytest.importorskip("PySide6.QtCharts")
    package = Path(__file__).resolve().parents[2] / "src/kai_bridge_inspection"
    script = """
import sys
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, QUrl
from PySide6.QtQml import QQmlApplicationEngine, QQmlExpression
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

app = QApplication([])
engine = QQmlApplicationEngine()
package = Path(sys.argv[1])
engine.addImportPath(str(package))
qml = '''
import QtQuick
import "qml/components/sensor"

Window {
    width: 720
    height: 480
    visible: true

    MotionChart {
        objectName: "motion"
        anchors.fill: parent
        autoScaleY: false
        seriesDefinitions: [{name: "X", color: "orange"}, {name: "Y", color: "blue"}]
    }
}
'''
engine.loadData(qml.encode(), QUrl.fromLocalFile(str(package / "hover-smoke.qml")))
window = engine.rootObjects()[0]
motion = window.findChild(QQuickItem, "motion")
callout = motion.findChild(QQuickItem, "chartPointCallout")
details = callout.findChild(QQuickItem, "chartPointDetails")

def evaluate(code):
    expression = QQmlExpression(engine.contextForObject(motion), motion, code)
    result, _ = expression.evaluate()
    assert not expression.hasError(), expression.error().toString()
    return result

evaluate("seriesAt(0).append(0.5, 1.25); seriesAt(1).append(0.5, -1.25)")
QTest.qWait(100)
point = evaluate("chartView.mapToPosition(seriesAt(0).at(0), seriesAt(0))").toPoint()
QTest.mouseMove(window, point)
QTest.qWait(100)
assert callout.isVisible() and details.property("text").splitlines() == ["X  1.25", "0.5000 s"]
QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=point)
QTest.qWait(50)
assert not callout.isVisible()
QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=point)
evaluate("setSeriesVisible(0, false)")
QTest.qWait(100)
assert not callout.isVisible()
point = evaluate("chartView.mapToPosition(seriesAt(1).at(0), seriesAt(1))").toPoint()
QTest.mouseMove(window, point)
QTest.qWait(100)
assert callout.isVisible() and details.property("text").splitlines()[0] == "Y  -1.25"
QTest.mouseMove(window, QPoint(1, 1))
QTest.qWait(100)
assert not callout.isVisible()
"""
    environment = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software"}
    subprocess.run([sys.executable, "-c", script, str(package)], env=environment, check=True, timeout=15)
