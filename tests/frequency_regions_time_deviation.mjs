import { strict as assert } from "node:assert";
import { calculateElectricalTimeDeviation, formatSignedSeconds, daySeconds, periodDates,
  maskOrdinalArtifact, missingRuns, summarizeDeviationDays } from "../assets/frequency-regions.mjs";

assert.equal(daySeconds("2027-03-28", "netztransparenz"), 82800);
assert.equal(daySeconds("2027-10-31", "netztransparenz"), 90000);
assert.equal(daySeconds("2027-03-28", "teias"), 86400);
assert.equal(periodDates("2028-02-29", "latest-month").length, 29);
assert.equal(calculateElectricalTimeDeviation(new Float32Array(61).fill(NaN)).hasLargeGap, true);
const nearFull = new Float32Array(86400).fill(50.01);
nearFull.fill(NaN, 25000, 25061);
const single = calculateElectricalTimeDeviation(nearFull);
assert.ok(single.coverageRatio > 0.98);
assert.equal(single.confidence, "medium");
assert.deepEqual(missingRuns(nearFull), { leading: 0, trailing: 0, longest: 61 });
const acrossMidnight = summarizeDeviationDays([
  { expectedSamples: 86400, validSamples: 86360, averageHz: 50, gaps: { leading: 0, trailing: 40, longest: 40 } },
  { expectedSamples: 86400, validSamples: 86360, averageHz: 50, gaps: { leading: 40, trailing: 0, longest: 40 } }
]);
assert.equal(acrossMidnight.longestGapSeconds, 80);
assert.equal(acrossMidnight.confidence, "medium");
const filled = summarizeDeviationDays([{ expectedSamples: 86400, validSamples: 86400, averageHz: 50.01, forwardFilledSeconds: 3 }]);
assert.equal(filled.imputedSeconds, 3);
assert.equal(filled.validSamples, 86397);
assert.equal(filled.confidence, "medium");
const sparse = summarizeDeviationDays([
  { date: "2027-01-01", expectedSamples: 86400 },
  { date: "2027-01-02", expectedSamples: 86400, validSamples: 43200, averageHz: 50.01 }
]);
assert.equal(sparse.coverageRatio, 0.25);
assert.ok(Math.abs(sparse.seconds - 8.64) < 1e-10);
assert.equal(sparse.rows[0].seconds, null);
assert.equal(summarizeDeviationDays([{ expectedSamples: 90000 }]).seconds, null);
const legacy = new Float32Array(80).fill(NaN);
legacy.set([49, 50, 51], 48);
assert.equal(maskOrdinalArtifact(legacy), 45);
assert.ok(legacy.every(Number.isNaN));
legacy.set([49, 50, 51, 52], 48);
assert.equal(maskOrdinalArtifact(legacy), null);
assert.equal(legacy[48], 49);
assert.equal(summarizeDeviationDays([{expectedSamples: 10, averageHz: 50, validSamples: 10,
  legacyOrdinalStart: 45}]).validSamples, 7);

{
  const result = calculateElectricalTimeDeviation([49.99, 50.01, 50.00], {
    nominalFrequencyHz: 50,
    sampleIntervalSeconds: 1
  });
  assert.ok(Math.abs(result.seconds) < 1e-9, "balanced frequency deviations should cancel out");
  assert.equal(result.validSamples, 3);
  assert.equal(result.coverageRatio, 1);
  assert.equal(result.confidence, "high");
}

{
  const result = calculateElectricalTimeDeviation([49.99, 49.99], {
    nominalFrequencyHz: 50,
    sampleIntervalSeconds: 1
  });
  assert.ok(Math.abs(result.seconds - -0.0004) < 1e-10, "time deviation should accumulate delta f / f0 over duration");
}

{
  const result = calculateElectricalTimeDeviation([
    { frequencyHz: 49.98, durationSeconds: 1 },
    { frequencyHz: Number.NaN, durationSeconds: 2 },
    { frequencyHz: 50.02, durationSeconds: 1 }
  ], { nominalFrequencyHz: 50 });
  assert.equal(result.validSamples, 2);
  assert.equal(result.skippedSamples, 1);
  assert.equal(result.totalDurationSeconds, 4);
  assert.equal(result.validDurationSeconds, 2);
  assert.equal(result.coverageRatio, 0.5);
  assert.equal(result.confidence, "low");
}

{
  const result = calculateElectricalTimeDeviation([], { nominalFrequencyHz: 50 });
  assert.equal(result.seconds, null);
  assert.equal(result.confidence, "none");
}

assert.equal(formatSignedSeconds(1.234), "+1.234 s");
assert.equal(formatSignedSeconds(-0.25), "-0.250 s");
assert.equal(formatSignedSeconds(null), "—");

console.log("frequency_regions_time_deviation ok");
