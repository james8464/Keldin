# Each Themes decision owns the evidence and credit for one extract.

from dataclasses import dataclass

FIGURE_READINGS_LAYOUT = "ocr-themes-figure-readings-v1"


@dataclass(frozen=True)
class Decision:
    topic_id: str
    title: str
    policy: str
    outcome: str
    fact: str
    proposal: str
    constraint: str
    knowledge: str
    mechanism: str
    evaluation: str
    judgement: str

    def prompt(self, index: int) -> str:
        return (
            f"Using Extract {index}, evaluate whether the {self.policy} would "
            f"{self.outcome}."
        )

    def extract(self, index: int, evidence: str) -> str:
        return (
            f"Extract {index}: {self.title}. {self.fact} "
            f"{evidence}"
            f"<br/><br/>Policymakers propose the {self.policy} to {self.outcome}. "
            f"{self.proposal} {self.constraint}"
        )

    def guidance(self, index: int) -> list[str]:
        return [
            f"AO1: {self.knowledge}",
            f"AO2 (Extract {index}): {self.fact}",
            f"AO3, one analysis of the {self.policy}: {self.mechanism}",
            f"AO4, evaluation: {self.evaluation}",
            f"AO4, one supported judgement: {self.judgement}",
        ]


@dataclass(frozen=True)
class TrendEvidence:
    label: str
    measure: str
    rising_source: str
    falling_source: str
    rise_mechanism: str
    fall_mechanism: str
    rise_explanation: str
    fall_explanation: str

    def observations(self, first_year: str, last_year: str) -> str:
        return (
            f"The {self.label.lower()} measures {self.measure}. "
            f"From {first_year} to {last_year}, {self.rising_source}; "
            f"{self.falling_source}."
        )

    def mechanism(self, start: float, end: float) -> str:
        if end > start:
            return self.rise_mechanism
        if end < start:
            return self.fall_mechanism
        return (
            f"{self.rise_mechanism} {self.fall_mechanism} "
            "Equal opposing effects can leave the total unchanged."
        )

    def example(self, start: float, end: float) -> str:
        if end > start:
            return self.rise_explanation
        if end < start:
            return self.fall_explanation
        return (
            f"{self.rise_explanation} {self.fall_explanation} "
            "The two effects could offset one another over the period."
        )


@dataclass(frozen=True)
class Theme:
    title: str
    decisions: tuple[Decision, Decision, Decision]
    comparison_labels: tuple[str, str]
    opening_trend: TrendEvidence


_THEMES = (
    Theme(
        "Home energy upgrades",
        (
            Decision(
                topic_id="micro-6",
                title="A rebate for home insulation",
                policy="installation rebate",
                outcome="reduce household heating emissions",
                fact="A survey found that 36% of homes in the area have uninsulated lofts.",
                proposal="The council would reimburse 40% of the installation cost in homes that still use gas boilers.",
                constraint="Suppliers report that there are few qualified installers and landlords pay for work while tenants pay fuel bills.",
                knowledge="A positive external benefit arises when an action benefits third parties who do not pay for it.",
                mechanism="The rebate lowers the private cost of insulation. More insulated homes need less gas to reach the same temperature, reducing emissions imposed on others.",
                evaluation="With scarce installer capacity, the subsidy may raise quoted prices rather than installations. Households may also use some of the energy saving to heat their homes more.",
                judgement="The rebate is more likely to cut emissions if it pays for upgrades that would not happen anyway and installer capacity expands.",
            ),
            Decision(
                topic_id="macro-3",
                title="Skills for energy upgrades",
                policy="training grant",
                outcome="increase productive capacity",
                fact="Local colleges estimate that 240 applicants met the entry requirements last year, but only 90 received a place.",
                proposal="The grant pays for more supervised college places in insulation and heating installation.",
                constraint="Placements depend on local firms providing supervisors. Some qualified workers take jobs in other regions.",
                knowledge="Productive capacity is the output an economy can sustain with its available resources and technology.",
                mechanism="More trained workers can complete more jobs with the existing stock of equipment. If training also raises output per worker, potential output rises rather than only current spending.",
                evaluation="Diverting experienced installers to supervise trainees may temporarily cut output. The increase in capacity is smaller if trainees would have qualified elsewhere or leave the region.",
                judgement="The grant is likely to raise long-run capacity only if placements are additional and a substantial share of graduates stays in the local industry.",
            ),
            Decision(
                topic_id="micro-5",
                title="Where installers take jobs",
                policy="rural wage supplement",
                outcome="make more installers available in remote areas",
                fact="An employer survey found that 22 of 60 advertised rural installation posts remained open after three months.",
                proposal="The supplement raises pay for installation work in sparsely populated districts.",
                constraint="Most vacant posts require driving between homes. Workers cited travel time as well as pay.",
                knowledge="The supply of labour to an area depends on pay and non-wage conditions relative to alternatives.",
                mechanism="Higher hourly pay increases the reward for taking rural work relative to urban work and can raise the local supply of labour.",
                evaluation="The subsidy may simply draw installers out of other shortage areas or pay workers who would have taken the job anyway. Long journeys still reduce the effective wage.",
                judgement="The supplement is most useful where the pay gap drives vacancies, but travel support may matter more in the most isolated districts.",
            ),
        ),
        ("Vacancy index for skilled installers", "Rural travel-time index"),
        TrendEvidence(
            label="Loft insulation uptake index",
            measure="the number of households completing a loft insulation upgrade each year",
            rising_source="a local buying group negotiated lower installation quotes in some districts",
            falling_source="owners in other districts reported high installation quotes",
            rise_mechanism="Lower private installation costs increase the net benefit of an upgrade and encourage more households to install insulation.",
            fall_mechanism="Higher private installation costs reduce the net benefit of an upgrade and can deter households from installing insulation.",
            rise_explanation="The buying group could have lowered upfront costs enough for more households to complete upgrades.",
            fall_explanation="High installation quotes could have led households to delay work, reducing the number of completed upgrades.",
        ),
    ),
    Theme(
        "Island ferry links",
        (
            Decision(
                topic_id="micro-2",
                title="Passenger fares and spare seats",
                policy="off-peak fare cap",
                outcome="improve island residents’ access to ferry travel",
                fact="The operator reports that weekday midday sailings fill 58% of seats, compared with 91% at peak times.",
                proposal="The authority would limit the fare paid by island residents on weekday midday trips.",
                constraint="The operator receives no automatic compensation for ticket revenue lost under the cap.",
                knowledge="A price ceiling is binding if it is set below the price the market would otherwise charge.",
                mechanism="A binding cap lowers the price for off-peak passengers. Spare seats can accommodate extra trips initially with little additional operating cost.",
                evaluation="Spare midday seats make gains more likely for flexible travellers than for residents tied to peak departures. Without compensation, lost sailings could outweigh fare savings if revenue falls below operating costs.",
                judgement="The cap can improve access where residents switch to sailings with sustained spare capacity and the operator can keep running them.",
            ),
            Decision(
                topic_id="macro-4",
                title="Small exporters and ferry freight",
                policy="export consolidation hub",
                outcome="increase regional export volumes",
                fact="In a survey of 80 small exporters, 31 reported paying for part-empty freight units.",
                proposal="A shared hub would combine outbound shipments before loading and pass savings on through lower freight charges.",
                constraint="Some goods need chilled storage, and departures may be less frequent if shipments wait to be combined.",
                knowledge="Price competitiveness depends on the price of exports relative to substitute goods sold in the destination market.",
                mechanism="Sharing freight space reduces the transport cost per unit. If exporters pass the saving through and foreign demand responds, export volumes rise.",
                evaluation="Savings may be absorbed by carriers or exporters instead of lowering prices. Delays can also make island produce less attractive, especially for perishable goods.",
                judgement="The hub is most likely to increase export volumes for regular shipments whose cost savings outweigh any loss of speed.",
            ),
            Decision(
                topic_id="micro-4",
                title="Competition for ferry slots",
                policy="reserved berth window",
                outcome="increase competition on the ferry route",
                fact="The incumbent holds all eight morning departure slots at the only vehicle berth.",
                proposal="The harbour authority would reserve one morning berth slot for a new operator.",
                constraint="A new operator would still have to secure finance for a vessel and find enough customers to cover fixed costs.",
                knowledge="A barrier to entry is an obstacle that makes it harder for a new supplier to enter a market.",
                mechanism="Access to a commercially useful slot removes one barrier to entry. An entrant or credible threat of entry can put pressure on fares and service quality.",
                evaluation="One slot may be too little for a competitive timetable or to spread fixed costs. Reserving it could leave capacity idle if no entrant is viable.",
                judgement="The reservation helps if berth access is the binding entry barrier; it will achieve little if vessel finance or insufficient demand is the bigger constraint.",
            ),
        ),
        ("Freight cost index", "Sailing frequency index"),
        TrendEvidence(
            label="Ferry journeys index",
            measure="the annual number of passenger journeys on the ferry route",
            rising_source="new bus connections improved access to the ferry terminal",
            falling_source="some island residents switched to remote work. The index does not distinguish residents from visitors or identify why journeys changed",
            rise_mechanism="Easier access shifts the demand curve for ferry journeys to the right, increasing journeys demanded at an unchanged fare.",
            fall_mechanism="Less need to travel shifts the demand curve for ferry journeys to the left, reducing journeys demanded at an unchanged fare.",
            rise_explanation="The new bus connections could have made the crossing more attractive by reducing the time or inconvenience of getting to the ferry terminal.",
            fall_explanation="Remote work could have removed the need for some commuting trips and reduced passenger journeys.",
        ),
    ),
)


def theme_for_seed(seed: int) -> Theme:
    return _THEMES[seed % len(_THEMES)]
