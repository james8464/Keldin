"""Printed conditions and independently worked OCR Economics propositions."""

from dataclasses import dataclass

OCR_MACRO_ESSAY_SCOPE = "ocr-macro-essay-proposition-v1"
OCR_MICRO_ESSAY_SCOPE = "ocr-micro-essay-proposition-v1"
OCR_ECONOMICS_ESSAY_SCOPES = frozenset({OCR_MACRO_ESSAY_SCOPE, OCR_MICRO_ESSAY_SCOPE})
OCR_ESSAY_POLICY = "ocr-economics-25-mark"
DIAGRAM_INSTRUCTION = "using an appropriate diagram"
DIAGRAM_CREDIT = (
    "Within the 25 marks, eight assess quantitative skills. Credit the model "
    "(AO1), its application to the case (AO2), analysis of the diagram (AO3) "
    "and evaluation of its assumptions (AO4), two marks each. Accept other "
    "valid diagrams supported by the argument."
)


@dataclass(frozen=True)
class MacroEssay:
    prompt: str
    work: tuple[str, ...]
    premise_options: tuple[str, str]
    premise_index: int
    scope: str = OCR_MACRO_ESSAY_SCOPE


@dataclass(frozen=True)
class _Case:
    premise: str
    application: str
    judgement: str


@dataclass(frozen=True)
class _Proposition:
    question: str
    diagram: str
    analysis: str
    counter_effect: str
    conditions: str
    cases: tuple[_Case, _Case]


_TOPICS = {
    "macro-1": _Proposition(
        "Evaluate whether higher household spending would increase real output in the short run.",
        "On a price level and real output diagram, shift AD right and use the slope of short-run supply to explain the size of the output gain.",
        "Higher real consumption shifts aggregate demand right. With spare capacity, firms can raise production using idle labour and equipment.",
        "Where short-run supply is steep, extra demand raises prices more than output. Higher consumption alone does not shift productive capacity.",
        "The multiplier is smaller if extra income is saved, taxed or spent on imports. Cost pressures can further constrain the real response.",
        (
            _Case(
                "Firms have spare capacity.",
                "The printed spare capacity gives firms scope to produce more without a large rise in unit costs.",
                "A rise in real output is likely while capacity remains available and demand falls on domestic firms.",
            ),
            _Case(
                "Firms are close to full capacity.",
                "Against the printed capacity constraint, firms cannot meet much of the extra spending by expanding production immediately.",
                "A large real output gain is less likely unless bottlenecks ease. The price effect is likely to be larger near capacity.",
            ),
        ),
    ),
    "macro-2": _Proposition(
        "Evaluate whether higher interest rates would reduce inflation without a large rise in unemployment.",
        "Shift AD left on a price level and real output diagram. Use the output change to explain the risk to employment and distinguish a lower price level from a sustained fall in inflation.",
        "Higher borrowing costs can reduce consumption and investment, shifting aggregate demand left and easing demand-driven price pressure.",
        "Weaker demand reduces firms' sales and demand for labour. Higher interest rates do not reverse the original increase in firms' costs.",
        "Mortgage exposure, business borrowing, expectations and policy lags affect the size and timing of both outcomes.",
        (
            _Case(
                "Inflation follows strong consumer demand and employment is high.",
                "The printed demand pressure can ease as spending slows from its current high level.",
                "A calibrated rise may reduce inflation without a large employment loss if it mainly takes excess demand out of the economy.",
            ),
            _Case(
                "An energy-price shock raises inflation while unemployment is already high.",
                "The printed energy shock can reduce short-run aggregate supply even when spending is weak.",
                "A large rise risks further unemployment. A smaller rise could still help if the shock becomes persistent through expectations.",
            ),
        ),
    ),
    "macro-3": _Proposition(
        "Evaluate whether publicly funded training would raise potential output more effectively than cutting income tax.",
        "Use a rightward shift of long-run aggregate supply to show higher potential output. Compare this with a tax cut that shifts only demand if work incentives do not change.",
        "Training can improve skills and labour productivity, increasing the economy's capacity to produce at a given level of employment.",
        "An income tax cut can strengthen work incentives as well as boost demand. A demand increase alone does not raise productive capacity.",
        "Training takes time and has an opportunity cost. The tax effect depends on labour supply responses, the design of the cut and how it is financed.",
        (
            _Case(
                "Employers report shortages of trained workers.",
                "Training aimed at the printed shortages can remove a specific constraint on expansion.",
                "Targeted training is likely to do more for capacity if workers complete it and employers can use the acquired skills.",
            ),
            _Case(
                "Employers report persistent vacancies despite abundant qualified applicants.",
                "The printed availability of qualified applicants makes a simple shortage of skills a weaker explanation.",
                "Training has a weaker case unless it addresses a different mismatch. An income-tax cut might help if weak incentives to take jobs are the binding constraint.",
            ),
        ),
    ),
    "macro-4": _Proposition(
        "Evaluate whether the depreciation would improve net exports.",
        "Plot the trade balance against time. A J-curve can show an initial deterioration followed by recovery if trade volumes respond sufficiently.",
        "A depreciation can lower foreign-currency export prices and raise domestic-currency import prices. Quantities can then shift towards domestic production.",
        "At unchanged quantities, dearer imports can worsen net exports. The export gain may also be limited by higher imported input costs.",
        "The outcome depends on elasticities, price pass-through, capacity, contracts and the time allowed for quantities to adjust.",
        (
            _Case(
                "The currency depreciates while trade quantities are fixed by contracts.",
                "Under the printed contracts, expenditure can change before export and import volumes respond.",
                "Improvement is less likely immediately and becomes more plausible after contracts reset if quantities respond enough.",
            ),
            _Case(
                "The currency depreciates while exporters have spare capacity.",
                "The printed spare capacity makes it easier for exporters to meet any additional demand after the price change.",
                "Improvement is more likely after sufficient adjustment if the volume response outweighs the increased import bill.",
            ),
        ),
    ),
    "macro-5": _Proposition(
        "Evaluate whether lower interest rates would restore bank lending.",
        "Plot the lending rate against the quantity of loans. Show why greater demand at a lower rate may exceed the credit banks are prepared to supply.",
        "Lower rates can reduce some borrowers' repayments and the cost of new credit, making borrowing more attractive and improving debt service.",
        "Banks may keep lending standards tight when credit losses or binding capital requirements restrict their willingness or ability to lend.",
        "The effect depends on rate pass-through, creditworthy demand, financial resilience and how long the constraint persists.",
        (
            _Case(
                "Banks tighten lending after loan defaults rise.",
                "The printed rise in defaults can make banks require more security or reject applications even after rates fall.",
                "A rate cut can help some borrowers, but sustained recovery depends on credit risk easing as well as lower financing costs.",
            ),
            _Case(
                "Banks tighten lending to meet binding capital requirements.",
                "The printed capital constraint limits new risk-weighted lending independently of the price charged to borrowers.",
                "Lower rates are unlikely to restore much lending unless banks build capital or the demand is for loans that do not bind the constraint.",
            ),
        ),
    ),
}


_MICRO_TOPICS = {
    "micro-1": _Proposition(
        "Evaluate whether specialising in the service would improve resource allocation.",
        "On a production possibility curve for repairs and other services, show the output forgone as resources move into repairs. Distinguish this movement from an outward shift due to productivity gains.",
        "Specialisation can raise output per worker through practice, investment in suitable equipment and lower switching costs.",
        "Resources committed to the service cannot produce the best forgone alternative. Dependence on a single service increases the cost of demand shocks.",
        "The relevant comparison is the additional value of specialisation against opportunity cost and the cost of adapting when demand changes.",
        (
            _Case(
                "A region has a steady demand for its specialist repair service.",
                "The steady demand gives a reason to expect specialist capacity to be used.",
                "Specialisation can improve allocation if expected productivity gains exceed the value of other lost output.",
            ),
            _Case(
                "A region's demand for its specialist repair service fluctuates sharply.",
                "Fluctuating demand creates a risk that specialist capacity will sit idle.",
                "A diversified workforce may allocate resources better if the cost of idle capacity outweighs specialist gains.",
            ),
        ),
    ),
    "micro-2": _Proposition(
        "Evaluate whether raising the price would increase the firm's total revenue.",
        "On a demand diagram for peak tickets, compare the revenue rectangles at the two fares. Relate the change in area to the number of tickets no longer sold.",
        "A higher price raises revenue on each unit still sold. Total revenue rises if the proportional volume loss is smaller than the opposing price effect.",
        "If buyers can switch to close substitutes, the loss of volume can more than offset the higher price. A revenue increase alone does not establish a profit increase.",
        "Elasticity can change along demand and over time. Rivals' responses and the size of the price change matter.",
        (
            _Case(
                "A rail operator sells peak tickets where travellers have few alternatives.",
                "Few alternatives can make peak demand less responsive to price in the short run.",
                "A modest fare rise is more likely to raise revenue while travellers cannot switch.",
            ),
            _Case(
                "A rail operator sells peak tickets on routes served by frequent coaches.",
                "Frequent coaches give passengers a route for switching when fares rise.",
                "A fare rise has a weaker revenue case unless rail offers an advantage passengers value enough to stay.",
            ),
        ),
    ),
    "micro-3": _Proposition(
        "Evaluate whether increasing output would reduce the firm's average costs.",
        "Plot average cost against output. Compare unit costs at two outputs and explain whether expansion moves the firm towards or beyond the minimum.",
        "Higher output can spread fixed costs over more units and give firms access to bulk purchasing or specialist capital.",
        "If capacity is constrained, overtime or coordination problems may raise variable or average costs as the firm expands.",
        "Separate short-run spare capacity from economies of scale in the long run. Assess whether demand justifies retaining the extra capacity.",
        (
            _Case(
                "A packaging firm has idle machinery on its current site.",
                "The existing idle capacity offers scope to spread fixed site costs without a new plant.",
                "Average cost can fall while unused capacity is brought into production without a large rise in unit variable cost.",
            ),
            _Case(
                "A packaging firm's machinery already runs at full capacity.",
                "More production requires overtime, replacement equipment or a larger plant.",
                "Average cost may rise initially. A later fall depends on achievable scale economies and enough demand to use new capacity.",
            ),
        ),
    ),
    "micro-4": _Proposition(
        "Evaluate whether reducing barriers to entry would benefit consumers in this market.",
        "If firms enter, shift the supply of courier services right. Use the change in equilibrium price and quantity to explain the gain in consumer surplus.",
        "A stronger threat of entry can limit incumbents' prices and encourage better service even before substantial entry occurs.",
        "If a market relies on large scale economies or wide networks, entry may be slow or duplicate costly infrastructure. Rivalry does not guarantee lower long-run prices.",
        "Separate sunk costs from recoverable investment and consider incumbents' responses, switching costs and service quality.",
        (
            _Case(
                "In courier services, new firms can lease vans and customers switch easily.",
                "Leasing limits sunk commitment and easy switching makes potential entry credible.",
                "Consumer benefits are more likely if entrants can reach enough buyers quickly and rivals respond with realistic improvements.",
            ),
            _Case(
                "In courier services, incumbents control access to a nationwide depot network.",
                "Access to the network can remain a barrier even when other entry costs fall.",
                "Lower formal entry barriers may have limited effects unless entrants can obtain network access or build a viable alternative.",
            ),
        ),
    ),
    "micro-5": _Proposition(
        "Evaluate the effects of introducing a binding minimum wage on employment in this labour market.",
        "On a wage and employment diagram, show a floor above the competitive wage. Compare labour demanded at the floor with employment at the original equilibrium.",
        "In a competitive market, a binding wage floor increases labour costs. Some employers can reduce labour demand, leaving excess labour supply at the higher wage.",
        "A monopsonist can employ fewer workers at a lower wage than in competition. A moderate floor can raise its wage and employment by reducing the marginal cost of hiring over a range.",
        "The outcome depends on the floor's level, labour-demand elasticity, substitution opportunities, compliance and employer market power.",
        (
            _Case(
                "Several local care providers compete for the same workers.",
                "The printed competition makes substantial employer buying power less likely.",
                "Reduced employment is more plausible with a high floor and elastic labour demand, but firms may absorb some costs or improve retention.",
            ),
            _Case(
                "One care provider employs most of the local workers in this occupation.",
                "The dominant provider can face an upward-sloping labour supply curve and have wage-setting power.",
                "Employment could rise under a moderate floor that offsets buying power. A sufficiently high floor would reduce labour demand.",
            ),
        ),
    ),
    "micro-6": _Proposition(
        "Evaluate whether a charge per unit of waste would improve resource allocation.",
        "For a given waste intensity, draw marginal social cost above marginal private cost. Show how a charge could bring output closer to the socially efficient quantity.",
        "A charge can make firms account for part of the marginal external cost. It can reduce waste-intensive output or encourage firms to adopt cleaner methods.",
        "A charge that exceeds marginal damage may suppress worthwhile activity. Firms may evade the charge or shift waste if monitoring is weak.",
        "Compare the value of waste reduction with compliance and monitoring costs, considering how accurately marginal damage can be measured.",
        (
            _Case(
                "Inspectors can reliably measure the waste discharged by local manufacturers.",
                "Reliable measurement makes it easier to apply a charge to the activity causing damage.",
                "Allocation is more likely to improve if the charge is calibrated to marginal external harm and firms can adjust.",
            ),
            _Case(
                "Inspectors cannot reliably measure the waste discharged by local manufacturers.",
                "Weak measurement reduces the chance that the charge tracks actual pollution.",
                "An imperfect charge may have limited effects; monitoring or a verifiable standard may be needed first.",
            ),
        ),
    ),
}


def _essay(
    proposition: _Proposition,
    case_index: int,
    scope: str = OCR_MACRO_ESSAY_SCOPE,
    *,
    diagram: bool = False,
) -> MacroEssay:
    case = proposition.cases[case_index]
    question = proposition.question
    analysis = proposition.analysis
    if diagram:
        question = question.replace(
            "Evaluate ", f"Evaluate, {DIAGRAM_INSTRUCTION}, ", 1
        )
        analysis = f"{analysis} {proposition.diagram}"
    return MacroEssay(
        prompt=f"{case.premise} {question}",
        work=(
            case.application,
            analysis,
            proposition.counter_effect,
            proposition.conditions,
            case.judgement,
        ),
        premise_options=(proposition.cases[0].premise, proposition.cases[1].premise),
        premise_index=case_index,
        scope=scope,
    )


def build_ocr_macro_essay(
    topic_id: str, variant: int, *, diagram: bool = False
) -> MacroEssay:
    proposition = _TOPICS[topic_id]
    return _essay(proposition, variant % len(proposition.cases), diagram=diagram)


def build_ocr_micro_essay(
    topic_id: str, variant: int, *, diagram: bool = False
) -> MacroEssay:
    proposition = _MICRO_TOPICS[topic_id]
    return _essay(
        proposition,
        variant % len(proposition.cases),
        OCR_MICRO_ESSAY_SCOPE,
        diagram=diagram,
    )


_BY_PROMPT = {
    essay.prompt: essay
    for proposition in _TOPICS.values()
    for index in range(len(proposition.cases))
    for diagram in (False, True)
    for essay in [_essay(proposition, index, diagram=diagram)]
}
_MICRO_BY_PROMPT = {
    essay.prompt: essay
    for proposition in _MICRO_TOPICS.values()
    for index in range(len(proposition.cases))
    for diagram in (False, True)
    for essay in [_essay(proposition, index, OCR_MICRO_ESSAY_SCOPE, diagram=diagram)]
}


def ocr_economics_essay_for_prompt(prompt: str) -> MacroEssay | None:
    return _BY_PROMPT.get(prompt) or _MICRO_BY_PROMPT.get(prompt)


def ocr_macro_essay_for_prompt(prompt: str) -> MacroEssay | None:
    return _BY_PROMPT.get(prompt)


def ocr_macro_essay_work(prompt: str) -> list[str] | None:
    essay = ocr_macro_essay_for_prompt(prompt)
    return list(essay.work) if essay is not None else None
