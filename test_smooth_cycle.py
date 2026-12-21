"""Tests for smooth_cycle."""

import numpy as np
import pandas as pd
import pytest

from smooth_cycle import smooth_cycle

STEP_SECONDS = 300
CYCLE_STEPS = 288
WINDOW = 12


def build_curve(step_count=CYCLE_STEPS):
    """Build a synthetic curve that rises and falls over the cycle."""
    turn = 2 * np.pi * np.arange(step_count) / CYCLE_STEPS
    return 100 + 20 * np.sin(turn) + 8 * np.cos(3 * turn)


def build_means(values):
    """Build a table of means with one row per step of the cycle."""
    return pd.DataFrame({"seconds": np.arange(len(values)) * STEP_SECONDS, "mean": values})


@pytest.mark.parametrize("step_count", [2, 3, 84, 287, 288, 675])
def test_result_has_one_real_number_per_step(step_count):
    smoothed = smooth_cycle(build_means(build_curve(step_count)), "mean", WINDOW)
    assert list(smoothed.index) == list(np.arange(step_count) * STEP_SECONDS)
    assert smoothed.dtype == float
    assert smoothed.notna().all()


def test_rows_missing_from_the_data_change_no_other_row():
    smoothed = smooth_cycle(build_means(build_curve()), "mean", WINDOW)
    seconds = pd.Series(np.tile(np.arange(CYCLE_STEPS), 3) * STEP_SECONDS)
    complete = seconds.map(smoothed)
    kept = seconds.drop(index=[50, *range(200, 290), *range(600, 625)])
    assert complete.notna().all()
    pd.testing.assert_series_equal(kept.map(smoothed), complete[kept.index])


def test_steps_missing_from_the_cycle_are_left_out_and_blank_no_other_step():
    missing = [40, *range(100, 130), *range(200, 203)]
    smoothed = smooth_cycle(build_means(build_curve()).drop(index=missing), "mean", WINDOW)
    expected = [step * STEP_SECONDS for step in range(CYCLE_STEPS) if step not in missing]
    assert list(smoothed.index) == expected
    assert smoothed.notna().all()


def test_blank_means_give_the_same_result_as_missing_steps():
    means = build_means(build_curve())
    blank = means.copy()
    blank.loc[100:129, "mean"] = np.nan
    from_missing = smooth_cycle(means.drop(index=range(100, 130)), "mean", WINDOW)
    pd.testing.assert_series_equal(smooth_cycle(blank, "mean", WINDOW), from_missing)


@pytest.mark.parametrize("gap_length", [1, 3, 12, 48, 96])
def test_curve_stays_close_to_the_truth_next_to_a_gap_of_any_length(gap_length):
    curve = build_curve()
    means = build_means(curve).drop(index=range(110, 110 + gap_length))
    error = (smooth_cycle(means, "mean", WINDOW) - curve[means.index]).abs().max()
    moving_average_error = (means["mean"].rolling(WINDOW).mean() - curve[means.index]).abs().max()
    assert error < 1.5
    assert error < moving_average_error / 2


@pytest.mark.parametrize("scale, offset", [(7, 0), (1, 1767225600), (1, 0.25), (1, -50000)])
def test_result_does_not_depend_on_cycle_length_or_starting_point(scale, offset):
    means = build_means(build_curve()).drop(index=range(100, 130))
    moved = means.assign(seconds=means["seconds"] * scale + offset)
    expected = smooth_cycle(means, "mean", WINDOW)
    assert np.allclose(smooth_cycle(moved, "mean", WINDOW), expected)


def test_peak_does_not_lag_as_it_does_with_a_moving_average():
    curve = 100 + 20 * np.sin(2 * np.pi * np.arange(CYCLE_STEPS) / CYCLE_STEPS)
    smoothed = smooth_cycle(build_means(curve), "mean", WINDOW)
    moving_average = pd.Series(curve).rolling(WINDOW).mean()
    assert abs(int(np.argmax(smoothed.to_numpy())) - int(np.argmax(curve))) <= 1
    assert int(moving_average.idxmax()) - int(np.argmax(curve)) >= 5


def test_ends_are_not_bent_when_the_cycle_is_incomplete():
    curve = build_curve(100)
    smoothed = smooth_cycle(build_means(curve), "mean", WINDOW)
    error = np.abs(smoothed.to_numpy() - curve)
    assert error[:WINDOW].max() < 0.5
    assert error[-WINDOW:].max() < 0.5


def test_sudden_jumps_cause_no_ripple_outside_the_range_of_the_means():
    steps = np.arange(CYCLE_STEPS)
    jumps = np.where((steps >= 96) & (steps < 216), 100.0, 5.0)
    smoothed = smooth_cycle(build_means(jumps), "mean", WINDOW)
    assert smoothed.min() >= 5 - 1e-9
    assert smoothed.max() <= 100 + 1e-9


@pytest.mark.parametrize("window", [5, 12, 30])
def test_smooths_as_much_as_a_moving_average_of_the_same_window(window):
    distance = np.arange(1001) - 500
    smoothed = smooth_cycle(build_means((distance == 0).astype(float)), "mean", window)
    spread = np.sqrt((smoothed.to_numpy() * distance ** 2).sum())
    assert spread == pytest.approx(np.sqrt((window ** 2 - 1) / 12), rel=0.01)


def test_window_of_one_leaves_the_means_unchanged():
    curve = build_curve()
    assert np.allclose(smooth_cycle(build_means(curve), "mean", 1), curve)


def test_flat_cycle_is_unchanged():
    assert np.allclose(smooth_cycle(build_means(np.full(CYCLE_STEPS, 42.0)), "mean", WINDOW), 42.0)


def test_order_of_the_rows_does_not_matter():
    means = build_means(build_curve())
    shuffled = means.sample(frac=1, random_state=1)
    pd.testing.assert_series_equal(smooth_cycle(shuffled, "mean", WINDOW), smooth_cycle(means, "mean", WINDOW))


def test_first_mean_is_used_when_seconds_repeat():
    means = build_means(build_curve())
    repeated = pd.concat([means, means.assign(mean=0.0)])
    pd.testing.assert_series_equal(smooth_cycle(repeated, "mean", WINDOW), smooth_cycle(means, "mean", WINDOW))


def test_only_the_named_column_is_smoothed():
    means = build_means(build_curve()).assign(other_mean=7.0)
    assert np.allclose(smooth_cycle(means, "other_mean", WINDOW), 7.0)


def test_cycle_without_means_gives_an_empty_result():
    means = build_means(build_curve())
    assert len(smooth_cycle(means.iloc[:0], "mean", WINDOW)) == 0
    assert len(smooth_cycle(means.assign(mean=np.nan), "mean", WINDOW)) == 0


def test_single_mean_is_returned_as_it_is():
    smoothed = smooth_cycle(build_means([42.0]), "mean", WINDOW)
    assert smoothed.to_dict() == {0: 42.0}


def test_table_of_means_is_left_unchanged():
    means = build_means(build_curve())
    before = means.copy()
    smooth_cycle(means, "mean", WINDOW)
    pd.testing.assert_frame_equal(means, before)
