"""Verify the economic relationships visible in the rendered diagrams."""

import numpy as np
import pytest

from Backend.Core.overlay import graphs
from tests.test_macro_graph_geometry import at, capture


@pytest.mark.parametrize("gini", [0.0, 0.32, 0.75])
def test_lorenz_area_matches_stated_gini(monkeypatch, gini):
    result = capture(monkeypatch, graphs.lorenz_curve, gini=gini)
    x, y = result["lines"]["Lorenz curve"].T / 100
    assert 1 - 2 * np.trapezoid(y, x) == pytest.approx(gini, abs=0.00005)


@pytest.mark.parametrize("peak", [50, 37.5, 65])
def test_laffer_peak_is_on_the_requested_rate(monkeypatch, peak):
    params = {} if peak == 50 else {"revenue_peak_rate": peak}
    result = capture(monkeypatch, graphs.laffer_curve, params=params)
    assert result["markers"][0][0][0] == pytest.approx(peak)


def test_normal_profit_at_minimum_average_cost(monkeypatch):
    result = capture(
        monkeypatch, graphs.perfect_competition_diagram, price=43, q_firm=85
    )
    assert result["markers"][0][0] == pytest.approx([85, 43])
    mc, ac = result["lines"]["MC"], result["lines"]["AC"]
    assert np.min(ac[:, 1]) == pytest.approx(43)
    assert at(mc, 85) == pytest.approx(at(ac, 85))
    assert at(mc, 84) < 43 < at(mc, 86)


def test_monopoly_sets_output_where_marginal_curves_cross(monkeypatch):
    result = capture(monkeypatch, graphs.monopoly_diagram, price=95, quantity=64)
    assert result["markers"][0][0] == pytest.approx([64, 95])
    lines = result["lines"]
    assert at(lines["AR (Demand)"], 64) == pytest.approx(95)
    assert at(lines["MC"], 64) == pytest.approx(at(lines["MR"], 64))


def test_market_equilibrium_uses_both_slopes(monkeypatch):
    result = capture(
        monkeypatch,
        graphs.demand_supply_diagram,
        eq_quantity=260,
        eq_price=100,
        demand_slope=0.4,
        supply_slope=0.2,
    )
    assert result["markers"][0][0] == pytest.approx([260, 100])
    assert at(result["lines"]["D"], 270) == pytest.approx(96)
    assert at(result["lines"]["S"], 270) == pytest.approx(102)


@pytest.mark.parametrize(
    "function,params",
    [
        (graphs.lorenz_curve, {"gini": 1}),
        (graphs.laffer_curve, {"revenue_peak_rate": 0}),
        (graphs.demand_supply_diagram, {"eq_quantity": 0}),
        (graphs.monopoly_diagram, {"price": float("inf")}),
        (graphs.perfect_competition_diagram, {"price": True}),
    ],
)
def test_invalid_parameters_refuse_before_plotting(monkeypatch, function, params):
    monkeypatch.setattr(
        graphs, "_ax", lambda: pytest.fail("Invalid geometry reached axes")
    )
    with pytest.raises(ValueError):
        function(params=params)


def test_profit_and_revenue_maximising_outputs_are_distinct(monkeypatch):
    result = capture(monkeypatch, graphs.mr_mc_ac_diagram)
    lines = result["lines"]
    quantity, price = result["markers"][0][0]
    assert at(lines["AR"], quantity) == pytest.approx(price)
    assert at(lines["MC"], quantity) == pytest.approx(at(lines["MR"], quantity))
    assert at(lines["AC"], quantity) == pytest.approx(82)
    mr = lines["MR"]
    revenue_max = mr[np.argmin(np.abs(mr[:, 1])), 0]
    assert at(mr, revenue_max) == pytest.approx(0)
    assert revenue_max > quantity
