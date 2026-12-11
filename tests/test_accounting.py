import pytest

from access.optimisation.accounting import JobRecord, YearBudget, candidate_year, production_year

# One production job of 73 model days, five of which make a 365-day year:
# walltime 2000 s, of which the run loop is 1800 s, of which ordinary stepping is 1600 s.
JOB = JobRecord(model_days=73, walltime_s=2000.0, loop_s=1800.0, ordinary_s=1600.0)


@pytest.fixture
def production():
    """Production's year from one 73-day job, with 1000 s of daily output inside its ordinary stepping."""
    return production_year([JOB], ncpus=100, daily_io_s=1000.0)


def test_production_year_scales_one_job_to_a_year(production):
    """Each part of the job is multiplied by 365 / 73 = 5."""
    assert production.ordinary_s == pytest.approx(8000.0)
    assert production.events_s == pytest.approx(1000.0)  # (1800 - 1600) x 5
    assert production.outside_loop_s == pytest.approx(1000.0)  # (2000 - 1800) x 5
    assert production.jobs == pytest.approx(5.0)
    assert production.walltime_s == pytest.approx(10000.0)


def test_production_year_adds_jobs_before_scaling():
    """Two half-length jobs give the same year as one job with their sums, but twice as many jobs."""
    half = JobRecord(model_days=36.5, walltime_s=1000.0, loop_s=900.0, ordinary_s=800.0)
    year = production_year([half, half], ncpus=100)
    assert year.walltime_s == pytest.approx(10000.0)
    assert year.events_s == pytest.approx(1000.0)
    assert year.jobs == pytest.approx(10.0)


def test_production_year_from_a_job_table():
    """
    A table of the form the log readers produce: three monthly jobs of 31, 28 and 31 days.

    By hand: 90 days, run loop 8430 s, ordinary days 7920 s; a year is 365 / 90 of that, 12.17 jobs.
    Ordinary 7920 x 365 / 90 = 32120 s; events (8430 - 7920) x 365 / 90 = 2068.3 s. Outside the run loop the
    jobs spent 200, 150 and 170 s: the median 170 s x 12.17 jobs = 2068.3 s. Walltime 36256.7 s; 300 cores for
    that is 3021.4 core-hours.
    """
    jobs = [
        JobRecord(model_days=31, walltime_s=3100.0, loop_s=2900.0, ordinary_s=2700.0),
        JobRecord(model_days=28, walltime_s=2800.0, loop_s=2650.0, ordinary_s=2520.0),
        JobRecord(model_days=31, walltime_s=3050.0, loop_s=2880.0, ordinary_s=2700.0),
    ]
    year = production_year(jobs, ncpus=300)
    assert year.ordinary_s == pytest.approx(32120.0)
    assert year.events_s == pytest.approx(2068.333, rel=1e-6)
    assert year.outside_loop_s == pytest.approx(2068.333, rel=1e-6)
    assert year.jobs == pytest.approx(12.1667, rel=1e-4)
    assert year.walltime_s == pytest.approx(36256.667, rel=1e-6)
    assert year.core_hours == pytest.approx(3021.389, rel=1e-6)


def test_one_slow_job_does_not_distort_the_time_outside_the_run_loop():
    """
    Five 30-day jobs: four spend 200 s outside the run loop, one 3200 s (a slow archive step). The median, 200 s,
    times 5 x 365 / 150 = 12.17 jobs gives 2433.3 s a year; adding them up would give 4000 x 365 / 150 = 9733.3 s.
    """
    normal = [JobRecord(model_days=30, walltime_s=3000.0, loop_s=2800.0, ordinary_s=2700.0) for _ in range(4)]
    slow = JobRecord(model_days=30, walltime_s=6000.0, loop_s=2800.0, ordinary_s=2700.0)
    year = production_year([*normal, slow], ncpus=100)
    assert year.outside_loop_s == pytest.approx(2433.333, rel=1e-6)
    assert year.ordinary_s == pytest.approx(5 * 2700.0 * 365 / 150)  # the stepping is still added up


def test_production_year_respects_the_calendar_length():
    year = production_year([JOB], ncpus=100, days_per_year=146.0)
    assert year.walltime_s == pytest.approx(4000.0)


def test_parts_of_a_year(production):
    assert production.stepping_s == pytest.approx(7000.0)  # 8000 - 1000 of daily output
    assert production.fixed_s == pytest.approx(2000.0)
    assert production.core_hours == pytest.approx(100 * 10000.0 / 3600.0)


def test_service_units_of_a_year(production):
    """100 cores for 10000 s is 277.8 core-hours; at 2 SU per core-hour that is 555.6 SU."""
    assert production.service_units(2.0) == pytest.approx(2 * 100 * 10000.0 / 3600.0)
    with pytest.raises(ValueError):
        production.service_units(0.0)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"model_days": 0, "walltime_s": 10.0, "loop_s": 5.0, "ordinary_s": 1.0},
        {"model_days": 1, "walltime_s": 10.0, "loop_s": 11.0, "ordinary_s": 1.0},
        {"model_days": 1, "walltime_s": 10.0, "loop_s": 5.0, "ordinary_s": 6.0},
    ],
)
def test_job_record_rejects_inconsistent_times(kwargs):
    with pytest.raises(ValueError):
        JobRecord(**kwargs)


def test_year_budget_rejects_impossible_parts():
    with pytest.raises(ValueError):
        YearBudget(ordinary_s=10.0, events_s=0.0, outside_loop_s=0.0, jobs=1.0, ncpus=0)
    with pytest.raises(ValueError):
        YearBudget(ordinary_s=10.0, events_s=-1.0, outside_loop_s=0.0, jobs=1.0, ncpus=1)
    with pytest.raises(ValueError):
        YearBudget(ordinary_s=10.0, events_s=0.0, outside_loop_s=0.0, jobs=1.0, ncpus=1, daily_io_s=11.0)


def test_production_year_needs_a_job():
    with pytest.raises(ValueError):
        production_year([], ncpus=100)


def test_candidate_at_production_speed_has_production_year(production):
    year = candidate_year(production, stepping_speed=1.0, ncpus=100)
    assert year == production


def test_candidate_twice_as_fast_on_the_same_cores(production):
    """Stepping halves (7000 s to 3500 s); daily output, events and time outside the run loop stay."""
    year = candidate_year(production, stepping_speed=2.0, ncpus=100)
    assert year.ordinary_s == pytest.approx(3500.0 + 1000.0)
    assert year.events_s == pytest.approx(production.events_s)
    assert year.outside_loop_s == pytest.approx(production.outside_loop_s)
    assert year.walltime_s == pytest.approx(6500.0)
    assert year.core_hours == pytest.approx(production.core_hours * 0.65)


def test_candidate_year_uses_its_own_cores(production):
    year = candidate_year(production, stepping_speed=2.0, ncpus=200)
    assert year.ncpus == 200
    assert year.core_hours == pytest.approx(200 * 6500.0 / 3600.0)


def test_candidate_year_takes_the_io_saving_off_the_events_once(production):
    """An output saving measured on production's baseline comes off production's events, not twice."""
    year = candidate_year(production, stepping_speed=2.0, ncpus=200, io_saving_s=300.0)
    assert year.events_s == pytest.approx(700.0)
    assert year.walltime_s == pytest.approx(6200.0)


def test_candidate_year_rejects_bad_inputs(production):
    with pytest.raises(ValueError):
        candidate_year(production, stepping_speed=0.0, ncpus=100)
    with pytest.raises(ValueError):
        candidate_year(production, stepping_speed=1.0, ncpus=100, io_saving_s=1001.0)
