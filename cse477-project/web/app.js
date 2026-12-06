const rows = document.getElementById("rows");
const msg = document.getElementById("msg");

function esc(s) {
  const d = document.createElement("div");
  d.textContent = s;
  return d.innerHTML;
}

async function loadItems() {
  const res = await fetch("/api/items");
  const items = await res.json();
  rows.innerHTML = items.map(i => `
    <tr>
      <td>${i.id}</td>
      <td>${esc(i.title)}</td>
      <td><span class="tag ${i.item_type}">${i.item_type}</span></td>
      <td>${esc(i.location)}</td>
      <td>${i.file_key
        ? `<a href="/api/files/${encodeURIComponent(i.file_key)}" target="_blank">view</a>`
        : "-"}</td>
    </tr>`).join("");
}

document.getElementById("item-form").addEventListener("submit", async e => {
  e.preventDefault();
  msg.textContent = "Saving...";
  const res = await fetch("/api/items", { method: "POST", body: new FormData(e.target) });
  if (res.ok) {
    e.target.reset();
    msg.textContent = "Saved.";
    loadItems();
  } else {
    const err = await res.json().catch(() => ({}));
    msg.textContent = "Error: " + (err.error || res.status);
  }
});

loadItems();
