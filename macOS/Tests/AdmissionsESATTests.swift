import Foundation
import XCTest
@testable import Keldin

final class AdmissionsESATTests: XCTestCase {
    func testMathematicsOneHasTwentySevenVerifiedQuestions() throws {
        var unique = Set<String>()
        for variant in [nil, 999999] + (1...48).map(Optional.some) {
            let paper = try AdmissionsPaper(exam: .esat, variant: variant)
            XCTAssertEqual(paper.modules.map(\.section), [.mathematics1])
            XCTAssertEqual(paper.count, 27)
            XCTAssertEqual(paper.modules[0].section.minutes, 40)
            let items = paper.modules[0].items
            let inputs = items.map { item in
                item.stem.matches(of: /[0-9]+/).compactMap { Int($0.output) }
            }
            for (index, item) in items.enumerated() {
                let key = try XCTUnwrap(Array("ABCDEFGH").firstIndex(of: try XCTUnwrap(item.key.first)))
                XCTAssertTrue(item.choices.indices.contains(key))
                XCTAssertEqual(Int(item.choices[key]), solve(index, inputs[index]), item.stem)
                XCTAssertGreaterThan(item.explanation.count, 40)
                unique.insert(item.stem)
            }
        }
        XCTAssertGreaterThan(unique.count, 400)
    }

    // Reconstruct each answer from the printed quantities. These checks do
    // not share the generator's hidden input values or its answer index.
    private func solve(_ index: Int, _ n: [Int]) -> Int {
        switch index {
        case 0: return 2 * n[1] * n[2] / (n[1] + n[2])
        case 1: return 1_000_000 * n[1] / (n[0] * n[0] * n[0])
        case 2: return (1...1000).first { $0 % n[0] == 0 && $0 % n[1] == 0 } ?? 0
        case 3: return 2 * n[2] - n[5]
        case 4: return n[2] * 10000 / ((100 + n[0]) * (100 - n[1]))
        case 5: return n[0] * (n[1] - n[3]) / (n[3] - n[2])
        case 6: return n[0] * n[1] * n[1] / (n[2] * n[2])
        case 7:
            let x = (3 * n[5] - 2 * n[2]) / 5
            let y = (3 * n[2] - 2 * n[5]) / 5
            return x * x - y * y
        case 8: return n[0] * n[0] - 2 * n[1]
        case 9: return (1...150).first { ($0 + n[0]) * n[3] == ($0 - n[1]) * n[2] } ?? 0
        case 10: return n[1] + n[0] / n[2]
        case 11:
            return (-50...50).filter { x in x * x - n[0] * x + n[1] < n[2] }.count
        case 12:
            var result = n[1], difference = n[1] - n[0]
            for _ in 3...n[4] {
                difference += n[2] - 2 * n[1] + n[0]
                result += difference
            }
            return result
        case 13: return (n[2] - n[1] * (n[0] + 1)) / (n[0] * n[0])
        case 14: return (n[0] / 2) * (n[0] / 2) - 2 * n[1]
        case 15: return 2 * Int(Double(n[0] * n[0] - n[1] * n[1]).squareRoot())
        case 16: return n[0] * n[1] / 360
        case 17: return 360 / (180 - n[0]) - 3
        case 18: return (n[0] + n[1] + 2 * (n[2] + n[3])) / 3
        case 19: return n[2] * 27 / 8 - n[2]
        case 20: return (3 * n[0] + n[1]) * n[2] / 8
        case 21: return (n[2] / 3) * (n[2] / 4) / 2
        case 22: return ((n[0] + n[2]) * n[3] - n[0] * n[1]) / n[2]
        case 23:
            let largest = n[1] + n[2]
            return n[2] + n[0] - 1 + n[0] + largest - 1 + largest
        case 24: return n[2] - n[0] * (n[0] - 1) - n[1] * (n[1] - 1)
        case 25: return n[1] + n[2] + n[3] - n[0]
        default: return 3 * n[1] * n[1] - 3 * n[1] + 1
        }
    }
}
