pragma Singleton
import QtQuick

QtObject {
    id: theme

    property string currentTheme: "system"
    readonly property bool followsSystem: currentTheme === "system"
    readonly property SystemPalette systemPalette: SystemPalette {}
    readonly property bool darkMode: currentTheme === "dark"
                                    || (followsSystem && Qt.styleHints.colorScheme === Qt.Dark)
    readonly property string version: "v2.3.0"

    readonly property string fontFamily: Qt.application.font.family

    readonly property int gridUnit: 18
    readonly property int smallSpacing: 4
    readonly property int mediumSpacing: 8
    readonly property int largeSpacing: 16
    readonly property int cornerRadius: 8

    function linearColorChannel(channel) {
        return channel <= 0.04045 ? channel / 12.92 : Math.pow((channel + 0.055) / 1.055, 2.4);
    }

    function contrastingText(background) {
        const luminance = 0.2126 * linearColorChannel(background.r)
                        + 0.7152 * linearColorChannel(background.g)
                        + 0.0722 * linearColorChannel(background.b);
        // Select the foreground with the higher WCAG contrast ratio.
        return luminance > Math.sqrt(0.05 * 1.05) - 0.05 ? "black" : "white";
    }

    // Icon sizes consumed by LucideIcon (icons are bundled SVGs, see Icons.qml).
    readonly property int iconSizeSmall: 12
    readonly property int iconSize: 14
    readonly property int iconSizeLarge: 16

    property color sidebarBg: followsSystem ? systemPalette.window : darkMode ? "#090F17" : "#F7F9FC"
    property color bg: darkMode ? "#0E1621" : "#E9EEF5"
    property color surface: followsSystem ? systemPalette.window : darkMode ? "#121C29" : "#EEF2F7"
    property color card: followsSystem ? systemPalette.base : darkMode ? "#192536" : "#FFFFFF"
    property color card2: darkMode ? "#202F43" : "#F8FAFC"
    property color dialog: followsSystem ? systemPalette.window : darkMode ? "#172231" : "#FFFFFF"

    property color text: followsSystem ? systemPalette.windowText : darkMode ? "#F7FAFC" : "#111827"
    property color subText: darkMode ? "#B4C1D0" : "#4B5563"
    property color mutedText: darkMode ? "#7D8EA3" : "#64748B"
    property color disabledText: darkMode ? "#526276" : "#94A3B8"

    property color accent: "#F36F21"
    property color accentHover: "#FF8A45"
    property color accentPressed: "#D95712"
    // Orange is a bright surface; near-black provides materially better contrast than white.
    property color accentText: "#111318"
    property color accentSubText: "#3A2419"
    property color accentSoft: darkMode ? "#2E211C" : "#FFF0E8"

    property color success: "#22C55E"
    property color info: "#38BDF8"
    property color warning: "#F59E0B"
    property color danger: "#EF4444"
    readonly property color destructiveFill: "#B91C1C"
    readonly property color destructiveHover: "#C52222"
    readonly property color destructivePressed: "#991B1B"
    property color dangerHover: "#F87171"
    property color dangerPressed: "#B91C1C"

    property color controlBg: followsSystem ? systemPalette.button : darkMode ? "#202D3E" : "#F8FAFC"
    property color controlHover: darkMode ? "#2A3B50" : "#E6ECF3"
    property color controlPressed: darkMode ? "#141E2B" : "#D8E0EA"
    property color controlFocus: darkMode ? "#111A25" : "#FFFFFF"
    property color controlDisabled: darkMode ? "#1A2634" : "#E2E8F0"

    property color border: followsSystem ? systemPalette.mid : darkMode ? "#30445B" : "#D5DEE9"
    property color borderLight: darkMode ? "#40566E" : "#C7D2E2"
    property color divider: darkMode ? "#27394D" : "#E2E8F0"

    property color pitch: "#F59E0B"
    property color roll: "#C084FC"
    property color axisX: "#EF4444"
    property color axisY: "#22C55E"
    property color axisZ: "#38BDF8"

    readonly property color chartGrid: darkMode ? "#354A61" : "#D8E0EA"
    readonly property color chartLabel: subText

    function locationGroupColor(index) {
        return Qt.hsla((0.59 + Math.max(0, index) * 0.61803398875) % 1, 0.62, darkMode ? 0.53 : 0.43, 1);
    }

    function applyTheme(name) {
        const normalized = name === "light" || name === "kaiLight" ? "light"
                         : name === "dark" || name === "kaiDark" ? "dark" : "system";
        currentTheme = normalized;
    }
}
