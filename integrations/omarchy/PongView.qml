import QtQuick
import qs.Commons
import qs.Commons as Commons

// One screen's slice of the shared Pong court (see PongSim.qml). Maps the
// simulation's millimetres to this panel's pixels and draws only what falls
// on it: its own paddle, the ball while it is here, a faint score numeral,
// and on the taller panel the time and date above the court.
Item {
  id: view
  clip: true

  property var sim: null
  property string screenName: ""
  property date now: new Date()
  property color ink: "#ecebe6"
  property color leftColor: ink
  property color rightColor: ink
  property string sansFamily: "Adwaita Sans"
  property string serifFamily: "C059"
  property string monoFamily: "iA Writer Mono S"

  readonly property bool isLeft: !!sim && !!sim.leftScreen && sim.leftScreen.name === screenName
  readonly property bool isRight: !!sim && !!sim.rightScreen && sim.rightScreen.name === screenName
  readonly property bool onCourt: isLeft || isRight

  readonly property real ppm: isLeft ? sim.pxL : (isRight ? sim.pxR : 4)
  readonly property real offsetMm: isLeft ? 0 : (isRight ? sim.rightOffset : 0)
  readonly property real screenHmm: isLeft ? sim.hL : (isRight ? sim.hR : 0)
  readonly property real bandTop: onCourt ? (isLeft ? sim.courtInsetL : sim.courtInsetR) * ppm : 0
  readonly property real bandH: onCourt ? sim.fieldH * ppm : 0

  function px(xmm) { return (xmm - offsetMm) * ppm }
  function py(ymm) { return bandTop + ymm * ppm }

  readonly property color ballColor: !sim ? ink
    : sim.lastHit < 0 ? leftColor
    : sim.lastHit > 0 ? rightColor
    : ink

  visible: onCourt

  // Court edge on the taller panel: one hairline where the court begins.
  Rectangle {
    visible: view.bandTop > 2
    x: 0
    y: view.bandTop
    width: view.width
    height: 1
    color: Qt.rgba(view.ink.r, view.ink.g, view.ink.b, 0.09)
  }

  // Own score, huge and barely there, centred in the court.
  Text {
    textFormat: Text.PlainText
    anchors.horizontalCenter: parent.horizontalCenter
    y: view.bandTop + (view.bandH - height) / 2
    text: !view.sim ? "" : String(view.isLeft ? view.sim.scoreL : view.sim.scoreR)
    color: view.ink
    opacity: 0.06
    font.family: view.sansFamily
    font.weight: Font.Thin
    font.pixelSize: Math.max(40, view.bandH * 0.62)
  }

  // Time + date in the taller panel's upper area.
  Column {
    visible: view.bandTop > 160
    anchors.horizontalCenter: parent.horizontalCenter
    y: (view.bandTop - height) / 2
    spacing: 8
    Text {
      textFormat: Text.PlainText
      anchors.horizontalCenter: parent.horizontalCenter
      text: Qt.locale(Commons.I18n.formatLocale).toString(view.now, "HH:mm")
      color: Qt.rgba(view.ink.r, view.ink.g, view.ink.b, 0.85)
      font.family: view.sansFamily
      font.weight: Font.ExtraLight
      font.pixelSize: 112
      font.letterSpacing: -3
    }
    Text {
      textFormat: Text.PlainText
      anchors.horizontalCenter: parent.horizontalCenter
      text: Qt.locale(Commons.I18n.formatLocale).toString(view.now, "dddd, d MMMM")
      color: Qt.rgba(view.ink.r, view.ink.g, view.ink.b, 0.5)
      font.family: view.serifFamily
      font.italic: true
      font.pixelSize: 22
    }
    Text {
      textFormat: Text.PlainText
      anchors.horizontalCenter: parent.horizontalCenter
      text: !view.sim ? "" : view.sim.scoreL + "   ·   " + view.sim.scoreR
      color: Qt.rgba(view.ink.r, view.ink.g, view.ink.b, 0.38)
      font.family: view.monoFamily
      font.pixelSize: 13
      font.letterSpacing: 4
      topPadding: 14
    }
  }

  // Paddle on this panel.
  Rectangle {
    readonly property real cy: !view.sim ? 0 : (view.isLeft ? view.sim.padL : view.sim.padR)
    readonly property real cx: !view.sim ? 0 : (view.isLeft ? view.sim.padXL : view.sim.padXR)
    width: Math.max(3, view.sim ? view.sim.padW * view.ppm : 3)
    height: view.sim ? view.sim.padH * view.ppm : 0
    radius: width / 2
    x: view.px(cx) - width / 2
    y: view.py(cy) - height / 2
    color: Qt.rgba(view.ink.r, view.ink.g, view.ink.b, 0.85)
  }

  // Fading trail behind the ball.
  Repeater {
    model: view.sim ? view.sim.trail.length : 0
    Rectangle {
      readonly property var p: view.sim.trail[index] || ({ x: -1000, y: -1000 })
      readonly property real r: view.sim.ballR * view.ppm * (1 - index * 0.12)
      width: r * 2
      height: r * 2
      radius: r
      x: view.px(p.x) - r
      y: view.py(p.y) - r
      color: view.ballColor
      opacity: 0.18 * (1 - index / 6)
    }
  }

  // Ball. Fades in while a serve waits.
  Rectangle {
    readonly property real r: view.sim ? view.sim.ballR * view.ppm : 0
    width: r * 2
    height: r * 2
    radius: r
    x: view.sim ? view.px(view.sim.bx) - r : -100
    y: view.sim ? view.py(view.sim.by) - r : -100
    color: view.ballColor
    opacity: !view.sim ? 0 : (view.sim.serveWait > 0 ? 1 - view.sim.serveWait / view.sim.serveDelay : 1)
    Behavior on color { ColorAnimation { duration: Style.duration(250) } }
  }
}
