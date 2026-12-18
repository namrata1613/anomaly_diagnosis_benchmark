'use strict';

const SAMPLES = Number(process.argv[2] || 2000000);
const DECAY = 1.0000001;
const WARMUP_SLICE = 50000;
const WARMUP_PASSES = 3;

const series = new Float64Array(SAMPLES);
for (let i = 0; i < SAMPLES; i++) series[i] = (i % 9973) * 0.5 + 1;

function viaReduce(block) {
  return block.reduce((acc, v) => acc + v * DECAY, 0);
}

function viaLoop(block) {
  let acc = 0;
  for (let i = 0; i < block.length; i++) acc += block[i] * DECAY;
  return acc;
}

function bench(fn, block) {
  const started = process.hrtime.bigint();
  const total = fn(block);
  return [Number(process.hrtime.bigint() - started) / 1e6, total];
}

const warm = series.subarray(0, WARMUP_SLICE);
for (let w = 0; w < WARMUP_PASSES; w++) {
  bench(viaReduce, warm);
  bench(viaLoop, warm);
}

const [loopMs, loopTotal] = bench(viaLoop, series);
const [reduceMs, reduceTotal] = bench(viaReduce, series);

console.log(`samples=${SAMPLES} reduce=${reduceMs.toFixed(2)} ms loop=${loopMs.toFixed(2)} ms ` +
            `ratio=${(reduceMs / loopMs).toFixed(2)}x`);
console.log(`totals=${reduceTotal.toFixed(2)}/${loopTotal.toFixed(2)} identical=${reduceTotal === loopTotal}`);
