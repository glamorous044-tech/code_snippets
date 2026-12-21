"""Smooth the mean curve of one cycle with an FFT low-pass filter."""

import numpy as np
import pandas as pd


def smooth_cycle(mean_df, data_col, window):
    """Smooths the mean curve of one cycle with an FFT low-pass filter.

    The curve is smoothed in mean_df, before it is matched to the actual
    data, so rows missing from the actual data cannot affect it. An FFT
    needs evenly spaced values and no NaN, so the means are placed on an
    even grid by their seconds, and gaps of any length are bridged with a
    straight line. Both ends are extended with a flipped mirror image,
    because an FFT joins the end of its input to the start, and a jump
    there would bend both ends. The cutoff is gradual, because a hard
    cutoff makes the curve ripple around sudden jumps.

    Args:
        mean_df (pandas.DataFrame): Means of one cycle, one row per seconds value.
        data_col (str): Name of the column that holds the means.
        window (int): Smoothing strength, equal to a moving average over
            this many steps of the cycle.
    Returns:
        pandas.Series: Smoothed means, indexed by seconds. Seconds without
            a mean are left out.
    """
    means = mean_df.drop_duplicates("seconds").dropna(subset=["seconds", data_col])
    means = means.set_index("seconds")[data_col].sort_index()
    if len(means) < 2:
        return means
    step = np.median(np.diff(means.index))
    grid = np.arange(means.index[0], means.index[-1] + step / 2, step)
    pad = 3 * window
    padded = np.pad(np.interp(grid, means.index, means), pad, mode="reflect", reflect_type="odd")
    freqs = np.fft.rfftfreq(len(padded))
    gain = np.exp(-(np.pi * freqs) ** 2 * (window ** 2 - 1) / 6)
    smooth = np.fft.irfft(np.fft.rfft(padded) * gain, n=len(padded))[pad:-pad]
    return pd.Series(np.interp(means.index, grid, smooth), index=means.index)
