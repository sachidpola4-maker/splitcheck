// Bill page. Everyone on the bill has this page open on their own phone.
// It asks the server for the latest state every 2 seconds and redraws.

const billId = location.pathname.split("/").pop();
const storageKey = "splitcheck-person-" + billId;
const message = document.getElementById("message");

let bill = null;
let me = null;          // {id, name} once this phone has joined
let busy = false;       // true while a request is in flight; pauses polling

// Remember who this phone is, so a refresh doesn't ask for the name again.
// Storage can be blocked (private browsing), so every use is wrapped.
function loadMe() {
  try { return JSON.parse(localStorage.getItem(storageKey)); } catch (error) { return null; }
}
function saveMe(person) {
  try { localStorage.setItem(storageKey, JSON.stringify(person)); } catch (error) { /* still works this visit */ }
}

function nameOf(personId) {
  const person = bill.people.find((p) => p.id === personId);
  return person ? person.name : "?";
}

function draw() {
  document.title = bill.title + " | SplitCheck";
  document.getElementById("title").textContent = bill.title;
  const status = document.getElementById("status");
  status.textContent = bill.status;
  status.className = "badge " + bill.status;

  const open = bill.status === "open";
  document.getElementById("summary").textContent = open
    ? "Tick the items you had. Anything nobody ticks is shared by everyone."
    : bill.status === "locked"
      ? formatCents(bill.paid_cents) + " of " + formatCents(bill.total_cents) + " paid"
      : "All paid. Nothing left to do.";

  document.getElementById("join-card").hidden = Boolean(me) || !open;
  document.getElementById("qr-card").hidden = !open;

  // Items
  const items = document.getElementById("items");
  items.replaceChildren(...bill.items.map((item) => {
    const row = el("li");
    if (me && open) {
      const box = el("input");
      box.type = "checkbox";
      box.checked = item.claimed_by.includes(me.id);
      box.setAttribute("aria-label", "I had " + item.name);
      box.addEventListener("change", () => toggleClaim(item.id, box.checked));
      row.append(box);
    }
    const text = el("div", undefined, "grow");
    text.append(el("div", item.name));
    const who = item.claimed_by.length ? item.claimed_by.map(nameOf).join(", ") : "shared by everyone";
    text.append(el("div", who, "who"));
    row.append(text, el("span", formatCents(item.price_cents), "amount"));
    return row;
  }));
  document.getElementById("subtotal").textContent = formatCents(bill.subtotal_cents);
  document.getElementById("tax").textContent = formatCents(bill.tax_cents);
  document.getElementById("tip").textContent = formatCents(bill.tip_cents);
  document.getElementById("total").textContent = formatCents(bill.total_cents);
  document.getElementById("items-hint").textContent =
    me || !open ? "" : "Join the bill to tick your items.";

  // People and what they owe
  const requests = {};
  for (const request of bill.requests) requests[request.person_id] = request;

  const people = document.getElementById("people");
  people.replaceChildren(...bill.people.map((person) => {
    const row = el("li", undefined, me && person.id === me.id ? "me" : "");
    const share = bill.shares[String(person.id)];
    const request = requests[person.id];
    const text = el("div", undefined, "grow");
    text.append(el("div", person.name + (me && person.id === me.id ? " (you)" : "")));
    text.append(el("div",
      formatCents(share.subtotal) + " food + " + formatCents(share.tax) + " tax + " + formatCents(share.tip) + " tip",
      "who"));
    row.append(text, el("span", formatCents(share.total), "amount"));

    if (request && request.status === "paid") {
      row.append(el("span", "paid ··" + request.card_last4, "badge paid"));
    } else if (request && me && person.id === me.id) {
      const button = el("button", "Pay");
      button.addEventListener("click", () => payRequest(request));
      row.append(button);
    } else if (request) {
      row.append(el("span", "requested", "badge locked"));
    }
    return row;
  }));
  if (!bill.people.length) people.append(el("li", "Nobody has joined yet."));

  document.getElementById("lock").hidden = !(open && me && bill.people.length);
}

async function refresh() {
  if (busy) return;
  try {
    bill = await api("GET", "/api/bills/" + billId);
    draw();
  } catch (error) {
    document.getElementById("title").textContent = error.status === 404 ? "Bill not found" : "Offline, retrying...";
  }
}

// Run one action, then redraw. `busy` stops a poll from landing mid-action
// and briefly showing stale checkboxes.
async function act(work) {
  busy = true;
  message.textContent = "";
  try {
    await work();
  } catch (error) {
    message.textContent = error.message;
  } finally {
    busy = false;
    await refresh();
  }
}

function toggleClaim(itemId, claimed) {
  return act(async () => {
    bill = await api("POST", "/api/bills/" + billId + "/claims",
      { person_id: me.id, item_id: itemId, claimed });
  });
}

function payRequest(request) {
  const card = window.prompt(
    "Pay " + formatCents(request.amount_cents) + "\n\nThis is a demo. Use test card 4242 4242 4242 4242.");
  if (!card) return;
  // One key per tap. If the network drops and the browser sends this same
  // request again, the server sees the same key and charges once.
  const key = crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random();
  return act(async () => {
    await api("POST", "/api/requests/" + request.id + "/pay",
      { card_number: card }, { "Idempotency-Key": key });
  });
}

document.getElementById("join-form").addEventListener("submit", (event) => {
  event.preventDefault();
  act(async () => {
    me = await api("POST", "/api/bills/" + billId + "/people",
      { name: document.getElementById("name").value });
    saveMe(me);
  });
});

document.getElementById("lock").addEventListener("click", () => {
  if (!window.confirm("Lock the bill? Nobody can change their items after this.")) return;
  act(async () => { bill = await api("POST", "/api/bills/" + billId + "/lock"); });
});

me = loadMe();
document.getElementById("qr").src = "/api/bills/" + billId + "/qr.svg";
document.getElementById("url").textContent = location.href;
refresh();
setInterval(refresh, 2000);
