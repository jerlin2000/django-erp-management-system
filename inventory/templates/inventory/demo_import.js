(() => {
"use strict";
const byId = id => document.getElementById(id);
const stock = new Map(JSON.parse(byId("demo-stock-data").textContent).map(item => [item.sku, item]));
const input = byId("csv-input"), file = byId("csv-file"), message = byId("csv-message");
const output = byId("csv-output"), rows = byId("csv-rows"), issues = byId("csv-issues"), download = byId("csv-download");
const maxBytes = 32 * 1024;
let exportText = "", generation = 0;
const sample = "sku,counted_stock\nDEMO-001,34\nDEMO-002,9\nDEMO-003,0\n";
const tooLarge = "Use a CSV file no larger than 32 KB.";
function clear() {
    output.hidden = true;
    issues.replaceChildren();
    rows.replaceChildren();
    message.textContent = "";
    exportText = "";
}
function issueList(messages) {
    message.textContent = "No preview created. Fix the following and try again.";
    for (const value of messages) {
        const item = document.createElement("li");
        item.textContent = value;
        issues.append(item);
    }
}
function twoColumns(line) {
    const match = line.match(/^\s*(?:"([^"]*)"|([^",]*))\s*,\s*(?:"([^"]*)"|([^",]*))\s*$/);
    return match ? [(match[1] ?? match[2]).trim(), (match[3] ?? match[4]).trim()] : null;
}
function preview() {
    clear();
    const raw = input.value;
    if (new TextEncoder().encode(raw).length > maxBytes) { issueList([tooLarge]); return; }
    const lines = raw.replace(/^\uFEFF/, "").split(/\r\n?|\n/)
        .map((text, index) => ({text, number: index + 1})).filter(line => line.text.trim());
    if (lines.length > 101) { issueList(["Use no more than 100 data rows."]); return; }
    const head = lines.length ? twoColumns(lines[0].text) : null;
    if (!head || head.map(v => v.toLowerCase()).join(",") !== "sku,counted_stock") {
        issueList(["The header must be sku,counted_stock. Try the sample CSV to see the format."]); return;
    }
    if (lines.length === 1) { issueList(["Add at least one count below the header."]); return; }
    const errors = [], result = [], seen = new Set();
    for (const {text, number} of lines.slice(1)) {
        const values = twoColumns(text);
        const sku = values?.[0]?.toUpperCase();
        if (!values) { errors.push("Row " + number + ": expected two columns."); continue; }
        if (!stock.has(sku)) { errors.push("Row " + number + ": use a sample SKU from the list above."); continue; }
        if (!/^[0-9]{1,4}$/.test(values[1])) { errors.push("Row " + number + ": enter a whole number from 0 to 9999."); continue; }
        if (seen.has(sku)) { errors.push("Row " + number + ": this SKU appears more than once."); continue; }
        seen.add(sku);
        const item = stock.get(sku), counted = Number(values[1]);
        result.push({...item, counted, difference: counted - item.quantity});
    }
    if (errors.length) { issueList(errors); return; }
    for (const item of result) {
        const row = document.createElement("tr");
        const labels = ["Product / SKU", "Current stock", "Counted stock", "Difference"];
        const values = [item.name + " / " + item.sku, item.quantity, item.counted,
            item.difference > 0 ? "+" + item.difference : item.difference];
        for (const [index, value] of values.entries()) {
            const cell = document.createElement("td"), label = document.createElement("span");
            cell.setAttribute("role", "cell");
            label.className = "detail-label";
            label.setAttribute("aria-hidden", "true");
            label.textContent = labels[index];
            cell.append(label, document.createTextNode(value));
            row.append(cell);
        }
        row.setAttribute("role", "row");
        rows.append(row);
    }
    message.textContent = result.filter(item => item.difference !== 0).length + " count(s) differ out of " +
        result.length + " product(s) checked. No stock was changed.";
    exportText = "sku,current_stock,counted_stock,difference\r\n" +
        result.map(item => [item.sku, item.quantity, item.counted, item.difference].join(",")).join("\r\n") + "\r\n";
    output.hidden = false;
}
byId("csv-example").addEventListener("click", () => {
    generation++; file.value = ""; input.value = sample; preview();
});
byId("csv-preview").addEventListener("click", preview);
input.addEventListener("input", () => { generation++; file.value = ""; clear(); });
file.addEventListener("change", async () => {
    const selected = file.files[0], ticket = ++generation;
    clear(); input.value = "";
    if (!selected) return;
    if (selected.size > maxBytes) { issueList([tooLarge]); return; }
    if (!/\.csv$/i.test(selected.name)) { issueList(["Choose a .csv file, not an Excel workbook."]); return; }
    try {
        const raw = new TextDecoder("utf-8", {fatal: true}).decode(await selected.arrayBuffer());
        if (ticket === generation) { input.value = raw; preview(); }
    } catch {
        if (ticket === generation) issueList(["Save the sheet as CSV UTF-8 and try again."]);
    }
});
download.addEventListener("click", () => {
    if (!exportText) return;
    const url = URL.createObjectURL(new Blob([exportText], {type: "text/csv;charset=utf-8"}));
    const link = document.createElement("a");
    link.href = url; link.download = "bizorvia-sample-stock-differences.csv";
    document.body.append(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
});
})();
