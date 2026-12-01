import Foundation
import PDFKit
import XCTest
@testable import Keldin

final class BackendLifecycleClientTests: XCTestCase {
    @MainActor
    private final class PreviewReceipt {
        var events: [BackendEvent] = []
        var result: Result<Int32, Error>?
    }

    @MainActor
    func testNativeHostGeneratesPreviewWithBundledService() async throws {
        let output = FileManager.default.temporaryDirectory
            .appendingPathComponent("KeldinNativePreview-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: output, withIntermediateDirectories: false)
        addTeardownBlock { try FileManager.default.removeItem(at: output) }

        let lifecycle = BackendProcessLifecycle()
        let client = BackendClient(lifecycle: lifecycle)
        let arguments = [
            "generate", "--subject", "economics_ocr", "--paper", "3",
            "--seed", "123", "--dry-run", "--output", output.path,
        ]
        let launch = try client.launchConfiguration(arguments: arguments)
        XCTAssertEqual(
            launch.executable,
            Bundle.main.bundleURL.appendingPathComponent("Contents/Resources/KeldinBackend/KeldinBackend")
        )
        XCTAssertEqual(launch.arguments, arguments)

        let receipt = PreviewReceipt()
        let finished = expectation(description: "Bundled preview finishes")
        let process = try client.run(
            arguments: arguments,
            onEvent: { receipt.events.append($0) },
            onFinish: {
                receipt.result = $0
                finished.fulfill()
            }
        )
        defer { if process.isRunning { client.cancel(process) } }
        await fulfillment(of: [finished], timeout: 30)
        guard let result = receipt.result else {
            lifecycle.prepareForShutdown()
            let stopped = await lifecycle.waitForShutdown()
            XCTAssertTrue(stopped, "The timed-out preview must stop its owned helper")
            return
        }
        XCTAssertEqual(try result.get(), 0)
        var files: [String: URL] = [:]
        var completed = 0
        let destination = output.resolvingSymlinksInPath()
        for event in receipt.events {
            switch event {
            case let .file(role, path):
                let file = URL(fileURLWithPath: path).resolvingSymlinksInPath()
                XCTAssertEqual(file.deletingLastPathComponent(), destination)
                XCTAssertNil(files.updateValue(file, forKey: role), "Repeated file role: \(role)")
            case .done:
                completed += 1
            case let .error(message, _):
                XCTFail(message)
            default:
                break
            }
        }
        XCTAssertEqual(completed, 1)
        XCTAssertEqual(lifecycle.activeCount, 0)
        XCTAssertEqual(Set(files.keys), ["question_paper", "mark_scheme", "assessment_package", "package_manifest"])
        for role in ["question_paper", "mark_scheme"] {
            let file = try XCTUnwrap(files[role])
            let document = try XCTUnwrap(PDFDocument(url: file))
            XCTAssertGreaterThan(document.pageCount, 0)
        }
        let manifestData = try Data(contentsOf: XCTUnwrap(files["package_manifest"]))
        let manifest = try XCTUnwrap(JSONSerialization.jsonObject(with: manifestData) as? [String: Any])
        let request = try XCTUnwrap(manifest["request"] as? [String: Any])
        XCTAssertEqual(request["subject"] as? String, "economics_ocr")
        XCTAssertEqual(request["seed"] as? Int, 123)
        XCTAssertEqual(request["preview_mode"] as? Bool, true)
    }

    @MainActor
    func testNormalCancellationKillsStubbornOwnedHelperWithoutStoppingReplacement() async throws {
        let lifecycle = BackendProcessLifecycle()
        let client = try fixtureClient(
            #"trap '' TERM; printf '%s\n' '{"type":"done","message":"Ready"}'; exec /bin/sleep 30"#,
            lifecycle: lifecycle
        )
        let ready = expectation(description: "Owned helper ignores TERM")
        let finished = expectation(description: "Normal cancellation stops owned helper")
        let process = try client.run(arguments: [], onEvent: { event in
            if event == .done(message: "Ready") { ready.fulfill() }
        }, onFinish: { _ in finished.fulfill() })
        await fulfillment(of: [ready], timeout: 3)
        let replacement = try fixtureClient("exec /bin/sleep 30", lifecycle: lifecycle)
            .run(arguments: [], onEvent: { _ in }, onFinish: { _ in })
        defer {
            process.forceTerminate()
            replacement.forceTerminate()
        }

        client.cancel(process)
        await fulfillment(of: [finished], timeout: 3)
        XCTAssertFalse(process.isRunning)
        if !process.isRunning { XCTAssertEqual(process.terminationStatus, SIGKILL) }
        XCTAssertTrue(replacement.isRunning, "Cancellation cannot stop a replacement job")
        XCTAssertTrue(lifecycle.prepareForShutdown())
        let stopped = await lifecycle.waitForShutdown(gracePolls: 0)
        XCTAssertTrue(stopped)
    }

    @MainActor
    func testOwnedHelperIgnoringGracefulTerminationIsKilledWithinBound() async throws {
        let lifecycle = BackendProcessLifecycle()
        let client = try fixtureClient(
            #"trap '' TERM; printf '%s\n' '{"type":"done","message":"Ready"}'; exec /bin/sleep 30"#,
            lifecycle: lifecycle
        )
        let ready = expectation(description: "Fixture installs ignored TERM handler")
        let finished = expectation(description: "Stubborn owned helper exits")
        let process = try client.run(arguments: [], onEvent: { event in
            if event == .done(message: "Ready") { ready.fulfill() }
        }, onFinish: { _ in finished.fulfill() })
        await fulfillment(of: [ready], timeout: 3)
        XCTAssertTrue(lifecycle.prepareForShutdown())
        let stopped = await lifecycle.waitForShutdown(gracePolls: 1)
        XCTAssertTrue(stopped)
        await fulfillment(of: [finished], timeout: 3)
        XCTAssertEqual(process.terminationReason, .uncaughtSignal)
        XCTAssertEqual(process.terminationStatus, SIGKILL)
        XCTAssertEqual(lifecycle.activeCount, 0)
    }

    @MainActor
    func testStreamingHelperIsOwnedUntilExitAndStopsOnShutdown() async throws {
        let lifecycle = BackendProcessLifecycle()
        let client = try fixtureClient("exec /bin/sleep 30", lifecycle: lifecycle)
        let finished = expectation(description: "Owned helper exits")
        let process = try client.run(arguments: [], onEvent: { _ in }, onFinish: { _ in finished.fulfill() })
        XCTAssertEqual(lifecycle.activeCount, 1)
        XCTAssertTrue(lifecycle.prepareForShutdown())
        let stopped = await lifecycle.waitForShutdown()
        XCTAssertTrue(stopped)
        await fulfillment(of: [finished], timeout: 3)
        XCTAssertFalse(process.isRunning)
        XCTAssertEqual(lifecycle.activeCount, 0)
    }

    func testCollectionCompletionCleansOwnershipAndBothLaunchPathsRefuseAfterQuit() async throws {
        let lifecycle = BackendProcessLifecycle()
        let client = try fixtureClient(
            #"printf '%s\n' '{"type":"done","message":"Fixture complete"}'"#,
            lifecycle: lifecycle
        )
        let events = try await client.collect(arguments: [])
        XCTAssertEqual(events, [.done(message: "Fixture complete")])
        XCTAssertEqual(lifecycle.activeCount, 0)
        XCTAssertFalse(lifecycle.prepareForShutdown())
        XCTAssertThrowsError(try client.run(arguments: [], onEvent: { _ in }, onFinish: { _ in }))
        do {
            _ = try await client.collect(arguments: [])
            XCTFail("Collection must not launch after Quit")
        } catch BackendClientError.shuttingDown {
            // Both entry points use the same closed launch gate.
        }
    }

    private func fixtureClient(_ body: String, lifecycle: BackendProcessLifecycle) throws -> BackendClient {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("KeldinLifecycleFixture-\(UUID().uuidString)")
        addTeardownBlock { try? FileManager.default.removeItem(at: root) }
        let helper = root.appendingPathComponent("Contents/Resources/KeldinBackend/KeldinBackend")
        try FileManager.default.createDirectory(at: helper.deletingLastPathComponent(), withIntermediateDirectories: true)
        try ("#!/bin/sh\n" + body + "\n").write(to: helper, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: helper.path)
        return BackendClient(bundleURL: root, distributionMode: .appStore, lifecycle: lifecycle)
    }
}
