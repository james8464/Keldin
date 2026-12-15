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

    mutating func choice(_ stem: String, _ correct: String, _ distractors: [String],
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
        case .mathematics1, .biology, .chemistry, .physics, .mathematics2: return esat(section)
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

// Timed SAT practice retains some common questions in each second module.
// The replacements have the same domain and response type as the source slot.
// Use a separate seed stream so earlier variant draws cannot change a route.
extension AdmissionsVariants {
    mutating func secondModule(_ source: AdmissionsModule, advanced: Bool) -> AdmissionsModule {
        var items = source.items
        switch source.section {
        case .math: routeMath(&items, advanced: advanced)
        case .reading: routeReading(&items, advanced: advanced)
        default: return source
        }
        return AdmissionsModule(section: source.section, number: source.number, items: items)
    }

    private mutating func routeMath(_ items: inout [AdmissionsItem], advanced: Bool) {
        let fee = 15 + draw(18), rate = 4 + draw(6), hours = 5 + draw(8)
        let cost = fee + rate * hours
        let slope = 3 + draw(8)
        if advanced {
            items[0] = numeric(
                "A studio charges $\(fee + rate) for the first hour and $\(rate) for each additional hour. A second studio charges $\(fee - hours) per booking plus $\(rate + 1) for every hour. For how many whole hours will the two studios cost the same?",
                hours, [rate, -1, 1],
                "For h hours the first cost is \(fee + rate) + \(rate)(h − 1) = \(fee) + \(rate)h. Setting this equal to \(fee - hours) + \(rate + 1)h gives h = \(hours).")
            items[1] = numeric(
                "The equations kx + 3y = 11 and \(3 * slope)x + 9y = 32 have no common solution. What is k?",
                slope, [-1, slope, 2 * slope],
                "Multiply the first equation by 3. The y coefficients now match but the constants differ. The x coefficients must also match for parallel lines, so 3k = \(3 * slope).")
        } else {
            items[0] = numeric(
                "A studio charges $\(fee) per booking plus $\(rate) per hour. How much, in dollars, is a \(hours)-hour booking?",
                cost, [-fee, -rate, rate],
                "Add the booking fee to the charge for \(hours) hours. The total is \(fee) + \(hours) × \(rate) = \(cost).")
            items[1] = numeric(
                "In the xy-plane, a line has equation y = \(slope)x + \(slope + 2). What is the slope of this line?",
                slope, [-2 * slope, 2, slope],
                "The coefficient of x in slope-intercept form is the slope, \(slope).")
        }

        let group = 8 + draw(10), share = 2 + draw(6)
        let radios = group * share
        let batch = 6 + draw(9), count = 4 + draw(7)
        if advanced {
            items[2] = numeric(
                "A survey included \(18 * group) households. Of these, \(8 * group) own a car, \(radios + 3 * group) own a radio, and \(3 * group) own both. A household without a car is selected at random. What is the probability, expressed as a percent, that it owns a radio?",
                10 * share, [-10, 10, 30],
                "Of the \(10 * group) households without a car, \(radios + 3 * group) − \(3 * group) = \(radios) own a radio. Their share is \(10 * share)%.")
            items[4] = numeric(
                "Three identical ovens working at a constant rate bake \(3 * batch * count) rolls in \(count) minutes. How many rolls can five such ovens bake in \(count + 2) minutes?",
                5 * batch * (count + 2), [-10 * batch, -2 * batch * (count + 2), 5 * batch],
                "One oven bakes \(batch) rolls per minute. Multiply that rate by five ovens and \(count + 2) minutes to obtain \(5 * batch * (count + 2)).")
        } else {
            items[2] = numeric(
                "A radio station called \(10 * group) households. Of these, \(radios) listened to the station that morning. What percentage of the households called listened that morning?",
                10 * share, [-10, 5, 10],
                "The fraction is \(radios)/\(10 * group). Multiply by 100 to get \(10 * share)%.")
            items[4] = numeric(
                "A bakery packs \(batch) rolls in each box. How many rolls are in \(count) full boxes?",
                batch * count, [-batch, batch, 2 * batch],
                "Multiply the number of rolls per box by the number of boxes. This gives \(batch * count) rolls.")
        }

        let radius = 4 + 4 * draw(6), eighths = 1 + 2 * draw(4)
        let a = 4 + draw(7), b = a + 1 + draw(6)
        let scale = 2 + draw(4)
        if advanced {
            items[6] = numeric(
                "A sector of a circle of radius \(radius) has area \(eighths * radius * radius / 8)π. What is the measure in degrees of the sector’s central angle?",
                45 * eighths, [],
                "The sector covers \(eighths * radius * radius / 8)/\(radius * radius) of the disk, or \(eighths)/8. Multiply by 360° to get \(45 * eighths)°.")
            items[8] = numeric(
                "The solutions of x² + kx − \(a * b) = 0 differ by \(a + b). If k is positive, what is k?",
                b - a, [a, 2 * a, -2 * (b - a)],
                "The product is negative. The roots \(a) and −\(b) have the required product and difference. Since the sum equals −k, the larger root in absolute value must be negative. Thus k = \(b - a).")
            items[9] = numeric(
                "Two similar triangles have areas \(a * a) and \(b * b) square centimeters. The smaller has a side of length \(scale * a) cm. What is the corresponding length in centimeters in the larger triangle?",
                scale * b, [a - b, b, -b],
                "The ratio of lengths is the square root of the ratio of areas, or \(b)/\(a). Multiply \(scale * a) by that ratio to get \(scale * b).")
        } else {
            items[6] = numeric(
                "A sector of a circle of radius \(radius) has central angle 180°. Its area is kπ. What is k?",
                radius * radius / 2, [],
                "A semicircle has half the area of its disk. Divide \(radius)² by 2 to get \(radius * radius / 2).")
            items[8] = numeric(
                "What is the greater solution of (x − \(a))(x + \(b)) = 0?",
                a, [-2 * a, b - a, -(a + b)],
                "One factor must be zero. The roots are \(a) and −\(b), so the greater is \(a).")
            items[9] = numeric(
                "A triangle has perimeter \(a * b) centimeters. Each side is multiplied by \(scale). What is the new perimeter in centimeters?",
                a * b * scale, [a * b, -a * b, a * b * scale * (scale - 1)],
                "Each term in the sum of the three sides is multiplied by \(scale), so the perimeter is \(a * b * scale).")
        }

        let power = 2 + draw(8), shift = 2 + draw(5)
        let h = 3 + draw(11), gain = 5 + draw(16)
        let speed = 2 + draw(7), minutes = 4 + draw(8)
        if advanced {
            items[11] = numeric(
                "If 4 raised to the power (x + \(shift)) is equal to 8 raised to the power (x − \(power)), what is x?",
                2 * shift + 3 * power, [],
                "The powers of 2 must agree. From 2x + \(2 * shift) = 3x − \(3 * power), x = \(2 * shift + 3 * power).")
            items[12] = numeric(
                "For real x the maximum value of f(x) = −2x² + \(4 * h)x + c is \(2 * h * h + gain). What is c?",
                gain, [h * h, 2 * h * h, -2 * h * h],
                "Completing the square gives −2(x − \(h))² + \(2 * h * h) + c. The squared term vanishes at the maximum, so c = \(gain).")
            items[17] = numeric(
                "A train travels \(speed * minutes) kilometers in \(minutes) minutes and then covers the same distance in \(2 * minutes) minutes. What is its average speed for the entire trip in kilometers per hour?",
                40 * speed, [5 * speed, 20 * speed, -10 * speed],
                "The total distance is \(2 * speed * minutes) km in \(3 * minutes) minutes. Multiply distance divided by time by 60 to get \(40 * speed) km/h.")
        } else {
            items[11] = numeric(
                "If 4 raised to the power x equals 2 raised to the power \(2 * power), what is x?",
                power, [],
                "Since 4 is 2², equate exponents to get 2x = \(2 * power), so x = \(power).")
            items[12] = numeric(
                "For real x what is the maximum value of f(x) = −2(x − \(h))² + \(h + gain)?",
                h + gain, [-gain, -2 * (h + gain), 2],
                "The squared expression is at least zero. Setting x equal to \(h) leaves the greatest possible value, \(h + gain).")
            items[17] = numeric(
                "A train moves at a constant speed of \(speed * 60) kilometers per hour. How far, in kilometers, does it travel in \(minutes) minutes?",
                speed * minutes, [-speed, speed, 2 * speed],
                "Divide the hourly speed by 60 to get \(speed) kilometers per minute. In \(minutes) minutes the train covers \(speed * minutes) kilometers.")
        }

        let vertex = 4 + draw(6), intercept = 3 + draw(7)
        let leg = 2 + draw(9)
        if advanced {
            items[19] = numeric(
                "The graphs of y = x² − \(2 * vertex - 2)x + \(vertex * vertex + intercept) and y = 2x + c have exactly one point in common. What is c?",
                intercept, [vertex * vertex, -vertex * vertex, 2 * vertex - 1],
                "Equating the expressions gives (x − \(vertex))² = c − \(intercept). Exactly one solution requires c = \(intercept).")
            items[20] = numeric(
                "A right triangle has perimeter \(12 * leg) and hypotenuse \(5 * leg). What is its area?",
                6 * leg * leg, [],
                "For legs a and b, a + b = \(7 * leg) and a² + b² = \(25 * leg * leg). Subtract a² + b² from (a + b)² to obtain 2ab. The area ab/2 is \(6 * leg * leg).")
        } else {
            items[19] = numeric(
                "The graph of y = (x − \(vertex))² + \(vertex + intercept) has a minimum at (p, q). What is p?",
                vertex, [-2 * vertex, intercept, -vertex],
                "The square is zero at x = \(vertex), and positive elsewhere. The x-coordinate of the vertex is \(vertex).")
            items[20] = numeric(
                "The two perpendicular sides of a right triangle have lengths \(3 * leg) and \(4 * leg). What is the area of this triangle?",
                6 * leg * leg, [],
                "Multiply the lengths of the perpendicular sides and divide by two to get \(6 * leg * leg).")
        }
    }

    private mutating func routeReading(_ items: inout [AdmissionsItem], advanced: Bool) {
        let count = 12 + draw(18)
        if advanced {
            items[0] = choice(
                "Most surveys of the composer’s career treat her early songs as little more than exercises. The resemblance of their rhythms to those of her celebrated late quartets, however, makes it difficult to _____ the songs as works of little consequence. Which choice most precisely completes the text?",
                "dismiss", ["reproduce", "extol", "emulate"],
                "The songs anticipate the quartets, which gives them significance. To dismiss the songs is to treat them as unimportant.")
            items[1] = choice(
                "The historian had no wish to _____ the village council’s influence. Yet by calling the council’s vote decisive, she gave it credit for a change already under way months before its members met. Which choice most precisely completes the text?",
                "inflate", ["circumscribe", "exercise", "corroborate"],
                "The historian overstates the council’s role by crediting it with an earlier change. To inflate its influence is to exaggerate it.")
            items[5] = choice(
                "“Each morning I struck a neat line through the name of the town we had left. By evening I had written it back in the margin, with the color of a door or the price of an apple beside it.” Which choice best describes the function of the second sentence?",
                "It complicates an apparent act of finality by revealing a desire to preserve details.",
                ["It shows that an earlier entry contained an error about the order of the towns.",
                 "It explains why the narrator has abandoned an interest in recording the journey.",
                 "It identifies the practical difficulty that prevented the narrator from leaving town."],
                "Crossing out a name suggests the visit is over. Restoring it with small details shows a competing impulse to remember.")
            items[6] = choice(
                "Text 1\nAll \(count) jars found in the storeroom bear the same mark. A single potter probably supplied them.\n\nText 2\nClay analysis links the jars to three distant workshops. The mark was cut through the fired surface, a feature consistent with a merchant marking incoming goods.\n\nHow would the author of Text 2 most likely respond to Text 1?",
                "The mark could record a common destination even if the jars had different makers.",
                ["The absence of marks on some jars rules out a common supplier.",
                 "The clay proves that a single potter worked at three different sites.",
                 "The potter had to mark each jar while its clay was still soft."],
                "Different clay sources point to multiple workshops. A mark made after firing could have been applied when a merchant received the jars.")
        } else {
            items[0] = choice(
                "From the path, the nest looked empty. When the bird shifted slightly, its brown feathers became _____ against the green leaves, and the guide could point it out to the group. Which choice most precisely completes the text?",
                "visible", ["fragile", "silent", "distant"],
                "Movement allowed the guide to see the bird against the leaves. Visible means able to be seen.")
            items[1] = choice(
                "The coach wanted to _____ the number of people who could attend the free lessons. She added a second class each week and hired another instructor. Which choice most precisely completes the text?",
                "increase", ["estimate", "reduce", "record"],
                "The extra class and instructor create room for additional learners, increasing the number who can attend.")
            items[5] = choice(
                "“My brother could find the faintest track in the snow. Once, after an hour of steady snowfall, he pointed out the tiny trail a mouse had left beside a fence.” What does the second sentence do?",
                "It gives an example of a skill described in the first sentence.",
                ["It questions the accuracy of the first sentence.",
                 "It explains how the brother learned a skill.",
                 "It describes a change in the narrator’s opinion."],
                "Spotting a small trail after more snow had fallen illustrates the brother’s skill in noticing faint tracks.")
            items[6] = choice(
                "Text 1\nThe new library has \(count) quiet rooms. The local paper praised the design because people can read there without interruptions.\n\nText 2\nMy favorite place in the library is a small room away from the busy entrance. There I can finish a chapter without losing my place.\n\nWhat feature do both texts praise?",
                "Spaces that help readers concentrate",
                ["The number of books available", "The location of the entrance", "The length of the opening hours"],
                "The first text mentions reading without interruptions. The second describes finishing a chapter without losing concentration.")
        }

        let groups = 3 + draw(6), year = 1850 + draw(40)
        if advanced {
            items[8] = choice(
                "A librarian predicted that the branch with the most loans would also have the most loans per open day. In April, North issued \(20 * count) loans in 20 days, South issued \(15 * (count + 1)) in 15 days, and West issued \(18 * (count - 1)) in 18 days. Which finding most directly challenges the prediction?",
                "North issued the most loans, but South averaged more per day than North.",
                ["North issued the most loans, but West averaged more per day than South.",
                 "South averaged the most loans per day and issued the most loans overall.",
                 "West opened for more days than South and averaged the same number of loans per day."],
                "The daily rates were \(count), \(count + 1), and \(count - 1) for North, South, and West. The highest total and the highest rate belong to different branches.")
            items[9] = choice(
                "A landscape signed in \(year) appears to show a bridge completed in \(year + 6). Several scholars have therefore questioned the signature’s date. An art historian proposes that the painting was signed in \(year) but that a later owner had the bridge added. Which finding would most strongly support the historian’s proposal?",
                "A dated photograph from \(year + 2) shows the signed painting with an empty river crossing.",
                ["The artist had access to a design for the bridge several years before construction.",
                 "The paint used for the bridge was commercially available by \(year - 5).",
                 "Another painting by the artist, signed in \(year + 9), depicts the same bridge."],
                "The photograph establishes that the signature was present before the bridge appeared in the painting. Access to an early design would instead support an alternative explanation.")
            items[13] = choice(
                "Farms in a valley grew \(groups) varieties of apple in \(year). A survey a decade later found twice as many varieties, each occupying exactly the same area as every other variety that year. The total area of apple orchards had increased by 50%. Which conclusion follows?",
                "The average area per variety fell by 25%.",
                ["The average area per variety fell by 50%.",
                 "Each original variety lost exactly 25% of its area.",
                 "The average area per variety increased by 50%."],
                "Divide the area factor of 1.5 by the variety factor of 2. The new average is 75% of the earlier one. Individual starting areas are unknown.")
            items[14] = choice(
                "The \(count) surviving copies of a poem omit the same line, although the line appears in a letter from its author. A scholar argues that every surviving copy descends from a single damaged manuscript. Which discovery would most directly weaken this explanation?",
                "The author instructed several printers working from separate complete manuscripts to remove the line.",
                ["Copies in two libraries contain the same unusual spelling in their titles.",
                 "An early inventory lists a manuscript of the poem with a torn page.",
                 "The author quoted the missing line in a second letter."],
                "Separate complete manuscripts and an instruction to omit the line explain the omission without a shared damaged source.")
        } else {
            items[8] = choice(
                "A librarian compared book loans at three branches open for the same number of days in April. North issued \(count * 20) loans, South issued \(count * 20 + 15), and West issued \(count * 20 - 10). Which statement is supported by these data?",
                "South issued 15 more loans than North.",
                ["West issued 10 more loans than North.", "North issued the most loans.", "South and West issued the same number of loans."],
                "Subtract the North total from the South total. The difference is \(count * 20 + 15) − \(count * 20) = 15 loans.")
            items[9] = choice(
                "A museum curator thinks that a painting was already on display in the town hall by \(year). Which piece of evidence would most directly support that claim?",
                "A newspaper review from \(year) describes the painting hanging in the town hall.",
                ["The painter lived near the town hall in \(year).",
                 "The town hall opened to the public in \(year - 5).",
                 "An undated sketch shows the outside of the town hall."],
                "Only the dated review places this particular painting in the town hall by the specified year.")
            items[13] = choice(
                "In spring, volunteers counted \(groups * 10) apple trees in an orchard. By autumn the count had risen to \(groups * 10 + 12). Every tree counted in spring was still there in autumn. What can be concluded from this information?",
                "There were 12 more trees in autumn than in spring.",
                ["Every tree produced apples in autumn.", "The number of trees doubled.", "The trees were planted on the same day."],
                "Subtract the spring count from the autumn count. The difference is 12. The counts give no information about fruit production or planting dates.")
            items[14] = choice(
                "On each trip, the photographer stayed by the lake until the last visitors had gone. She wanted a picture of the pier with no people in the frame. Why did the photographer wait?",
                "She wanted to show the pier without visitors.",
                ["She was waiting for a boat.", "She planned to photograph a crowd.", "She needed to speak with a visitor."],
                "The stated aim of an empty pier explains why she waited for the visitors to leave.")
        }

        let standard = "Which choice completes the text so that it conforms to the conventions of Standard English?"
        if advanced {
            items[15] = choice(
                "Among the \(count) objects that the divers recovered from the wreck _____ a copper bowl bearing the initials of the ship’s cook. \(standard)",
                "was", ["were", "have been", "being"],
                "The subject follows the verb. It is the singular noun phrase “a copper bowl,” so the past-tense verb is “was.”")
            items[18] = choice(
                "Having examined the fibers under a microscope, _____ the fabric had been woven from two kinds of thread. \(standard)",
                "the conservators concluded that",
                ["it was concluded by the conservators that", "the conclusion reached by the conservators was that",
                 "the analysis led the conservators to conclude that"],
                "The subject immediately following the opening modifier must name those who examined the fibers. That subject is “the conservators.”")
            items[19] = choice(
                "The north wall of the theater, the only part of the building to survive the fire of \(year) _____ still bears traces of its original blue paint. \(standard)",
                "intact,", ["intact", "intact and", "intact."],
                "The phrase beginning with “the only part” adds optional information about the north wall. A second comma closes that phrase before “still bears.”")
            items[21] = choice(
                "Although the samples came from different parts of the _____ their mineral compositions were nearly identical. \(standard)",
                "island,", ["island", "island, and", "island."],
                "The opening dependent clause begins with “Although.” It takes a comma before the main clause, which starts with “their mineral compositions.”")
            items[23] = choice(
                "One might expect a detailed map of a city’s transit lines to make planning a trip easier. The city’s designers found that travelers chose routes more quickly when minor streets were omitted. _____ removing information had made the map more useful. Which transition most logically completes the text?",
                "In other words,", ["By contrast,", "In the meantime,", "For instance,"],
                "The final sentence restates the finding about quicker route choices in broader terms. It neither contrasts with that finding nor gives a specific instance of it.")
            items[25] = choice(
                "A student has these notes.\n• \(year) edition of the atlas, \(count) maps, all coastal.\n• \(year + 4) edition, \(count + groups) maps, including \(groups) inland maps.\n• Both editions were printed in Leeds.\n\nWhich choice most effectively emphasizes a change in geographic coverage while identifying a feature that remained the same?",
                "The atlas expanded beyond coastal regions in \(year + 4), though it continued to be printed in Leeds.",
                ["The \(year + 4) edition included \(groups) inland maps among its \(count + groups) maps.",
                 "Both editions of the atlas were printed in Leeds and included maps of the coast.",
                 "Between \(year) and \(year + 4), the atlas gained \(groups) maps while keeping the same place of publication."],
                "The correct choice names the new inland coverage and the unchanged printing location. A change in the number of maps alone does not establish a change in geographic coverage.")
        } else {
            items[15] = choice(
                "The \(count) letters in the museum’s collection _____ written by the same person in \(year). \(standard)",
                "were", ["was", "is", "being"],
                "The plural subject “letters” requires a plural verb. “Were written” describes an event in the past.")
            items[18] = choice(
                "To see the entire valley, _____ to the top of the hill. \(standard)",
                "the hikers climbed", ["the path led", "a steep slope rose", "a stone wall extended"],
                "The opening phrase gives the purpose of the climb. Only the hikers could have intended to see the valley.")
            items[19] = choice(
                "The local museum opens at nine every _____ it closes at five. \(standard)",
                "morning, and", ["morning,", "morning", "morning and,"],
                "The two clauses can each stand alone. A comma followed by “and” joins them correctly.")
            items[21] = choice(
                "When the final bell _____ the actors returned to the stage. \(standard)",
                "rang,", ["rang.", "rang, and", "ringing,"],
                "A comma separates the introductory clause “When the final bell rang” from the main clause about the actors.")
            items[23] = choice(
                "A heavy storm covered the mountain trail in deep snow. _____ the park closed the trail until the snow could be cleared. Which transition most logically completes the text?",
                "As a result,", ["In contrast,", "For example,", "Similarly,"],
                "The deep snow caused the closure. “As a result” connects a cause with its consequence.")
            items[25] = choice(
                "A student has these notes.\n• A local atlas was printed in \(year).\n• It contained \(count) maps.\n• It was printed in Leeds.\n\nWhich choice most effectively tells the reader both when and where the atlas was printed?",
                "The atlas was printed in Leeds in \(year).",
                ["The atlas contained \(count) maps.", "The \(year) atlas included \(count) maps.", "The atlas printed in Leeds contained \(count) maps."],
                "The requested details are the year, \(year), and the place, Leeds. Only one choice gives both.")
        }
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
        case .biology: 7
        case .chemistry: 8
        case .physics: 9
        case .mathematics2: 10
        }
    }
}
