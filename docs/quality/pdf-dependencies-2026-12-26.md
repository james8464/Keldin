# PDF dependency review, 26 December 2026

## Reading and extraction

The build and test manifests, Edexcel Economics A and AQA Computer Science now use pypdf 7.4.2. This includes the upstream correction for [excessive memory use in CMap handling](https://github.com/py-pdf/pypdf/security/advisories/GHSA-vxwm-8m4v-3m2w). The registry test checks the same exact version in both environments. Refresh editable generator metadata as well as the Python package when upgrading an existing environment.

Two versions of pypdf, 7.2.0 and 7.4.2, joined neighbouring diagram labels in their inferred text lines. The Edexcel fixtures now parse the single page strictly, then use Keldin's document reader to verify every expected chart label and all four ordered matrix cells. This keeps layout assertions independent of pypdf's line inference. The PDF drawing code is unchanged.

## App packaging

Pillow 13.0.0 has an [ImageMath arithmetic advisory](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9). The Python dependency remains necessary for image processing. No project runtime code imports ImageMath. The backend build excludes the Python wrapper and native extension. Release preflight checks both the embedded archive and the unpacked files before accepting the bundle. Tests cover the wrapper and extension in both locations. The existing checks for PDFium, PDF dependencies and unwanted development modules remain in force.

The installed dependency audit still reports Pillow. Keep the advisory visible until a patched distribution is available. Recheck the packaged product and the dependency audit independently on each release.
