// Decode backend records and represent the selections shown by the app.

// Generation progress, estimates and saved quality evidence.

import CoreFoundation
import CryptoKit
import Foundation

struct ProgressEntry: Identifiable, Equatable {
    let id = UUID()
    let date = Date()
    let stage: String?
    let message: String
}

struct EstimateFactor: Identifiable, Equatable {
    let id = UUID()
    let title: String
    let detail: String
    let impact: Double
}

struct GenerationEstimate: Equatable {
    let startedAt: Date
    var totalSeconds: TimeInterval
    var remainingSeconds: TimeInterval
    var confidence: Double
    var factors: [EstimateFactor]
    var lastUpdatedAt: Date? = nil
    var lastObservedProgress: Double? = nil
    var elapsedSeconds: TimeInterval? = nil
    var hasDurationEstimate = true

    var etaDate: Date {
        Date().addingTimeInterval(max(0, remainingSeconds))
    }

    var remainingText: String {
        guard hasDurationEstimate else {
            return String(localized: "Time remaining is not yet known.")
        }
        guard remainingSeconds > 0 else {
            return String(localized: "Taking longer than estimated")
        }
        return Self.formatDuration(max(1, remainingSeconds))
    }

    static func formatDuration(_ seconds: TimeInterval) -> String {
        let clamped = max(0, Int(seconds.rounded()))
        if clamped < 60 {
            return "\(clamped)s"
        }
        let minutes = clamped / 60
        let remainder = clamped % 60
        return remainder == 0 ? "\(minutes)m" : "\(minutes)m \(remainder)s"
    }
}


enum SavedGenerationMode: String, Equatable {
    case preview = "Preview"
    case live = "Live"
    case unknown = "Unknown"
}

struct SavedPackageIdentity: Equatable {
    let subject: String?
    let paper: String?
    let seed: Int?
    let jobID: String?
    let generatorID: String?
    let generatorVersion: String?
    let formID: String?
}

enum AuthoringProvenanceKind: Equatable {
    case reviewedFixedOnly
    case aiAuthoredOnly
    case mixed
    case unreviewed
    case unknown
}

struct AuthoringProvenanceSummary: Equatable {
    let kind: AuthoringProvenanceKind
    let reviewedFixedItems: Int?
    let aiAuthoredItems: Int?
    let aiAuthoredStemItems: Int?
    let unreviewedItems: Int?
    let unknownItems: Int?

    static let unknown = AuthoringProvenanceSummary(
        kind: .unknown,
        reviewedFixedItems: nil,
        aiAuthoredItems: nil,
        aiAuthoredStemItems: nil,
        unreviewedItems: nil,
        unknownItems: nil
    )
}

enum GenerationQualityState: Equatable {
    case passed
    case pending
    case preview
    case atCreation
    case unknown
    case insufficient

    var title: String {
        switch self {
        case .passed: "Passed"
        case .pending: "Pending"
        case .preview: "Preview"
        case .atCreation: "At creation"
        case .unknown: "Unknown"
        case .insufficient: "Insufficient"
        }
    }
}

struct GenerationQualityPresentation: Equatable {
    let originalityState: GenerationQualityState
    let originalityDetail: String
    let referenceDemandState: GenerationQualityState
    let referenceDemandDetail: String
    let pathEvidenceState: GenerationQualityState
    let pathEvidenceDetail: String
    let diagnosticLines: [String]
}

enum ArtifactCheck: String, CaseIterable {
    case assessmentPackage = "assessment_package"
    case pdf
    case liveAuthoring = "live_authoring"
    case withinPaperDuplicates = "within_paper_duplicates"
    case originalityAgainstHistory = "originality_against_history"
    case fixtureReferenceDemand = "fixture_reference_demand"
    case referenceDemand = "reference_demand"
    case visual
    case expertReview = "expert_review"
    case studentCalibration = "student_calibration"

    var title: LocalizedStringResource {
        switch self {
        case .assessmentPackage: "Assessment package validation"
        case .pdf: "PDF validation"
        case .liveAuthoring: "Live authoring"
        case .withinPaperDuplicates: "Duplicate checks within this paper"
        case .originalityAgainstHistory: "Originality against earlier papers"
        case .fixtureReferenceDemand: "Preview reference-demand check"
        case .referenceDemand: "Live reference-demand check"
        case .visual: "Visual qualification of this file"
        case .expertReview: "Independent expert review"
        case .studentCalibration: "Empirical calibration with learners"
        }
    }

    static func displayed(forPreview preview: Bool?) -> [Self] {
        allCases.filter { check in
            if check == .fixtureReferenceDemand { return preview == true }
            if check == .referenceDemand { return preview != true }
            return true
        }
    }

    func status(in checks: ArtifactChecks?) -> LocalizedStringResource {
        checks?[self]?.title ?? "Not recorded"
    }
}

enum ArtifactCheckState: String, Codable, Equatable {
    case passed, failed
    case notRun = "not_run"
    case notApplicable = "not_applicable"

    var title: LocalizedStringResource {
        switch self {
        case .passed: "Passed"
        case .failed: "Failed"
        case .notRun: "Not run"
        case .notApplicable: "Not applicable"
        }
    }
}

typealias ArtifactChecks = [String: ArtifactCheckState]

extension ArtifactChecks {
    subscript(check: ArtifactCheck) -> ArtifactCheckState? {
        self[check.rawValue]
    }
}

enum CatalogueQualificationLevel: String, CaseIterable {
    case engineering = "engineering_validated"
    case visual = "visually_calibrated"
    case empirical = "empirically_calibrated"

    var title: LocalizedStringResource {
        switch self {
        case .engineering: "Engineering"
        case .visual: "Visual"
        case .empirical: "Empirical demand"
        }
    }

    static func status(_ value: Bool?) -> LocalizedStringResource {
        switch value {
        case .some(true): "Qualified"
        case .some(false): "Not qualified"
        case nil: "Not recorded"
        }
    }
}

struct GenerationQualityReport: Equatable {
    let identity: SavedPackageIdentity
    let savedMode: SavedGenerationMode
    let itemCount: Int
    let fingerprintsVerified: Bool
    let historicComparisons: Int
    let noveltyPassed: Bool?
    let crossGenerationPolicy: String?
    let withinPaperPassed: Bool?
    let historicalOverlap: Bool?
    let nearestSimilarity: Double?
    let pdfCount: Int
    let routeQualification: [String: Bool]
    let artifactChecks: ArtifactChecks?
    let referenceDemandPassed: Bool?
    let referenceDemandItems: Int
    let referenceDemandDocuments: Int
    let referenceDemandMaxDistance: Double?
    let referenceDemandExtractionCoverage: Double?
    let referenceDemandFailedChecks: [String]?
    let difficultyReviewedItems: Int
    let difficultyApprovedItems: Int?
    let difficultyReviewCoverage: Double?
    let difficultyReasoningFitItems: Int?
    let difficultyContextFitItems: Int?
    let difficultyShortcutFitItems: Int?
    let candidatePathEvidencePassed: Bool?
    let referenceEvidenceState: String?
    let pathEvidenceState: String?
    let candidatePathCount: Int?
    let candidateMarkRange: [Int]?
    let printedMarks: Int?
    let evidenceGaps: [String]
    let authoringProvenance: AuthoringProvenanceSummary

    // JSONSerialization bridges both numbers and booleans to NSNumber.
    // A numeric 1 must never serve as evidence that a check passed.
    private static func boolean(_ value: Any?) -> Bool? {
        guard let number = value as? NSNumber, CFGetTypeID(number) == CFBooleanGetTypeID() else { return nil }
        return number.boolValue
    }

    private static func integer(_ value: Any?) -> Int? {
        guard boolean(value) == nil else { return nil }
        return value as? Int
    }

    private static func decimal(_ value: Any?) -> Double? {
        guard boolean(value) == nil, let number = value as? Double, number.isFinite else { return nil }
        return number
    }

    private static func integerArray(_ value: Any?) -> [Int]? {
        guard let values = value as? [Any] else { return nil }
        let result = values.compactMap { integer($0) }
        return result.count == values.count ? result : nil
    }

    static func load(from url: URL) -> GenerationQualityReport? {
        guard let data = try? Data(contentsOf: url),
              let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return nil }
        return decode(root)
    }

    // Only the exact bytes published for this request can supply saved-artifact
    // evidence. Exported PDFs and private JSON records may live in different folders.
    static func loadVerified(for job: GenerationJobRecord, artifacts: [GeneratedFile]) -> GenerationQualityReport? {
        let manifests = artifacts.filter { $0.role == "package_manifest" }
        guard manifests.count == 1, let manifest = manifests.first,
              let board = ExamCatalog.board(id: job.configuration.boardID),
              let paper = board.papers.first(where: { $0.id == job.configuration.paperID }),
              let data = try? BoundedFileReader.read(manifest.url, maxBytes: 16 * 1024 * 1024),
              let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let version = integer(root["schema_version"]), [2, 3].contains(version),
              let report = decode(root),
              let jobID = report.identity.jobID.flatMap({ UUID(uuidString: $0) }), jobID == job.id,
              report.identity.subject == board.backendSubject,
              report.identity.paper == job.configuration.paperID,
              let seed = job.configuration.seed, report.identity.seed == seed,
              report.savedMode == (job.configuration.dryRun ? .preview : .live),
              let request = root["request"] as? [String: Any],
              let outputs = root["outputs"] as? [String: Any],
              Set(outputs.keys) == paper.outputRoles else { return nil }
        let usesModel = board.usesAI && !job.configuration.dryRun
        guard (request["provider"] as? String) == (usesModel ? job.configuration.provider : nil),
              (request["model"] as? String) == (usesModel ? job.configuration.model.trimmingCharacters(in: .whitespacesAndNewlines) : nil) else { return nil }
        let files = artifacts.filter { $0.role != "package_manifest" }
        guard files.count == outputs.count, Set(files.map(\.role)) == Set(outputs.keys),
              files.allSatisfy({ verifyArtifact($0, metadata: outputs[$0.role]) }) else { return nil }
        return report
    }

    private static func verifyArtifact(_ file: GeneratedFile, metadata value: Any?) -> Bool {
        guard let metadata = value as? [String: Any],
              let filename = metadata["filename"] as? String, filename == file.url.lastPathComponent,
              let bytes = integer(metadata["bytes"]), bytes > 0,
              let expected = metadata["sha256"] as? String,
              let values = try? file.url.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey]),
              values.isRegularFile == true, values.isSymbolicLink != true, values.fileSize == bytes,
              let handle = try? FileHandle(forReadingFrom: file.url) else { return false }
        defer { try? handle.close() }
        do {
            var hash = SHA256()
            while let chunk = try handle.read(upToCount: 1_048_576), !chunk.isEmpty {
                hash.update(data: chunk)
            }
            return hash.finalize().map { String(format: "%02x", $0) }.joined() == expected
        } catch {
            return false
        }
    }

    private static func decode(_ root: [String: Any]) -> GenerationQualityReport? {
        guard
              let evidence = root["evidence"] as? [String: Any],
              let assessment = evidence["assessment_validation"] as? [String: Any],
              let novelty = evidence["novelty_validation"] as? [String: Any],
              let outputs = root["outputs"] as? [String: Any] else {
            return nil
        }
        let nearest = novelty["nearest_match"] as? [String: Any]
        let request = root["request"] as? [String: Any]
        let generator = root["generator"] as? [String: Any]
        let version = integer(root["schema_version"])
        let qualification = evidence[version == 3 ? "route_qualification" : "qualification_levels"] as? [String: Any] ?? [:]
        let checks = version == 3 ? evidence["artifact_checks"] as? [String: Any] : nil
        let referenceDemand = assessment["reference_demand"] as? [String: Any]
        let distances = referenceDemand?["gated_distances"] as? [String: Any]
        let validDistances = distances?.values.compactMap { decimal($0) }
        let itemReview = referenceDemand?["item_review_evidence"] as? [String: Any]
        let pathEvidence = assessment["path_evidence"] as? [String: Any]
            ?? referenceDemand?["path_evidence"] as? [String: Any]
        let topicEvidence = referenceDemand?["topic_evidence"] as? [String: Any]
        let assessmentItemCount = integer(assessment["item_count"]) ?? 0
        let mode: SavedGenerationMode
        if let preview = boolean(request?["preview_mode"]) {
            mode = preview ? .preview : .live
        } else {
            mode = .unknown
        }
        let pdfCount = outputs.values.compactMap { value -> [String: Any]? in
            value as? [String: Any]
        }.filter { $0["pdf_validation"] is [String: Any] }.count
        return GenerationQualityReport(
            identity: SavedPackageIdentity(
                subject: Self.nonEmpty(request?["subject"] as? String),
                paper: Self.nonEmpty(request?["paper"] as? String),
                seed: integer(request?["seed"]),
                jobID: Self.nonEmpty(root["job_id"] as? String),
                generatorID: Self.nonEmpty(generator?["id"] as? String),
                generatorVersion: Self.nonEmpty(generator?["version"] as? String),
                formID: Self.nonEmpty(assessment["form_id"] as? String)
            ),
            savedMode: mode,
            itemCount: assessmentItemCount,
            fingerprintsVerified: boolean(assessment["fingerprints_verified"]) ?? false,
            historicComparisons: integer(novelty["historic_comparisons"]) ?? 0,
            noveltyPassed: boolean(novelty["preview_skipped_history"]) == true ? nil : boolean(novelty["passed"]),
            crossGenerationPolicy: novelty["cross_generation_policy"] as? String,
            withinPaperPassed: boolean(novelty["within_paper_passed"]),
            historicalOverlap: boolean(novelty["historical_overlap"]),
            nearestSimilarity: decimal(nearest?["similarity"]),
            pdfCount: pdfCount,
            routeQualification: qualification.compactMapValues { boolean($0) },
            artifactChecks: checks?.compactMapValues { ($0 as? String).flatMap(ArtifactCheckState.init(rawValue:)) },
            referenceDemandPassed: boolean(referenceDemand?["passed"]),
            referenceDemandItems: integer(referenceDemand?["items_checked"]) ?? 0,
            referenceDemandDocuments: integer(referenceDemand?["source_document_count"]) ?? 0,
            referenceDemandMaxDistance: validDistances?.count == distances?.count ? validDistances?.max() : nil,
            referenceDemandExtractionCoverage: decimal(referenceDemand?["extraction_coverage"]),
            referenceDemandFailedChecks: referenceDemand?["failed_checks"] as? [String],
            difficultyReviewedItems: integer(itemReview?["reviewed_items"]) ?? 0,
            difficultyApprovedItems: integer(itemReview?["approved_items"]),
            difficultyReviewCoverage: decimal(itemReview?["coverage"]),
            difficultyReasoningFitItems: integer(itemReview?["reasoning_range_fit"]),
            difficultyContextFitItems: integer(itemReview?["context_fit"]),
            difficultyShortcutFitItems: integer(itemReview?["shortcut_resistant"]),
            candidatePathEvidencePassed: boolean(pathEvidence?["passed"]),
            referenceEvidenceState: referenceDemand?["evidence_state"] as? String,
            pathEvidenceState: pathEvidence?["evidence_state"] as? String,
            candidatePathCount: integer(pathEvidence?["path_count"]),
            candidateMarkRange: integerArray(pathEvidence?["candidate_mark_range"]),
            printedMarks: integer(pathEvidence?["printed_marks"]),
            evidenceGaps: topicEvidence?["gaps"] as? [String] ?? [],
            authoringProvenance: Self.decodeAuthoringProvenance(
                assessment["authoring_provenance"] as? [String: Any],
                expectedItems: assessmentItemCount
            )
        )
    }

    private static func decodeAuthoringProvenance(
        _ value: [String: Any]?,
        expectedItems: Int
    ) -> AuthoringProvenanceSummary {
        guard let value,
              integer(value["schema_version"]) == 1,
              let items = integer(value["items"]),
              let fixed = integer(value["reviewed_fixed_items"]),
              let authored = integer(value["ai_authored_items"]),
              let stems = integer(value["ai_authored_stem_items"]),
              let unreviewed = integer(value["unreviewed_or_builtin_items"]),
              let unknown = integer(value["unknown_items"]),
              items > 0,
              items == expectedItems
        else { return .unknown }
        // Consume the declared total so malformed counts cannot overflow a sum.
        var remaining = items
        for count in [fixed, authored, stems, unreviewed, unknown] {
            guard count >= 0, count <= remaining else { return .unknown }
            remaining -= count
        }
        guard remaining == 0 else { return .unknown }
        let kind: AuthoringProvenanceKind
        if unknown > 0 {
            kind = .unknown
        } else if fixed == items {
            kind = .reviewedFixedOnly
        } else if authored + stems == items {
            kind = .aiAuthoredOnly
        } else if unreviewed > 0 {
            kind = .unreviewed
        } else {
            kind = .mixed
        }
        return AuthoringProvenanceSummary(
            kind: kind,
            reviewedFixedItems: fixed,
            aiAuthoredItems: authored,
            aiAuthoredStemItems: stems,
            unreviewedItems: unreviewed,
            unknownItems: unknown
        )
    }

    private static func nonEmpty(_ value: String?) -> String? {
        guard let value = value?.trimmingCharacters(in: .whitespacesAndNewlines),
              !value.isEmpty else { return nil }
        return value
    }
}

enum GenerationQualityPolicy {
    static func presentation(
        for report: GenerationQualityReport?, locale: Locale = .current
    ) -> GenerationQualityPresentation {
        func text(_ resource: LocalizedStringResource) -> String {
            String(localized: InterfaceText.localizedResource(resource, locale: locale))
        }
        guard let report else {
            return GenerationQualityPresentation(
                originalityState: .atCreation,
                originalityDetail: text("Originality evidence is created with a saved package."),
                referenceDemandState: .atCreation,
                referenceDemandDetail: text("Reference-demand evidence is created with a saved package."),
                pathEvidenceState: .unknown,
                pathEvidenceDetail: text("Candidate-path evidence is not available."),
                diagnosticLines: ["Saved package evidence: None"]
            )
        }
        let originalityState: GenerationQualityState
        let originalityDetail: String
        switch report.savedMode {
        case .preview:
            originalityState = .preview
            originalityDetail = text("Preview history comparison is skipped; authorship and originality are not reviewed.")
        case .live where report.crossGenerationPolicy == "repeat-practice-v1":
            originalityState = .unknown
            originalityDetail = report.withinPaperPassed == true
                ? text("Repeat practice allows overlap with earlier papers. Questions within this paper were checked for duplicates.")
                : text("Repeat practice allows overlap with earlier papers. Duplicate checks within this paper are incomplete.")
        case .live where report.crossGenerationPolicy != nil && report.crossGenerationPolicy != "strict-cross-generation-v1":
            originalityState = .unknown
            originalityDetail = text("Saved-package originality evidence is incomplete. \(provenanceDetail(report, locale: locale))")
        case .live where report.noveltyPassed == true:
            originalityState = switch report.authoringProvenance.kind {
            case .unreviewed, .unknown: .unknown
            case .reviewedFixedOnly, .aiAuthoredOnly, .mixed: .passed
            }
            originalityDetail = text("Saved-package similarity checks passed. \(provenanceDetail(report, locale: locale))")
        case .live where report.noveltyPassed == false:
            originalityState = .pending
            originalityDetail = text("Saved-package similarity checks did not pass. \(provenanceDetail(report, locale: locale))")
        case .live, .unknown:
            originalityState = .unknown
            originalityDetail = text("Saved-package originality evidence is incomplete. \(provenanceDetail(report, locale: locale))")
        }

        let coverageText = report.difficultyReviewCoverage.map {
            text("\(report.difficultyReviewedItems) of \(report.referenceDemandItems) items (\($0.formatted(.percent.precision(.fractionLength(0)).locale(locale))))")
        } ?? text("unknown item coverage")
        let validItemReview = validatedItemReview(report)
        let completeLiveReview = report.savedMode == .live
            && validItemReview
            && report.referenceDemandPassed == true
            && report.difficultyReviewCoverage == 1.0
            && report.difficultyApprovedItems == report.referenceDemandItems
            && report.difficultyReasoningFitItems == report.difficultyReviewedItems
            && report.difficultyContextFitItems == report.difficultyReviewedItems
            && report.difficultyShortcutFitItems == report.difficultyReviewedItems
            && report.referenceDemandFailedChecks?.isEmpty == true
        let referenceState: GenerationQualityState
        let referenceDetail: String
        if report.referenceEvidenceState == "insufficient" {
            referenceState = .insufficient
            referenceDetail = text("Reference calibration is insufficient; item review covers \(coverageText).")
                + " " + report.evidenceGaps.joined(separator: " ")
        } else if report.savedMode == .preview {
            referenceState = .preview
            referenceDetail = text("Aggregate profile fit is preview-only; validated item depth covers \(coverageText).")
        } else if completeLiveReview {
            referenceState = .passed
            referenceDetail = text("Aggregate profile fit passed and validated item depth covers \(coverageText).")
        } else if report.savedMode == .unknown
                    || report.referenceDemandPassed == nil
                    || !validItemReview {
            referenceState = .unknown
            referenceDetail = text("Saved profile or item-review coverage is missing; item depth is unknown.")
        } else {
            referenceState = .pending
            referenceDetail = text("Profile fit or validated item coverage is incomplete: \(coverageText).")
        }
        let pathState: GenerationQualityState
        if report.pathEvidenceState == "insufficient" {
            pathState = .insufficient
        } else {
            pathState = switch report.candidatePathEvidencePassed {
            case .some(true): .passed
            case .some(false): .pending
            case nil: .unknown
            }
        }
        let pathDetail = report.pathEvidenceState == "insufficient"
            ? text("Candidate-path reference qualification is insufficient. A structurally valid practice bank is not calibrated or externally qualified.")
            : (report.candidatePathEvidencePassed.map {
            $0 ? text("Candidate-path evidence passed.") : text("Candidate-path evidence needs review.")
        } ?? text("Candidate-path and focused-bank evidence is not present in this package."))
        let identity = [report.identity.subject, report.identity.paper]
            .compactMap { $0 }
            .joined(separator: " / ")
        return GenerationQualityPresentation(
            originalityState: originalityState,
            originalityDetail: originalityDetail,
            referenceDemandState: referenceState,
            referenceDemandDetail: referenceDetail,
            pathEvidenceState: pathState,
            pathEvidenceDetail: pathDetail,
            diagnosticLines: [
                "Saved package: \(identity.isEmpty ? "Unknown" : identity)",
                "Saved seed: \(report.identity.seed.map(String.init) ?? "Unknown")",
                "Saved job: \(report.identity.jobID ?? "Unknown")",
                "Saved mode: \(report.savedMode.rawValue)",
                "Saved form: \(report.identity.formID ?? "Unknown")",
                "Saved generator: \(report.identity.generatorID ?? "Unknown") \(report.identity.generatorVersion ?? "")".trimmingCharacters(in: .whitespaces),
                "Originality (\(originalityState.title)): \(originalityDetail)",
                "Reference demand: \(referenceDetail)",
                "Candidate paths: \(pathDetail)",
                "Valid paper routes: \(report.candidatePathCount.map(String.init) ?? "Unknown"); candidate marks: \(report.candidateMarkRange.map { $0.map(String.init).joined(separator: " to ") } ?? "Unknown"); printed marks: \(report.printedMarks.map(String.init) ?? "Unknown"). Times are estimates; no learner timings are recorded.",
            ]
        )
    }

    private static func provenanceDetail(_ report: GenerationQualityReport, locale: Locale) -> String {
        func text(_ resource: LocalizedStringResource) -> String {
            String(localized: InterfaceText.localizedResource(resource, locale: locale))
        }
        let provenance = report.authoringProvenance
        switch provenance.kind {
        case .reviewedFixedOnly:
            return text("All content follows reviewed fixed contracts; no AI-authored wording is recorded.")
        case .aiAuthoredOnly:
            return text("The package records AI-authored content; review coverage remains a separate check.")
        case .mixed:
            if let stems = provenance.aiAuthoredStemItems, stems > 0 {
                return text("Mixed provenance includes \(stems) stem edit(s) and reviewed fixed contracts; a stem edit is not full-question authorship.")
            }
            return text("The package records mixed authored and reviewed fixed content.")
        case .unreviewed:
            return text("The package records built-in or unreviewed content, not reviewed originality.")
        case .unknown:
            return text("Authoring provenance is unknown.")
        }
    }

    private static func validatedItemReview(_ report: GenerationQualityReport) -> Bool {
        guard report.itemCount > 0,
              report.referenceDemandItems == report.itemCount,
              let approved = report.difficultyApprovedItems,
              let coverage = report.difficultyReviewCoverage,
              report.referenceDemandFailedChecks != nil,
              report.difficultyReviewedItems >= 0,
              approved >= 0,
              approved <= report.difficultyReviewedItems,
              report.difficultyReviewedItems <= report.referenceDemandItems,
              (0.0 ... 1.0).contains(coverage),
              let reasoningFit = report.difficultyReasoningFitItems,
              reasoningFit >= 0,
              reasoningFit <= report.difficultyReviewedItems,
              let contextFit = report.difficultyContextFitItems,
              contextFit >= 0,
              contextFit <= report.difficultyReviewedItems,
              let shortcutFit = report.difficultyShortcutFitItems,
              shortcutFit >= 0,
              shortcutFit <= report.difficultyReviewedItems
        else { return false }
        let expectedCoverage = Double(report.difficultyReviewedItems)
            / Double(report.referenceDemandItems)
        return abs(coverage - expectedCoverage) < 0.000_001
    }
}
