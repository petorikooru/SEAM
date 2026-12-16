"""Exercise motion controls and map geometry in an isolated Qt event loop."""

import os
import subprocess
import sys
from pathlib import Path

import pytest


def test_motion_controls_and_map() -> None:
    pytest.importorskip("PySide6.QtCharts")
    package = Path(__file__).resolve().parents[2] / "src/kai_bridge_inspection"
    script = """
import sys
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QUrl, QObject
from PySide6.QtQml import QQmlApplicationEngine, QQmlExpression
from PySide6.QtTest import QTest

app = QApplication([])
engine = QQmlApplicationEngine()
root = Path(sys.argv[1])
engine.addImportPath(str(root))
engine.loadData(
    b'''
import QtQuick
import QtLocation
import "qml/components"
import "qml/components/sensor"
import "qml/dialogs"
Window {
    width: 1100; height: 780; visible: true
    HistoryChartDialog { objectName: "hist" }
    MotionChartPanel { id: panel; objectName: "panel"; width: 1050; height: 600
        MotionChart { objectName: "chart"; defaultYMin: -panel.yLimit; defaultYMax: panel.yLimit; autoScaleY: panel.autoScaleY }
    }
    LocationGroupRegions { id: regions; objectName: "regions"
        groups: [{name:"a", colorIndex:0, sensorCoordinates:[{lat:0,lon:2},{lat:0,lon:0},{lat:0,lon:1},{lat:0,lon:1}]},{name:"b",colorIndex:1,lat:4,lon:3}]
    }
    Map { objectName: "map"; width: 500; height: 300
        plugin: Plugin {name:"itemsoverlay"}
        LocationGroupAreas { model: regions }
    }
}
''',
    QUrl.fromLocalFile(str(root / "test.qml")),
)
win = engine.rootObjects()[0]
QTest.qWait(150)


def ev(name, code):
    obj = win.findChild(QObject, name)
    ctx = engine.contextForObject(obj)
    # Resolve private QML ids in the component context, not the window.
    for child in obj.children():
        c = engine.contextForObject(child)
        if c and c.objectForName(
            {"chart": "axisY", "hist": "metricCombo", "panel": "rangePicker"}.get(name, "never")
        ):
            ctx = c
            break
    ex = QQmlExpression(ctx, obj, code)
    value, _ = ex.evaluate()
    assert not ex.hasError(), ex.error().toString()
    return value


assert ev("regions", "get(0).route.count === 3 && get(0).route.get(1).lon === 1")
assert ev("map", "mapItems.some(item => item.path && item.path.length === 3)")
assert ev("map", "mapItems.some(item => item.visible && item.radius === 50)")
assert ev("chart", "axisY.min === -3 && axisY.max === 3")
for index, limit in enumerate([2, 3, 4, 8]):
    ev("panel", f"rangePicker.activated({index})")
    assert ev("chart", f"axisY.min === -{limit} && axisY.max === {limit}")
ev("panel", "autoScaleY = true; rangePicker.activated(2)")
assert ev("panel", "!autoScaleY && yLimit === 4")
ev("panel", "inclination = true")
assert ev("chart", "axisY.max") == 45
ev("panel", "rangePicker.activated(1)")
assert ev("chart", "axisY.max") == 90

assert ev("hist", "appendMetrics(['ACC/X','ACC/ROLL','OTHER']); metricModel.count-presetMetricCount") == 1
for label, group, limit, index, new_limit in [
    ("Acceleration", "ACC/X,ACC/Y,ACC/Z", 3, 0, 2),
    ("Inclination", "ACC/PITCH,ACC/ROLL", 45, 1, 90),
]:
    ev("hist", f"metricCombo.currentIndex = metricCombo.find('{label}')")
    assert ev("hist", "motionAxes.join(',')") == group
    assert ev("hist", "!historyChart.legend.visible")
    ev("hist", "setSeriesVisibility(motionAxes); chartReady = true; fitVisibleY()")
    assert ev("hist", "axisY.max") == limit
    assert ev("hist", "lineB.visible")
    ev("hist", "toggleAxis(1, false); setSeriesVisibility(motionAxes)")
    assert ev("hist", "lineA.visible && !lineB.visible")
    ev(
        "hist",
        "displayHistory([1, 20].map(v => ({count: 2, points: [[1000,v],[1200,v]], "
        "minX: 1000, maxX: 1200, minY: v, maxY: v, gaps: [[1000,1200]]}))); "
        "autoScaleY=true; fitVisibleY()",
    )
    assert ev("hist", "historyLines.length === 1 && historyLines[0].gaps.length === 1 && axisY.max < 2")
    assert ev("hist", "toggleAxis(1,true); historyLines.length === 2")
    ev("hist", f"motionRange.activated({index})")
    assert ev("hist", f"axisY.min === -{new_limit} && axisY.max === {new_limit}")
ev("hist", "metricCombo.currentIndex = 0")
assert ev("hist", "historyChart.legend.visible && motionAxes.length === 0")
"""
    subprocess.run(
        [sys.executable, "-c", script, str(package)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software"},
        check=True,
        timeout=30,
    )
