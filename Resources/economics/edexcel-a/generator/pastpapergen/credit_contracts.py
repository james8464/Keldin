# Task-specific credit projections; examples never add to a tariff twice.

from __future__ import annotations

import re

from pastpapergen.source_credit import source_bound_points

# Each scenario states a direction rather than asking about unspecified 'changes'.
# The pair supplies an economic mechanism and its consequence, not revision notes.
TOPIC_CHAINS = {
    "1.1": (
        "Consumers compare extra benefit with extra cost.",
        "A further purchase is worthwhile only while marginal benefit is at least marginal cost.",
    ),
    "1.2.1": (
        "Consumers compare extra benefit with extra cost.",
        "A further purchase is worthwhile only while marginal benefit is at least marginal cost.",
    ),
    "1.2.2": (
        "Consumer incomes increase for a normal good.",
        "Demand shifts right; at the original price excess demand encourages a higher equilibrium price and quantity.",
    ),
    "1.2.3": (
        "The cost of a productive input increases.",
        "Higher marginal costs reduce supply; the equilibrium price rises and equilibrium quantity falls, other things equal.",
    ),
    "1.2.4": (
        "Demand increases while the supply curve remains unchanged.",
        "Excess demand at the original price bids price up, inducing an extension of supply to a higher equilibrium quantity.",
    ),
    "1.3": (
        "Production imposes a cost on people outside the market transaction.",
        "Private production decisions omit external costs, so market output can exceed the socially efficient output.",
    ),
    "1.4": (
        "An indirect tax is imposed on a product with external costs.",
        "The tax increases private marginal cost, reducing quantity demanded and produced and potentially reducing external damage.",
    ),
    "2.1": (
        "Aggregate demand falls while productive capacity is unchanged.",
        "Firms reduce output and derived demand for labour, increasing cyclical unemployment and reducing household incomes.",
    ),
    "2.2": (
        "Investment spending increases while there is spare productive capacity.",
        "Investment is an injection into aggregate demand; additional income induces further consumption, increasing real output.",
    ),
    "2.3": (
        "Investment in technology raises labour productivity.",
        "Lower unit costs and greater productive capacity shift aggregate supply right, allowing more output with less price pressure.",
    ),
    "2.4": (
        "Government spending increases without an immediate increase in taxation.",
        "The injection raises recipients' incomes; induced consumption generates further income, limited by saving, taxation and imports.",
    ),
    "2.5": (
        "Skills investment increases workers' productivity.",
        "Potential output rises; when additional capacity is used, real incomes and consumption possibilities can increase.",
    ),
    "2.6": (
        "Interest rates are increased to reduce demand-pull inflation.",
        "Higher borrowing costs reduce consumption and investment, lowering price pressure but risking weaker output and higher unemployment.",
    ),
    "3.1": (
        "A firm expands its scale of production.",
        "Spreading fixed costs or specialising production can lower average costs and improve price competitiveness, subject to diseconomies.",
    ),
    "3.2": (
        "Managers prioritise sales growth over maximum short-run profit.",
        "A lower price and higher output can increase sales, but output beyond the profit maximum reduces profit at the margin.",
    ),
    "3.3": (
        "A firm's average total cost rises while its selling price is unchanged.",
        "Profit per unit falls; at unchanged output, total profit falls and losses may occur.",
    ),
    "3.4": (
        "An industry has high barriers to entry.",
        "The threat of entry is weaker, allowing incumbents greater discretion over prices; actual power also depends on rivalry and substitutes.",
    ),
    "3.5": (
        "Firms increase demand for labour while labour supply is unchanged.",
        "Competition for workers raises the equilibrium wage and employment; the size of the response depends on labour-supply elasticity.",
    ),
    "3.6": (
        "A subsidy lowers producers' marginal costs.",
        "Supply expands, reducing the consumer price and increasing quantity, while creating an opportunity cost for public funds.",
    ),
    "4.1": (
        "The domestic currency appreciates.",
        "Exports become more expensive to overseas buyers and imports cheaper domestically; export volume and net trade may fall, depending on elasticities.",
    ),
    "4.2": (
        "Transfers raise the disposable incomes of lower-income households.",
        "Income inequality can fall and access to necessities can improve; the effect on poverty also depends on absolute income levels.",
    ),
    "4.3": (
        "Improved transport infrastructure reduces firms' distribution costs.",
        "Market access and investment can increase, supporting employment and development; benefits depend on maintenance and access for poorer groups.",
    ),
    "4.4": (
        "A bank expands lending to businesses.",
        "Finance enables investment, but excessive risk-taking can raise default losses and threaten financial stability.",
    ),
    "4.5": (
        "Government raises spending on education.",
        "Human capital and productivity can improve, raising productive capacity, but spending displaces another use of public funds.",
    ),
}

STYLE_CHAINS = {
    "marginal_utility_table": (
        "Additional units yield diminishing marginal utility.",
        "A rational buyer stops when the marginal benefit of another unit is below its marginal cost; total utility alone is not the purchase criterion.",
    ),
    "opportunity_cost_ppc_table": (
        "Capital and consumer goods compete for scarce resources.",
        "Producing more capital goods requires forgoing consumer goods; that forgone alternative is the opportunity cost.",
    ),
    "market_share_bar_chart": (
        "A few large firms account for substantial market shares.",
        "Concentration is consistent with oligopoly and interdependence; firms consider rivals' responses to price changes, but concentration alone does not prove collusion.",
    ),
    "concentration_ratio_table": (
        "A few large firms account for substantial market shares.",
        "Market concentration may weaken competitive pressure and support higher prices, depending on entry barriers and rival behaviour.",
    ),
    "business_objective_context": (
        "Managers may be rewarded for revenue or market-share growth.",
        "This incentive can make them choose greater sales even when the additional output reduces short-run profit.",
    ),
    "financial_market_context": (
        "Market participants may manipulate prices or information for private gain.",
        "Sharing information to manipulate foreign exchange prices makes those prices unreliable. Investors acting on the distorted signals can send finance to less productive uses and lose trust in the market.",
    ),
    "imperfect_information_context": (
        "Buyers lack relevant information about a product's costs or benefits.",
        "Their perceived marginal benefit can differ from its actual benefit, causing over- or under-consumption and a welfare loss.",
    ),
    "xed_context": (
        "A price change for one product affects demand for another.",
        "Positive cross elasticity indicates substitutes, while negative cross elasticity indicates complements; apply the stated relationship rather than confuse it with own-price elasticity.",
    ),
    "minimum_wage_context": (
        "A binding minimum wage raises hourly labour costs.",
        "Firms may reduce labour demand or substitute capital, although productivity, retention and market power can alter the employment effect.",
    ),
    "investment_line_chart": (
        "Investment is a component of aggregate demand.",
        "A fall in investment reduces the initial injection and induced consumption, lowering equilibrium real output when other components do not offset it.",
    ),
    "current_account_line_chart": (
        "Higher domestic spending can increase demand for imports.",
        "Imports rising relative to exports reduce net trade and can widen the current-account deficit; accept weaker foreign demand reducing exports as an alternative.",
    ),
    "exchange_rate_index_chart": (
        "An appreciation raises the foreign-currency price of domestic exports.",
        "Overseas quantity demanded may fall, reducing export sales; the revenue effect depends on demand elasticity.",
    ),
    "household_savings_line_chart": (
        "Uncertainty can raise precautionary saving.",
        "Households defer consumption to build a financial buffer, increasing saving as a proportion of disposable income; a recovery in confidence can reverse this.",
    ),
    "terms_of_trade_index_chart": (
        "A rising terms-of-trade index means export prices rise relative to import prices.",
        "Higher export prices can raise receipts when demand is inelastic, but lower export volumes can offset this; the current-account effect is therefore conditional.",
    ),
    "labour_inactivity_context": (
        "A larger share of working-age people are outside the labour force.",
        "Effective labour supply and productive potential can fall, worsening recruitment constraints; inactivity is not the same as unemployment.",
    ),
    "wage_rate_table": (
        "Higher real wages raise the reward from employment.",
        "Participation or hours supplied may increase through substitution towards work, although income effects or non-wage barriers may limit the response.",
    ),
}


def objective_budget(marks: int, command: str) -> dict[str, int]:
    if command == "mcq":
        return {
            "AO2": 1
        }  # Generated contextual selection; this is not official MCQ metadata.
    if command == "calculate":
        return {"AO2": 2} if marks == 2 else {"AO1": 2, "AO2": 2}
    if command == "draw":
        return {"AO1": 2, "AO2": 2}
    return {
        2: {"AO1": 1, "AO3": 1},
        4: {"AO1": 2, "AO2": 1, "AO3": 1},
        5: {"AO1": 2, "AO2": 2, "AO3": 1},
        8: {"AO1": 2, "AO2": 2, "AO3": 2, "AO4": 2},
        10: {"AO1": 2, "AO2": 2, "AO3": 2, "AO4": 4},
        12: {"AO1": 2, "AO2": 2, "AO3": 4, "AO4": 4},
        15: {"AO1": 3, "AO2": 3, "AO3": 3, "AO4": 6},
        25: {"AO1": 4, "AO2": 4, "AO3": 8, "AO4": 9},
    }[marks]


def drawing_contract(question, part):
    if not any("Correctly identifies or defines" in p for p in part.mark_scheme):
        return part.prompt, part.mark_scheme
    kind = question.stimulus_kind
    if kind == "context_extract":
        kind = {
            "1.2.2": "demand_increase",
            "1.2.4": "demand_increase",
            "1.2.3": "supply_decrease",
            "1.3": "negative_externality",
            "1.4": "indirect_tax",
            "3.1": "economies_of_scale",
            "3.3": "fixed_cost_increase",
            "3.4": "monopoly_diagram",
            "3.5": "labour_market_diagram",
            "3.6": "subsidy",
        }[question.topic_id]
    records = {
        "demand_increase": (
            "Draw a demand and supply diagram showing an increase in demand with supply unchanged.",
            [
                "Price and quantity axes; downward demand and upward supply.",
                "Correct original equilibrium.",
                "Demand shifts right with supply unchanged.",
                "New equilibrium has higher price and quantity, correctly identified.",
            ],
        ),
        "supply_decrease": (
            "Draw a demand and supply diagram showing higher input costs with demand unchanged.",
            [
                "Price and quantity axes; downward demand and upward supply.",
                "Correct original equilibrium.",
                "Supply shifts left/up following higher costs.",
                "New equilibrium has higher price and lower quantity, correctly identified.",
            ],
        ),
        "negative_externality": (
            "Draw a negative production externality diagram showing market output, socially efficient output and welfare loss.",
            [
                "Marginal costs/benefits and output axes; MSB = MPB.",
                "MSC above MPC for positive output.",
                "Market output where MPB = MPC exceeds efficient output where MSB = MSC.",
                "Welfare-loss area between MSC and MSB over the excess-output range.",
            ],
        ),
        "indirect_tax": (
            "Draw a demand and supply diagram showing the effect of a per-unit indirect tax.",
            [
                "Price and quantity axes, demand and initial supply.",
                "Correct initial equilibrium.",
                "Post-tax supply shifted vertically upwards by the tax.",
                "Higher consumer price, lower quantity and producer price net of tax shown consistently.",
            ],
        ),
        "subsidy": (
            "Draw a demand and supply diagram showing the effect of a per-unit producer subsidy.",
            [
                "Price and quantity axes, demand and initial supply.",
                "Correct initial equilibrium.",
                "Post-subsidy supply shifted down by the subsidy.",
                "Lower consumer price and higher equilibrium quantity; producer receipt including subsidy shown consistently.",
            ],
        ),
        "economies_of_scale": (
            "Draw a long-run average cost diagram showing expansion over a range with economies of scale.",
            [
                "Average cost and output axes.",
                "LRAC curve with a downward-sloping economies-of-scale range.",
                "Initial and higher output both located in that range.",
                "Lower average cost at the higher output, identified with projections or labels.",
            ],
        ),
        "fixed_cost_increase": (
            "Draw a cost and revenue diagram for a price-taking firm showing how higher fixed costs reduce profit at unchanged price and output.",
            [
                "Costs/revenues and output axes, horizontal AR = MR.",
                "MC crossing MR at the selected output and an initial AC below price at that output.",
                "Higher AC following the fixed-cost increase; MC unchanged.",
                "Smaller profit area at the same price and output, correctly identified.",
            ],
        ),
        "monopoly_diagram": (
            "Draw a cost and revenue diagram showing a profit-maximising monopoly earning supernormal profit.",
            [
                "Costs/revenues and output axes; downward AR with MR below AR.",
                "Appropriate MC and AC curves.",
                "Profit-maximising output at MC = MR with price read from AR.",
                "Price above AC at that output and the supernormal-profit area identified.",
            ],
        ),
        "perfect_competition_diagram": (
            part.prompt,
            [
                "Costs/revenues and output axes with horizontal AR = MR.",
                "Appropriate MC and U-shaped AC.",
                "Profit-maximising output where MC = MR.",
                "Price equals AC at its minimum, demonstrating normal profit.",
            ],
        ),
        "monopsony_diagram": (
            part.prompt,
            [
                "Wage/cost of labour and employment axes; upward ACL/labour supply.",
                "MCL above ACL and downward MRP/labour demand.",
                "Employment where MCL = MRP.",
                "Wage read from ACL at that employment, below the competitive wage.",
            ],
        ),
        "labour_market_diagram": (
            "Draw a labour market diagram showing an increase in demand for labour with labour supply unchanged.",
            [
                "Wage and employment axes; labour demand and labour supply.",
                "Correct initial equilibrium.",
                "Labour demand shifts right with labour supply unchanged.",
                "Higher equilibrium wage and employment correctly identified.",
            ],
        ),
        "business_objective_context": (
            part.prompt,
            [
                "Costs/revenues and output axes with downward AR and lower MR.",
                "Appropriate MC and AC curves.",
                "Profit-maximising output at MC = MR with its price on AR.",
                "Distinct revenue-maximising output at MR = 0 and its price on AR.",
            ],
        ),
        "minimum_wage_context": (
            part.prompt,
            [
                "Wage and employment axes; labour demand and labour supply.",
                "Correct original equilibrium.",
                "Binding minimum wage above the equilibrium wage.",
                "Lower labour demanded and excess labour supply at that minimum wage.",
            ],
        ),
    }
    if kind not in records:
        raise ValueError(f"unsupported Edexcel drawing credit: {kind}")
    prompt, points = records[kind]
    return prompt, [
        f"{'AO1' if i < 2 else 'AO2'} (1 mark): {point}"
        for i, point in enumerate(points)
    ]


def clean_points(points: list[str]) -> list[str]:
    result = []
    for point in points:
        text = re.sub(
            r"^(?:(?:Factor|Conflict)\s+\d+\s*[—–-]\s*)?AO[1-4][^:]*:\s*",
            "",
            point.strip(),
        )
        if not text or point.strip().endswith(":"):
            continue
        if text not in result:
            result.append(text)
    return result


def short_credit(question, part, source) -> list[str]:
    existing = part.mark_scheme
    generic = any("Correctly identifies or defines" in p for p in existing)
    if part.command_word == "draw":
        return drawing_contract(question, part)[1]
    if not generic and part.marks == 2:
        points = clean_points(existing)
        if source.kind == "terms_of_trade_index_chart":
            points = [
                f"Recognise that the increase from {source.values[0]} to {source.values[-1]} means average export prices rose relative to average import prices.",
                "Export receipts may rise if overseas demand is sufficiently price inelastic, but lower export volumes may offset this; link the mechanism to the current account.",
            ]
        if len(points) < 2:
            raise ValueError(
                "Two-mark credit requires knowledge and a distinct consequence"
            )
        return [f"AO1 (1 mark): {points[0]}", f"AO3 (1 mark): {points[1]}"]
    if (
        source.kind == "shutdown_cost_table"
        and part.command_word == "explain"
        and part.marks == 4
    ):
        return list(existing)
    if not generic and part.marks == 4:
        points = clean_points(existing)
        if len(points) < 3:
            raise ValueError(
                "Four-mark credit requires knowledge, application and analysis"
            )
        if source.kind == "ped_data_table":
            return [
                f"AO1 (1 mark): {points[0]}",
                "AO1 (1 mark): Identifies a relevant determinant of price elasticity and states what it means, such as close substitutes being alternatives to the product.",
                f"AO2 (1 mark): {points[1]}",
                f"AO3 (1 mark): {' '.join(points[2:])}",
                "Accept one equivalent determinant with source application and a developed causal link.",
            ]
        # Retain the source-specific theory, application and mechanism,
        # but count the analysis chain within one budget to avoid duplicate marks.
        return [
            f"AO1 (2 marks): {points[0]} Identify the relevant factor and explain its economic meaning.",
            f"AO2 (1 mark): {points[1]}",
            f"AO3 (1 mark): {' '.join(points[2:])}",
            "Accept an equivalent relevant factor with its own source application and developed link, within the same tariff.",
        ]
    cause, mechanism = STYLE_CHAINS.get(source.kind) or TOPIC_CHAINS[question.topic_id]
    if part.marks == 2:
        return [f"AO1 (1 mark): {cause}", f"AO3 (1 mark): {mechanism}"]
    evidence = source.context
    if source.rows:
        evidence = "; ".join(
            " | ".join(cell.printed() for cell in row)
            for row in (source.rows if source.kind == "data_table" else source.rows[:3])
        )
    elif source.values:
        # Use the same observation pair as the question and its selected response.
        indices = (3, 6) if source.kind == "investment_line_chart" else (0, -1)
        if (
            source.kind in {"line_graph", "index_number_chart"}
            and question.topic_id == "2.1"
        ):
            indices = (1, 2)  # The observed decline in demand.
        evidence = "; ".join(
            f"{source.labels[i]}: {source.values[i]} {source.y_label}" for i in indices
        )
    if (
        source.kind in {"line_graph", "index_number_chart"}
        and question.topic_id == "3.1"
        and part.command_word == "explain"
        and part.marks == 4
    ):
        change = source.values[-1] - source.values[0]
        return [
            "AO1 (1 mark): Identify organic growth as expansion through the firm's own operations without a merger or acquisition.",
            "AO1 (1 mark): Explain the growth motive: internal economies of scale mean that long-run average cost falls as output expands. A label alone earns no mark.",
            f"AO2 (1 mark): Apply the output increase ({evidence}, a change of {change} index points) to a saving from expanding the firm's own factory. Accept another accurate comparison showing expansion or an equivalent calculated change. A quotation alone earns no credit.",
            "AO3 (1 mark): Expanding its own production line enables greater specialisation, raising output per worker and cutting unit labour cost at unchanged wages. Alternatively, own expansion can spread fixed costs over more units, cutting average fixed cost and hence average cost, other unit costs unchanged.",
            "Accept one equivalent chain linking organic expansion to lower unit costs. Neither price competitiveness nor evaluation is required.",
        ]
    if (
        source.kind == "context_extract"
        and question.topic_id == "4.3"
        and "distribution costs" in source.context
        and part.command_word == "explain"
        and part.marks == 4
    ):
        return [
            "AO1 (1 mark): Transport infrastructure is physical capital used to move people or goods, such as roads.",
            "AO1 (1 mark): Economic development means improving living standards, including health or education, beyond output growth alone.",
            "AO2 (1 mark): Link shorter road journeys for crops to lower distribution costs, enabling farmers to reach more distant customers profitably. Quoting the cost reduction alone earns no credit.",
            "AO3 (1 mark): Wider market access can raise sales and employment, enabling households to afford schooling or healthcare. Accept an equivalent developed link to living standards.",
        ]
    if (
        source.kind == "labour_inactivity_context"
        and part.command_word == "explain"
        and part.marks == 4
    ):
        return [
            "AO1 (1 mark): Inactive people are outside the labour force, unlike unemployed people actively seeking and available for work.",
            "AO1 (1 mark): Productive potential is the maximum sustainable output with available resources and technology.",
            f"AO2 (1 mark): {evidence} Apply this rise in the inactive share to a smaller proportion available for work. Do not credit copying the definition or inferring a headcount change from a rate alone.",
            "AO3 (1 mark): With working-age population and productivity unchanged, fewer available labour hours constrain production, so productive potential can fall. Accept another valid causal chain.",
        ]
    if (
        source.kind == "investment_line_chart"
        and part.command_word == "explain"
        and part.marks == 4
    ):
        fall = source.values[3] - source.values[6]
        return [
            f"AO1 (1 mark): {cause}",
            "AO1 (1 mark): Investment is spending on capital goods, such as new machinery.",
            f"AO2 (1 mark): Use both observations ({evidence}) or the fall of {fall} percentage points in the investment share. One observation alone earns no application mark.",
            "AO3 (1 mark): At unchanged GDP a lower investment share means lower investment spending. Link this to less planned expenditure at each price level and a leftward shift in aggregate demand, other components unchanged. Accept equivalent reasoning. Withhold AO3 for the ratio change alone.",
        ]
    if (
        source.kind == "minimum_wage_context"
        and part.command_word == "explain"
        and part.marks == 4
    ):
        return [
            "AO1 (1 mark): A minimum wage is a legal floor on hourly pay.",
            "AO1 (1 mark): A binding increase raises the cost of employing affected workers.",
            "AO2 (1 mark): Apply the £11 to £12 rise to the bakery’s packers, for example £1 extra per packing hour. A generic wage rise is insufficient.",
            "AO3 (1 mark): Link the higher relative cost of packing labour to an incentive to automate packing and reduce labour demand.",
            "Accept another developed effect, such as a lower profit margin if prices stay fixed. No counterargument is required.",
        ]
    if source.kind == "financial_market_context":
        return [
            "AO1 (1 mark): Market rigging means deliberately manipulating a market price or the information used to set it.",
            "AO1 (1 mark): The conduct aims to give the participants an unfair advantage at the expense of fair competition.",
            f"AO2 (1 mark): Applies the printed foreign exchange example: {evidence}",
            f"AO3 (1 mark): {mechanism}",
            "Accept an equivalent consequence explained through the distortion in the source.",
        ]
    return [
        f"AO1 (2 marks): {cause} Identify the relevant economic concept and explain its meaning.",
        f"AO2 (1 mark): Apply a relevant detail from this source: {evidence}",
        f"AO3 (1 mark): {mechanism}",
        "Accept another valid source-linked mechanism answering this task; unrelated facts or a repeated point earn no extra credit.",
    ]


KNOWLEDGE_FACTS = {
    "1.2.2": (
        "Real income is purchasing power after allowing for the price level.",
        "Income elasticity of demand is the percentage change in quantity demanded divided by the percentage change in income.",
    ),
    "1.2.3": (
        "Price elasticity of supply measures the responsiveness of quantity supplied to a change in price.",
        "Price-inelastic supply means PES is less than one: the proportional quantity-supplied response is smaller than the proportional price change.",
    ),
    "1.2.4": (
        "Market equilibrium occurs where quantity demanded equals quantity supplied.",
        "Consumer surplus is willingness to pay above the actual price; producer surplus is receipts above the minimum supply price.",
    ),
    "1.3": (
        "A negative production externality is an uncompensated cost imposed on third parties by production.",
        "Marginal social cost includes marginal private cost plus marginal external cost.",
    ),
    "1.4": (
        "An indirect tax is charged on production or expenditure rather than directly on income.",
        "A specific tax charges a fixed amount per unit; an ad valorem tax charges a proportion of value.",
    ),
    "3.1": (
        "Economies of scale arise when expansion lowers long-run average cost.",
        "The long run permits all factors of production to vary; short-run spare-capacity use alone is not an economy of scale.",
    ),
    "3.2": (
        "Profit is total revenue minus total cost, so profit maximisation is distinct from maximising sales receipts.",
        "Satisficing means achieving an acceptable level of profit while pursuing another objective.",
    ),
    "3.3": (
        "Profit is total revenue minus total cost.",
        "Fixed costs do not change with output in the short run, whereas variable costs do.",
    ),
    "3.4": (
        "Contestability depends on the threat of entry and exit, not simply the current number of firms.",
        "Sunk entry costs cannot be recovered on exit and therefore create a risk for potential entrants.",
    ),
    "3.5": (
        "Demand for labour is derived from demand for the output it produces.",
        "Labour-supply elasticity measures the proportional employment-supply response to a proportional wage change.",
    ),
    "3.6": (
        "A maximum price is a legal ceiling on the price charged.",
        "The ceiling is binding only when it is below the market-clearing price.",
    ),
    "2.1": (
        "Aggregate demand is planned spending on domestically produced goods and services.",
        "Cyclical unemployment results from deficient aggregate demand, unlike unemployment caused by a skills mismatch.",
    ),
    "2.2": (
        "Investment is spending on capital goods and forms part of aggregate demand.",
        "An injection enters the income flow, whereas saving, taxation and imports are leakages.",
    ),
    "2.3": (
        "Long-run aggregate supply is the economy's sustainable productive potential.",
        "Productivity is output per unit of input, not simply an increase in total output.",
    ),
    "2.4": (
        "The multiplier is the final change in national income divided by the initial injection.",
        "Saving, taxation and imports withdraw spending from the domestic income flow.",
    ),
    "2.5": (
        "Actual economic growth is an increase in real output.",
        "Potential growth is an increase in productive capacity and need not be fully realised immediately.",
    ),
    "2.6": (
        "Bank Rate is the central bank's policy interest rate.",
        "Demand-pull inflation is rising prices caused by aggregate demand pressing against available productive capacity.",
    ),
    "4.1": (
        "An appreciation increases the value of a currency in terms of other currencies.",
        "Exports are sales abroad and imports are purchases from abroad; net exports are exports minus imports.",
    ),
    "4.2": (
        "Income inequality concerns how unevenly income is distributed.",
        "Relative poverty concerns income below a relative threshold, whereas absolute poverty concerns inability to meet basic needs.",
    ),
    "4.3": (
        "Foreign direct investment involves a lasting ownership interest and control in an overseas business.",
        "Economic development includes health, education and living standards, not just output per head.",
    ),
    "4.4": (
        "Banks channel finance from savers and other funding sources to borrowers.",
        "Asymmetric information means one party knows more about a transaction's relevant risks than the other.",
    ),
    "4.5": (
        "Public investment creates assets and is part of government spending in aggregate demand.",
        "Opportunity cost is the value of the next-best alternative use of committed resources.",
    ),
}


def _knowledge_pair(topic_id, *, prompt=""):
    if topic_id == "1.2.2" and "own-brand food" in prompt:
        return (
            KNOWLEDGE_FACTS[topic_id][0],
            "Income changes shift demand at each price, unlike a movement along demand. Accept instead the inverse income response of an inferior good or a correct definition of income elasticity. Award once.",
        )
    if topic_id == "4.1" and "trade barriers" in prompt:
        return (
            "A trade barrier restricts cross-border exchange, unlike a domestic transaction cost.",
            "A tariff is a tax on imports; reducing it lowers the tax-inclusive import price, other things equal.",
        )
    return KNOWLEDGE_FACTS[topic_id]


def _extended_points(question, source) -> list[str]:
    points = clean_points(question.mark_scheme)
    if source and question.number.startswith(("1(", "2(")):
        selected_points = source_bound_points(question, source)
        if selected_points is not None:
            points = selected_points
        elif source.rows and question.topic_id == "3.3":
            points[1] = (
                f"Use {question.source_reference} to apply the higher price per bag to "
                "monthly flour purchases. The monthly lease is unchanged."
            )
        elif source.rows and question.topic_id == "3.4":
            points[1] = (
                f"Use {question.source_reference} to explain the risk of paying the sunk "
                "cost per game before securing access to distribution."
            )
    generic = any(
        "Correctly identifies or defines" in p or "syllabus alignment" in p
        for p in question.mark_scheme
    )
    banned = (
        "syllabus alignment",
        "Accurately recalls",
        "Demonstrates knowledge",
        "Makes precise use",
        "Constructs a coherent chain",
        "Selects and applies relevant",
        "Shows how the theoretical",
        "Develops the analysis",
        "Uses appropriate economic",
        "Weighs competing",
        "Assesses the strength",
        "Makes a final, well-supported",
        "Where appropriate",
        "Where numerical",
        "Identifies limitations",
        "Level ",
        "Levels-based",
        "cannot reach Level",
        "Correctly identifies",
        "Accurately states",
        "Applies the concept",
        "Uses relevant numerical",
        "Develops a logical",
        "Connects the analysis",
    )
    points = [p for p in points if not any(b in p for b in banned)]
    # Existing explicitly source-authored extended routes supply contextual chains.
    # No broad revision notes are used as indicative credit.
    if generic or len(points) < 3:
        cause, mechanism = TOPIC_CHAINS[question.topic_id]
        points = [
            cause,
            mechanism,
            f"Apply the stated source evidence to this task: {question.prompt}",
            "Test the mechanism against the assumptions, affected groups and time period in the source.",
        ]
    return points


def _short_extended_credit(
    question, points: list[str], source
) -> tuple[list[str], dict]:
    if question.topic_id == "3.1" and question.marks == 5:
        scheme = [
            "AO1 (1 mark): Economies of scale arise when expansion lowers long-run average cost.",
            "AO1 (1 mark): The long run permits all factors of production to vary; short-run spare-capacity use alone is not an economy of scale.",
            "AO2 (1 mark): From Extract A: An expanding manufacturer negotiates bulk-input discounts.",
            "AO2 (1 mark): From Extract A: Specialist production lines can reduce unit labour costs.",
            "AO3 (1 mark): These cost savings lower long-run average cost and, if passed on, can lower prices for consumers.",
            "Alternatively, accept one coherent source-linked diseconomy route to higher average costs and higher consumer prices within the same five-mark tariff.",
        ]
        return scheme, {"scheme_mode": "points", "credit": scheme}
    if (
        question.topic_id == "4.1"
        and question.marks == 5
        and "trade barriers" in question.prompt
        and source
        and "tariffs on manufactured products and components" in source.context
    ):
        points[1:] = [
            "Link lower component tariffs to a fall in unit costs for manufacturers using imported parts.",
            "Use stronger foreign competition to explain why firms may pass these savings on to buyers. Award one mark per distinct application to Extract A, not for quotation alone.",
            "Credit one chain covering all three groups: lower unit costs allow firms to cut prices, raising consumers' real purchasing power and potentially easing inflationary pressure across the economy. Accept another source-supported chain covering firms, consumers and the wider economy. An isolated effect on one group is insufficient.",
        ]
    if (
        question.topic_id == "1.2.4"
        and question.marks == 5
        and source
        and "vegetable harvest" in source.context
        and "Protected growers" in source.context
        and "consumers and producers" in question.prompt
    ):
        points[1:] = [
            "Link the weather-damaged harvest to less supply at each price while vegetable demand is unchanged.",
            "Use protected growers' smaller crop losses to explain why they have more of their usual harvest left to sell at the higher market price.",
            "One linked effect on both groups: the shortage raises price, reducing consumer surplus and increasing receipts per unit for growers still selling. Both groups are required for this mark. One valid producer effect suffices.",
        ]
        if "draw down stocks" in source.context:
            points[2] += (
                " Alternatively, use retailers' stocks or replacement deliveries to explain why the initial price rise facing buyers and growers may be smaller."
            )
        points[2] += (
            " Accept any two distinct applications to this market, one mark each. Quotation alone earns neither mark."
        )
    if (
        question.topic_id == "1.2.2"
        and "own-brand food" in question.prompt
        and source
        and "essential bills rise" in source.context
        and "ranges as substitutes" in source.context
    ):
        points[1:] = [
            "Apply the squeeze on purchasing power after essential bills rise to the affordability of premium food. Quoting the bills increase alone earns no mark.",
            "Use shoppers’ view of the ranges as substitutes to explain why the cheaper own-brand range is a feasible replacement. A quotation alone earns no mark.",
            "Falling real income encourages switching from premium products, raising demand for own-brand food at each price. Accept another source-supported chain only if it explains this rightward shift, not just a movement along demand.",
        ]
        if source.rows:
            points[1] = (
                "Use the fall in real income and the price gap for equal weights to "
                "explain why premium food is harder to afford as essential bills rise. "
                "Quoting the bills increase alone earns no mark."
            )
    if question.topic_id == "2.6" and "higher Bank Rate" in question.prompt:
        points = [
            points[0],
            points[1],
            "Apply the extract's mortgage or business-loan exposure to the affected households or firms.",
            "Higher debt-servicing costs reduce interest-sensitive consumption or investment; weaker aggregate demand reduces demand-pull inflation. One developed transmission route is sufficient.",
        ]
    if len(points) < 4:
        raise ValueError("Five-mark credit requires two applications and analysis")
    knowledge_name, knowledge_meaning = _knowledge_pair(
        question.topic_id, prompt=question.prompt
    )
    scheme = [
        f"AO1 (1 mark): {knowledge_name}",
        f"AO1 (1 mark): {knowledge_meaning}",
        f"AO2 (1 mark): From {question.source_reference or 'the supplied source'}: {points[1]}",
        f"AO2 (1 mark): From {question.source_reference or 'the supplied source'}: {points[2]}",
        f"AO3 (1 mark): {' '.join(points[3:])}",
    ]
    return scheme, {"scheme_mode": "points", "credit": scheme}


def _eight_mark_credit(question, points: list[str]) -> tuple[list[str], dict]:
    if len(points) == 8:
        knowledge, application, analysis, limits = (
            [points[i] for i in indexes] for indexes in ([0, 4], [1, 5], [2, 6], [3, 7])
        )
    elif len(points) == 7:
        knowledge = list(_knowledge_pair(question.topic_id, prompt=question.prompt))
        application, analysis, limits = points[1:3], points[3:5], points[5:7]
    else:
        raise ValueError(
            "Eight-mark task needs two complete source-linked credit routes"
        )
    harvest = (
        question.topic_id == "1.2.4" and "vegetable harvest" in question.source_text
    )
    evaluation_rule = (
        "Award 1 for one relevant qualification applied to the market. Award 2 for two distinct applied qualifications or one developed by explaining how the condition changes the relative effects on consumers and producers. No separate conclusion required."
        if harvest
        else "Award 2 for one developed relevant qualification, or 1 each for two distinct relevant qualifications. An overall conclusion is not required."
    )
    scheme = [
        "Point-based credit: up to 6 KAA marks plus up to 2 evaluation marks; no level bands.",
        *[
            f"{ao} (1 mark): {point}"
            for ao, group in (
                ("AO1", knowledge),
                ("AO2", application),
                ("AO3", analysis),
            )
            for point in group
        ],
        f"AO4 (up to 2 marks): {evaluation_rule}",
        *[
            f"Evaluation example (within the same 2-mark budget): {point}"
            for point in limits
        ],
        "Accept equivalent source-linked factors and reasoning within these budgets; no credit twice for the same point.",
    ]
    if harvest:
        scheme[0] += (
            " Require two distinct factors for full credit, each worth up to one AO1, one AO2 and one AO3 mark. "
            "Apply each factor to the vegetable market and cover both consumers and producers across the answer."
        )
    if (
        question.topic_id == "3.5"
        and "chef and hospitality-supervisor vacancies" in question.source_text
    ):
        scheme[0] += (
            " Require two distinct labour-market factors for full credit. "
            "Award up to one AO1, one AO2 and one AO3 mark per factor. "
            "Apply the vacancy or pay data to staffing and costs, rather than quoting figures alone."
        )
    return scheme, {
        "scheme_mode": "points",
        "credit": scheme,
        "kaa_marks": 6,
        "evaluation_marks": 2,
    }


def extended_credit(
    question, budget: dict[str, int], source=None
) -> tuple[list[str], dict]:
    if type(question.marks) is not int or question.marks not in {5, 8, 10, 12, 15, 25}:
        raise ValueError("Unsupported extended question tariff")
    if question.marks == 8 and budget.get("AO4") != 2:
        raise ValueError("Eight-mark task requires two evaluation marks")
    if any(
        type(value) is not int for value in budget.values()
    ) or budget != objective_budget(question.marks, question.command_word):
        raise ValueError(
            "Assessment objectives do not match the extended question tariff"
        )
    points = _extended_points(question, source)
    if question.marks < 8:
        return _short_extended_credit(question, points, source)
    if question.marks == 8:
        return _eight_mark_credit(question, points)
    evaluation = budget["AO4"]
    kaa = question.marks - evaluation
    bands = {
        10: [(1, 2), (3, 4), (5, 6)],
        12: [(1, 2), (3, 5), (6, 8)],
        15: [(1, 3), (4, 6), (7, 9)],
        25: [(1, 4), (5, 8), (9, 12), (13, 16)],
    }[question.marks]
    evaluation_bands = {
        2: [[1, 2]],
        4: [[1, 2], [3, 4]],
        6: [[1, 2], [3, 4], [5, 6]],
        9: [[1, 3], [4, 6], [7, 9]],
    }[evaluation]
    caps = []
    if question.source_reference:
        caps.append(
            "Highest KAA band requires relevant application of the designated source, not an unrelated example."
        )
    if re.search(r"\b(two|policies|methods|strategies)\b", question.prompt, re.I):
        caps.append(
            "Highest KAA band requires the breadth requested in the question; one route alone cannot satisfy a plural task."
        )
    if "diagram" in question.prompt.casefold():
        caps.append(
            "Highest KAA band requires a correct relevant diagram integrated into the explanation."
        )
    if question.marks == 25 and question.section in {"A", "B"}:
        caps.append(
            "For this synoptic task, the strongest answer integrates relevant microeconomic and macroeconomic effects."
        )
    kaa_descriptors = [
        "Limited relevant knowledge with isolated assertions; context is absent or incidental and causal links are missing or unreliable.",
        "Relevant knowledge is applied to the task with some causal development, but explanation or contextual support is uneven and important links remain incomplete.",
        "Accurate knowledge supports connected economic reasoning, with relevant source evidence used to explain the requested effects and sufficient breadth to address the task.",
    ]
    if len(bands) == 4:
        kaa_descriptors[-1] = (
            "Mostly accurate, contextual reasoning develops several relevant effects; some links or integration remain uneven, although the argument addresses the task coherently."
        )
        kaa_descriptors.append(
            "Precise economic reasoning is sustained throughout a coherent argument; contextual evidence supports complete causal chains and the full scope of the task is integrated."
        )
    evaluation_descriptors = [
        "A relevant qualification or alternative is identified, but its explanation is brief and its importance for this particular task is not established.",
        "Relevant qualifications are developed in context, explaining how assumptions or competing effects alter the outcome and supporting an answer to the question.",
    ]
    if len(evaluation_bands) == 3:
        evaluation_descriptors[-1] = (
            "Relevant qualifications are explained with some contextual support; competing effects are considered but their relative importance or the final judgement is uneven."
        )
        evaluation_descriptors.append(
            "Sustained contextual evaluation weighs competing effects and their importance; a reasoned judgement follows from explicit conditions, evidence and the question's focus."
        )
    points = [
        re.sub(
            r"Award 1 mark for identifying (.*?); award 2 only when the response develops",
            r"Consider \1; stronger assessment develops",
            p,
            flags=re.I,
        )
        for p in points
    ]
    scheme = [
        "Levels-based credit: use best fit separately for KAA and evaluation; the indicative examples are not a point-counting grid.",
        f"Knowledge (AO1), Application (AO2) and Analysis (AO3): 0 for no relevant credit; up to {kaa} KAA marks.",
        *[
            f"KAA {lo}-{hi} marks: {descriptor}"
            for (lo, hi), descriptor in zip(bands, kaa_descriptors, strict=True)
        ],
        f"Evaluation (AO4): 0 for no relevant assessment; up to {evaluation} marks, separately from KAA.",
        *[
            f"Evaluation {lo}-{hi} marks: {descriptor}"
            for (lo, hi), descriptor in zip(
                evaluation_bands, evaluation_descriptors, strict=True
            )
        ],
        "Indicative content: the routes below are alternatives/examples, not additive marks. Do not award the same point in two budgets.",
        "Accept an equivalent valid economic argument or evaluation when it answers this task and uses the designated evidence; the examples below are not an exhaustive checklist.",
        *caps,
        *points,
    ]
    return scheme, {
        "scheme_mode": "levels",
        "credit": points,
        "kaa_marks": kaa,
        "kaa_bands": [list(band) for band in bands],
        "evaluation_marks": evaluation,
        "evaluation_bands": evaluation_bands,
        "highest_band_conditions": caps,
        "kaa_descriptors": kaa_descriptors,
        "evaluation_descriptors": evaluation_descriptors,
    }
