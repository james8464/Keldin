# Native dependency checks for macOS 15

A deployment target on the main binary cannot establish that every helper or extension can load. The release checker now recognises thin and universal Mach-O headers under arbitrary filenames, including extensionless framework images. It still checks the three expected executables and files named as libraries even when the header is missing or unreadable. Internal symlinks resolve to the inspected image. The separate bundle link check runs first.

The checker evaluates required local imports against the importing image’s declared runpaths or relative paths. A missing library or an ordinary data file with the required name fails. The current Keldin wheels resolve their own dependencies. This is a check of Keldin’s packaging convention, not a general simulation of dyld or its inherited search paths.

The Apple Intelligence helper guards the newer APIs by system version. Foundation Models must also remain weak-linked so the loader does not require it at launch on older systems. The tests cover strong, weak and re-exported framework loads, search roots declared after imports, references through internal links and inaccessible inventories.

Static checks cannot establish runtime behaviour on macOS 15. A test installation on that system is still needed.
