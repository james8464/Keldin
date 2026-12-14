// Each numbered form replaces selected source items and calculates its own
// answers. The offset is local to the section, even for a standalone export.
import Foundation

struct AdmissionsVariants {
    private var state: UInt64

    init(form: Int, section: AdmissionsSection, module: Int) {
        state = UInt64(form) * 100 + UInt64(module * 10 + section.index)
    }

    // Fixed algorithm so a form number remains reproducible across Swift versions.
    mutating func draw(_ count: Int) -> Int {
        state = state &* 6_364_136_223_846_793_005 &+ 1_442_695_040_888_963_407
        return Int((state >> 32) % UInt64(count))
    }

    private mutating func choice(_ stem: String, _ correct: String, _ distractors: [String],
                                 _ explanation: String) -> AdmissionsItem {
        var choices = distractors
        // A single out-of-order number among sorted distractors reveals the key.
        for last in choices.indices.reversed() where last > 0 {
            choices.swapAt(last, draw(last + 1))
        }
        let index = draw(choices.count + 1)
        choices.insert(correct, at: index)
        return AdmissionsItem(stem: stem, choices: choices, key: String("ABCDEFGH".dropFirst(index).prefix(1)),
                              explanation: explanation)
    }

    mutating func numeric(_ stem: String, _ answer: Int, _ offsets: [Int],
                                  _ explanation: String) -> AdmissionsItem {
        if offsets.isEmpty {
            return AdmissionsItem(stem: stem, choices: [], key: String(answer), explanation: explanation)
        }
        return choice(stem, String(answer), offsets.map { String(answer + $0) }, explanation)
    }

    mutating func apply(to items: [AdmissionsItem], section: AdmissionsSection, module: Int) -> [AdmissionsItem] {
        var result = items
        switch section {
        case .mathematics1: return esatMathematics()
        case .applications:
            let sum = 7 + draw(7), product = 2 + draw(6)
            let cubes = sum * sum * sum - 3 * product * sum
            result[0] = numeric(
                "The roots of x² − \(sum)x + \(product) = 0 are a and b. Find a³ + b³.",
                cubes, [-3 * sum, -sum, sum, 2 * product * sum, 3 * product * sum],
                "Here a + b = \(sum) and ab = \(product). Expand (a + b)³ − 3ab(a + b) to obtain \(cubes).")
            let middle = 4 + draw(17), difference = 2 + draw(8)
            let eighth = middle + 5 * difference
            let target = 11 + draw(8)
            let term = eighth + (target - 8) * difference
            result[2] = numeric(
                "An arithmetic sequence has first five terms summing to \(5 * middle). Its next five terms sum to \(5 * eighth). Find the term at position \(target).",
                term, [-3, -2, -1, 1, 2].map { $0 * difference },
                "The two block means give terms 3 and 8, namely \(middle) and \(eighth). The common difference is \(difference). Add \(target - 8) differences to \(eighth) to obtain \(term).")
            let x = 2 + draw(5), k = 2 + draw(12)
            let intercept = -2 * x * x * x
            result[5] = numeric(
                "The tangent to the curve y = x³ − \(k)x at x = \(x) meets the y-axis at (0, b). Find b.",
                intercept, [-k, -1, 1, k, -2 * intercept],
                "The slope at x = \(x) is \(3 * x * x - k). Subtracting x times the derivative from the curve value gives −2x³ = \(intercept).")
            let tosses = 5 + draw(8)
            result[8] = choice(
                "A biased coin has a fixed probability of heads strictly between 0 and 1. Given exactly two heads in \(tosses) independent tosses, what is the probability that they were consecutive?",
                "2/\(tosses)", ["1/\(tosses)", "1/\(tosses - 1)", "2/\(tosses - 1)", "3/\(tosses)"],
                "There are \(tosses * (tosses - 1) / 2) equally likely pairs of positions and \(tosses - 1) adjacent pairs. Their ratio is 2/\(tosses).")
            let root = 2 + draw(6), other = 1 + draw(6)
            let total = 2 * root * other + root * root - 2 * root - other
            result[13] = numeric(
                "The polynomial x³ + ax² + bx − \(root * root * other) is divisible by (x − \(root))². Find a + b.",
                total, [-2 * root, -other - 2 * root, -1, 1, other + 2 * root],
                "The constant term fixes the third root at \(other). Expand (x − \(root))²(x − \(other)) to obtain a = \(-2 * root - other), b = \(2 * root * other + root * root), and a + b = \(total).")
            let radius = 3 + draw(7), ordinate = 2 + draw(8)
            result[7] = numeric(
                "A circle has centre (\(radius), \(ordinate)) and passes through the origin. Its non-zero intercepts with the axes form a triangle with the origin. What is the area of that triangle?",
                2 * radius * ordinate, [-3, -2, -1, 1, 2].map { $0 * radius },
                "Each axis cuts a chord bisected by the perpendicular from the centre. The non-zero intercepts are \(2 * radius) and \(2 * ordinate). Halving their product gives \(2 * radius * ordinate).")
            let base = 2 + draw(6), top = 2 * base
            result[10] = numeric(
                "The curve y = x(\(top) − x) and the x-axis enclose a region of area A. What is 3A?",
                4 * base * base * base, [-3, -2, -1, 2, 4].map { $0 * base * base * base },
                "Integrate \(top)x − x² from 0 to \(top). The area is \(top)³/6, so three times that area is \(4 * base * base * base).")
        case .reasoning:
            let a = 2 + draw(8), square = a * a
            result[6] = choice(
                "Which condition on real k is necessary and sufficient for x² − \(2 * a)x + k to be strictly positive for every real x?",
                "k > \(square)", ["k ≥ \(square)", "k < \(square)", "k ≤ \(square)", "k > \(a)", "k ≥ \(2 * square)"],
                "Completing the square gives (x − \(a))² + k − \(square). Its minimum, attained at x = \(a), must be strictly positive.")
            let step = 3 + draw(7), start = 10 + draw(12)
            result[10] = choice(
                "The only induction step available is P(n) implies P(n + \(step)) for every integer n ≥ \(start). Which is the smallest sufficient set of base cases to prove all P(n) for n ≥ \(start)?",
                "All integers from \(start) through \(start + step - 1)",
                ["Only \(start)", "Only \(start) and \(start + step)",
                 "All integers from \(start) through \(start + step - 2)",
                 "All integers from \(start + 1) through \(start + step)",
                 "All integers from \(start) through \(start + step)"],
                "A step of \(step) preserves the remainder on division by \(step). The first \(step) consecutive integers cover every class and none can be inferred from earlier allowed cases.")
            let size = 5 + draw(6), mappings = (1 << size) - 2
            result[12] = numeric(
                "A function maps a set of \(size) elements onto the two-element set {0, 1}. How many functions satisfy this condition?",
                mappings, [-(1 << (size - 1)), -2, -1, 1, 2],
                "There are 2^\(size) assignments. Exclude both constant maps, which each miss one target, leaving \(mappings).")
            let modulus = 3 + draw(8)
            result[18] = numeric(
                "What is the smallest number of distinct integers that guarantees three whose pairwise differences are all divisible by \(modulus)?",
                2 * modulus + 1, [-modulus, -2, -1, 1, modulus],
                "There are \(modulus) remainder classes. Two numbers in each class avoid such a triple. The next number forces three in one class, giving \(2 * modulus + 1).")
            let threshold = 3 + draw(15)
            result[3] = choice(
                "A claim says that if the positive integers a and b have product greater than \(threshold * threshold), then both exceed \(threshold). Which ordered pair disproves it?",
                "(\(threshold), \(threshold + 1))",
                ["(\(threshold), \(threshold))", "(\(threshold + 1), \(threshold + 2))",
                 "(\(threshold - 1), \(threshold + 1))", "(\(threshold + 1), \(threshold + 1))", "(1, \(threshold * threshold))"],
                "A counterexample must satisfy the hypothesis while violating the conclusion. The product \(threshold * (threshold + 1)) exceeds \(threshold * threshold), but the first factor equals \(threshold).")
        case .thinking:
            let price = 3 + draw(6), extra = 2 + draw(6), seats = 70 + draw(50), adults = 23 + draw(33)
            result[1] = numeric(
                "A theatre sold \(seats) tickets for £\(price * seats + adults * extra). Adult tickets cost £\(price + extra) and child tickets £\(price). How many adults bought tickets if each person bought one?",
                adults, [-extra, -1, 1, extra],
                "Charging the child price for every seat would raise £\(price * seats). Each adult adds £\(extra), so the extra £\(adults * extra) represents \(adults) adults.")
            let bikes = 6 + draw(9), trips = bikes + 1 + draw(8)
            result[4] = choice(
                "The library has \(bikes) delivery bikes but its records show \(trips) trips yesterday. The manager concludes that at least one bike was used more than once. Which assumption makes that conclusion follow?",
                "Every trip used one of those \(bikes) bikes.",
                ["All trips took the same amount of time.", "Every bike was used at least once.",
                 "A different person made each trip.", "The library had more trips yesterday than last week."],
                "If \(trips) trips are shared between just \(bikes) bikes, some bike must make at least two. The other claims allow extra bikes or other means of delivery.")
            let length = 12 + draw(16), width = 6 + draw(6), path = 1 + draw(3)
            let area = (length + 2 * path) * (width + 2 * path) - length * width
            result[7] = numeric(
                "A rectangular flower bed is \(length) m by \(width) m. A path \(path) m wide surrounds it on the outside, making a larger rectangle. What is the area of the path in square metres?",
                area, [-4 * path * path, -2 * path * path, 2 * path * path, 4 * path * path],
                "Subtract the bed area from the outer area. The result is \(length + 2 * path) × \(width + 2 * path) − \(length) × \(width) = \(area) square metres.")
            let colours = 4 + draw(5), needed = 3 + draw(4)
            let draws = colours * (needed - 1) + 1
            result[15] = numeric(
                "A bag contains 20 beads of each of \(colours) colours. How many must be taken without looking, without replacement, to guarantee at least \(needed) beads of one colour?",
                draws, [-(needed + 1), -1, 1, colours - 1],
                "The worst case places \(needed - 1) beads of every colour in the sample. The next draw guarantees \(needed) of one colour, after \(draws) draws.")
            let first = 27 + draw(18), second = 30 + draw(14), both = 6 + draw(12), neither = 3 + draw(7)
            result[17] = numeric(
                "Of \(first + second - both + neither) people, \(first) cycle, \(second) swim and \(neither) do neither. How many both cycle and swim?",
                both, [-neither, -1, 1, neither],
                "There are \(first + second - both) people doing at least one activity. Counting memberships gives \(first + second), so \(both) people were counted twice.")
            let edge = 4 + draw(9)
            result[21] = numeric(
                "A solid cube is painted on all faces, then divided into \(edge) × \(edge) × \(edge) identical smaller cubes. How many have exactly two painted faces?",
                12 * (edge - 2), [-12, -6, 12, 24],
                "Each of the 12 edges has \(edge - 2) non-corner cubes. Only these have two painted faces, giving \(12 * (edge - 2)).")
            let played = 15 + draw(11), losses = 2 + draw(4), drawn = 2 + draw(5)
            let won = played - losses - drawn
            result[43] = numeric(
                "A team played \(played) matches, lost \(losses) and scored \(3 * won + drawn) points. It earns three points for a win, one for a draw and none for a loss. How many draws did it have?",
                drawn, [-2, -1, 1, 2],
                "Winning every match other than the losses would give \(3 * (played - losses)) points. Each draw reduces that by two, hence \(drawn) draws.")
            let rate = [3, 4, 5, 6, 10, 12][draw(6)], hours = 2 + draw(7), target = 20 + draw(10)
            result[11] = numeric(
                "At noon a clock is \(target) minutes slow. It gains \(rate) minutes per real hour. How many minutes after noon does it first show the correct time?",
                60 * target / rate, [-60, -rate, rate, 60],
                "The clock erases its \(target)-minute deficit at a rate of \(rate) minutes per hour. This takes \(target)/\(rate) hours, or \(60 * target / rate) minutes.")
            result[26] = choice(
                "After a shop extended its opening day by \(hours) hours, its average sales per day rose by \(hours * 3)%. The owner claims that staff now sell more per hour. Which fact would most directly establish whether this is true?",
                "The percentage increase in opening hours per day.",
                ["The number of staff employed at other shops.", "The names of the most popular goods.",
                 "The age of the shop's customers.", "The number of competing shops nearby."],
                "Hourly sales are daily sales divided by hours open. If hours rose by less than \(hours * 3)%, sales per hour rose. If hours rose by more, the hourly figure fell.")
            let group = 22 + draw(20), votes = group + 5 + draw(7)
            result[24] = choice(
                "A board has \(2 * group) members. Exactly \(votes) favour the budget and \(votes) favour the timetable. Which conclusion must follow?",
                "At least \(2 * (votes - group)) members favour both.",
                ["Nobody opposes both proposals.", "Exactly \(votes) members favour both.",
                 "Exactly one member opposes both proposals.", "More than half the board favours both."],
                "The two counts sum to \(2 * votes), exceeding the board size by \(2 * (votes - group)). At least this many members must belong to both groups. The precise overlap is unknown.")
        case .reading:
            let amount = 12 + draw(24)
            if module == 1 {
                let word = draw(2) == 0
                result[1] = word ? choice(
                    "The botanist was reluctant to call the loss permanent. One spring without flowers, she wrote, was too _____ a basis for a conclusion about a century-old woodland. Which choice most precisely completes the text?",
                    "tenuous", ["substantial", "coherent", "lasting"],
                    "One season gives too little evidence for a permanent conclusion. “Tenuous” describes a weak basis for the claim.") : choice(
                    "In the play, the detective's confident speech is _____ by a stage direction instructing the actor to hide a trembling hand. Which choice most precisely completes the text?",
                    "undercut", ["confirmed", "translated", "imitated"],
                    "The visible sign of fear works against the detective's spoken confidence, so the direction undercuts the speech.")
                result[10] = choice(
                    "A survey team counted bird nests in three plots. In spring it found \(amount), \(amount * 2), and \(amount * 3) nests in plots A, B, and C respectively. In summer it found \(amount + 4), \(2 * amount + 6), and \(3 * amount + 9). Which statement is best supported by these counts?",
                    "Plot A had the greatest percentage increase.",
                    ["Plot A gained the greatest number of nests.", "Plot B lost nests between surveys.", "Plot C doubled its nest count."],
                    "The relative gains are 4/\(amount), 3/\(amount), and 3/\(amount). Plot A had the largest proportional increase even though it gained the fewest nests.")
                result[15] = draw(2) == 0 ? choice(
                    "Which choice completes the text in accordance with the conventions of Standard English? The inventory of \(amount) newly restored paintings _____ now available online.",
                    "is", ["are", "have been", "being"],
                    "The singular subject is “inventory.” The plural noun in the phrase beginning with “of” does not determine the verb.") : choice(
                    "Which choice completes the text in accordance with the conventions of Standard English? The \(amount) sketches in the curator's private collection _____ now on display.",
                    "are", ["is", "has been", "being"],
                    "The main subject “sketches” is plural. The singular word “collection” is part of a modifying phrase.")
                result[22] = choice(
                    "Earlier observers classified the \(amount) rock carvings as separate works. A recent survey, _____, shows that their outlines form a single image when viewed from the ridge. Which transition most logically completes the text?",
                    "however", ["for example", "similarly", "in other words"],
                    "The new finding contradicts the earlier classification. “However” introduces that contrast.")
            } else {
                result[4] = choice(
                    "The editor arranged the \(amount) surviving letters by destination instead of by date. This choice lets readers follow individual friendships, although it obscures the order in which the author visited each town. What is the main purpose of the second sentence?",
                    "To identify a benefit and a drawback of the editor's decision.",
                    ["To explain why several letters were lost.", "To challenge the authenticity of one letter.", "To show why the author chose each destination."],
                    "Following friendships is a benefit of the arrangement, while losing chronological clarity is a drawback.")
                result[10] = choice(
                    "Curators expected the smaller gallery to attract fewer visitors per hour. The smaller gallery welcomed \(amount * 4) visitors over four hours, while the larger gallery welcomed \((amount - 1) * 6) over six hours. Which statement most accurately uses the data?",
                    "The smaller gallery attracted one more visitor per hour on average.",
                    ["The larger gallery attracted fewer visitors in total.", "The galleries had equal hourly averages.", "The smaller gallery had twice the hourly average of the larger one."],
                    "Divide each count by the corresponding hours. The hourly averages are \(amount) for the smaller gallery and \(amount - 1) for the larger gallery.")
                let growth = 2 + draw(3)
                result[24] = choice(
                    "A student has these notes. A project started in 2010 with \(amount) garden plots. By 2020 it had \(amount * growth) plots. Volunteers record flower species. Which choice most effectively emphasizes the scale of the project's growth?",
                    "Between 2010 and 2020, the number of garden plots grew by \((growth - 1) * 100)%.",
                    ["Volunteers record the species of flowers in the plots.", "In 2010 the project had \(amount) garden plots.", "By 2020 the project was ten years old."],
                    "The comparison of the two dates shows the scale of growth. The other choices describe one detail without comparing the plot counts.")
                result[16] = choice(
                    "Which choice completes the text in accordance with the conventions of Standard English? The archive contains \(amount) original _____ each one is stored in a separate sleeve.",
                    "maps, and", ["maps,", "maps and,", "maps"],
                    "Both clauses could stand as sentences. A comma followed by the coordinating conjunction “and” correctly joins them.")
            }
        case .math:
            if module == 1 {
                let x = 5 + draw(16), c = 1 + draw(4)
                result[1] = numeric("If 3(x − \(c)) = 2x + \(x - 3 * c + 12), what is x?",
                                    x + 12, [-3 * c, -1, 3 * c], "Subtract 2x and add \(3 * c) to get x = \(x + 12).")
                let miles = 5 + draw(9), distance = 3 + draw(8)
                result[2] = numeric("A map uses 1 inch for every \(miles) miles. Two towns are \(distance) inches apart. How many miles apart are they?",
                                    miles * distance, [], "Multiply \(distance) inches by \(miles) miles per inch to get \(miles * distance) miles.")
                let radius = 3 + draw(8), height = 4 + draw(11)
                result[6] = numeric("A cylinder has radius \(radius) cm and height \(height) cm. Its volume is kπ cubic centimeters. What is k?",
                                    radius * radius * height, [], "From V = πr²h, the coefficient is \(radius)² × \(height) = \(radius * radius * height).")
                let v = 2 + draw(6), minimum = 1 + draw(13)
                result[9] = numeric("What is the minimum value of f(x) = x² − \(2 * v)x + \(v * v + minimum)?",
                                    minimum, [-v * v, v, v * v], "Complete the square to obtain (x − \(v))² + \(minimum). The square is smallest at x = \(v).")
                let width = 4 + draw(12), length = width + 2 + draw(8)
                result[15] = numeric("A rectangular garden is \(length - width) feet longer than it is wide and has area \(width * length) square feet. What is its width in feet?",
                                     width, [], "The width w satisfies (w − \(width))(w + \(length)) = 0. Only \(width) is positive.")
            } else {
                let fee = 25 + draw(42), rate = 30 + draw(45), hours = 2 + draw(6)
                result[0] = numeric("A repair service charges a flat $\(fee) plus $\(rate) per hour. A bill totals $\(fee + rate * hours). How many hours were billed?",
                                    hours, [-2, -1, 1], "Subtract $\(fee) from the bill and divide the remaining $\(rate * hours) by $\(rate), giving \(hours) hours.")
                let y = 2 + draw(9), dx = 2 + draw(5), dy = 3 + draw(7)
                result[3] = numeric("The graph of y = f(x) passes through (1, \(y)). The graph of y = f(x − \(dx)) + \(dy) passes through (\(1 + dx), k). What is k?",
                                    y + dy, [], "Substituting x = \(1 + dx) gives f(1) + \(dy) = \(y + dy).")
                let radius = 4 + 2 * draw(8)
                result[6] = numeric("A circle of radius \(radius) has a sector with central angle 90°. The area of the sector is kπ. What is k?",
                                    radius * radius / 4, [], "A right angle covers one quarter of a circle. Divide \(radius)² by 4 to get \(radius * radius / 4).")
                let power = 2 + draw(8)
                result[11] = numeric("If 4 raised to the power x equals 8 raised to the power \(2 * power), what is x?",
                                     3 * power, [], "Equate powers of 2. Since 2x = \(6 * power), x = \(3 * power).")
                let scale = 2 + draw(8)
                result[20] = numeric("In a right triangle, the hypotenuse is \(5 * scale) and the shorter leg is \(3 * scale). What is the area of the triangle?",
                                     6 * scale * scale, [], "By Pythagoras the other leg is \(4 * scale). Half the product of the legs gives \(6 * scale * scale).")
            }
        }
        return result
    }
}

private extension AdmissionsSection {
    var index: Int {
        switch self {
        case .applications: 1
        case .reasoning: 2
        case .thinking: 3
        case .reading: 4
        case .math: 5
        case .mathematics1: 6
        }
    }
}
