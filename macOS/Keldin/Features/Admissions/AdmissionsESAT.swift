// Original non-calculator problems aligned to the UAT-UK Mathematics 1
// specification, M1 to M7. This practice set covers a single module only.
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
        items.append(numeric(
            "The number (6 × 10^\(power))² ÷ (9 × 10^\(shift)) is written as 4 × 10^n. What is n?",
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
