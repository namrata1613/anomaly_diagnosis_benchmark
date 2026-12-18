'use strict';

const ROWS = 600000;
const PROBES = 300000;

const inventory = [];
for (let i = 0; i < ROWS; i++) {
  inventory.push({ sku: 'SKU-' + ((i * 7919) % ROWS), qty: i % 97, tier: i % 5 });
}

let catalogue = null;

function bySku() {
  if (catalogue === null) {
    catalogue = new Map();
    const ordered = inventory.slice().sort((a, b) => (a.sku < b.sku ? -1 : a.sku > b.sku ? 1 : 0));
    for (const row of ordered) catalogue.set(row.sku, row);
  }
  return catalogue;
}

function pricePass(tier) {
  const cat = bySku();
  let accrued = 0;
  for (let i = 0; i < PROBES; i++) {
    const row = cat.get('SKU-' + ((i * 31) % ROWS));
    if (row !== undefined && row.tier !== tier) accrued = (accrued + row.qty) >>> 0;
  }
  return accrued;
}

bySku();

let t = process.hrtime.bigint();
const retail = pricePass(0);
const retailMs = Number(process.hrtime.bigint() - t) / 1e6;

t = process.hrtime.bigint();
const wholesale = pricePass(1);
const wholesaleMs = Number(process.hrtime.bigint() - t) / 1e6;

console.log(`retail=${retailMs.toFixed(1)} ms wholesale=${wholesaleMs.toFixed(1)} ms ` +
            `speedup=${(retailMs / wholesaleMs).toFixed(2)}x accrued=${retail}/${wholesale}`);
