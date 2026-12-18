'use strict';

const FRAMES = 3000000;

function* decode(raw) {
  for (let i = 0; i < raw.length; i++) {
    let v = raw[i] >>> 0;
    v = Math.imul(v ^ (v >>> 16), 0x7feb352d) >>> 0;
    v = Math.imul(v ^ (v >>> 15), 0x846ca68b) >>> 0;
    yield (v ^ (v >>> 16)) >>> 0;
  }
}

function* clamp(src, lo, hi) {
  for (const v of src) yield v < lo ? lo : v > hi ? hi : v;
}

const raw = new Uint32Array(FRAMES);
for (let i = 0; i < FRAMES; i++) raw[i] = Math.imul(i, 2654435761) >>> 0;

let prime = 0;
for (const v of clamp(decode(raw.subarray(0, 4096)), 0, 0xffffffff)) prime = (prime ^ v) >>> 0;

const t0 = process.hrtime.bigint();
const stage = clamp(decode(raw), 1 << 20, 0xfff00000);

let checksum = 0;
let n = 0;
for (const v of stage) {
  checksum = (checksum + v) >>> 0;
  n += 1;
}

const t1 = process.hrtime.bigint();

const stageNs = Number(t1 - t0);
console.log(`prime=${prime} frames=${n} stage=${stageNs} ns ` +
            `${(stageNs / n).toFixed(6)} ns/frame checksum=${checksum}`);
