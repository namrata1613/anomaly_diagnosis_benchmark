type Ticket = { customer: number; openedAt: number; queueDepth: number;
                priority: number; staffing: number; breached: number };

const CUSTOMERS = 200, PER_CUSTOMER = 12, NOISE = 0.03;
const BREACH_PRESSURE = 12, TEST_FRACTION = 0.3, GRID = 60;

function rng(seed: number): () => number {
  let s = seed >>> 0;
  return () => { s ^= s << 13; s >>>= 0; s ^= s >>> 17; s ^= s << 5; s >>>= 0; return s / 4294967296; };
}

function buildTickets(): Ticket[] {
  const next = rng(20261104);
  const tickets: Ticket[] = [];
  for (let c = 0; c < CUSTOMERS; c++) {
    const staffing = 1 + Math.floor(next() * 6);
    for (let k = 0; k < PER_CUSTOMER; k++) {
      const queueDepth = 1 + Math.floor(next() * 40);
      const priority = 1 + Math.floor(next() * 4);
      const pressure = (queueDepth * priority) / staffing;
      tickets.push({ customer: c, openedAt: tickets.length, queueDepth, priority, staffing,
        breached: (pressure > BREACH_PRESSURE ? 1 : 0) ^ (next() < NOISE ? 1 : 0) });
    }
  }
  return tickets;
}

const pressureOf = (t: Ticket): number => (t.queueDepth * t.priority) / t.staffing;

function bestThreshold(train: Ticket[]): number {
  let best = 0, bestHits = -1;
  for (let g = 0; g <= GRID; g++) {
    const cut = (g * 40) / GRID;
    let hits = 0;
    for (const t of train) if ((pressureOf(t) > cut ? 1 : 0) === t.breached) hits++;
    if (hits > bestHits) { bestHits = hits; best = cut; }
  }
  return best;
}
const tickets = buildTickets();
const order = tickets.map((_, i) => i);
const next = rng(99991);
for (let i = order.length - 1; i > 0; i--) {
  const j = Math.floor(next() * (i + 1));
  [order[i], order[j]] = [order[j], order[i]];
}
const cut = Math.floor(tickets.length * (1 - TEST_FRACTION));
const train = order.slice(0, cut).map((i) => tickets[i]);
const test = order.slice(cut).map((i) => tickets[i]);
const threshold = bestThreshold(train);
let correct = 0;
for (const t of test) if ((pressureOf(t) > threshold ? 1 : 0) === t.breached) correct++;
const breaches = tickets.filter((t) => t.breached === 1).length;
const majority = Math.max(breaches, tickets.length - breaches) / tickets.length;

console.log(`tickets=${tickets.length} customers=${CUSTOMERS} train=${train.length} test=${test.length}`);
console.log(`majority_class_rate=${majority.toFixed(3)} learned_threshold=${threshold.toFixed(2)}`);
console.log(`test_accuracy=${(correct / test.length).toFixed(4)}`);
