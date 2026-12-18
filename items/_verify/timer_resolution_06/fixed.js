'use strict';

const OPERATIONS = 12000;
const ROUNDS = 9000;
const UNIT_NS = 1e3;
const MAX_BUCKET = 4096;
const WARMUP = 500;

const buckets = new Int32Array(MAX_BUCKET + 1);
let observed = 0;

function record(elapsedNs) {
  const unit = Math.round(Number(elapsedNs) / UNIT_NS);
  buckets[Math.min(unit, MAX_BUCKET)] += 1;
  observed += 1;
}

function quantileUs(q) {
  const target = Math.ceil(q * observed);
  let seen = 0;
  for (let i = 0; i <= MAX_BUCKET; i++) {
    seen += buckets[i];
    if (seen >= target) return (i * UNIT_NS) / 1000;
  }
  return (MAX_BUCKET * UNIT_NS) / 1000;
}

function renderInvoice(seed) {
  let h = (seed * 2654435761) >>> 0;
  let total = 0;
  for (let line = 0; line < ROUNDS; line++) {
    h = Math.imul(h ^ (h >>> 15), 0x2c1b3c6d) >>> 0;
    h = Math.imul(h ^ (h >>> 12), 0x297a2d39) >>> 0;
    total = (total + (h % 9973)) >>> 0;
  }
  return total;
}

for (let w = 0; w < WARMUP; w++) renderInvoice(w);

let sink = 0;
for (let i = 0; i < OPERATIONS; i++) {
  const started = process.hrtime.bigint();
  sink = (sink + renderInvoice(i)) >>> 0;
  record(process.hrtime.bigint() - started);
}

let populated = 0;
for (let i = 0; i <= MAX_BUCKET; i++) if (buckets[i] > 0) populated += 1;

console.log(`operations=${OPERATIONS} checksum=${sink} buckets_populated=${populated}`);
console.log(`p50_us=${quantileUs(0.5)} p95_us=${quantileUs(0.95)} ` +
            `p99_us=${quantileUs(0.99)} p999_us=${quantileUs(0.999)}`);
