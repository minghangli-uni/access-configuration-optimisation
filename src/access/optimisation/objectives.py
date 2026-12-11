"""
The two answers of an optimisation, and the rule that picks them.

Every configuration is judged on a model year against production's present configuration:

- **cheapest:** the lowest cost per model year among configurations that are not slower than production
  (by at least ``min_speed_pct``);
- **fastest:** the highest speed among configurations whose cost per model year is at most
  ``cost_allowance_pct`` above the cheapest answer's.

The cheapest answer is chosen first, because the fastest answer's cost limit is measured from it. A
confirmed answer is kept unless another configuration beats it by more than the noise can resolve;
configurations that close are reported as tied with it.

A year is measured when a final check ran the configuration with full output; otherwise it is estimated from
test runs. Estimated years have been seen to be too cheap, so after a final check the fastest answer's limit for
estimated years is reduced by the year error, the largest amount by which a final check's cost came out above the
estimate for the same configuration. A measured year is judged against the limit itself. A cheapest answer whose
final check is slower than production simply fails the cheapest answer's constraint.

The cheapest answer is always a candidate for the fastest answer. Once the year error is taken off, an estimated
cheapest answer can miss its own usable limit; it stays a candidate all the same, so a cheaper but slower
configuration cannot win on speed. When nothing faster qualifies, the cheapest answer is also the fastest.

With the default constraints, production's own configuration meets both, so it is the answer when nothing
better is known. When no configuration meets the cheapest answer's constraint, production's key is returned.
See docs/design.md, section 3.
"""

from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass

from access.optimisation.accounting import YearBudget


@dataclass(frozen=True)
class Objectives:
    """
    The constraints of the two answers.

    Attributes:
        cost_allowance_pct: How much more a model year of the fastest answer may cost than the cheapest answer's [%].
        min_speed_pct: How much faster a model year of the cheapest answer must be than production's [%].
            0 means not slower.
    """

    cost_allowance_pct: float = 10.0
    min_speed_pct: float = 0.0


@dataclass(frozen=True)
class YearEstimate:
    """
    A configuration's model year relative to production's.

    Attributes:
        key: The configuration's name.
        speed: Production's walltime per year divided by this configuration's (production = 1; larger is faster).
        cost: This configuration's core-hours per year divided by production's (production = 1).
        measured: True if a final check measured the year; False if it is estimated from test runs or predicted.
    """

    key: str
    speed: float
    cost: float
    measured: bool = False

    def __post_init__(self):
        if self.speed <= 0 or self.cost <= 0:
            raise ValueError(f"{self.key}: speed and cost must be positive, not {self.speed} and {self.cost}")

    @property
    def faster_pct(self) -> float:
        """How much faster a model year is than production's [%]."""
        return 100.0 * (self.speed - 1.0)

    @property
    def cost_pct(self) -> float:
        """How much more a model year costs than production's [%]."""
        return 100.0 * (self.cost - 1.0)


@dataclass(frozen=True)
class Answers:
    """
    The two answers.

    Attributes:
        cheapest: Key of the cheapest answer (production's key when nothing meets its constraint).
        fastest: Key of the fastest answer.
        cost_limit: The fastest answer's cost limit, a year's cost relative to production's (production = 1).
        tied_cheapest: Other configurations within the resolution of the cheapest answer's cost, answers left out.
        tied_fastest: Other configurations within the resolution of the fastest answer's speed, answers left out.
    """

    cheapest: str
    fastest: str
    cost_limit: float
    tied_cheapest: tuple[str, ...] = ()
    tied_fastest: tuple[str, ...] = ()


def relative_year(key: str, year: YearBudget, production: YearBudget, measured: bool = False) -> YearEstimate:
    """A configuration's year as a ``YearEstimate`` against production's year."""
    return YearEstimate(
        key=key,
        speed=production.walltime_s / year.walltime_s,
        cost=year.core_hours / production.core_hours,
        measured=measured,
    )


def meets_cheapest(estimate: YearEstimate, objectives: Objectives) -> bool:
    """Whether a configuration may be the cheapest answer: its year is fast enough (speeds compared as ratios)."""
    return estimate.speed >= 1.0 + objectives.min_speed_pct / 100.0


def cost_limit(cheapest: YearEstimate, objectives: Objectives) -> float:
    """The fastest answer's cost limit: the cheapest answer's cost per year plus the allowance (production = 1)."""
    return cheapest.cost * (1.0 + objectives.cost_allowance_pct / 100.0)


def meets_fastest(estimate: YearEstimate, limit: float, year_error_pct: float = 0.0) -> bool:
    """
    Whether a configuration may be the fastest answer: its year costs no more than the limit.

    An estimated year must stay ``year_error_pct`` points (of production's cost) below the limit; a measured one only
    within it.
    """
    return estimate.cost <= limit - (0.0 if estimate.measured else year_error_pct / 100.0)


def final_check_year_error_pct(
    estimated_cost_pct: Mapping[str, float], measured_cost_pct: Mapping[str, float]
) -> float:
    """
    How much too cheap the estimated years were: the largest amount by which a final check's measured cost exceeded
    the cost estimated for the same configuration from its test runs [percentage points of production's cost], or 0.

    Args:
        estimated_cost_pct: Cost per model year against production estimated from test runs, by configuration [%].
        measured_cost_pct: Cost per model year against production measured by final checks, by configuration [%].
    """
    errors = [measured_cost_pct[k] - estimated_cost_pct[k] for k in measured_cost_pct if k in estimated_cost_pct]
    return max([0.0, *errors])


def _within(a: float, b: float, resolve_pct: float) -> bool:
    """Whether two values differ by no more than ``resolve_pct`` percent of the second."""
    return 100.0 * abs(a / b - 1.0) <= resolve_pct


def _keep_confirmed(
    best: YearEstimate,
    pool: list[YearEstimate],
    confirmed: Collection[str],
    value: Callable[[YearEstimate], float],
    larger: bool,
    resolve_pct: float,
) -> YearEstimate:
    """
    The answer after keeping a confirmed one: ``best`` replaces the best confirmed configuration in ``pool`` (by
    ``value``, larger or smaller being better) only if it differs from it by more than ``resolve_pct`` percent.
    """
    held = [e for e in pool if e.key in confirmed]
    if best.key in confirmed or not held:
        return best
    incumbent = min(held, key=lambda e: (-value(e) if larger else value(e), e.key))
    return incumbent if _within(value(best), value(incumbent), resolve_pct) else best


def _ties(answer: YearEstimate, pool: list[YearEstimate], value: Callable[[YearEstimate], float], resolve_pct, answers):
    """Configurations within ``resolve_pct`` of ``answer``, leaving out every configuration that is itself an answer."""
    return tuple(sorted(e.key for e in pool if e.key not in answers and _within(value(e), value(answer), resolve_pct)))


def choose_answers(
    estimates: Iterable[YearEstimate],
    production_key: str,
    objectives: Objectives | None = None,
    confirmed: Collection[str] = (),
    resolve_pct: float = 0.0,
    year_error_pct: float = 0.0,
) -> Answers:
    """
    Pick the cheapest answer, then the fastest answer within the cost limit measured from it.

    Ties are broken so that the choice does not depend on the order of ``estimates``: the cheapest goes to the faster
    of equally cheap configurations, the fastest to the cheaper of equally fast ones, and then to the first key in
    alphabetical order.

    Args:
        estimates: The model years of the configurations known so far. Production's is added if missing.
        production_key: The key of production's present configuration.
        objectives: The constraints; the defaults if None.
        confirmed: Keys of configurations whose comparison with production has been confirmed (two runs each).
        resolve_pct: The smallest difference the noise can resolve [%]: a confirmed answer is replaced only by a
            configuration better by more than this, and configurations within it of an answer are reported as tied.
        year_error_pct: How far below the limit an estimated year must stay (see ``final_check_year_error_pct()``).

    Returns:
        The two answers, the fastest answer's cost limit and the configurations tied with each answer.
    """
    objectives = objectives or Objectives()
    estimates = list(estimates)
    pool = {e.key: e for e in estimates}
    if len(pool) != len(estimates):
        raise ValueError("each configuration must have one estimate; some keys appear more than once")
    pool.setdefault(production_key, YearEstimate(production_key, speed=1.0, cost=1.0, measured=True))

    def cost(e):
        return e.cost

    def speed(e):
        return e.speed

    cheap = [e for e in pool.values() if meets_cheapest(e, objectives)]
    cheapest = min(cheap, key=lambda e: (e.cost, -e.speed, e.key), default=pool[production_key])
    cheapest = _keep_confirmed(cheapest, cheap, confirmed, cost, False, resolve_pct)

    limit = cost_limit(cheapest, objectives)
    fast = [e for e in pool.values() if meets_fastest(e, limit, year_error_pct)]
    if cheapest not in fast:
        fast.append(cheapest)
    fastest = min(fast, key=lambda e: (-e.speed, e.cost, e.key))
    fastest = _keep_confirmed(fastest, fast, confirmed, speed, True, resolve_pct)

    answers = {cheapest.key, fastest.key}
    return Answers(
        cheapest=cheapest.key,
        fastest=fastest.key,
        cost_limit=limit,
        tied_cheapest=_ties(cheapest, cheap, cost, resolve_pct, answers) if resolve_pct > 0 else (),
        tied_fastest=_ties(fastest, fast, speed, resolve_pct, answers) if resolve_pct > 0 else (),
    )
