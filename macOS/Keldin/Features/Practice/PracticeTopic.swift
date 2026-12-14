import Foundation

enum PracticeLevel: String, Codable, CaseIterable, Sendable {
    case foundation = "Foundation"
    case standard = "Standard"
    case challenge = "Challenge"
}

enum PracticeTopic: String, Codable, CaseIterable, Sendable {
    case binary = "Binary representation"
    case storage = "Image storage"
    case algorithms = "Algorithm tracing"
    case addressing = "Network addressing"
    case margins = "Profit margins"
    case breakEven = "Break-even analysis"
    case capacity = "Capacity utilisation"
    case cash = "Cash flow"
    case depreciation = "Depreciation"
    case working = "Working capital"
    case inventory = "Inventory valuation"
    case inflation = "Price indices"
    case elasticity = "Price elasticity"
    case growth = "Economic growth"
    case trade = "Terms of trade"

    static func subjects(for family: String) -> [Self] {
        switch family {
        case "computer_science", "computer_science_ocr": [.binary, .storage, .algorithms, .addressing]
        case "business_aqa": [.margins, .breakEven, .capacity, .cash]
        case "accounting_aqa": [.depreciation, .working, .inventory, .margins, .cash]
        case "economics", "economics_aqa", "economics_ocr": [.inflation, .elasticity, .growth, .trade]
        default: []
        }
    }

    func fresh(level: PracticeLevel, avoiding seen: Set<String>) throws -> PracticeItem {
        for _ in 0..<120 {
            let item = example(level: level)
            if !seen.contains(item.fingerprint) { return item }
        }
        throw PracticeIssue.exhausted
    }

    private func example(level: PracticeLevel) -> PracticeItem {
        let easy = level == .foundation
        let reverse = level == .challenge
        func n(_ range: ClosedRange<Int>) -> Int { Int.random(in: range) }
        func task(_ prompt: String, _ key: Int, _ hint: String, _ steps: String) -> PracticeItem {
            PracticeItem(topic: rawValue, prompt: prompt, answer: String(key), hint: hint, solution: steps)
        }

        switch self {
        case .binary:
            let number = n(1...(easy ? 255 : 127))
            let positive = easy || (!reverse && Bool.random())
            let unsigned = positive ? number : 256 - number
            let bits = String(unsigned, radix: 2)
            let byte = String(repeating: "0", count: 8 - bits.count) + bits
            if reverse {
                let addend = n(1...100)
                return task("An eight-bit two’s complement register contains \(byte). Add \(addend) in decimal. What is the signed decimal result?",
                            addend - number, "The sign bit has weight −128.",
                            "\(unsigned) − 256 = −\(number). Adding \(addend) gives \(addend - number).")
            }
            return task("Convert \(byte) from \(easy ? "unsigned binary" : "eight-bit two’s complement") to decimal.",
                        positive ? number : -number, "Write down the weight of each bit.",
                        positive ? "Adding the weights of the set bits gives \(number)." : "The unsigned value is \(unsigned). Subtract 256 to get −\(number).")
        case .storage:
            let width = n(10...90) * 32, height = n(6...65) * 32, depth = easy ? 8 : n(2...4) * 8
            let size = width * height / 1024 * (depth / 8)
            let stem = "An uncompressed bitmap is \(width) × \(height) pixels. Ignore metadata. One KiB is 1024 bytes."
            if reverse {
                return task("\(stem) It occupies \(size) KiB. How many bits per pixel are used?", depth,
                            "Convert the file size into bits first.", "\(size) × 1024 × 8 ÷ (\(width) × \(height)) = \(depth) bits per pixel.")
            }
            return task("\(stem) The colour depth is \(depth) bits. Give the size in KiB.", size,
                        "There are eight bits per byte.", "\(width) × \(height) × \(depth) ÷ 8 ÷ 1024 = \(size) KiB.")
        case .algorithms:
            let initial = n(1...40), step = n(2...15), limit = n(3...9)
            let operation = easy ? "\(step)" : "\(step) × i"
            let loop = "FOR i FROM 1 TO \(limit) inclusive\n    x ← x + \(operation)\nEND FOR"
            let total = (1...limit).reduce(initial) { $0 + step * (easy ? 1 : $1) }
            let delta = total - initial
            return task(reverse ? "\(loop)\nThe final value of x is \(total). What was its initial value?" : "x ← \(initial)\n\(loop)\nGive the final value of x.",
                        reverse ? initial : total, "Keep a running total for each pass.",
                        "The loop adds \(delta) in total. \(reverse ? "\(total) − \(delta) = \(initial)" : "\(initial) + \(delta) = \(total)").")
        case .addressing:
            let prefix = n(17...(reverse ? 28 : 29)), octet = n(1...245), bits = 32 - prefix
            let subnets = reverse ? 1 << n(1...2) : 1
            let count = (1 << bits) / subnets
            let stem = "The IPv4 network 10.\(octet).0.0/\(prefix)" + (reverse ? " is split into \(subnets) equal subnets." : " is used by a college.")
            return task(stem + (easy ? " How many addresses are there in total?" : " Reserve network and broadcast addresses. How many host addresses remain per subnet?"),
                        easy ? count : count - 2, "IPv4 addresses have 32 bits.",
                        "There are \(bits) host bits before splitting. 2^\(bits) ÷ \(subnets) = \(count) addresses." + (easy ? "" : " Deduct two for a usable count of \(count - 2)."))
        case .margins:
            let revenue = n(12...95) * 1000, margin = n(3...48), profit = revenue / 100 * margin
            let hint = "Gross profit margin is gross profit divided by revenue, multiplied by 100."
            if reverse {
                return task("Revenue is £\(revenue). The gross profit margin is \(margin)%. Find cost of sales in pounds.",
                            revenue - profit, hint, "Gross profit = £\(profit). Deduct this from revenue to get £\(revenue - profit).")
            }
            let given = easy ? "gross profit is £\(profit)" : "cost of sales is £\(revenue - profit)"
            return task("Revenue is £\(revenue) and \(given). Find the gross profit margin as a percentage.",
                        margin, hint, "Gross profit is £\(profit). \(profit) ÷ \(revenue) × 100 = \(margin)%.")
        case .breakEven:
            let cost = n(3...45), unit = n(2...18), units = n(20...190)
            let extra = reverse ? n(10...65) : 0
            let given = easy ? "Unit contribution is £\(unit)." : "Each unit sells for £\(unit + cost) and has a variable cost of £\(cost)."
            return task("\(given) Fixed costs are £\(units * unit). How many units must be sold to " + (reverse ? "earn a profit of £\(extra * unit)?" : "break even?"),
                        units + extra, "Use the contribution earned by selling one unit.",
                        "Unit contribution is £\(unit). Divide required contribution of £\((units + extra) * unit) by £\(unit) to get \(units + extra) units.")
        case .capacity:
            let full = n(8...95) * 100, percent = n(45...98), actual = full / 100 * percent
            if reverse {
                return task("A factory operates at \(percent)% of capacity and produces \(actual) units. How many extra units can it produce at full capacity?",
                            full - actual, "Find the maximum possible output first.", "\(actual) × 100 ÷ \(percent) = \(full). Spare capacity = \(full - actual) units.")
            }
            return task("A factory can produce \(full) units per week. It produces \(actual) units. What percentage of capacity is \(easy ? "used" : "unused")?",
                        easy ? percent : 100 - percent, "Compare actual output with maximum output.",
                        "\(actual) ÷ \(full) × 100 = \(percent)% used, leaving \(100-percent)% unused.")
        case .cash:
            let start = n(10...60) * 100, received = n(20...80) * 100, payments = n(6...28) * 100
            let end = start + received - payments
            let extra = easy ? "" : " A further £\(n(1...9)*100) of sales will be paid next month."
            return task("A shop receives £\(received) and pays £\(payments) this month.\(extra) " + (reverse ? "It closes with £\(end). Find its opening balance in pounds." : "Its opening balance is £\(start). Find the closing balance in pounds."),
                        reverse ? start : end, "Include only cash movements this month.", "Opening balance plus receipts less payments gives £\(start) + £\(received) − £\(payments) = £\(end).")
        case .depreciation:
            let years = n(3...9), residual = easy ? 0 : n(1...8) * 100, annual = n(5...98) * 100
            let cost = annual * years + residual
            let elapsed = reverse ? n(2...(years-1)) : 1
            return task("A machine costs £\(cost), with a residual value of £\(residual) and a useful life of \(years) years. Using straight-line depreciation, give " + (reverse ? "its carrying amount after \(elapsed) complete years in pounds." : "annual depreciation in pounds."),
                        reverse ? cost - elapsed * annual : annual, "Spread depreciable cost over the useful life.",
                        "(£\(cost) − £\(residual)) ÷ \(years) = £\(annual) per year." + (reverse ? " Carrying amount = £\(cost) − \(elapsed) × £\(annual) = £\(cost - elapsed * annual)." : ""))
        case .working:
            let stock = n(8...50)*100, cash = n(3...28)*100, debt = n(3...47)*100
            let net = stock + cash - debt
            return task("Inventory is £\(stock), cash is £\(cash) and trade payables are £\(debt). There are no other current balances." + (easy ? "" : " Equipment is worth £\(n(1...12)*1000).") + (reverse ? " Inventory costing £200 is sold for £350 cash. Find working capital afterwards in pounds." : " Find working capital in pounds."),
                        net + (reverse ? 150 : 0), "Subtract current liabilities from current assets.",
                        "£\(stock) + £\(cash) − £\(debt) = £\(net)." + (reverse ? " The sale adds £150 net, giving £\(net + 150)." : ""))
        case .inventory:
            let first = n(2...35), second = first + n(1...8), quantity = n(15...55), sold = n(1...12)
            let remaining = quantity - sold
            return task("A trader buys \(quantity) identical items at £\(first) each and then \(quantity) more at £\(second) each. Opening inventory is nil. Using FIFO, find " + (easy ? "the cost of \(sold) items sold in pounds." : reverse ? "cost of sales in pounds after selling \(quantity+sold) items." : "closing inventory in pounds after selling \(quantity+sold) items."),
                        easy ? sold*first : reverse ? quantity*first+sold*second : remaining*second,
                        "The oldest items are issued first.", easy ? "\(sold) × £\(first) = £\(sold*first)." : "Sales use all \(quantity) items at £\(first) and \(sold) at £\(second). \(remaining) items remain at £\(second).")
        case .elasticity:
            let change = n(2...13), factor = n(1...7)
            let hint = "Divide the percentage change in quantity demanded by the percentage change in price."
            if reverse {
                let original = n(5...45) * 100
                return task("Price elasticity of demand is −\(factor). Price rises by \(change)% from the base period. Using the base-period percentage method, by how many units does demand fall from \(original) units?",
                            original * change * factor / 100, hint, "Demand falls by \(change * factor)%. \(original) × \(change * factor) ÷ 100 = \(original * change * factor / 100).")
            }
            let base = n(12...95) * 100
            let tenths = easy ? n(10...135) : change * 10
            func percent(_ value: Int) -> String {
                value.isMultiple(of: 10) ? String(value / 10) : "\(value / 10).\(value % 10)"
            }
            let rise = percent(tenths), fall = percent(tenths * factor)
            let movement = easy ? "price rises by \(rise)%" : "price rises from \(base) to \(base + base/100*change) pence"
            return task("Quantity demanded falls by \(fall)% when \(movement). Using base-period percentages, give signed price elasticity of demand.",
                        -factor, hint, "Price rises by \(rise)%. −\(fall) ÷ \(rise) = −\(factor).")
        case .inflation, .growth, .trade:
            let rate = n(2...25)
            let start = n(11...29) * 10
            let end = Double(start * (100 + rate)) / 100
            let formatted = String(format: "%.1f", locale: Locale(identifier: "en_US_POSIX"), end)
            if self == .trade {
                let m = easy ? 100 : n(76...148)
                let hundredths = easy ? n(650...1750) * 10 : n(75...145) * m
                let index = hundredths / m
                let x = String(format: "%.2f", locale: Locale(identifier: "en_US_POSIX"), Double(hundredths) / 100)
                let stem = reverse ? "The terms of trade index is \(index) and the import price index is \(m). Find the export price index." : "The export price index is \(x) and the import price index is \(m). Calculate the terms of trade index."
                return PracticeItem(topic: rawValue, prompt: stem, answer: reverse || easy ? x : String(index),
                                    hint: "Express export prices relative to import prices.",
                                    solution: "\(x) ÷ \(m) × 100 = \(easy ? x : String(index)).")
            }
            let series = self == .inflation ? "consumer price index" : "level of real GDP in billions of pounds"
            let result = self == .inflation ? "inflation rate" : "real GDP growth rate"
            if reverse {
                return task("The \(series) rose by \(rate)% to \(formatted). Find its initial value.",
                            start, "Divide by the growth factor.", "\(formatted) ÷ (1 + \(rate)/100) = \(start).")
            }
            let change = easy ? "rises by \(String(format: "%.1f", locale: Locale(identifier: "en_US_POSIX"), end - Double(start))) from \(start)" : "rises from \(start) to \(formatted)"
            return task("The \(series) \(change) in one year. What is the annual \(result) as a percentage?",
                        rate, "Use the original value as the denominator.", "(\(formatted) − \(start)) ÷ \(start) × 100 = \(rate)%.")
        }
    }
}
