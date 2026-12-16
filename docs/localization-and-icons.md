# Localization and Lucide icons

Select the interface language in **Settings → Language**. Edit the canonical
`qml/i18n/en.json` and `qml/i18n/id.json` dictionaries, keeping their keys in
sync. Run `python tools/sync_translations.py` to regenerate the JavaScript
dictionaries consumed by QML.

Use the semantic `Icons` registry with `LucideIcon`, or set `WinButton.iconName`
for a button with an icon and text. The bundled SVGs and license are in
`qml/assets/icons/lucide/`. The generated registry identifies the upstream
version and supplies local SVG markup for theme tinting.

## Desktop interface

Apply the [KDE layout and navigation guidelines](https://develop.kde.org/hig/layout_and_nav/)
and [KDE guidance for consistent controls and progress feedback](https://develop.kde.org/hig/simple_by_default/)
using Qt Quick Controls and the shared `Theme` singleton. The shell uses a leading navigation sidebar and a toolbar with centered search
and window controls. The notification panel docks to the trailing side.
Use the shared grid unit, spacing and radius for new layouts. Use a modal dialog
with an indeterminate progress bar when a blocking operation has no measurable
completion percentage. The default appearance follows the system palette.
Existing profiles retain their saved appearance and can select **Follow system**.

Use `StatusPill` for compact status labels with an opaque semantic fill.
The component chooses the higher-contrast black or white foreground for
both the text and icon. Keep a visible text label so color is supplementary.

Use the shared text fields and text areas for the themed editing menu. Use
`FadingScrollView` on vertically scrolling pages and match its edge color
to the page background.

The Dashboard’s structure artwork is Peter Craig’s public domain
[Golden Gate Bridge photo](https://commons.wikimedia.org/wiki/File:GoldenGateBridge.jpg).
The sensor tile uses the existing NemoSense picker photo.
