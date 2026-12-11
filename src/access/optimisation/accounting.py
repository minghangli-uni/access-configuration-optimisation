"""
A model year: where its walltime goes.

Production pays per simulated year, so every configuration is judged on a year. Production's own job
records give its year at no cost. A year's walltime has three parts:

- ordinary stepping: every simulated day as if it were an ordinary day, including the daily output
  written inside those days;
- events: what the other days cost above an ordinary day (monthly output, restarts, the first day of a
  job);
- the time outside the run loop: start-up, finalisation and job overhead, once per job.

This module only does the arithmetic. Reading the numbers from the logs is the job of the parsers.
See docs/design.md, section 3.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from statistics import median

SECONDS_PER_HOUR = 3600.0


@dataclass(frozen=True)
class JobRecord:
    """
    What one production job did, from its logs.

    Attributes:
        model_days: Simulated days the job ran.
        walltime_s: The job's walltime from the scheduler [s].
        loop_s: The sum of the times of every simulated day, i.e. the run loop [s].
        ordinary_s: The time of those days had every one been an ordinary day: the median ordinary day
            times the number of days [s].
    """

    model_days: float
    walltime_s: float
    loop_s: float
    ordinary_s: float

    def __post_init__(self):
        if self.model_days <= 0:
            raise ValueError(f"a job must simulate at least part of a day, not {self.model_days}")
        if not 0 <= self.ordinary_s <= self.loop_s <= self.walltime_s:
            raise ValueError(
                "a job's times must satisfy 0 <= ordinary_s <= loop_s <= walltime_s, not "
                f"{self.ordinary_s}, {self.loop_s}, {self.walltime_s}"
            )


@dataclass(frozen=True)
class YearBudget:
    """
    Where a model year's walltime goes, for one configuration.

    Attributes:
        ordinary_s: Ordinary stepping per model year, including the daily output written inside ordinary
            days [s].
        events_s: Events per model year: what output, restarts and job starts cost above ordinary days [s].
        outside_loop_s: Time outside the run loop per model year, over all its jobs [s].
        jobs: Jobs per model year.
        ncpus: Cores of the configuration.
        daily_io_s: The part of ``ordinary_s`` that is daily output, which does not change with the layout [s].
    """

    ordinary_s: float
    events_s: float
    outside_loop_s: float
    jobs: float
    ncpus: int
    daily_io_s: float = 0.0

    def __post_init__(self):
        if self.ncpus <= 0:
            raise ValueError(f"a configuration needs at least one core, not {self.ncpus}")
        if min(self.ordinary_s, self.events_s, self.outside_loop_s, self.jobs, self.daily_io_s) < 0:
            raise ValueError("the parts of a year cannot be negative")
        if self.daily_io_s > self.ordinary_s:
            raise ValueError("the daily output is part of the ordinary stepping, so it cannot be larger than it")

    @property
    def walltime_s(self) -> float:
        """Walltime per model year [s]."""
        return self.ordinary_s + self.events_s + self.outside_loop_s

    @property
    def stepping_s(self) -> float:
        """The part of a year that a faster layout makes faster: ordinary stepping without the daily output [s]."""
        return self.ordinary_s - self.daily_io_s

    @property
    def fixed_s(self) -> float:
        """The part of a year that the layout does not change: events and time outside the run loop [s]."""
        return self.events_s + self.outside_loop_s

    @property
    def core_hours(self) -> float:
        """Core-hours per model year."""
        return self.ncpus * self.walltime_s / SECONDS_PER_HOUR

    def service_units(self, su_per_core_hour: float) -> float:
        """Service units (SU) per model year, at the machine's charge per core-hour."""
        if su_per_core_hour <= 0:
            raise ValueError(f"a charge per core-hour must be positive, not {su_per_core_hour}")
        return self.core_hours * su_per_core_hour


def production_year(
    jobs: Sequence[JobRecord], ncpus: int, days_per_year: float = 365.0, daily_io_s: float = 0.0
) -> YearBudget:
    """
    Production's year from the records of its jobs.

    The jobs' ordinary days and run loops are added up and scaled to ``days_per_year`` simulated days;
    events are the run loop minus the ordinary days. The time outside the run loop (walltime minus run
    loop) is taken as the median over the jobs times the jobs per year, so that one job with a slow
    start-up or archive step does not distort the year.

    Args:
        jobs: Records of production jobs, all with the same configuration.
        ncpus: Cores of production's configuration.
        days_per_year: Simulated days in a model year (365 for a no-leap calendar).
        daily_io_s: Daily output per model year inside the ordinary days [s], if it has been measured.

    Returns:
        Production's year.
    """
    if not jobs:
        raise ValueError("production's year needs at least one job")
    days = sum(j.model_days for j in jobs)
    per_year = days_per_year / days
    ordinary = sum(j.ordinary_s for j in jobs)
    loop = sum(j.loop_s for j in jobs)
    jobs_per_year = len(jobs) * per_year
    return YearBudget(
        ordinary_s=ordinary * per_year,
        events_s=(loop - ordinary) * per_year,
        outside_loop_s=median(j.walltime_s - j.loop_s for j in jobs) * jobs_per_year,
        jobs=jobs_per_year,
        ncpus=ncpus,
        daily_io_s=daily_io_s,
    )
