# Native library paths and bundle links

The Apple Intelligence helper contained a SwiftPM search path inside the Xcode toolchain. Its linked libraries did not require that path. This was a portability risk, with no observed launch failure.

The build removes toolchain Swift search paths from the temporary helper before signing. The cached product remains untouched. A failed edit stops installation. Packaging tests cover a toolchain path with spaces, retention of the system path and the order of signing.

Store preflight checks the arm64 load commands of the app, its helpers and packaged Python extensions and dynamic libraries. It rejects developer-specific paths and unrecognised locations, checks loader-relative paths against the bundle and rejects broken, absolute or escaping links. Tests cover weak imports, re-exports, malformed commands, traversal and link cycles. These checks do not simulate dyld or replace a launch test on macOS 15.
