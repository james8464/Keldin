# French folder permissions

macOS reads the purpose strings for Documents and Downloads from the application bundle. The French interface catalog did not supply localized values for these system messages. The new French InfoPlist.strings uses the same keys as Info.plist and retains the user’s choice of output folder. The unofficial material notice follows Keldin’s existing French terminology. English remains the development language.

The new case in AppTests.swift reads the compiled French resource through the app bundle. It checks both PDF destination messages and the notice. The other cases retain the [earlier review](manual-review-2026-12-20.md). This resource change grants no additional file access. The system chooses the language for its own alerts, which can differ from an override inside the app.

For release, compare the localized values with the source and check that the original English values remain in the app’s Info.plist. See [Apple’s guidance on localizing property list values](https://developer.apple.com/library/archive/documentation/General/Reference/InfoPlistKeyReference/Articles/AboutInformationPropertyListFiles.html).
