// Original non-calculator problems aligned to the UAT-UK Mathematics 1
// specification, M1 to M7. Other modules use independent form seeds.
extension AdmissionsVariants {
    mutating func esatMathematics() -> [AdmissionsItem] {
        var items: [AdmissionsItem] = []
        let near = [-3, -2, -1, 1, 2, 3]
        let wide = [-4, -2, -1, 1, 2, 4]
        // M1 to M3. Units, number, ratio and proportion.
        let speed = 5 + draw(11), distance = speed * (3 + draw(8))
        items.append(numeric(
            "A van travels \(distance) km at \(3 * speed) km/h and returns along the same route at \(6 * speed) km/h. Ignoring stops, what is its mean speed for the round trip in km/h?",
            4 * speed, [-speed, -2, 2, speed, 2 * speed],
            "For equal distances the slower leg takes twice as long. Weighting the two speeds in the ratio 2 to 1 gives \(4 * speed) km/h."))
        let side = 2 + draw(4), density = 3 + draw(6)
        items.append(numeric(
            "A solid metal cube has edge \(side * 10) mm and mass \(density * side * side * side) g. A second solid cube of the same metal has twice that edge length. What is its density in kg/m³?",
            density * 1000, [-1000, -density * 900, density * 1000, 1000, density * 7000],
            "The original volume is \(side * side * side) cm³. Density is unchanged by size and each g/cm³ corresponds to 1000 kg/m³. The density is \(1000 * density) kg/m³."))
        let factor = 4 + draw(10)
        items.append(numeric(
            "Two wheels complete a revolution in \(4 * factor) s and \(9 * factor) s. Each has a mark initially at the top. After how many seconds will both marks next be at the top together?",
            36 * factor, [-32, -27, -23, -18, 36].map { $0 * factor },
            "The first coincidence is at the least common multiple. Removing the shared factor \(factor) leaves 4 and 9, which are coprime. The wait is \(36 * factor) s."))
        let power = 4 + draw(8), shift = 2 + draw(6)
        let powers = ["⁰", "¹", "²", "³", "⁴", "⁵", "⁶", "⁷", "⁸", "⁹", "¹⁰", "¹¹"]
        items.append(numeric(
            "The number (6 × 10\(powers[power]))² ÷ (9 × 10\(powers[shift])) is written as 4 × 10ⁿ. What is n?",
            2 * power - shift, near,
            "The numerical coefficient is 36 ÷ 9 = 4. Squaring doubles the first exponent and division subtracts the second, giving n = \(2 * power - shift)."))
        let price = 3 + draw(13)
        items.append(numeric(
            "A retailer raises a price by 20% and then discounts the new price by 25%. The final price is £\(18 * price). What was the original price in pounds?",
            20 * price, [-5, -2, -1, 1, 2, 4].map { $0 * price },
            "The multipliers give (6/5)(3/4) = 9/10. Multiply the final price by 10/9 to recover £\(20 * price)."))
        let part = 3 + draw(14)
        items.append(numeric(
            "A tank holds \(5 * part) litres of a mixture containing 40% dye by volume. How many litres of a 10% dye mixture must be added to make the concentration 25%? Assume volumes add.",
            5 * part, [-3, -2, -1, 1, 2, 5].map { $0 * part },
            "The two concentrations are equally far from 25%, so the two volumes must be equal. Add \(5 * part) litres."))
        let units = 4 + draw(10), radius = 2 + draw(6)
        items.append(numeric(
            "A reading R varies inversely as the square of a distance d. It is \(9 * units) at d = \(2 * radius). What is R at d = \(3 * radius)?",
            4 * units, [-3, -2, -1, 1, 2, 5].map { $0 * units },
            "Distance is multiplied by 3/2, so the reading is multiplied by (2/3)². This gives \(4 * units)."))

        // M4. Algebra, graphs and sequences.
        let x = 5 + draw(10), y = 2 + draw(7)
        items.append(numeric(
            "If 2x + 3y = \(2 * x + 3 * y) and 3x + 2y = \(3 * x + 2 * y), find x² − y².",
            x * x - y * y, [-x - y, -5, -1, 1, 5, x + y],
            "Adding gives 5(x + y) = \(5 * (x + y)). Subtracting the first equation from the second gives x − y = \(x - y). Multiply the sum by the difference to obtain \(x * x - y * y)."))
        let a = 2 + draw(5), b = a + 1 + draw(5)
        items.append(numeric(
            "Two roots p and q satisfy x² − \(a + b)x + \(a * b) = 0. What is p² + q²?",
            a * a + b * b, [-2, -1, 1, 2, 3].map { $0 * a * b },
            "The quadratic factors as (x − \(a))(x − \(b)). Squaring and adding the two roots gives \(a * a + b * b)."))
        let d = 3 + draw(8), m = 2 + draw(6)
        items.append(numeric(
            "A positive number t satisfies (t + \(d)) / (t − \(d)) = \(m + 2)/\(m). Find t.",
            d * (m + 1), [-2, -1, 1, 2, 3].map { $0 * d },
            "Cross-multiplication gives \(m)t + \(m * d) = \(m + 2)t − \((m + 2) * d). Thus 2t = \(2 * d * (m + 1)), so t = \(d * (m + 1))."))
        let gradient = 2 + draw(6), ordinate = 6 + draw(10)
        items.append(numeric(
            "The line through (\(3 * gradient), \(ordinate)) perpendicular to y = \(gradient)x − 1 crosses the y-axis at (0, c). What is c?",
            ordinate + 3, [-6, -3, -1, 1, 3, 6],
            "The perpendicular gradient is −1/\(gradient). Moving left \(3 * gradient) units raises y by 3, giving c = \(ordinate + 3)."))
        let centre = 3 + draw(10), bound = 3 + draw(7)
        items.append(numeric(
            "How many integers x satisfy x² − \(2 * centre)x + \(centre * centre) < \(bound * bound)?",
            2 * bound - 1, wide,
            "The left side is (x − \(centre))². The integers strictly between \(centre - bound) and \(centre + bound) number \(2 * bound - 1)."))
        let first = 2 + draw(7), multiplier = 2 + draw(5), target = 7 + draw(7)
        let term = first + target * (target - 1) * multiplier / 2
        items.append(numeric(
            "A sequence starts \(first), \(first + multiplier), \(first + 3 * multiplier), \(first + 6 * multiplier). Its second differences remain constant. What is the term at position \(target)?",
            term, [-target, -2, -1, 1, 2, target].map { $0 * multiplier },
            "The successive increases are \(multiplier) times 1, 2, 3 and so on. The sum of the first \(target - 1) increases is \(term - first). Adding \(first) gives \(term)."))
        let initial = 4 + draw(14), increment = 2 + draw(7)
        items.append(numeric(
            "For f(x) = 2x + \(increment), a number u satisfies f(f(u)) = \(4 * initial + 3 * increment). What is u?",
            initial, near,
            "Applying f twice gives 4u + \(3 * increment). Subtract \(3 * increment) and divide by 4, giving u = \(initial)."))
        let edge = 4 + draw(12)
        items.append(numeric(
            "A rectangle has perimeter \(4 * edge + 4) cm and area \(edge * (edge + 2)) cm². What is the square of its diagonal length in cm²?",
            edge * edge + (edge + 2) * (edge + 2), [-8, -4, -2, 2, 4, 8],
            "If the sides are p and q, then p + q = \(2 * edge + 2). By Pythagoras, the square is (p + q)² − 2pq = \(edge * edge + (edge + 2) * (edge + 2))."))

        // M5. Geometry and measures.
        let scale = 2 + draw(9)
        items.append(numeric(
            "A point P is \(5 * scale) cm from the centre of a circle of radius \(3 * scale) cm. Tangents from P touch the circle at S and T. What is PS + PT in cm?",
            8 * scale, [-4, -3, -2, 1, 2, 4].map { $0 * scale },
            "Each radius meets its tangent at 90°. Pythagoras gives each tangent length \(4 * scale) cm, so their sum is \(8 * scale) cm."))
        let sector = 3 + draw(8)
        items.append(numeric(
            "A circular sector of radius \(3 * sector) cm and angle 120° is rolled into a cone. Its arc forms the entire circumference of the base without overlap. What is the base radius in cm?",
            sector, [-2, -1, 1, 2, sector, 2 * sector],
            "The arc is one third of the original circumference. The radius is therefore one third of \(3 * sector) cm, or \(sector) cm."))
        let sides = [8, 9, 10, 12, 15, 18, 20, 24][draw(8)]
        items.append(numeric(
            "Each interior angle of a regular polygon is \(180 - 360 / sides)°. How many diagonals can be drawn from one vertex?",
            sides - 3, wide,
            "Each turn is \(360 / sides)°, giving \(sides) sides. Remove the chosen vertex and its two neighbours to leave \(sides - 3) possible endpoints."))
        let u = 2 + draw(9), v = 2 + draw(9)
        items.append(numeric(
            "A is at (\(u), \(v)) and B is at (\(u + 6), \(v + 3)). Point C lies on AB with AC to CB in the ratio 2 to 1. What is the sum of the coordinates of C?",
            u + v + 6, [-6, -4, -3, -1, 1, 3],
            "The displacement from A to B is (6, 3). Two thirds of this is (4, 2), so C = (\(u + 4), \(v + 2)). The sum is \(u + v + 6)."))
        let volume = 2 + draw(8)
        items.append(numeric(
            "Two similar solids have surface areas in the ratio 4 to 9. The smaller has volume \(8 * volume) cm³. What is the difference of the volumes in cm³?",
            19 * volume, [-11, -9, -1, 1, 8, 16].map { $0 * volume },
            "The linear ratio is 2 to 3, so the volumes are in the ratio 8 to 27. Subtracting leaves \(19 * volume) cm³."))
        let base = 5 + draw(11), height = 4 + draw(7)
        items.append(numeric(
            "In a trapezium the parallel sides have lengths \(base) cm and \(base + 8) cm. A line halfway between them and parallel to both cuts off a smaller trapezium adjacent to the shorter side. The original height is \(2 * height) cm. What is the area of the smaller trapezium in cm²?",
            (base + 2) * height, [-2, -1, 1, 2, 4].map { $0 * height },
            "The middle segment has length \(base + 4) cm. Average this and \(base) cm, then multiply by the half-height \(height) cm to get \((base + 2) * height) cm²."))
        let leg = 2 + draw(10)
        items.append(numeric(
            "An acute angle θ of a right triangle satisfies tan θ = 3/4. The perimeter is \(12 * leg) cm. What is the area of the triangle in cm²?",
            6 * leg * leg, [-3, -2, -1, 1, 4, 6].map { $0 * leg * leg },
            "The side lengths are in the ratio 3 to 4 to 5, giving legs \(3 * leg) cm and \(4 * leg) cm. Half their product is \(6 * leg * leg) cm²."))

        // M6 to M7. Statistics and probability.
        let mean = 7 + draw(15), difference = 1 + draw(5), count = 3 + draw(7)
        items.append(numeric(
            "A group of \(2 * count) readings has mean \(mean - difference). A second group of \(count) readings brings the overall mean to \(mean). What is the mean of the second group?",
            mean + 2 * difference, [-3, -2, -1, 1, 2, 3].map { $0 * difference },
            "The first group falls \(2 * count * difference) below its share of the total. The second must exceed \(mean) by \(2 * difference) per reading, giving \(mean + 2 * difference)."))
        let median = 7 + draw(14), gap = 2 + draw(5)
        items.append(numeric(
            "Five distinct integers are in increasing order. Their median is \(median), their range is \(gap + 5), and their smallest value is \(median - gap). What is the largest possible sum of all five integers?",
            5 * median + 8 - gap, near,
            "The maximum is \(median + 5). Choose \(median - 1) and \(median + 4) as the second and fourth terms. Adding all five gives \(5 * median + 8 - gap)."))
        let red = 3 + draw(6), blue = 3 + draw(6), total = red + blue
        items.append(numeric(
            "A bag contains \(red) red and \(blue) blue counters. Two counters are selected uniformly without replacement. The probability of different colours is k/\(total * (total - 1)). What is k?",
            2 * red * blue, [-red, -2, -1, 1, 2, red],
            "There are \(total * (total - 1)) ordered pairs. Each colour order contributes \(red * blue) favourable pairs, so k = \(2 * red * blue)."))
        let both = 3 + draw(6), onlyA = 5 + draw(9), onlyB = 4 + draw(7)
        items.append(numeric(
            "In a class of \(both + onlyA + onlyB + 3), \(both + onlyA) study art, \(both + onlyB) study music and 3 study neither. A pupil is chosen uniformly from those who study art. The probability they study music is k/\(both + onlyA). Find k.",
            both, [-2, -1, 1, 2, 3, 4],
            "Count the \(both + onlyA + onlyB) pupils taking at least one subject. The sum of the subject counts exceeds this by \(both), the number in both groups. Thus k = \(both)."))
        let faces = 5 + draw(5)
        let triples = faces * faces * faces
        let otherFaces = faces - 1
        let noOnes = otherFaces * otherFaces * otherFaces
        let favourable = triples - noOnes
        items.append(numeric(
            "A fair spinner numbered 1 to \(faces) is spun independently three times. The probability of at least one 1 is k/\(triples). Find k.",
            favourable, [-faces, -2, -1, 1, 2, faces],
            "There are \(triples) possible triples. Of these, \(noOnes) contain no 1. Subtraction gives k = \(favourable)."))
        return items
    }
}

// Timed ESAT practice. Each module has its own seed and may also be taken alone.
extension AdmissionsVariants {
    mutating func esat(_ section: AdmissionsSection) -> [AdmissionsItem] {
        switch section {
        case .mathematics1: esatMathematics()
        case .mathematics2: furtherMaths()
        case .biology: biology()
        case .chemistry: chemistry()
        case .physics: physics()
        default: []
        }
    }

    private mutating func problem(_ stem: String, _ key: Int, _ working: String,
                                  step: Int = 1, mistakes: [Int] = []) -> AdmissionsItem {
        // Keep the draw count fixed so new distractors never reseed later questions.
        let lower = draw(1 + min(5, max(0, key / step)))
        let neighbours = (-lower...(5 - lower)).map { key + $0 * step }
        var distractors: [Int] = []
        for value in mistakes + neighbours where value != key && !distractors.contains(value) {
            distractors.append(value)
            if distractors.count == 5 { break }
        }
        return choice(stem, String(key), distractors.map(String.init), working + " This gives \(key).")
    }
}

extension AdmissionsVariants {
    private mutating func furtherMaths() -> [AdmissionsItem] {
        var items: [AdmissionsItem] = []

        // MM1. Algebra and functions
        let a = 3 + draw(6), b = 2 + draw(5)
        items.append(problem("The equation x² − \(2*a)x + k = 0 has exactly one real root. What is k?",
            a*a, "Completing the square gives (x − \(a))² + k − \(a*a). The constant must vanish."))
        items.append(problem("If f(x) = \(b)x + \(a), what is f(f(2))?",
            b*(2*b+a)+a, "First find f(2) = \(2*b+a), then multiply by \(b) and add \(a).", step: b))
        items.append(problem("The expression √\(3*a*a) + √\(3*b*b) is equal to n√3. Find n.",
            a+b, "Extract the two perfect square factors to obtain \(a)√3 and \(b)√3."))
        items.append(problem("How many integers satisfy (x + \(a))(x − \(b)) < 0?",
            a+b-1, "The product is negative strictly between −\(a) and \(b). Exclude both endpoints."))
        let r = a + b
        items.append(problem("A polynomial P(x) = x³ − \(b)x + \(r) is divided by x − 2. Find the remainder.",
            8-2*b+r, "By the remainder theorem, evaluate P(2) = 8 − \(2*b) + \(r)."))
        items.append(problem("Two real numbers have sum \(r) and product \(a*b). Find the sum of their squares.",
            a*a+b*b, "Square the sum and subtract twice the product.", step: 2))

        // MM2. Sequences and series
        let d = 2 + draw(5), t = 2 + draw(5)
        items.append(problem("The fifth term of an arithmetic sequence is \(t+4*d) and the eighth is \(t+7*d). Find its tenth term.",
            t+9*d, "Divide the difference by three to find a step of \(d). Add two steps to the eighth term.", step: d, mistakes: [t+7*d, t+10*d, t+13*d]))
        items.append(problem("The sum of the first five terms of an arithmetic sequence is \(5*(t+2*d)). Its first term is \(t). Find the common difference.",
            d, "The third term is the mean, \(t+2*d). The increase from the first term represents two steps."))
        items.append(problem("A geometric sequence begins \(t), \(2*t), \(4*t). Find the sum of its first six terms.",
            63*t, "Multiply \(t) by 1 + 2 + 4 + 8 + 16 + 32.", step: t, mistakes: [31*t, 32*t, 64*t, 127*t]))
        items.append(problem("What is the coefficient of x² in (1 + \(d)x)⁴?",
            6*d*d, "Choose the x term from two of four brackets. Each of the six selections contributes \(d*d).", step: d*d, mistakes: [d*d, 4*d*d, 6*d, 12*d*d]))
        items.append(problem("A sequence starts with u₁ = \(t) and satisfies uₙ₊₁ = 2uₙ + \(d). What is u₄?",
            8*t+7*d, "Applying the recurrence three times gives 8u₁ + 7 × \(d).", step: d))

        // MM3 and MM4. Coordinate geometry and trigonometry
        let p = 2 + draw(7), k = 3 + draw(5)
        items.append(problem("A line through (2, \(p)) is perpendicular to a line of gradient −1/\(k). Find its y-coordinate at x = 5.",
            p+3*k, "The perpendicular gradient is \(k). A horizontal change of three adds \(3*k).", step: k))
        items.append(problem("A circle has centre (\(p), \(k)) and passes through (\(p+3), \(k+4)). Find the square of its radius.",
            25, "Use the horizontal and vertical displacements in Pythagoras’ theorem.", mistakes: [5, 7, 12, 49]))
        items.append(problem("The point (\(p), \(k)) bisects a segment from (−2, 1) to (x, y). Find x + y.",
            2*p+2*k+1, "Doubling each midpoint coordinate and subtracting the known endpoint gives (\(2*p+2), \(2*k-1))."))
        items.append(problem("Two sides of lengths \(2*p) and \(2*k) include an angle of 30°. Find the area of the triangle.",
            p*k, "Use half the product of the sides times sin 30°, which is one half.", step: p, mistakes: [2*p*k, 4*p*k, p+k]))
        items.append(problem("Two sides of a triangle have lengths \(p) and \(k) with included angle 60°. Find the square of the third side.",
            p*p+k*k-p*k, "Use the cosine rule with cos 60° equal to one half."))
        items.append(problem("For 0° ≤ θ < 360°, how many solutions are there to sin(\(k)θ) = 1/2?",
            2*k, "In each of the \(k) cycles there are two solutions."))

        // MM5 to MM8. Logarithms, calculus and graphs
        let m = 2 + draw(5), n = 2 + draw(6)
        items.append(problem("If 2ˣ × 4ᵐ = 8ⁿ, where m = \(m) and n = \(m+n), find x.",
            m+3*n, "Equate powers of 2. Subtract \(2*m) from \(3*(m+n))."))
        items.append(problem("If log₂ x = \(m) and log₂ y = \(n), find log₂(x²y).",
            2*m+n, "Apply the product rule and bring down the power of two.", mistakes: [m+n, m+2*n, 2*(m+n)]))
        items.append(problem("Find the gradient of y = x³ − \(m)x at x = \(n).",
            3*n*n-m, "Differentiate to get 3x² − \(m), then substitute \(n).", step: 2))
        items.append(problem("The curve y = x² − \(2*m)x + \(n) has a stationary point. Find its x-coordinate.",
            m, "The derivative is 2x − \(2*m). Set it to zero."))
        items.append(problem("The tangent to y = \(m)x² + c at x = 2 passes through (0, \(n)). Find c.",
            n+4*m, "The tangent has slope \(4*m) and meets the curve at (2, \(4*m) + c). Compare intercepts.", step: m))
        items.append(problem("If f′(x) = \(2*m)x + \(n) and f(0) = 3, find f(2).",
            4*m+2*n+3, "Integrate to obtain \(m)x² + \(n)x + 3 and evaluate at 2.", step: 2))
        items.append(problem("Find the area under y = \(3*m)x² between x = 1 and x = 2.",
            7*m, "Evaluate \(m)x³ at the upper and lower bounds and subtract.", step: m, mistakes: [6*m, 8*m, 9*m, 21*m]))
        items.append(problem("The integral of \(2*m)x from 0 to a positive b is \(m*n*n). Find b.",
            n, "The integral is \(m)b². Divide by \(m) and take the positive square root."))
        items.append(problem("The function f has a unique minimum at (\(n), \(m)). At what x-coordinate does y = f(x − \(m)) + 4 reach its minimum?",
            m+n, "The argument x − \(m) must equal \(n). The vertical shift does not change x."))
        items.append(problem("How many distinct real roots does (x² − \(m*m))(x − \(m))(x² + \(n)) = 0 have?",
            2, "The last factor is positive. The root \(m) occurs twice but counts once, alongside −\(m)."))
        return items
    }
}

extension AdmissionsVariants {
    private mutating func physics() -> [AdmissionsItem] {
        var items: [AdmissionsItem] = []

        // P1 and P2. Circuits and fields
        let i = 2 + draw(4), r = 3 + draw(5), t = 2 + draw(5)
        items.append(problem("A current of \(i) A passes through a resistor for \(t) minutes. How much charge passes in coulombs?",
            60*i*t, "Convert the time to \(60*t) seconds and use charge = current × time.", step: 60, mistakes: [i*t, 60*t, 60*i, 60*(i+t)]))
        items.append(problem("Two resistors of \(r) Ω and \(2*r) Ω in series draw \(i) A. What is the supply voltage in volts?",
            3*r*i, "The series resistance is \(3*r) Ω. Multiply this by the current.", step: r, mistakes: [r*i, 2*r*i, 3*r]))
        items.append(problem("Two identical \(2*r) Ω resistors are connected in parallel. The supply voltage is \(r*i) V. What total current in amperes does the supply deliver?",
            i, "The equivalent resistance is half the resistance of one branch, so divide the voltage by \(r) Ω."))
        items.append(problem("A lamp takes \(i) A at \(2*r) V. How much electrical energy, in joules, does it use in \(t) s?",
            2*r*i*t, "The power is \(2*r*i) W. Multiply by the time in seconds.", step: 2*r, mistakes: [2*r*i, 2*r*t, i*t, 2*r*i*t*60]))
        items.append(problem("A fixed resistor is connected across a supply. If the voltage is multiplied by \(t) while resistance is unchanged, by what factor does its power increase?",
            t*t, "Both current and voltage rise by the same factor. Power is their product.", mistakes: [1, t, 2*t, t*t*t]))
        items.append(choice("A wire carrying a current lies perpendicular to a magnetic field. What happens to the force when both the field and the current are reversed?",
            "It stays the same", ["It reverses", "It doubles", "It becomes zero", "It halves"],
            "Each reversal reverses the force. Two reversals restore its original direction and magnitude."))
        items.append(choice("A magnet is stationary inside a coil. Which change produces a sustained alternating voltage across the coil?",
            "Rotate the coil so its flux varies periodically", ["Use a stronger stationary magnet", "Add more stationary turns", "Leave both fixed for longer", "Connect a larger resistance"],
            "An alternating voltage requires a repeated change in magnetic flux with alternating sign of the rate of change."))

        // P3. Motion, forces and energy
        let m = 2 + draw(5), a = 2 + draw(5), v = 4 + draw(6)
        items.append(problem("A trolley accelerates uniformly from \(v) m/s to \(v+3*a) m/s over 3 s. How far, in metres, does it travel during the first 2 s?",
            2*v+2*a, "Its acceleration is \(a) m/s². Its mean speed over the first two seconds is \(v+a) m/s.", step: 2))
        items.append(problem("A \(m) kg box is pulled by a horizontal force of \(m*a+4) N against friction of 4 N. Find its acceleration in m/s².",
            a, "Subtract friction to obtain the resultant force, then divide by \(m) kg."))
        items.append(problem("A trolley of mass \(m) kg moving at \(3*v) m/s couples to a stationary trolley of mass \(2*m) kg. Neglect external forces. Find their final speed in m/s.",
            v, "The initial momentum is \(3*v*m) kg m/s. Divide by the combined mass, \(3*m) kg."))
        items.append(problem("A cyclist and bicycle have a total mass of \(10*m) kg. Their speed rises from 2 m/s to 4 m/s. Find the increase in kinetic energy in joules.",
            60*m, "Multiply half the mass by the difference in squared speeds, 16 − 4.", step: 10, mistakes: [10*m, 20*m, 80*m, 120*m]))
        items.append(problem("A \(m) kg mass is lifted \(a) m in 5 s at constant speed. Take g as 10 N/kg. What is the useful power in watts?",
            2*m*a, "The gain in gravitational potential energy is \(10*m*a) J. Divide by five seconds.", step: 2, mistakes: [10*m*a, m*a, 5*m*a]))
        items.append(problem("A horizontal beam pivots at its centre of mass. A force of \(3*v) N acts downwards 20 cm to the left of the pivot. What downward force in newtons applied 30 cm to the right will balance the beam?",
            2*v, "Equate the moments about the pivot. The right force is two thirds of the left force.", step: 2))
        items.append(problem("A spring extends by \(a) cm under \(a*m) N. Within the proportional region, how far in centimetres will it extend under \(m*(a+2)) N?",
            a+2, "The spring requires \(m) N per centimetre. Divide the new force by this value."))

        // P4 and P5. Thermal physics and matter
        let h = 2 + draw(6), q = 3 + draw(5)
        items.append(problem("A block of mass \(h) kg has specific heat capacity 500 J/(kg °C). It absorbs \(h*q) kJ with no change of state. Find its temperature rise in °C.",
            2*q, "Convert kilojoules to joules and divide by the product of mass and specific heat capacity.", step: 2))
        items.append(problem("A liquid of mass \(h) kg absorbs \(h*q*10) kJ while boiling completely. Find its specific latent heat in kJ/kg.",
            10*q, "At constant temperature, divide the energy supplied by the mass changing state.", step: 10))
        items.append(problem("Two samples of the same liquid at \(10+3*h) °C and 10 °C are mixed without heat loss. The warmer sample has twice the mass of the cooler one. Find the final temperature in °C.",
            10+2*h, "The warmer sample supplies two thirds of the mass. Add two thirds of the initial temperature difference to 10 °C."))
        items.append(problem("An object of mass \(h*q*5) g raises the reading on a water cylinder from 40 to \(40+h*5) cm³ when fully submerged. Find its density in g/cm³.",
            q, "Divide the mass by the displaced volume of \(h*5) cm³."))
        items.append(problem("A force of \(q*h) N acts normally over \(h) cm². Find the pressure in kPa.",
            10*q, "There are 10,000 cm² in 1 m². One N/cm² is 10 kPa.", step: 10, mistakes: [q, 100*q, 10000*q]))
        items.append(choice("Gas in a sealed rigid container is heated. Which change explains the rise in pressure?",
            "Faster particles collide with the walls more often and harder", ["Each particle gains mass", "The number of particles increases", "The walls move inwards", "The particles expand in size"],
            "Greater mean kinetic energy increases momentum transfer to the walls per second."))

        // P6 and P7. Waves and decay
        let f = 3 + draw(6), w = 2 + draw(6), cycles = 2 + draw(3)
        items.append(problem("A wave has frequency \(f*10) Hz and wavelength \(w*10) cm. What is its speed in m/s?",
            f*w, "Convert wavelength to metres before multiplying it by the frequency.", step: f, mistakes: [10*f*w, 100*f*w, f+w]))
        items.append(problem("A pulse returns from a wall after \(w*10) milliseconds. The speed of sound is 340 m/s. What is the distance to the wall in centimetres?",
            170*w, "The pulse travels there and back. Multiply the time in seconds by 340, halve it, then convert to centimetres.", step: 170, mistakes: [340*w, 17*w, 34*w, 1700*w]))
        items.append(problem("A source at constant frequency produces \(f*w*10) complete waves in \(w) s. How many complete waves are emitted in 0.5 s?",
            5*f, "Find the frequency by dividing by \(w), then multiply by half a second.", step: 5))
        items.append(choice("Light passes from air into glass at an oblique angle. Which quantities decrease?",
            "Speed and wavelength", ["Speed and frequency", "Frequency only", "Wavelength and frequency", "All three quantities"],
            "The source fixes the frequency. Reduced speed therefore requires a shorter wavelength."))
        items.append(problem("A plane mirror turns through \(w)° about an axis perpendicular to the plane of incidence. The incident ray stays fixed. Through how many degrees does the reflected ray turn?",
            2*w, "The normal rotates with the mirror. Both the normal and the angle measured from it contribute to the change.", step: 2))
        items.append(problem("A detector reads \(f*(1<<cycles)+3) counts per minute including a steady background of 3. What reading is expected after \(cycles) half-lives?",
            f+3, "Subtract the background, halve the source rate \(cycles) times, then add 3 again."))
        items.append(problem("A radioactive sample has a half-life of \(f) hours. What time in hours is required for its activity to fall to one eighth of its initial value?",
            3*f, "One eighth is reached by three halvings. Multiply the half-life by three.", step: f, mistakes: [2*f, 4*f, 8*f]))
        return items
    }
}

extension AdmissionsVariants {
    private mutating func chemistry() -> [AdmissionsItem] {
        var items: [AdmissionsItem] = []

        // Atomic structure, periodicity and equations
        let z = 11 + draw(7), mass = 2*z + 1 + draw(3)
        items.append(problem("An ion X²⁺ has mass number \(mass) and atomic number \(z). By how many does the number of neutrons exceed the number of electrons?",
            mass-2*z+2, "There are \(mass-z) neutrons and \(z-2) electrons. Subtract the second number from the first."))
        let p = 1 + draw(4)
        items.append(problem("An element has only two isotopes of mass 20 and 25. For every five atoms, \(p) \(p == 1 ? "has" : "have") mass 25. Find the mean relative atomic mass.",
            20+p, "The mean is 20 plus \(p)/5 of the mass difference of 5."))
        items.append(choice("Which pair of particles has the same number of electrons but different numbers of protons?",
            "Na⁺ and O²⁻", ["Na and Na⁺", "Mg and Na", "F⁻ and Na", "O and O²⁻"],
            "Each has 10 electrons. Sodium has 11 protons and oxygen has 8."))
        items.append(choice("Element X has electron arrangement 2,8,3. What is the simplest formula of its oxide?",
            "X₂O₃", ["XO", "X₃O₂", "X₂O", "XO₃"],
            "X forms 3+ ions. Two of these balance three oxide ions, each with charge 2−."))
        let n = 2 + draw(5)
        items.append(problem("An alkane has \(n) carbon atoms per molecule. In its complete combustion equation, how many molecules of water form for every two molecules of alkane?",
            2*(n+1), "Each molecule contains \(2*n+2) hydrogen atoms. Each pair of hydrogen atoms gives one water molecule.", mistakes: [n, n+1, 2*n, 4*(n+1)]))

        // Quantitative chemistry
        let x = 2 + draw(6)
        items.append(choice("A sample contains \(3*x) g of carbon and \(8*x) g of oxygen only. Using relative atomic masses C = 12 and O = 16, what is the empirical formula?",
            "CO₂", ["CO", "C₂O", "C₃O₈", "C₂O₃"],
            "Divide each mass by the relative atomic mass. Carbon to oxygen is \(3*x)/12 to \(8*x)/16, or 1 to 2."))
        let k = 1 + draw(5)
        items.append(problem("A hydrated salt has formula X·nH₂O. A \(60+9*k) g sample contains \(9*k) g of water. The formula masses of X and H₂O are 120 and 18 respectively. Find n.",
            k, "The amount of X is 60/120 mol. Divide \(9*k)/18 mol of water by this amount."))
        let v = 2 + draw(6)
        items.append(problem("A balance shows a mass increase of \(8*v) g when pure magnesium is completely converted into MgO. What was the initial mass of magnesium in grams? Use Mg = 24, O = 16.",
            12*v, "The increase is oxygen. The magnesium mass is 24/16 times the increase.", step: 4, mistakes: [8*v, 16*v, 20*v, 24*v]))
        let y = 11 + draw(8)
        items.append(problem("The theoretical yield of a salt is 40 g. A first crop gives \(2*y-4) g and a second gives 4 g. What is the total percentage yield?",
            5*y, "Add the two crops, divide by 40 and multiply by 100.", step: 5))
        let d = 3 + draw(5)
        items.append(problem("A solution of concentration \(2*d) g/dm³ has volume 250 cm³. Water is added until the volume is 500 cm³. What is the new concentration in g/dm³?",
            d, "The solute mass is unchanged. Doubling the volume halves the concentration.", mistakes: [2*d, 4*d, 8*d]))
        let a = 2 + draw(6)
        items.append(problem("For the reaction 2A + 3B → 2C, a mixture contains \(2*a+3) mol of A and \(3*a) mol of B. How many moles of A remain after complete reaction?",
            3, "B is limiting. It consumes 2/3 × \(3*a) mol of A, leaving the excess."))

        // Bonding, redox and separation
        items.append(choice("In the change Fe₂O₃ → Fe₃O₄, what happens to the mean oxidation number of iron?",
            "It decreases from +3 to +8/3.", ["It increases from +2 to +3.", "It remains +3.", "It decreases from +3 to +2.", "It increases from +2 to +8/3."],
            "Oxygen has oxidation number −2. The total for iron changes from +6 across two atoms to +8 across three."))
        items.append(choice("Which structural feature explains both electrical conduction along graphite sheets and its absence in diamond?",
            "Graphite has delocalised electrons within the layers.", ["Graphite contains mobile positive ions.", "Graphite has fewer atoms per mole.", "The layers in graphite slide.", "Diamond has no covalent bonds."],
            "Each carbon forms three bonds in graphite, leaving an electron for delocalisation. In diamond each carbon makes four bonds."))
        items.append(choice("Which change occurs down Group 1 from lithium to potassium?",
            "The outer electron is more shielded and more easily removed.", ["The radius and reactivity both decrease.", "The number of outer electrons increases.", "The nuclear charge decreases.", "The number of occupied shells decreases."],
            "Additional inner shells increase shielding and the outer electron is further from the nucleus."))
        let f = 3 + draw(5)
        items.append(problem("Two dyes on a chromatogram have Rf values 0.25 and 0.75. The solvent front moves \(4*f) cm from the origin. How far apart in cm are the centres of their spots?",
            2*f, "Multiply the solvent distance by the difference in Rf values, 0.50."))
        items.append(choice("Two miscible liquids have similar boiling points. Why does a fractionating column improve separation?",
            "Repeated vaporisation and condensation enrich the vapour in the more volatile liquid.", ["It increases the difference in boiling points.", "It chemically binds the less volatile liquid.", "It makes the liquids immiscible.", "It prevents all condensation."],
            "The lower boiling component forms a larger fraction of each successive vapour."))

        // Acids, rates and energy
        let h = 2 + draw(4)
        items.append(problem("An aqueous solution changes from pH \(h) to pH \(h+2). By what factor has its hydrogen ion concentration fallen?",
            100, "Each unit increase in pH corresponds to a tenfold fall. Multiply 10 by 10.", step: 50, mistakes: [2, 10, 20, 1000]))
        let b = 2 + draw(5)
        items.append(problem("One mole of an acid neutralises two moles of NaOH. What volume in cm³ of 0.20 mol/dm³ NaOH exactly neutralises \(10*b) cm³ of 0.10 mol/dm³ acid?",
            10*b, "Twice the moles are needed at twice the concentration, so the two volumes are equal.", step: 5))
        let t = 3 + draw(6)
        items.append(problem("The volume of gas collected is 12 cm³ after 5 s and \(12+5*t) cm³ after 15 s. Find the mean rate of gas production over this interval in cm³ per minute.",
            30*t, "The change is \(5*t) cm³ in 10 s. Multiply this volume by six for the rate per minute.", step: 15))
        items.append(choice("Which statement about a catalyst is correct for a reversible reaction at constant temperature?",
            "Both directions speed up and the equilibrium composition stays the same.", ["Only the forward reaction speeds up.", "The reaction becomes more exothermic.", "The yield at equilibrium always increases.", "Particles have a higher mean kinetic energy."],
            "The alternative pathway lowers the activation energy in both directions. The equilibrium constant is unchanged."))
        let e = 3 + draw(8)
        items.append(problem("Products have energy \(10*e) kJ/mol below the reactants. The forward activation energy is 60 kJ/mol. Find the reverse activation energy in kJ/mol.",
            60+10*e, "The reverse reaction starts lower and reaches the same maximum. Add the energy difference to 60.", step: 10, mistakes: [10*e, 60, 120+10*e]))
        let m = 2 + draw(5)
        items.append(problem("A change releases enough heat to warm \(50*m) g of water by 5 °C. How many kJ enter the water? Use 4 J per gram per °C.",
            m, "Multiply mass by 4 and by 5, then divide by 1000 to convert joules to kilojoules.", mistakes: [5*m, 100*m, 1000*m]))

        // Electrolysis, organic chemistry and particles
        let j = 2 + draw(6)
        items.append(problem("In a half-equation, aluminium ions Al³⁺ gain a total of \(3*j) mol of electrons to form neutral atoms. How many moles of aluminium atoms are formed?",
            j, "Each ion gains three electrons. Divide the number of moles of electrons by three.", mistakes: [3*j, 9*j, j+3]))
        let c = 3 + draw(5)
        items.append(problem("An open-chain hydrocarbon contains one double bond and no other multiple bonds. Its relative molecular mass is \(14*c). How many carbon atoms does it have? Use C = 12, H = 1.",
            c, "The formula is CₙH₂ₙ, so each carbon contributes 14 to the total with its share of hydrogen."))
        items.append(choice("Why is a substitutional alloy often harder than the pure metal?",
            "Atoms of different sizes hinder the sliding of layers.", ["The alloy contains no free electrons.", "All metallic bonds become ionic.", "The alloy has no particles in layers.", "Every atom has the same radius."],
            "Different atomic radii distort the regular arrangement and impede slip."))
        let u = 2 + draw(7)
        items.append(problem("A fixed amount of ideal gas at constant temperature occupies \(3*u) dm³ at 80 kPa. Find its volume in dm³ at 120 kPa.",
            2*u, "Pressure times volume is constant. Multiply \(3*u) by 80/120."))
        let q = 3 + draw(6)
        items.append(problem("A dry gas sample of volume \(10*q) cm³ contains 20% oxygen and 80% nitrogen by volume. All the oxygen is removed. What volume in cm³ remains at the same temperature and pressure?",
            8*q, "The nitrogen is unchanged and occupies four fifths of the initial volume.", step: 2))
        return items
    }
}

extension AdmissionsVariants {
    private mutating func biology() -> [AdmissionsItem] {
        var items: [AdmissionsItem] = []

        // Cell structure and transport
        let magnification = 2 + draw(6), a = 3 + draw(6)
        items.append(problem("A cell is \(a*5) μm long. Its image is \(a*magnification) mm long. What is the magnification?",
            200*magnification, "Convert the image length to \(a*magnification*1000) μm and divide by \(a*5) μm.", step: 100))
        let s = 2 + draw(5)
        items.append(problem("A cube of side \(2*s) mm is cut into cubes of side 2 mm. By what factor does the total surface area increase?",
            s, "Volume is unchanged. For cubes, area per unit volume is 6 divided by side length."))
        items.append(choice("A cell exports large amounts of protein. Which structures directly synthesise the polypeptide and then modify and sort it for secretion?",
            "Ribosomes and Golgi apparatus", ["Nucleus and mitochondria", "Golgi apparatus and nucleus", "Lysosomes and ribosomes", "Mitochondria and cell membrane"],
            "Ribosomes join amino acids. The Golgi apparatus modifies and packages proteins for transport."))
        items.append(choice("A root hair cell accumulates nitrate even when its nitrate concentration exceeds that in the soil. Which process explains this?",
            "Active transport", ["Osmosis", "Simple diffusion", "Evaporation", "Facilitated diffusion alone"],
            "Transport against the concentration gradient requires energy and membrane carriers."))
        let p = 2 + draw(7)
        items.append(problem("A piece of plant tissue weighs 20 g. In a solution its mass falls to \(20-p) g. What percentage of the initial mass has it lost?",
            5*p, "Divide the loss of \(p) g by the initial 20 g and multiply by 100.", step: 5, mistakes: [p, 20-p, 100-5*p]))
        items.append(choice("Which cell would become turgid in pure water while retaining its normal outline?",
            "An intact onion epidermal cell", ["A human red blood cell", "A mammalian sperm cell", "A nerve cell without its nucleus", "An animal egg cell"],
            "Water enters by osmosis and the plant cell wall resists further expansion."))

        // Cell division, inheritance, DNA and variation
        let n = 6 + draw(10)
        items.append(problem("A species has \(2*n) chromosomes in each diploid body cell. A gamete fuses with another normal gamete. How many chromosomes are in each cell after the zygote divides twice by mitosis?",
            2*n, "Each gamete contributes \(n) chromosomes. Mitosis preserves the restored diploid number in every daughter cell.", step: 2, mistakes: [n, 4*n, 8*n]))
        let m = 3 + draw(5)
        items.append(problem("Starting with three cells, all cells divide by mitosis in \(m) successive rounds. How many cells are present at the end if none dies?",
            3*(1 << m), "Each round doubles the population. Multiply three by 2 raised to the power \(m).", step: 1 << (m-1)))
        items.append(choice("Two parents are heterozygous for a recessive allele. Their child does not show the recessive trait. Assuming complete dominance, what is the probability that the child is a carrier?",
            "2/3", ["1/4", "1/2", "3/4", "1/3"],
            "The equally likely combinations are AA, Aa, aA and aa. Excluding aa leaves two carriers among three outcomes."))
        let r = 4 + draw(7)
        items.append(problem("In a cross AaBb × aabb the genes assort independently. Both dominant traits require at least one dominant allele each. Out of \(4*r) offspring how many are expected to show both traits?",
            r, "Each trait has probability one half. Multiply the two probabilities and then multiply by \(4*r).", mistakes: [2*r, 3*r, 4*r]))
        let d = 12 + draw(8)
        items.append(problem("In a double-stranded DNA sample \(d)% of all bases are adenine. What percentage are cytosine?",
            50-d, "Thymine also accounts for \(d)%. Cytosine and guanine share the remaining \(100-2*d)% equally.", step: 2, mistakes: [d, 2*d, 100-2*d, 100-d]))
        let k = 4 + draw(7)
        items.append(problem("A coding sequence contains \(3*k+3) bases, including one terminal stop codon and no introns. How many amino acids does it encode?",
            k, "Each triplet represents one codon. Divide by three and exclude the terminal stop codon.", mistakes: [k+1, 3*k, 3*k+3]))
        items.append(choice("A DNA profile has bands absent from the biological mother. Ignoring mutation and laboratory error, what must be true of these bands?",
            "They occur in the biological father’s profile.", ["All are absent from both parents.", "They must occur in every sibling.", "They must be on the Y chromosome.", "They arose solely from diet."],
            "Each inherited allele comes from one parent. A band absent from the mother must be accounted for by the father."))
        items.append(choice("Which pattern most strongly supports an environmental contribution to height?",
            "Genetically identical seedlings differ in height under different light levels.", ["All tall plants have the same allele.", "Height is identical in every environment.", "Offspring resemble their parents in the same soil.", "Two species grow to different heights in the same field."],
            "The genotype is held constant and the environment varies, isolating an environmental effect."))

        // Enzymes and animal physiology
        items.append(choice("Which change best explains why an enzyme loses activity permanently at a high temperature?",
            "Bonds maintaining the active site shape are disrupted.", ["The enzyme is used up as a reactant.", "The substrate stops moving.", "The active site gains a second identical copy.", "The activation energy of all reactions falls to zero."],
            "Denaturation alters the three-dimensional shape so fewer substrates bind."))
        let t = 2 + draw(6)
        items.append(problem("The same amount of starch disappears in 60 s with one enzyme sample and \(60*t) s with another. By what factor is the first mean rate greater than the second?",
            t, "For equal changes the rate is inversely proportional to the time taken. Divide \(60*t) by 60."))
        let h = 6 + draw(5)
        items.append(problem("A heart pumps 75 cm³ per beat at \(10*h) beats per minute. How many litres are pumped in four minutes?",
            3*h, "Multiply 75 by \(10*h) and by four. Divide by 1000 to convert cm³ to litres.", step: 3))
        let b = 3 + draw(5)
        items.append(problem("A person takes 12 breaths per minute, each of volume \(100*b) cm³. Of each breath 100 cm³ stays in the conducting airways. What volume in litres reaches the alveoli in five minutes?",
            6*(b-1), "Subtract 100 from each breath volume and multiply by 60 breaths. Convert cm³ to litres.", step: 3))
        items.append(choice("Blood leaving a resting muscle has less oxygen and more carbon dioxide than the blood entering it. Which process directly accounts for both changes?",
            "Aerobic respiration", ["Osmosis", "Lactic acid fermentation alone", "Digestion of starch", "Protein synthesis alone"],
            "Muscle cells use oxygen in aerobic respiration and release carbon dioxide."))
        items.append(choice("After a carbohydrate-rich meal, what is the normal effect of increased insulin secretion?",
            "More glucose is converted to glycogen in the liver.", ["More glycogen is converted to glucose.", "Less glucose enters muscle cells.", "More glucose is released by the liver.", "More glucose is produced from amino acids."],
            "Insulin promotes glucose uptake and storage, lowering blood glucose towards its normal level."))
        items.append(choice("Which feature reduces the distance travelled by oxygen diffusing from the lungs to the blood?",
            "Thin alveolar and capillary walls", ["A large number of alveoli", "Rapid blood flow", "A large air volume", "A high concentration of haemoglobin"],
            "The two thin cell layers provide a short diffusion path. Ventilation and circulation maintain the gradient."))

        // Ecosystems and plant physiology
        let e = 3 + draw(6)
        items.append(problem("A food chain transfers 10% of energy from plants to herbivores and 20% from herbivores to carnivores. If plants store \(500*e) kJ, how many kJ reach the carnivores?",
            10*e, "Multiply the plant energy by 1/10 and then by 1/5.", step: 5, mistakes: [50*e, 100*e, 150*e]))
        let q = 3 + draw(8)
        items.append(problem("In eight randomly placed quadrats of area 0.25 m² each, \(2*q) daisies are counted in total. Estimate the number of daisies in a meadow of area 60 m².",
            60*q, "The sample area is 2 m². Multiply the count per square metre by 60.", step: 30))
        let f = 3 + draw(6)
        items.append(problem("In a closed population, 40 animals are marked and released. Later, \(5*f) animals are sampled, of which five are marked. Assuming thorough mixing and no mark loss, estimate the population size.",
            40*f, "Equate the marked fractions, 40 divided by the population and 5 divided by \(5*f).", step: 20))
        items.append(choice("On a hot dry day stomata close. Which immediate pair of changes is expected, with all other conditions constant?",
            "Less water vapour exits and less carbon dioxide enters.", ["More water vapour exits and less carbon dioxide enters.", "Less water vapour exits and more carbon dioxide enters.", "More of both gases moves across the leaf.", "Water uptake stops but gas exchange increases."],
            "Closing stomata restricts diffusion of both gases across the leaf surface."))
        let w = 2 + draw(7)
        items.append(problem("An illuminated leaf produces a net \(3*w) cm³ of oxygen per hour. In darkness it consumes \(w) cm³ per hour. If respiration is unchanged by light, what is the gross oxygen production in cm³ per hour in the light?",
            4*w, "Net production is gross production less respiratory use. Add the consumption to the net production.", step: 2, mistakes: [2*w, 3*w, w]))
        items.append(choice("Which transport pathway carries newly made sucrose from a mature leaf to a developing fruit?",
            "Translocation through phloem", ["Transpiration through xylem", "Osmosis through the cuticle", "Diffusion along the stomata", "Active transport through xylem vessels"],
            "A mature leaf is a source and the developing fruit a sink. Phloem carries dissolved organic compounds between them."))
        return items
    }
}
