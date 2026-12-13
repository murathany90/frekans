import assert from "node:assert/strict";
import {
  analyzeDataQuality, computeBasicStats, computeCrossCorrelation,
  computeCrossPowerSpectralDensity, computeMagnitudeSquaredCoherence,
  computeOscillationCandidates, computeRocof, computeWelchPsd,
  normalizeOscillationParameters, prepareSegment
} from "../assets/analysis-core.mjs";
import { typed } from "../assets/analysis-worker.mjs";

// A few perfectly aligned pairs, a flat trace and a shared missing mask are
// not evidence of synchronized motion.
const tiny = [1, 2, 3, NaN, 4];
const short = computeCrossCorrelation(tiny, tiny);
assert.equal(short.unavailableReason, "insufficient-pairs");
assert(Number.isNaN(short.bestAbsoluteCorrelation));
assert(Number.isNaN(short.bestAbsoluteLagSeconds));
const flat = new Float64Array(512).fill(50.01);
assert.equal(computeCrossCorrelation(flat, flat).unavailableReason, "zero-variance");
const x = Float64Array.from(flat, (_, i) => 50 + 0.02 * Math.sin(2 * Math.PI * 0.125 * i));
const y = Float64Array.from(x, (_, i) => i < 2 ? NaN : x[i - 2]);
const lagged = computeCrossCorrelation(x, y, { maxLagSeconds: 511 });
assert.equal(lagged.bestPairCount, 510);
assert.equal(lagged.bestLagSeconds, 2);
assert(lagged.correlations.every(p => p.pairCount >= 255));
const spectral = { segmentSamples: 128, stepSamples: 64, targetHz: 0.125 };
const oneWindow = computeMagnitudeSquaredCoherence(x.slice(0, 128), y.slice(0, 128), spectral);
assert.equal(oneWindow.unavailableReason, "insufficient-segments");
assert(Number.isNaN(oneWindow.maxCoherence));
assert(oneWindow.coherence.every(Number.isNaN));
assert.equal(computeMagnitudeSquaredCoherence(flat, flat, spectral).unavailableReason, "insufficient-power");
const csd = computeCrossPowerSpectralDensity(x, y, { ...spectral, gapHandlingMethod: "reject" });
assert(Math.abs(csd.selectedPhaseDegrees + 90) < 0.01);
assert.equal(csd.phaseConvention, "conj(A)*B");
const maskA = x.map((v, i) => i % 4 === 0 ? NaN : v);
const maskB = x.map((v, i) => i % 4 === 1 ? NaN : v);
assert.equal(computeMagnitudeSquaredCoherence(maskA, maskB, spectral).segmentCount, 0);

const gaps = [50, null, "", 50.03];
assert.deepEqual(Array.from(typed(gaps)), [50, NaN, NaN, 50.03]);
const filled = prepareSegment(gaps, 0, 4, {
  minValidRatio: 0.5, gapHandlingMethod: "short-gap-linear", detrend: "none"
});
assert.equal(filled.imputedCount, 2);
assert(Math.abs(filled.values[1] - 50.01) < 1e-12);
assert(Math.abs(filled.values[2] - 50.02) < 1e-12);
const record = [46.723, 48.95, 51.05, null, 53.277, 55];
const quality = analyzeDataQuality(null, record, { nonFiniteAsMissing: true, startSecond: 20 });
assert.equal(quality.validCount, 4);
assert.equal(quality.invalidCount, 1);
assert.equal(quality.missingCount, 1);
assert.deepEqual(quality.masks.good, [true, true, true, false, true, false]);
assert.equal(quality.goodQualityRatio, 4/6);
assert.equal(quality.endSecond, 26);
assert.equal(analyzeDataQuality(null, new Float64Array(172800).fill(50)).expectedCount, 172800);
const excursions = computeBasicStats([49.9, 49.7, 49.72, 49.9, NaN, 50.2], { sampleIntervalSeconds: 2 });
assert.equal(excursions.nadirRecoverySeconds, 4);
assert(Number.isNaN(excursions.zenithRecoverySeconds));
assert.equal(excursions.observedSeconds, 10);
assert(Number.isNaN(computeBasicStats([]).electricalTimeDeviationSeconds));
assert.throws(() => computeRocof(x, { sampleIntervalSeconds: 0 }), /sampleIntervalSeconds/);
assert.throws(() => computeWelchPsd(x, { sampleRateHz: 1, sampleIntervalSeconds: 2 }), /sampleRateHz/);
assert.throws(() => normalizeOscillationParameters({ sampleIntervalSeconds: 4 }), /Nyquist/);

const modal = Array.from({length: 650}, (_, i) => 50 + 0.055 * Math.exp(-0.004*i) * Math.cos(2*Math.PI*0.125*i));
const options = { dampingEnabled: true, enterThresholdMilliHz: 4, exitThresholdMilliHz: 2 };
for (const dampingMethod of ["envelope-regression", "log-decrement", "damped-sinusoid-fit", "matrix-pencil"]) {
  const { candidates } = computeOscillationCandidates(modal, { ...options, dampingMethod });
  const { damping } = candidates[0];
  assert.equal(damping.dampingMethod, dampingMethod);
  assert.equal(damping.dampingStatus, "available");
  assert(Math.abs(damping.dampingConstantPerSecond + 0.004) < 0.00005);
  assert(Math.abs(damping.halfLifeSeconds - Math.log(2)/0.004) < 1);
  const forced = computeOscillationCandidates(x, { ...options, dampingMethod });
  assert.equal(forced.candidates[0].damping.dampingStatus, "unavailable");
}
modal[200] = null;
const imputed = computeOscillationCandidates(modal, { ...options, gapHandlingMethod: "short-gap-linear" });
assert.equal(imputed.imputedCount, 1);
assert.equal(imputed.candidates[0].dataQuality.imputedCount, 1);
assert.equal(imputed.candidates[0].damping.dampingUnavailableReason, "missing-data");
assert.equal(computeOscillationCandidates(modal, options).imputedCount, 0);
console.log("scientific_edge_cases ok");
