import QtQuick
import QtQuick.Window

MouseArea {
    id: root
    property int edges: Qt.LeftEdge
    property var win: null
    hoverEnabled: true
    visible: win !== null && win.visibility !== Window.Maximized
    cursorShape: {
        if (edges === (Qt.LeftEdge | Qt.TopEdge) || edges === (Qt.RightEdge | Qt.BottomEdge))
            return Qt.SizeFDiagCursor
        if (edges === (Qt.RightEdge | Qt.TopEdge) || edges === (Qt.LeftEdge | Qt.BottomEdge))
            return Qt.SizeBDiagCursor
        if (edges === Qt.LeftEdge || edges === Qt.RightEdge)
            return Qt.SizeHorCursor
        return Qt.SizeVerCursor
    }
    onPressed: {
        if (root.win)
            root.win.startSystemResize(root.edges)
    }
}
