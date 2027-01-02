"""Original quantitative evidence shared by the Paper 3 insert and scheme."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Indicator:
    name: str
    before: str
    after: str
    unit: str
    step: str
    meaning: str

    def observation(self, offset: int) -> str:
        shift = Decimal(self.step) * offset
        start = format(Decimal(self.before) + shift, "f")
        end = format(Decimal(self.after) + shift, "f")
        return f"{self.name} changed from {start}{self.unit} to {end}{self.unit}"


@dataclass(frozen=True)
class EvidenceProfile:
    indicators: tuple[Indicator, Indicator]
    limitation: str
    evaluation: str


# Observed baselines and changes are synthetic, not estimates for real places.
# Small same-unit offsets vary the level without reversing the direction.
_PROFILES = {
    "4.1.1": EvidenceProfile(
        (
            Indicator(
                "Median retraining time",
                "18",
                "13",
                " weeks",
                "1",
                "a shorter retraining period can reduce output lost during a switch",
            ),
            Indicator(
                "Workers reassigned within three months",
                "42",
                "54",
                "%",
                "1",
                "more rapid reassignment makes it easier to switch resources between uses",
            ),
        ),
        "The list of industries covered by the survey changed in 2026.",
        "Changes in the industries surveyed could account for some of the improvement.",
    ),
    "4.1.2": EvidenceProfile(
        (
            Indicator(
                "Median time spent comparing prices",
                "26",
                "18",
                " minutes",
                "1",
                "shorter searches are consistent with lower information costs",
            ),
            Indicator(
                "Buyers switching supplier after a comparison",
                "14",
                "22",
                "%",
                "1",
                "more switching is consistent with information changing demand across suppliers",
            ),
        ),
        "Use of the price comparison service was voluntary.",
        "People who choose to compare prices may be more willing to switch in the first place.",
    ),
    "4.1.3": EvidenceProfile(
        (
            Indicator(
                "Mean selling price",
                "24",
                "27",
                " pounds per unit",
                "1",
                "a higher price is consistent with rising demand when supply is unchanged",
            ),
            Indicator(
                "Weekly quantity sold",
                "1400",
                "1540",
                " units",
                "10",
                "higher sales alongside a higher price are consistent with a shift in demand",
            ),
        ),
        "Prices and quantities were recorded at the start and end of the period only.",
        "Two observed equilibria do not separately identify demand and supply elasticities.",
    ),
    "4.1.4": EvidenceProfile(
        (
            Indicator(
                "Output per worker-hour",
                "18",
                "22",
                " units",
                "1",
                "higher labour productivity can spread labour costs across more output",
            ),
            Indicator(
                "Real recurring cost per unit excluding installation",
                "11.4",
                "10.2",
                " pounds",
                "0.1",
                "lower recurring unit cost can improve the margin at an unchanged price",
            ),
        ),
        "Installation costs are recorded separately from recurring expenses.",
        "Recurring cost excludes installation, so it does not establish the investment's net return.",
    ),
    "4.1.5": EvidenceProfile(
        (
            Indicator(
                "Typical upfront entry cost",
                "65",
                "51",
                " thousand pounds",
                "1",
                "lower entry costs can make the threat of entry more credible",
            ),
            Indicator(
                "Incumbent real average selling price",
                "52",
                "48",
                " pounds",
                "1",
                "lower incumbent prices are consistent with competitive pressure",
            ),
        ),
        "During the same period a new supplier entered the market and household incomes rose.",
        "The price fall could also reflect lower costs or a change in demand.",
    ),
    "4.1.6": EvidenceProfile(
        (
            Indicator(
                "Revenue added by an additional trained worker-hour",
                "38",
                "46",
                " pounds",
                "1",
                "higher marginal revenue product raises what firms can afford to pay for labour",
            ),
            Indicator(
                "Advertised vacant trained posts",
                "120",
                "152",
                " posts",
                "2",
                "more vacancies may indicate stronger demand for trained labour",
            ),
        ),
        "The survey recorded advertised vacancies on the first working day of each month.",
        "Vacancies do not show how many workers were hired or whether labour supply also changed.",
    ),
    "4.1.7": EvidenceProfile(
        (
            Indicator(
                "Gini coefficient of disposable income",
                "0.42",
                "0.37",
                "",
                "0.01",
                "a lower coefficient indicates less unequal disposable incomes",
            ),
            Indicator(
                "Disposable-income share of the poorest fifth",
                "7.0",
                "9.0",
                "%",
                "0.1",
                "a higher share for the lowest-income fifth supports the distributional change",
            ),
        ),
        "The survey also recorded changes in working hours and hourly earnings.",
        "A before-and-after comparison cannot isolate the tax and transfer reform from changes in earnings or employment.",
    ),
    "4.1.8": EvidenceProfile(
        (
            Indicator(
                "Estimated external damage per extra unit",
                "4.8",
                "6.1",
                " pounds",
                "0.1",
                "a positive damage estimate indicates a gap between marginal private and social cost",
            ),
            Indicator(
                "Observed output above the modelled social optimum",
                "210",
                "260",
                " units per month",
                "5",
                "the estimated gap is consistent with overproduction under the model",
            ),
        ),
        "Estimates of external damage use the average of two valuation surveys.",
        "The estimated social optimum depends on how external damage is valued.",
    ),
    "4.2.1": EvidenceProfile(
        (
            Indicator(
                "Real GDP per head",
                "26300",
                "28400",
                " pounds per person",
                "100",
                "higher real output per person is consistent with higher average material resources",
            ),
            Indicator(
                "Real median disposable household income",
                "24200",
                "24500",
                " pounds",
                "100",
                "median household income grew at a lower percentage rate than real output per person",
            ),
        ),
        "The accounts cover paid activity and exclude changes in air quality.",
        "Neither income measure captures unpaid activity or environmental quality.",
    ),
    "4.2.2": EvidenceProfile(
        (
            Indicator(
                "Additional autonomous investment against baseline",
                "0",
                "48",
                " million pounds per year",
                "0",
                "the additional investment is the initial injection",
            ),
            Indicator(
                "Real output above the same baseline",
                "0",
                "72",
                " million pounds per year",
                "0",
                "a larger rise in real output than the initial injection is consistent with a multiplier",
            ),
        ),
        "The common baseline is estimated from the previous five years of data.",
        "The common baseline is estimated; other demand changes or supply responses could affect the comparison.",
    ),
    "4.2.3": EvidenceProfile(
        (
            Indicator(
                "Real household consumption index",
                "106",
                "101",
                "",
                "1",
                "falling consumption reduces aggregate demand, other things equal",
            ),
            Indicator(
                "Unemployment rate",
                "4.4",
                "5.3",
                "%",
                "0.1",
                "rising unemployment is consistent with weaker aggregate demand",
            ),
        ),
        "The unemployment figures combine all reported reasons for being out of work.",
        "The unemployment rate includes structural and frictional unemployment as well as cyclical unemployment.",
    ),
    "4.2.4": EvidenceProfile(
        (
            Indicator(
                "Policy interest rate",
                "2.0",
                "4.0",
                "%",
                "0.1",
                "higher rates can raise the cost of borrowing",
            ),
            Indicator(
                "Real purchases financed by new consumer borrowing",
                "460",
                "405",
                " million pounds per year",
                "5",
                "lower credit-financed spending is consistent with a weaker demand channel",
            ),
        ),
        "Lenders changed their eligibility rules during the study period.",
        "Credit conditions and disposable income may also have changed.",
    ),
    "4.2.5": EvidenceProfile(
        (
            Indicator(
                "Real output per hour in participating industries",
                "39",
                "44",
                " pounds",
                "1",
                "higher output per hour is consistent with improved labour productivity",
            ),
            Indicator(
                "Average freight journey time on improved routes",
                "76",
                "65",
                " minutes",
                "1",
                "shorter journeys can reduce transport bottlenecks and costs",
            ),
        ),
        "The pilot covered two industries and three freight routes.",
        "Participating industries and routes may not represent the wider economy.",
    ),
    "4.2.6": EvidenceProfile(
        (
            Indicator(
                "Trade-weighted exchange-rate index",
                "104",
                "94",
                "",
                "1",
                "the fall indicates a depreciation against the trading-partner basket",
            ),
            Indicator(
                "Real net exports",
                "-110",
                "-82",
                " million pounds per year",
                "2",
                "a smaller real trade deficit is consistent with an improvement after contracts reset",
            ),
        ),
        "The trade statistics record values at constant prices for the two years only.",
        "Foreign demand and domestic spending could also change real net exports; the figures do not identify elasticities.",
    ),
}


@dataclass(frozen=True)
class InvestigationEvidence:
    observations: tuple[str, str]
    interpretations: tuple[str, str]
    limitation: str
    evaluation: str

    @property
    def source_text(self) -> str:
        return (
            "Observed comparisons between 2024 and 2028: "
            f"{self.observations[0]}. {self.observations[1]}. {self.limitation}"
        )

    @property
    def marking_points(self) -> list[str]:
        return [
            f"{observation}; {meaning}."
            for observation, meaning in zip(
                self.observations, self.interpretations, strict=True
            )
        ] + [
            f"{self.limitation} {self.evaluation} The comparison does not by itself demonstrate causation."
        ]


def investigation_for(topic_id: str, case_id: int) -> InvestigationEvidence:
    profile = _PROFILES[topic_id]
    first, second = profile.indicators
    offset = case_id % 5 - 2
    return InvestigationEvidence(
        (first.observation(offset), second.observation(-offset)),
        (first.meaning, second.meaning),
        profile.limitation,
        profile.evaluation,
    )
