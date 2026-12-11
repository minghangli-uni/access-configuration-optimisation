import pytest

from access.optimisation.accounting import YearBudget
from access.optimisation.objectives import (
    Objectives,
    YearEstimate,
    choose_answers,
    cost_limit,
    final_check_year_error_pct,
    meets_cheapest,
    meets_fastest,
    relative_year,
)

PRODUCTION = "production"

# Invented configurations, relative to production (speed 1, cost 1):
CHEAP = YearEstimate("cheap", speed=1.20, cost=0.90)  # faster and cheaper: the cheapest answer
TOO_SLOW = YearEstimate("too_slow", speed=0.98, cost=0.70)  # cheapest of all, but slower than production
MID = YearEstimate("mid", speed=1.50, cost=0.98)  # within the cheapest answer's cost + 10 % (0.99)
FAST = YearEstimate("fast", speed=1.80, cost=1.08)  # within production's cost + 10 %, not the cheapest answer's
TOO_COSTLY = YearEstimate("too_costly", speed=2.00, cost=1.15)  # fastest of all, but +15 % cost
ALL = [CHEAP, TOO_SLOW, MID, FAST, TOO_COSTLY]


def test_relative_year():
    production = YearBudget(ordinary_s=8000.0, events_s=1000.0, outside_loop_s=1000.0, jobs=5.0, ncpus=100)
    other = YearBudget(ordinary_s=6000.0, events_s=1000.0, outside_loop_s=1000.0, jobs=5.0, ncpus=120)
    estimate = relative_year("other", other, production)
    assert estimate.speed == pytest.approx(10000.0 / 8000.0)
    assert estimate.cost == pytest.approx(120 * 8000.0 / (100 * 10000.0))
    assert estimate.faster_pct == pytest.approx(25.0)
    assert estimate.cost_pct == pytest.approx(-4.0)
    assert not estimate.measured


def test_the_two_answers():
    """The cheapest answer costs 0.90, so the fastest answer may cost at most 0.90 x 1.10 = 0.99."""
    answers = choose_answers(ALL, PRODUCTION)
    assert answers.cheapest == "cheap"
    assert answers.cost_limit == pytest.approx(0.99)
    assert answers.fastest == "mid"


def test_the_limit_is_measured_from_the_cheapest_answer_not_from_production():
    """Measured from production (1.10), 'fast' at 1.08 would be the fastest answer; from the cheapest it is not."""
    assert FAST.cost <= 1.10
    assert not meets_fastest(FAST, cost_limit(CHEAP, Objectives()))
    assert choose_answers(ALL, PRODUCTION).fastest != "fast"


def test_answers_do_not_depend_on_the_order():
    assert choose_answers(reversed(ALL), PRODUCTION) == choose_answers(ALL, PRODUCTION)


def test_production_is_the_answer_when_nothing_beats_it():
    """Production is the cheapest (cost 1); its limit 1.10 leaves 'too_costly' (1.15) out."""
    answers = choose_answers([TOO_SLOW, TOO_COSTLY], PRODUCTION)
    assert answers.cheapest == PRODUCTION
    assert answers.fastest == PRODUCTION
    assert answers.cost_limit == pytest.approx(1.10)


def test_a_required_speed_up_moves_both_answers():
    """With 60 % faster required, 'fast' (+80 %) is the cheapest; its limit 1.08 x 1.10 = 1.188 admits 'too_costly'."""
    answers = choose_answers(ALL, PRODUCTION, Objectives(min_speed_pct=60.0))
    assert answers.cheapest == "fast"
    assert answers.fastest == "too_costly"


def test_production_is_returned_when_no_configuration_meets_the_cheapest_constraint():
    answers = choose_answers([CHEAP], PRODUCTION, Objectives(min_speed_pct=50.0))
    assert answers.cheapest == PRODUCTION
    assert answers.fastest == "cheap"  # cost 0.90 is within production's 1.10


def test_a_wider_allowance_admits_a_costlier_answer():
    assert choose_answers(ALL, PRODUCTION, Objectives(cost_allowance_pct=25.0)).fastest == "fast"  # limit 1.125
    assert choose_answers(ALL, PRODUCTION, Objectives(cost_allowance_pct=30.0)).fastest == "too_costly"  # 1.17


def test_a_confirmed_answer_is_kept_against_a_change_the_noise_cannot_resolve():
    """'cheaper' undercuts the confirmed 'cheap' by 0.6 %: within a 2 % resolution 'cheap' stays; the two are tied."""
    cheaper = YearEstimate("cheaper", speed=1.21, cost=0.8946)
    answers = choose_answers([CHEAP, cheaper, MID], PRODUCTION, confirmed={"cheap"}, resolve_pct=2.0)
    assert answers.cheapest == "cheap"
    assert answers.tied_cheapest == ("cheaper",)


def test_a_confirmed_answer_gives_way_to_a_resolved_improvement():
    cheaper = YearEstimate("cheaper", speed=1.21, cost=0.8946)
    answers = choose_answers([CHEAP, cheaper, MID], PRODUCTION, confirmed={"cheap"}, resolve_pct=0.5)
    assert answers.cheapest == "cheaper"
    assert answers.tied_cheapest == ()


def test_a_confirmed_fastest_answer_is_kept_and_close_ones_are_tied():
    """'quicker' is 1 % faster than the confirmed 'mid': within 2 % 'mid' stays and 'quicker' is reported as tied."""
    quicker = YearEstimate("quicker", speed=1.515, cost=0.985)
    answers = choose_answers([CHEAP, MID, quicker], PRODUCTION, confirmed={"mid"}, resolve_pct=2.0)
    assert answers.fastest == "mid"
    assert answers.tied_fastest == ("quicker",)
    assert choose_answers([CHEAP, MID, quicker], PRODUCTION).fastest == "quicker"  # nothing confirmed


def test_a_speed_exactly_at_the_required_speed_up_qualifies():
    """1.2 is exactly 20 % faster; computed as a percentage it would read 19.999999999999996 and fail."""
    assert meets_cheapest(YearEstimate("x", speed=1.2, cost=0.9), Objectives(min_speed_pct=20.0))
    assert not meets_cheapest(YearEstimate("x", speed=1.19, cost=0.9), Objectives(min_speed_pct=20.0))


def test_a_tie_list_leaves_out_the_other_answer():
    """'a' is the cheapest and 'b' the fastest, 1 % apart in each: neither is listed as tied with the other."""
    a = YearEstimate("a", speed=1.50, cost=0.900)
    b = YearEstimate("b", speed=1.51, cost=0.905)
    answers = choose_answers([a, b], PRODUCTION, resolve_pct=2.0)
    assert (answers.cheapest, answers.fastest) == ("a", "b")
    assert answers.tied_cheapest == ()
    assert answers.tied_fastest == ()


def test_no_ties_are_reported_without_a_resolution():
    answers = choose_answers(ALL, PRODUCTION)
    assert answers.tied_cheapest == ()
    assert answers.tied_fastest == ()


def test_ties_go_to_the_better_other_measure_then_the_key():
    cheap_slow = YearEstimate("b_slow", speed=1.10, cost=0.90)
    cheap_fast = YearEstimate("a_fast", speed=1.30, cost=0.90)
    assert choose_answers([cheap_slow, cheap_fast], PRODUCTION).cheapest == "a_fast"
    twin_a, twin_b = YearEstimate("twin_a", 1.5, 0.95), YearEstimate("twin_b", 1.5, 0.95)
    assert choose_answers([twin_b, twin_a], PRODUCTION).fastest == "twin_a"


def test_meets_cheapest():
    assert meets_cheapest(CHEAP, Objectives())
    assert not meets_cheapest(TOO_SLOW, Objectives())
    assert not meets_cheapest(CHEAP, Objectives(min_speed_pct=25.0))


def test_duplicate_keys_are_rejected():
    with pytest.raises(ValueError):
        choose_answers([CHEAP, CHEAP], PRODUCTION)


def test_estimates_must_be_positive():
    with pytest.raises(ValueError):
        YearEstimate("broken", speed=0.0, cost=1.0)


def test_year_error_is_the_largest_underestimate():
    """'a' came out 3.5 points dearer than estimated, 'b' 0.5 points: the error is 3.5."""
    assert final_check_year_error_pct({"a": -1.5, "b": -10.0}, {"a": 2.0, "b": -9.5}) == pytest.approx(3.5)


def test_year_error_ignores_overestimates_and_unmatched_configurations():
    assert final_check_year_error_pct({"a": 5.0}, {"a": 3.0, "b": 50.0}) == 0.0
    assert final_check_year_error_pct({}, {}) == 0.0


def test_an_answer_that_fails_its_final_check_is_replaced_by_the_next():
    """
    The cheapest answer costs 0.90, so the limit is 0.99. 'a' was estimated at 0.985 and became the fastest answer;
    its final check measured 1.02, over the limit, and 3.5 points dearer than estimated. With that error, estimated
    years must stay below 0.99 - 0.035 = 0.955: 'b' (0.97) is out and 'c' (0.94) is the new fastest answer.
    """
    a_estimated = YearEstimate("a", speed=1.60, cost=0.985)
    b = YearEstimate("b", speed=1.45, cost=0.97)
    c = YearEstimate("c", speed=1.35, cost=0.94)
    assert choose_answers([CHEAP, a_estimated, b, c], PRODUCTION).fastest == "a"
    a_measured = YearEstimate("a", speed=1.55, cost=1.02, measured=True)
    error = final_check_year_error_pct({"a": a_estimated.cost_pct}, {"a": a_measured.cost_pct})
    assert error == pytest.approx(3.5)
    assert choose_answers([CHEAP, a_measured, b, c], PRODUCTION).fastest == "b"  # without the error
    assert choose_answers([CHEAP, a_measured, b, c], PRODUCTION, year_error_pct=error).fastest == "c"


def test_a_measured_year_is_judged_against_the_limit_itself():
    """A final-checked 0.985 is within 0.99 even with a 3.5-point error; an estimated 0.985 is not."""
    measured = YearEstimate("m", speed=1.60, cost=0.985, measured=True)
    estimated = YearEstimate("m", speed=1.60, cost=0.985)
    assert meets_fastest(measured, 0.99, year_error_pct=3.5)
    assert not meets_fastest(estimated, 0.99, year_error_pct=3.5)


def test_a_cheapest_answer_slower_in_its_final_check_loses_its_role():
    """'cheap' measured 1 % slower than production in its final check: 'mid' (0.98) becomes the cheapest answer."""
    cheap_measured = YearEstimate("cheap", speed=0.99, cost=0.90, measured=True)
    answers = choose_answers([cheap_measured, MID], PRODUCTION)
    assert answers.cheapest == "mid"
    assert answers.cost_limit == pytest.approx(0.98 * 1.10)


def test_the_cheapest_answer_is_the_fastest_when_nothing_fits_under_the_limit():
    """An estimated cheapest at 0.50 has a limit of 0.55; a 10-point year error leaves 0.45, which nothing meets."""
    answers = choose_answers([YearEstimate("cheap", speed=1.2, cost=0.5)], PRODUCTION, year_error_pct=10.0)
    assert answers.cheapest == "cheap"
    assert answers.fastest == "cheap"


def test_a_slower_configuration_does_not_replace_a_cheapest_answer_missing_its_usable_limit():
    """
    The year error can take an estimated cheapest answer above its own usable limit, but it stays a candidate for
    the fastest answer, so a cheaper but slower configuration does not become the fastest answer.

    "cheap" (speed 1.2, cost 0.50) has a limit of 0.55, and a 10-point error leaves 0.45 for estimated years.
    "slow" (speed 0.9, cost 0.40) is under that, but it is slower than production and than the cheapest answer.
    """
    estimates = [YearEstimate("cheap", speed=1.2, cost=0.5), YearEstimate("slow", speed=0.9, cost=0.4)]
    answers = choose_answers(estimates, PRODUCTION, year_error_pct=10.0)
    assert answers.cheapest == "cheap"
    assert answers.fastest == "cheap"


def test_a_faster_measured_configuration_still_wins_when_the_cheapest_is_out_of_the_pool():
    """
    With the cheapest answer above its usable limit, a faster configuration whose year was measured is judged against
    the limit itself (0.55), so "quick" (speed 1.4, measured cost 0.53) is the fastest answer. This guards against
    falling back to the cheapest answer whenever it misses its usable limit.
    """
    estimates = [
        YearEstimate("cheap", speed=1.2, cost=0.5),
        YearEstimate("slow", speed=0.9, cost=0.4),
        YearEstimate("quick", speed=1.4, cost=0.53, measured=True),
    ]
    answers = choose_answers(estimates, PRODUCTION, year_error_pct=10.0)
    assert answers.cheapest == "cheap"
    assert answers.fastest == "quick"


def test_without_a_year_error_a_confirmed_fastest_answer_within_the_noise_of_the_cheapest_is_kept():
    """
    "x" (speed 1.19) is confirmed; "f" (1.21) beats it by 1.7 %, within a 3 % resolution, so "x" stays the fastest
    answer although it is 0.8 % slower than the cheapest answer "c" (1.20): the noise cannot resolve either gap.
    """
    estimates = [
        YearEstimate("c", speed=1.20, cost=0.50),
        YearEstimate("x", speed=1.19, cost=0.52),
        YearEstimate("f", speed=1.21, cost=0.54),
    ]
    answers = choose_answers(estimates, PRODUCTION, confirmed={"x"}, resolve_pct=3.0)
    assert answers.cheapest == "c"
    assert answers.fastest == "x"
    assert answers.tied_fastest == ("f",)
