"use strict";

const ORDER_COUNT = 4096;
const SAMPLES = 1000;
const LINES_PER_ORDER = 12;

function buildOrder(i) {
  const lines = [];
  for (let k = 0; k < LINES_PER_ORDER; k++) {
    lines.push({
      sku: "SKU-" + ((i + k) % 997).toString().padStart(4, "0"),
      quantity: ((i + k) % 7) + 1,
      unitPrice: (((i + k) * 37) % 10000) / 100,
      warehouse: (i + k) % 2 === 0 ? "AMS-1" : "DUB-3",
    });
  }
  return {
    orderId: 100000 + i,
    channel: i % 2 === 0 ? "web" : "mobile",
    currency: "EUR",
    tags: ["retail", "eu"],
    lines: lines,
  };
}

function encodeOrder(order) {
  return JSON.stringify(order);
}

const orders = [];
for (let i = 0; i < ORDER_COUNT; i++) {
  orders.push(buildOrder(i));
}
console.log("sample_bytes=" + encodeOrder(orders[0]).length);

let bytes = 0;
const latencies = [];
for (let i = 0; i < SAMPLES; i++) {
  const order = orders[i % orders.length];
  const started = performance.now();
  bytes += encodeOrder(order).length;
  latencies.push(performance.now() - started);
}

latencies.sort((a, b) => a - b);
const pct = (p) => latencies[Math.floor(p * (latencies.length - 1))];
console.log("samples=" + latencies.length + " bytes=" + bytes +
            " p50_ms=" + pct(0.5) + " p95_ms=" + pct(0.95) +
            " p99_ms=" + pct(0.99) + " max_ms=" + pct(1.0));
