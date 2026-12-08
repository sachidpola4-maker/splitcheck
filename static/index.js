// New-bill page: collect items, tax and tip, then create the bill.

const itemsBox = document.getElementById("items");
const message = document.getElementById("message");

function addItemRow(name, cents) {
  const row = el("div", undefined, "item-row");
  const nameInput = el("input");
  nameInput.type = "text";
  nameInput.placeholder = "Item";
  nameInput.maxLength = 60;
  nameInput.value = name || "";
  const priceInput = el("input");
  priceInput.type = "number";
  priceInput.placeholder = "0.00";
  priceInput.min = "0";
  priceInput.step = "0.01";
  priceInput.inputMode = "decimal";
  priceInput.value = cents ? (cents / 100).toFixed(2) : "";
  const remove = el("button", "×", "icon");
  remove.type = "button";
  remove.setAttribute("aria-label", "Remove item");
  remove.addEventListener("click", () => {
    row.remove();
    if (!itemsBox.children.length) addItemRow();
  });
  row.append(nameInput, priceInput, remove);
  itemsBox.append(row);
}

// A restaurant check's QR code opens this page with ?d=<packed receipt>.
// Unpack it and fill in the form so nobody has to type the items.
function loadReceiptFromUrl() {
  const packed = new URLSearchParams(location.search).get("d");
  if (!packed) return false;
  try {
    const base64 = packed.replace(/-/g, "+").replace(/_/g, "/");
    const bytes = Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));
    const receipt = JSON.parse(new TextDecoder().decode(bytes));
    document.getElementById("title").value = String(receipt.t || "").slice(0, 80);
    for (const [name, cents] of receipt.i) {
      if (Number.isInteger(cents) && cents > 0) addItemRow(String(name).slice(0, 60), cents);
    }
    if (Number.isInteger(receipt.x)) document.getElementById("tax").value = (receipt.x / 100).toFixed(2);
    return itemsBox.children.length > 0;
  } catch (error) {
    message.textContent = "Couldn't read that check. Enter the items by hand.";
    return false;
  }
}

document.getElementById("add-item").addEventListener("click", () => addItemRow());

document.getElementById("bill-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  message.textContent = "";

  const items = [];
  for (const row of itemsBox.children) {
    const [nameInput, priceInput] = row.querySelectorAll("input");
    const name = nameInput.value.trim();
    if (!name && !priceInput.value) continue;                 // skip blank rows
    const cents = dollarsToCents(priceInput.value);
    if (!name || !cents) {
      message.textContent = "Every item needs a name and a price above $0.";
      return;
    }
    items.push({ name, price_cents: cents });
  }
  if (!items.length) {
    message.textContent = "Add at least one item.";
    return;
  }

  const tax = dollarsToCents(document.getElementById("tax").value || "0");
  const tip = dollarsToCents(document.getElementById("tip").value || "0");
  if (tax === null || tip === null) {
    message.textContent = "Tax and tip must be dollar amounts like 4.50.";
    return;
  }

  try {
    const bill = await api("POST", "/api/bills", {
      title: document.getElementById("title").value.trim(),
      items, tax_cents: tax, tip_cents: tip,
    });
    location.href = "/b/" + bill.id;
  } catch (error) {
    message.textContent = error.message;
  }
});

if (!loadReceiptFromUrl()) {
  addItemRow();
  addItemRow();
}
