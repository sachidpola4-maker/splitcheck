// Shared helpers. Money is whole cents everywhere; dollars only appear on screen.

// "12.5" -> 1250. Parses the text by hand instead of using parseFloat * 100,
// because 19.99 * 100 is 1998.9999999999998 in floating point.
function dollarsToCents(text) {
  const match = String(text).trim().match(/^(\d*)(?:\.(\d{0,2}))?$/);
  if (!match || (match[1] === "" && !match[2])) return null;
  const dollars = parseInt(match[1] || "0", 10);
  const cents = parseInt(((match[2] || "") + "00").slice(0, 2), 10);
  return dollars * 100 + cents;
}

// 1250 -> "$12.50"
function formatCents(cents) {
  const whole = Math.floor(cents / 100);
  const part = String(cents % 100).padStart(2, "0");
  return "$" + whole.toLocaleString("en-US") + "." + part;
}

// Build an element with text. textContent means a name like "<b>Sam</b>" is
// shown as typed instead of being treated as HTML.
function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function api(method, path, body, headers) {
  const response = await fetch(path, {
    method,
    headers: Object.assign({ "Content-Type": "application/json" }, headers || {}),
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = data.error ? data.error.message : "Something went wrong (" + response.status + ").";
    const error = new Error(detail);
    error.status = response.status;
    throw error;
  }
  return data;
}
