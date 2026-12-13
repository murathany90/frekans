"""Independent numerical checks. Run with python -m pytest -s tests/test_analysis_scipy.py.

NumPy and SciPy are optional development dependencies. No runtime dependency
is added to the static site or to the data acquisition jobs.
"""

import json
from pathlib import Path
import subprocess

import pytest

np = pytest.importorskip("numpy")
signal = pytest.importorskip("scipy.signal")
optimize = pytest.importorskip("scipy.optimize")

ROOT = Path(__file__).resolve().parents[1]


def core(expression, **data):
    program = """
      import * as core from "./assets/analysis-core.mjs";
      import { readFileSync } from "node:fs";
      const data = JSON.parse(readFileSync(0, "utf8"));
      const result = (() => { %s })();
      console.log(JSON.stringify(result, (k, v) => ArrayBuffer.isView(v) ? Array.from(v) : v));
    """ % expression
    result = subprocess.run(
        ["node", "--input-type=module", "-e", program],
        cwd=ROOT, text=True, capture_output=True, check=True,
        input=json.dumps(data, allow_nan=False),
    )
    return json.loads(result.stdout)


def check(name, actual, reference, atol=1e-12, rtol=1e-9):
    actual = np.asarray(actual, dtype=float)
    reference = np.asarray(reference, dtype=float)
    np.testing.assert_allclose(actual, reference, atol=atol, rtol=rtol, equal_nan=True)
    print(f"{name}: max abs error {np.nanmax(np.abs(actual - reference)):.4g}")


def test_spectral_and_correlation_reference():
    rng = np.random.default_rng(2281)
    fs, n, step, nfft = 2, 150, 75, 256
    x = 50 + 0.01 * rng.standard_normal(1800)
    y = np.roll(x, 7) + 0.003 * rng.standard_normal(x.size)
    result = core("""
      const {x, y, params} = data;
      const welch = core.computeWelchPsd(x, params);
      const median = core.computeWelchPsd(x, {...params, averaging: "median"});
      const stft = core.computeStftSpectrogram(x, params);
      const csd = core.computeCrossPowerSpectralDensity(x, y, params);
      const msc = core.computeMagnitudeSquaredCoherence(x, y, params);
      const corr = core.computeCrossCorrelation(x, y, {sampleRateHz: 2, maxLagSeconds: 8});
      return {welch, median: median.psd, times: stft.timeBinsSeconds, stft: stft.powerValues,
              magnitude: csd.crossPsdMagnitude, phase: csd.phaseRadians, msc: msc.coherence, corr};
    """, x=x.tolist(), y=y.tolist(), params={
        "sampleRateHz": fs, "segmentSamples": n, "stepSamples": step,
        "fftLengthSamples": nfft, "scale": "linear", "detrend": "linear",
        "bands": [{"minHz": 0, "maxHz": 0.5}, {"minHz": 0.5, "maxHz": 1}],
    })
    params = dict(fs=fs, window=np.hanning(n), nperseg=n, noverlap=n-step, nfft=nfft, detrend="linear")
    freq, psd = signal.welch(x, **params)
    welch = result["welch"]
    check("Welch mean", welch["psd"], psd)
    check("Welch median", result["median"], signal.welch(x, average="median", **params)[1])
    assert abs(welch["parsevalErrorRatio"]) < 1e-12
    energies = [band["energy"] for band in welch["bandEnergies"]]
    check("Adjacent bands", energies, [psd[freq < 0.5].sum() * fs/nfft, psd[freq >= 0.5].sum() * fs/nfft])
    assert sum(energies) == pytest.approx(welch["totalBandPower"])
    _, times, power = signal.spectrogram(x, **params, mode="psd")
    check("STFT center times", result["times"], times)
    check("STFT Float32 power", result["stft"], power.T.ravel(), atol=1e-14, rtol=6e-8)
    _, csd = signal.csd(x, y, **params)
    # Comparing the reconstructed complex spectrum tests both phase sign and wrapping.
    reconstructed = result["magnitude"] * np.exp(1j * np.array(result["phase"]))
    check("Cross PSD complex residual", np.abs(reconstructed - csd), np.zeros_like(freq))
    check("Coherence", result["msc"], signal.coherence(x, y, **params)[1])
    corr = result["corr"]
    assert corr["bestLagSeconds"] == 7 / fs
    assert corr["bestPairCount"] == x.size - 7
    expected = []
    for lag in range(-16, 17):
        i = np.arange(max(0, -lag), min(x.size, y.size - lag))
        expected.append(np.corrcoef(x[i], y[i + lag])[0, 1])
    check("Lagged Pearson r", [p["correlation"] for p in corr["correlations"]], expected)


def test_rocof_and_excursions():
    dt = 2
    t = np.arange(80) * dt
    x = 50 + 0.02 * np.sin(0.34 * t) + 0.00015 * t
    x[25] = np.nan
    result = core("""
      const x = data.x.map(v => v ?? NaN);
      return Object.fromEntries(["central","simple","filteredDerivative","movingRegression"].map(method =>
        [method, core.computeRocof(x, {method, sampleIntervalSeconds: 2, windowSeconds: 10, preFilterSeconds: 10}).series]));
    """, x=[v if np.isfinite(v) else None for v in x])

    def central(values):
        d = np.gradient(values, dt)
        d[~np.isfinite(values)] = np.nan
        d[[0, -1]] = np.nan
        return d

    check("RoCoF central", result["central"], central(x))
    check("RoCoF backward", result["simple"], np.diff(x, prepend=np.nan) / dt)
    smooth = np.pad(np.convolve(x, np.ones(5) / 5, "valid"), 2, constant_values=np.nan)
    check("RoCoF prefiltered", result["filteredDerivative"], central(smooth))
    slopes = [np.polyfit(t[:5], y, 1)[0] for y in np.lib.stride_tricks.sliding_window_view(x, 5)]
    check("RoCoF regression", result["movingRegression"], np.pad(slopes, 2, constant_values=np.nan))
    record = [49.8, 49.7, 50.3, 50.1, None, 49.6, None, 50, 50.2, 50]
    stats = core("return core.computeBasicStats(data.x, {sampleIntervalSeconds: 2, startSecond: 100});", x=record)
    assert stats["bandViolationEventCount"] == 4
    assert stats["longestBandViolationSeconds"] == 4
    assert stats["outOfBandSeconds"] == 10
    assert stats["nadirSecond"] == 110 and stats["zenithSecond"] == 104
    assert stats["nadirRecoverySeconds"] is None and stats["zenithRecoverySeconds"] == 2
    values = np.array(record, dtype=float)
    check("Observed electrical time deviation", stats["electricalTimeDeviationSeconds"], np.nansum(values - 50) * dt / 50)


@pytest.mark.parametrize("sigma, amplitude", [(-0.005, 0.06), (0.003, 0.008)])
def test_damping_methods_against_independent_fits(sigma, amplitude):
    t = np.arange(600)
    f = 0.1234
    rng = np.random.default_rng(8033)
    x = 50 + amplitude * np.exp(sigma * t) * np.cos(2 * np.pi * f * t + 0.55)
    x += rng.normal(scale=1e-5, size=t.shape)
    result = core("""
      return ["envelope-regression","log-decrement","damped-sinusoid-fit","matrix-pencil"].map(dampingMethod => {
        const analysis = core.computeOscillationCandidates(data.x, {
          dampingMethod, dampingEnabled: true, minFrequencyHz: 0.08, maxFrequencyHz: 0.18,
          filterOrder: 80, rmsWindowSeconds: 60, enterThresholdMilliHz: 5, exitThresholdMilliHz: 2
        });
        const {start, end, damping} = analysis.candidates[0];
        return {start, end, ...damping};
      });
    """, x=x.tolist())
    envelope, decrement, sinusoid, pencil = result
    for fit in result:
        assert fit["dampingStatus"] == "available", fit
        assert fit["dampingConstantPerSecond"] == pytest.approx(sigma, abs=5e-5)
        reference_ratio = -sigma / np.hypot(sigma, 2 * np.pi * f)
        assert fit["dampingRatio"] == pytest.approx(reference_ratio, abs=1e-4)
        assert (fit["halfLifeSeconds"] is None) == (sigma > 0)
    h = signal.firwin(81, [0.08, 0.18], fs=1, window="hamming", pass_zero=False, scale=False)
    filtered = signal.convolve(x - 50, h, mode="same")
    interior = slice(envelope["start"] + envelope["guardSamples"], envelope["end"] + 1 - envelope["guardSamples"])
    y = filtered[interior]
    u = np.arange(y.size)
    rms = np.sqrt(np.convolve(filtered**2, np.ones(60)/60, "same"))[interior]
    check("Envelope log slope", envelope["dampingConstantPerSecond"], np.polyfit(u, np.log(rms), 1)[0])
    p, _ = signal.find_peaks(y, height=0)
    delta = (y[p-1] - y[p+1]) / (2 * (y[p-1] - 2*y[p] + y[p+1]))
    peaks = y[p] - (y[p-1] - y[p+1]) * delta / 4
    slope = np.log(peaks[-1] / peaks[0]) / np.ptp(p + delta)
    check("Log decrement", decrement["dampingConstantPerSecond"], slope)

    def model(time, offset, amp, rate, freq, phase):
        return offset + amp * np.exp(rate * time) * np.cos(2 * np.pi * freq * time + phase)

    initial = [0, amplitude * np.exp(sigma * interior.start), sigma, f, (0.55 + 2*np.pi*f*interior.start) % (2*np.pi)]
    params, _ = optimize.curve_fit(model, u, y, p0=initial)
    check("Sinusoid nonlinear fit", [sinusoid["dampingConstantPerSecond"], sinusoid["dampedFrequencyHz"]], params[2:4], atol=2e-8)
    hankel = np.lib.stride_tricks.sliding_window_view(y, 33).T
    left, singular, right = np.linalg.svd(hankel[:-1], full_matrices=False)
    reduced = left[:, :2].T @ hankel[1:] @ right[:2].T @ np.diag(1/singular[:2])
    pole = np.log(np.linalg.eigvals(reduced)[0])
    check("Matrix pencil via SVD", [pencil["dampingConstantPerSecond"], pencil["dampedFrequencyHz"]], [pole.real, abs(pole.imag)/(2*np.pi)])

