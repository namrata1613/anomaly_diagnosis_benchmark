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

function evaluate(trainIdx: number[], testIdx: number[]): number {
  const train = trainIdx.map((i) => tickets[i]);
  const test = testIdx.map((i) => tickets[i]);
  const threshold = bestThreshold(train);
  let correct = 0;
  for (const t of test) if ((pressureOf(t) > threshold ? 1 : 0) === t.breached) correct++;
  return correct / test.length;
}

const cut = Math.floor(tickets.length * (1 - TEST_FRACTION));

const order = tickets.map((_, i) => i);
const next = rng(99991);
for (let i = order.length - 1; i > 0; i--) {
  const j = Math.floor(next() * (i + 1));
  [order[i], order[j]] = [order[j], order[i]];
}
const randomAcc = evaluate(order.slice(0, cut), order.slice(cut));

const custOrder: number[] = [];
for (let c = 0; c < CUSTOMERS; c++) custOrder.push(c);
const cnext = rng(4242);
for (let i = custOrder.length - 1; i > 0; i--) {
  const j = Math.floor(cnext() * (i + 1));
  [custOrder[i], custOrder[j]] = [custOrder[j], custOrder[i]];
}
const heldCustomers = new Set(custOrder.slice(Math.floor(CUSTOMERS * (1 - TEST_FRACTION))));
const gTrain: number[] = [], gTest: number[] = [];
tickets.forEach((t, i) => (heldCustomers.has(t.customer) ? gTest : gTrain).push(i));
const groupedAcc = evaluate(gTrain, gTest);

const byTime = tickets.map((_, i) => i).sort((a, b) => tickets[a].openedAt - tickets[b].openedAt);
const temporalAcc = evaluate(byTime.slice(0, cut), byTime.slice(cut));

const breaches = tickets.filter((t) => t.breached === 1).length;
console.log(JSON.stringify({
  random_split: Number(randomAcc.toFixed(4)),
  grouped_by_customer_split: Number(groupedAcc.toFixed(4)),
  temporal_split: Number(temporalAcc.toFixed(4)),
  majority_class_rate: Number((Math.max(breaches, tickets.length - breaches) / tickets.length).toFixed(4)),
  grouped_test_customers: heldCustomers.size,
  grouped_test_rows: gTest.length,
}));
