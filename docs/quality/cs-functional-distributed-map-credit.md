# Functional programming: credit for distributed mapping

The AQA 4.12 practice bank's three-mark distribution question used to describe
mapping as applying independent computations and combining their results. This
conflated `map` with a separate reduction step and was rejected by the live
editorial check before a paper could be exported.

The corrected criterion explains why separate groups can be processed in
parallel and keeps one result per input item. It does not make parallel
execution a requirement of `map`. The question and other two mark points are
unchanged. [AQA 7517, section 4.12.2.1](https://www.aqa.org.uk/subjects/computer-science/a-level/computer-science-7517/specification/subject-content/fundamentals-of-functional-programming)
distinguishes applying a function to each element from combining values.

The regression reads the generated bank and exported PDF. A subsequent live
trial found a separate mismatch in the first question: the printed answers
used bracketed list notation but the equivalent structured keys omitted
brackets and spaces. Both now use the same list value generated from the
candidate inputs. Empty, single-item and longer lists are covered without
changing the existing comparison or old saved files. This is not yet evidence
of a completed live bank.
