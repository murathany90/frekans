const DEFAULT_NOMINAL_FREQUENCY_HZ = 50;
const DEFAULT_SAMPLE_INTERVAL_SECONDS = 1;

function finiteNumber(value) {
  if (value === null || value === undefined || value === "") return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function normalizeSample(sample, fallbackDurationSeconds) {
  if (typeof sample === "number") {
    return {
      frequencyHz: finiteNumber(sample),
      durationSeconds: fallbackDurationSeconds,
      valid: Number.isFinite(sample)
    };
  }
  if (!sample || typeof sample !== "object") {
    return { frequencyHz: null, durationSeconds: fallbackDurationSeconds, valid: false };
  }
  const durationSeconds = Math.max(0, finiteNumber(sample.durationSeconds) ?? fallbackDurationSeconds);
  const frequencyHz = finiteNumber(sample.frequencyHz ?? sample.frequency ?? sample.value);
  return {
    frequencyHz,
    durationSeconds,
    valid: sample.valid === false ? false : frequencyHz !== null
  };
}

function confidenceForCoverage(coverageRatio, validDurationSeconds) {
  if (!validDurationSeconds) return "none";
  if (coverageRatio >= 0.98) return "high";
  if (coverageRatio >= 0.8) return "medium";
  return "low";
}

export function calculateElectricalTimeDeviation(samples, options = {}) {
  const nominalFrequencyHz = Math.max(
    0.000001,
    finiteNumber(options.nominalFrequencyHz) ?? DEFAULT_NOMINAL_FREQUENCY_HZ
  );
  const sampleIntervalSeconds = Math.max(
    0,
    finiteNumber(options.sampleIntervalSeconds) ?? DEFAULT_SAMPLE_INTERVAL_SECONDS
  );
  const gapThresholdSeconds = Math.max(0, finiteNumber(options.gapThresholdSeconds) ?? 60);

  let seconds = 0;
  let validSamples = 0;
  let skippedSamples = 0;
  let validDurationSeconds = 0;
  let totalDurationSeconds = 0;
  let hasLargeGap = false;

  let gap = 0;
  for (const rawSample of samples || []) {
    const sample = normalizeSample(rawSample, sampleIntervalSeconds);
    const durationSeconds = sample.durationSeconds;
    totalDurationSeconds += durationSeconds;
    if (!sample.valid || sample.frequencyHz === null || durationSeconds <= 0) {
      skippedSamples += 1;
      gap += durationSeconds;
      if (gap > gapThresholdSeconds) hasLargeGap = true;
      continue;
    }
    gap = 0;
    seconds += ((sample.frequencyHz - nominalFrequencyHz) / nominalFrequencyHz) * durationSeconds;
    validDurationSeconds += durationSeconds;
    validSamples += 1;
  }

  const coverageRatio = totalDurationSeconds > 0 ? validDurationSeconds / totalDurationSeconds : 0;
  return {
    seconds: validSamples ? seconds : null,
    validSamples,
    skippedSamples,
    validDurationSeconds,
    totalDurationSeconds,
    coverageRatio,
    hasLargeGap,
    confidence: confidenceForCoverage(coverageRatio, validDurationSeconds)
  };
}

// Daily files are elapsed seconds from local midnight, including both folds
// of the October hour. Use midnight, not noon, for the UTC offset.
export function berlinMidnightOffset(date, winter = 1, summer = 2) {
  const year = Number(date.slice(0, 4));
  const midnight = Date.parse(date + "T00:00:00Z");
  function transition(month) {
    const end = new Date(Date.UTC(year, month + 1, 0, 1));
    return end.getTime() - end.getUTCDay() * 86400000;
  }
  return midnight >= transition(2) && midnight < transition(9) ? summer : winter;
}

export function daySeconds(date, sourceId) {
  if (sourceId !== "netztransparenz") return 86400;
  const next = new Date(Date.parse(date + "T00:00:00Z") + 86400000).toISOString().slice(0, 10);
  return 86400 + (berlinMidnightOffset(date) - berlinMidnightOffset(next)) * 3600;
}

export function periodDates(latestDate, period) {
  if (period !== "latest-month") return [latestDate];
  return Array.from({ length: Number(latestDate.slice(-2)) },
    (_, i) => latestDate.slice(0, 8) + String(i + 1).padStart(2, "0"));
}

// Sum daily deviations using the actual number of valid one-second samples.
// A missing file contributes its entire civil day to the denominator.
export function summarizeDeviationDays(days, nominalHz = 50) {
  let valid = 0, total = 0, deviation = 0, gap = false;
  const rows = days.map(({ date, expectedSamples, validSamples = 0, averageHz, legacyOrdinalStart }) => {
    const masked = Number.isInteger(legacyOrdinalStart) ? 3 : 0;
    const n = Number.isInteger(validSamples) && validSamples <= expectedSamples && Number.isFinite(averageHz)
      ? Math.max(0, validSamples - masked) : 0;
    // The three known ordinal artifacts sum to 150 Hz. Never replace them with 50 Hz.
    const seconds = n ? ((averageHz - nominalHz) * validSamples - masked * (50 - nominalHz)) / nominalHz : null;
    total += expectedSamples;
    valid += n;
    deviation += seconds ?? 0;
    if (!n) gap = true;
    return { date, expectedSamples, validSamples: n, seconds, masked };
  });
  const coverageRatio = total ? valid / total : 0;
  return {
    rows, seconds: valid ? deviation : null, validSamples: valid, skippedSamples: total - valid,
    validDurationSeconds: valid, totalDurationSeconds: total, coverageRatio, hasLargeGap: gap,
    confidence: confidenceForCoverage(coverageRatio, valid)
  };
}

export function maskOrdinalArtifact(series) {
  const pattern = [NaN, NaN, NaN, 49, 50, 51, NaN, NaN, NaN];
  for (const start of [45, 46]) {
    if (pattern.every((value, i) => Object.is(series[start + i], value))) {
      series.fill(NaN, start + 3, start + 6);
      return start;
    }
  }
  return null;
}

export function formatSignedSeconds(value, digits = 3) {
  const number = finiteNumber(value);
  if (number === null) return "—";
  const sign = number >= 0 ? "+" : "";
  return `${sign}${number.toFixed(digits)} s`;
}

if (typeof window !== "undefined") {
  window.GridFreqRegions = {
    periodDates, daySeconds, berlinMidnightOffset, summarizeDeviationDays, maskOrdinalArtifact,
    calculateElectricalTimeDeviation,
    formatSignedSeconds
  };
}
