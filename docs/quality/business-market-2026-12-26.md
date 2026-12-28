# Business Paper 2 market comparison

The opening question awards a method mark for selecting the business sales series from a grouped chart. The original market index multiplied each sales value by 5.4 and rounded to one decimal place. In 962 of 1,001 examples, selecting the wrong series gave the credited percentage to the requested precision. For seed 26080106, both changes rounded to 9.4%.

## Source and scoring

New cases use one of four five-year market scenarios. Each starts at 100. The generator excludes any scenario whose endpoint would yield a percentage change within five percentage points of the business result. The endpoints are 15 points apart, so at least three remain eligible. Selection depends on the opening sales value and consumes no extra random draws. This preserves the business figures, independent solution, rubric and later questions. The release example now shows 29.0% market growth and 9.4% sales growth.

The drawing and reviewer share the printed chart data. The package exporter keeps Paper 2 questions when reconstructing review evidence because the source revision is part of the question context. Invalid or missing operands stop the new chart calculation. The second case retains its single series.

## Compatibility and checks

The v9 source revision keeps v8 applied marking. Earlier charts reproduce their original values. A separate checkpoint namespace prevents reusing earlier model decisions on a changed chart. Regression tests cover the previous namespace, historical rendering data, six original collisions, malformed chart inputs, and reconstruction of the review source. The same 1,001 seeds, zero through 999 and 26080106, yielded no collisions with the revised series. The smallest measured gap exceeded five points. This check concerns the two plotted series and does not establish complete live generation.
