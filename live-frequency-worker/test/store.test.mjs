import { DatabaseSync } from "node:sqlite";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FrequencyStore } from "../src/frequency-store";

const now = Date.parse("2027-01-01T00:01:30Z");
let db, store, alarms;
beforeEach(() => {
  vi.spyOn(Date, "now").mockReturnValue(now);
  db = new DatabaseSync(":memory:");
  alarms = [];
  const sql = { exec(statement, ...args) {
    if (statement.includes("CREATE TABLE")) return db.exec(statement);
    return db.prepare(statement).all(...args).map(row => {
      for (const key of ["samples", "validity_bitmap"]) {
        if (row[key]) row[key] = Uint8Array.from(row[key]).buffer;
      }
      return row;
    });
  }};
  store = new FrequencyStore({
    blockConcurrencyWhile: fn => fn(),
    storage: { sql, setAlarm: ms => alarms.push(ms) }
  }, { GRIDRADAR_TOKEN: "synthetic" });
});
afterEach(() => { db.close(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

async function collect(points) {
  vi.stubGlobal("fetch", async () => Response.json({ data: points }));
  await store.alarm();
}

it("uses bounded chunks for a full day's status and clips both edges", async () => {
  const day = 86400000;
  const samples = Array.from({length:86400}, (_, i) => ({
    timestampMs: now - day + (i+1)*1000,
    frequencyHz: 50 + ((i%3)-1)*0.01
  }));
  store.upsertSamples([...samples, {timestampMs:now-day-1000, frequencyHz:48}, {timestampMs:now+61000, frequencyHz:52}]);
  const times = [];
  for (let i=0; i<25; i++) {
    const t = performance.now();
    await store.getStatus();
    times.push(performance.now() - t);
  }
  if (process.env.GRIDFREQ_BENCH) console.log("status median (ms)", times.sort((a,b)=>a-b)[12]);
  const raw = vi.spyOn(store, "getRawSeries");
  const status = await store.getStatus();
  expect(status).toMatchObject({minFrequencyHz:49.99, maxFrequencyHz:50.01, latestFrequencyHz:50.01,
    latestMeasurementTime:new Date(now).toISOString(), availableHistorySeconds:86399, validSampleRatio:1});
  expect(status.meanFrequencyHz).toBeCloseTo(50, 10);
  expect(raw).not.toHaveBeenCalled();
});

it("merges late and corrected seconds without regressing the watermark or rewriting duplicates", async () => {
  await collect([[now-3000,49.9],[now,50.03]]);
  await collect([[now-2000,50.01],[now-3000,50.02],[now-1000,45]]);
  const updates = db.prepare("SELECT updated_at_ms FROM frequency_chunks").get();
  vi.spyOn(Date, "now").mockReturnValue(now+1000);
  await collect([[now-2000,50.01]]);
  expect(db.prepare("SELECT updated_at_ms FROM frequency_chunks").get()).toEqual(updates);
  expect((await store.getRawSeries(now-4000, now)).map(s => s.frequencyHz)).toEqual([50.02,50.01,50.03]);
  expect((await store.getStatus()).validSampleRatio).toBe(0.75);
  expect(db.prepare("SELECT value FROM collector_state WHERE key='last_measurement_ms'").get().value).toBe(String(now));
  expect(alarms).toHaveLength(3);
});

it("reports upstream outages, expires old samples and re-arms even on fetch rejection", async () => {
  store.upsertSamples([{timestampMs: now-90000000, frequencyHz:50}]);
  vi.stubGlobal("fetch", async () => { throw new Error("offline"); });
  await store.alarm();
  expect(await store.getStatus()).toMatchObject({status:"upstream-error", validSampleRatio:0, latestFrequencyHz:null});
  expect(alarms).toHaveLength(1);
  expect(db.prepare("SELECT count(*) AS n FROM frequency_chunks").get().n).toBe(0);
});
it("bounds explicit bootstrap and expired cursors to the same recent hour", async () => {
  store.upsertSamples([
    { timestampMs: now - 4 * 3600000, frequencyHz: 49.9 },
    { timestampMs: now - 3000000, frequencyHz: 50.01 },
    { timestampMs: now - 1000, frequencyHz: 50.02 }
  ]);
  expect((await store.getDelta(0)).map(sample => sample.frequencyHz)).toEqual([50.01, 50.02]);
  expect((await store.getDelta(now - 2000)).map(sample => sample.frequencyHz)).toEqual([50.02]);
});

it("applies default window bounds on /internal/raw-series when from/to query params are omitted", async () => {
  store.upsertSamples([
    { timestampMs: now - 2 * 3600_000, frequencyHz: 49.95 },
    { timestampMs: now - 1000, frequencyHz: 50.02 }
  ]);
  const res = await store.fetch(new Request("https://store.internal/internal/raw-series"));
  const rows = await res.json();
  expect(rows.map(r => r.frequencyHz)).toEqual([50.02]);
});
