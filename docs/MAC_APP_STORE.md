# Keldin on the Mac App Store

**Release decision — hold submission.** A passing preflight checks a local build. Apple assesses the signed product, its behaviour, the listing and the developer’s declarations together. Recheck the [App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/) and [submission requirements](https://developer.apple.com/news/upcoming-requirements/) on the upload date.

## Before signing

| Area | Evidence and remaining work |
| --- | --- |
| Safety · 1.1–1.6 | Papers and scores are private, with no public feed or messaging. Review fresh model outputs for inappropriate material, personal information, invented facts and incorrect answers. Keep the review-before-sharing warning. Complete the age questionnaire for actual content, AI and web access. Reassess the Kids Category rules before marketing to children. |
| Completeness · 2.1–2.3 | Demonstrate a complete preview, offline practice, marking and export on a clean Mac. Verify live generation, cancellation and retry with a supported model. Supply review access for every advertised provider through a provider-approved arrangement. Keep keys out of screenshots, logs and public support. Check all languages for placeholder or inaccessible features. Exclude archived NSI, unqualified system-model routes and debug-only tools from listing claims. |
| Mac packaging · 2.4.5, 2.5 | Verify the sandbox, hardened runtime, helper signatures, quit behaviour and file access after relaunch. Check a Mac running the oldest supported system and a current one. Confirm a fresh install needs no Python, shell setup or separate installer. The Store build must never install a runtime or manage another app. Explain optional local inference and data-only model downloads. Check processor requirements, private API diagnostics and all embedded binaries in the final archive. |
| Educational source · 2.5.2 | Computer Science can export editable Python exercises. Show the source and associated data in review. Verify these files remain learner material and cannot modify Keldin or run as plug-ins. Model repositories must never supply executable code. |
| Payments · 3.1–3.2 | There is no Keldin account or checkout. Optional hosted inference uses a provider credential and can incur charges. Explain exactly what it enables. Confirm the business model with App Review before relying on any exception. Avoid external purchase prompts. Reassess in-app purchase requirements if charging for digital features or credits. |
| Design · 4.1–4.8 | Show native PDF viewing, print, original practice, marking, history and offline activities. Use real screenshots and distinct branding. Check keyboard navigation, VoiceOver, compact windows and text clipping before claiming accessibility support. Revisit sign-in rules if accounts are introduced. |
| Privacy · 5.1 | Compare the release network traffic and every bundled SDK with the public policy, manifest and App Store Connect responses. Include model hosts, benchmark requests, credentials, prompts, draft answers and any retained diagnostics. Confirm each provider’s retention and relationship with the developer. Do not select “Data Not Collected” solely because the manifest lists no collected types. Verify consent before transmission, withdrawal, Keychain removal and local deletion. |
| Rights · 5.2 | The distributed PDF stack uses permissively licensed components. Verify the [PDF notices](https://pypi.org/project/pypdfium2/#license), fonts, model licences, exam names, artwork and reference-derived material against the final archive. Retain evidence of rights. Excluding the reference corpus alone does not establish permission. |
| Regional obligations · 5 and App Store Connect | Complete [export compliance](https://developer.apple.com/help/app-store-connect/manage-app-information/overview-of-export-compliance/) for the actual crypto libraries and uses, content rights, availability, applicable [EU trader declarations](https://developer.apple.com/help/app-store-connect/manage-compliance-information/manage-european-union-digital-services-act-trader-requirements/), [age rating](https://developer.apple.com/help/app-store-connect/manage-app-information/set-an-app-age-rating/) and support contact. Review local requirements in each chosen territory. There are no advertised gambling, financial, medical, location, VPN or regulated hardware features. Reassess if scope changes. |

Sources include Apple’s [review checklist](https://developer.apple.com/app-store/review/), [privacy definitions](https://developer.apple.com/app-store/app-privacy-details/), [third-party SDK requirements](https://developer.apple.com/support/third-party-SDK-requirements/) and the [PDF runtime review](quality/pdf-runtime-review-2026-12-20.md). Keep a record of rights and third-party agreements outside the public repository.

## PDF distribution checks

The build installs pypdf, pdfminer.six, pdfplumber and pypdfium2. Keep the
reference reader in the development environment. The preflight opens the
embedded Python archive and checks native files for MuPDF, verifies the
replacement modules and checks the notices. Inspect **Contents/Resources/Backend Notices.txt**
and the bundled licence trees again after dependency changes.

Run this before installing the test dependencies in a fresh build environment.

```sh
PYTHON=python3.12 make -C macOS backend-env
.venv/bin/python -c 'from importlib.util import find_spec; assert not find_spec("pymupdf") and not find_spec("fitz")'
.venv/bin/python bridge.py bundle-check
make -C macOS preflight-app-store AGENT_NAME=store-review SIGNING_IDENTITY=- SIGNING_STYLE=Manual
```

## Reproduce the engineering checks

Run from the repository root with Python 3.12 and the native tools listed in the README. Use a fresh checkout for release. Keep the code unchanged during generation because publication verifies its inputs.

```sh
PYTHON=python3.12 make -C macOS backend-env
.venv/bin/python tools/generator_development.py test
.venv/bin/python -m pip check
.venv/bin/python tools/repository_hygiene.py .
.venv/bin/python tools/release_compliance.py .
.venv/bin/ruff check Backend Resources tools tests bridge.py conftest.py
.venv/bin/ruff format --check Backend Resources tools tests bridge.py conftest.py
.venv/bin/mypy --config-file tools/typecheck.ini
.venv/bin/python -m pytest -q
swift test --package-path macOS/AppleIntelligenceHelper --scratch-path macOS/build/apple-helper-tests -Xswiftc -warnings-as-errors
make -C macOS test HEADLESS_BUILD=YES
make -C macOS preflight-app-store HEADLESS_BUILD=YES
```

The Store preflight inspects the arm64 deployment target of the app, both helpers and bundled dynamic libraries and Python extensions. It fails if a dependency requires a newer macOS than the advertised 15.0 minimum or if the backend notices are missing. Run on a real macOS 15 system as well to catch unavailable APIs and runtime issues.

The CI audit checks installed non-editable Python distributions against published advisories. It cannot cover all native libraries, private project code or unknown defects. The six interactive tests require a person or UI automation in isolated test windows. Ordinary XCTest skips them. Repeat the [paper quality checks](ASSESSMENT_QUALITY.md) with live generation before declaring a model supported.

## Draft App Review notes

Keldin is an independent practice tool for Apple Silicon Macs. No Keldin login is required. Choose **Start with a Preview**, select a subject and paper, then create a layout preview. In **Documents**, switch between the paper and marking guidance. Use **History** to restore the configuration. In **Admissions Tests**, try a practice form without a model. Scores are unofficial.

For offline use, enable **Settings → Privacy → Offline Mode**. Hosted generation is optional and requires a separate provider key and consent. The key authenticates requests to that provider. Keldin requires no licence key. Use **Settings → AI → Save Key** to save a credential, then **Settings → Privacy → Remove Key** to delete it. Withdrawing consent is a separate control. The local benchmark contacts www.apple.com when online. The bundled Python service generates and checks documents. The native helper handles supported on-device requests. Keldin may produce editable programming exercises as student files.

## With a developer account

1. Confirm the registered bundle ID, team and unique build number. Archive the Release configuration using the Store settings in the Makefile and the production icon. Verify both nested helpers and the main target with distribution signing and provisioning.
2. Run Xcode Organizer validation and inspect the privacy report. Check installation, upgrades, output bookmarks, sandboxed helper launch, model setup, offline mode, printing and deletion through TestFlight. Repeat the reviewer journey on a clean account.
3. Publish and check the [privacy policy](https://github.com/james8464/Keldin#privacy) and [support page](https://github.com/james8464/Keldin/issues) anonymously. Provide a working private contact method. Complete the listing, accurate screenshots, declarations, reviewer contact and any required demo access. Resolve validation warnings before submitting.
