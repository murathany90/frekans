import { computePfkReplay } from "./pfk-simulation.mjs";
import {
  computeBasicStats,
  computeCrossCorrelation,
  computeCoherenceAndCrossPsd,
  computeCrossPowerSpectralDensity,
  computeDailyFrequencyTrend,
  computeOscillationCandidates,
  computeRocof,
  computeStftSpectrogram,
  computeWelchPsd,
  numericSample
} from "./analysis-core.mjs";

const cancelled = new Set();
const workerScope = typeof self !== "undefined" ? self : null;

if (workerScope) workerScope.onmessage = event => {
  const message = event.data || {};
  if (message.type === "cancel" && message.id) {
    cancelled.add(message.id);
    workerScope.postMessage({ id: message.id, status: "cancelled" });
    return;
  }

  const { id, type, payload = {}, parameters = {} } = message;
  try {
    if (cancelled.has(id)) {
      workerScope.postMessage({ id, status: "cancelled" });
      return;
    }
    const result = runAnalysis(type, payload, parameters);
    if (cancelled.has(id)) {
      workerScope.postMessage({ id, status: "cancelled" });
      return;
    }
    workerScope.postMessage({ id, status: "success", result }, spectrogramTransfers(result));
  } catch (error) {
    workerScope.postMessage({ id, status: "error", error: error?.message || String(error) });
  } finally {
    if (id) cancelled.delete(id);
  }
};

function runAnalysis(type, payload, parameters) {
  if (type === "pfk") return computePfkReplay(payload.series, parameters, payload.days);
  const series = typed(payload.series);
  const timestamps = typed(payload.timestamps);
  const a = typed(payload.a);
  const b = typed(payload.b);
  if (type === "welchPsd" || type === "psd") return computeWelchPsd(series, parameters);
  if (type === "spectrogram") return computeStftSpectrogram(series, parameters);
  if (type === "coherence") {
    return computeCoherenceAndCrossPsd(a, b, parameters);
  }
  if (type === "crossPsd") return computeCrossPowerSpectralDensity(a, b, parameters);
  if (type === "crossCorrelation") return computeCrossCorrelation(a, b, parameters);
  if (type === "stats" || type === "basicStats") return computeBasicStats(series, parameters);
  if (type === "rocof") return computeRocof(series, parameters);
  if (type === "oscillation") return computeOscillationCandidates(series, parameters);
  if (type === "trend") return computeDailyFrequencyTrend(series, timestamps, parameters);
  throw new Error(`Unknown analysis type: ${type}`);
}

export function typed(value) {
  if (!value) return new Float64Array();
  if (value instanceof Float64Array) return value;
  if (ArrayBuffer.isView(value)) return Float64Array.from(value);
  if (value instanceof ArrayBuffer) return new Float64Array(value);
  return Float64Array.from(value, numericSample);
}

export function spectrogramTransfers(result) {
  if (!result) return [];
  if (result.requested && result.delivered && result.frequency) return [...new Set(['frequency','requested','delivered','socSeries','recovery','net','readyUp','readyDown','flags'].map(k=>result[k]).filter(ArrayBuffer.isView).map(a=>a.buffer))];
  const transfers = [];
  if (result.series instanceof Float64Array && result.series.buffer instanceof ArrayBuffer) {
    transfers.push(result.series.buffer);
    return transfers;
  }
  if (result.method !== "stft-spectrogram" && result.method !== "oscillation-candidates") return [];
  if (ArrayBuffer.isView(result.powerValues) && result.powerValues.buffer instanceof ArrayBuffer) transfers.push(result.powerValues.buffer);
  if (ArrayBuffer.isView(result.timeBins) && result.timeBins.buffer instanceof ArrayBuffer) transfers.push(result.timeBins.buffer);
  if (ArrayBuffer.isView(result.timeBinsSeconds) && result.timeBinsSeconds.buffer instanceof ArrayBuffer) transfers.push(result.timeBinsSeconds.buffer);
  if (ArrayBuffer.isView(result.timeBinsEpochMs) && result.timeBinsEpochMs.buffer instanceof ArrayBuffer) transfers.push(result.timeBinsEpochMs.buffer);
  if (ArrayBuffer.isView(result.frequencyBins) && result.frequencyBins.buffer instanceof ArrayBuffer) transfers.push(result.frequencyBins.buffer);
  if (ArrayBuffer.isView(result.validityByTime) && result.validityByTime.buffer instanceof ArrayBuffer) transfers.push(result.validityByTime.buffer);
  if (ArrayBuffer.isView(result.imputedSamplesByTime) && result.imputedSamplesByTime.buffer instanceof ArrayBuffer) transfers.push(result.imputedSamplesByTime.buffer);
  if (ArrayBuffer.isView(result.filtered) && result.filtered.buffer instanceof ArrayBuffer) transfers.push(result.filtered.buffer);
  if (ArrayBuffer.isView(result.filteredSeries) && result.filteredSeries.buffer instanceof ArrayBuffer && result.filteredSeries.buffer !== result.filtered?.buffer) transfers.push(result.filteredSeries.buffer);
  if (ArrayBuffer.isView(result.envelopeMilliHz) && result.envelopeMilliHz.buffer instanceof ArrayBuffer) transfers.push(result.envelopeMilliHz.buffer);
  if (ArrayBuffer.isView(result.positiveEnvelopeMilliHz) && result.positiveEnvelopeMilliHz.buffer instanceof ArrayBuffer && result.positiveEnvelopeMilliHz.buffer !== result.envelopeMilliHz?.buffer) transfers.push(result.positiveEnvelopeMilliHz.buffer);
  if (ArrayBuffer.isView(result.negativeEnvelopeMilliHz) && result.negativeEnvelopeMilliHz.buffer instanceof ArrayBuffer) transfers.push(result.negativeEnvelopeMilliHz.buffer);
  return transfers;
}
