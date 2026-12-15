"""Sample workflows for the public demo. No production services are called."""
import csv
from decimal import Decimal

from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_safe

from inventory.models import Transaction

D = Decimal
MODULES = (
    ("sales", "Sales"), ("purchases", "Purchases"), ("invoices", "Invoices"),
    ("customers", "Customers"), ("suppliers", "Suppliers"),
    ("workforce", "Workforce"), ("leave", "Leave"), ("payroll", "Payroll"),
    ("finance", "Finance"), ("activity", "Stock history"),
)
LABELS = dict(MODULES)
INVOICES = (
    ("INV-DEMO-101", "Harbor Stationery", "2027-01-15", D("119"), D("60")),
    ("INV-DEMO-102", "Cedar Office Supplies", "2027-01-18", D("84"), D("84")),
)
EMPLOYEES = (("EMP-DEMO-01", "Asha Demo", "Inventory", D("18000")),
             ("EMP-DEMO-02", "Ravi Demo", "Sales", D("19500")))


def money(value):
    return f"{value:,.2f}"


def data(key):
    if key in {"sales", "purchases", "activity", "finance"}:
        records = list(Transaction.objects.filter(product__sku__startswith="DEMO-")
                       .select_related("product").order_by("-created_at", "-pk"))
        if key == "finance":
            sales = sum((r.quantity * r.unit_price for r in records if r.kind == "sale"), D("0"))
            purchases = sum((r.quantity * r.unit_price for r in records if r.kind == "purchase"), D("0"))
            invoiced = sum(i[3] for i in INVOICES)
            paid = sum(i[4] for i in INVOICES)
            return "Sample totals in INR. Sales minus purchases is not profit.", ("Metric", "Amount (INR)"), [
                ("Sales", money(sales)), ("Purchases", money(purchases)),
                ("Invoiced", money(invoiced)), ("Invoice payments", money(paid)),
                ("Outstanding invoices", money(invoiced - paid)),
                ("Net payroll", money(sum(e[3] for e in EMPLOYEES))),
            ]
        if key != "activity":
            records = [r for r in records if r.kind == ("sale" if key == "sales" else "purchase")]
        return "Recorded movements of sample products. Amounts are in INR.", (
            "SKU", "Product", "Movement", "Units", "Unit price", "Total"), [
            (r.product.sku, r.product.name, r.get_kind_display(), r.quantity,
             money(r.unit_price), money(r.quantity * r.unit_price)) for r in records]
    if key == "invoices":
        return "Compare sample invoice amounts, payments and outstanding balances.", (
            "Invoice", "Customer", "Due date", "Total (INR)", "Paid", "Balance", "Status"), [
            (number, name, due, money(total), money(paid), money(total-paid),
             "Paid" if paid == total else "Part paid" if paid else "Unpaid")
            for number, name, due, total, paid in INVOICES]
    if key == "customers":
        return "Sample customer balances linked to the invoice demo.", ("Customer", "Outstanding (INR)"), [
            (i[1], money(i[3]-i[4])) for i in INVOICES]
    if key == "suppliers":
        return "Sample supplier directory.", ("Supplier", "Category"), [
            ("Birch Packaging", "Packaging"), ("Summit Wholesale", "Office supplies")]
    if key == "workforce":
        return "Sample attendance register, showing onsite and remote shifts.", (
            "Staff", "Department", "Work mode", "Punch in", "Punch out"), [
            (EMPLOYEES[0][1], EMPLOYEES[0][2], "Onsite", "09:00", "17:00"),
            (EMPLOYEES[1][1], EMPLOYEES[1][2], "Work from home", "09:30", "17:30")]
    if key == "leave":
        return "Sample leave requests and approval states.", ("Staff", "Type", "Date", "Status"), [
            ("Asha Demo", "Annual leave", "2027-01-12", "Approved"),
            ("Ravi Demo", "Annual leave", "2027-01-16", "Pending")]
    if key == "payroll":
        return "Fictional payroll records. No employee or payment account information.", (
            "Staff ID", "Staff", "Department", "Net pay (INR)"), [
            (code, name, dept, money(net)) for code, name, dept, net in EMPLOYEES]
    raise Http404


@require_safe
def module(request, key):
    intro, columns, rows = data(key)
    q = request.GET.get("q", "").strip()[:100]
    if q:
        term = q.casefold()
        rows = [row for row in rows if any(term in str(cell).casefold() for cell in row)]
    if request.GET.get("format") == "csv":
        result = HttpResponse(content_type="text/csv; charset=utf-8")
        result["Content-Disposition"] = f'attachment; filename="bizorvia-demo-{key}.csv"'
        writer = csv.writer(result)
        writer.writerow(columns)
        writer.writerows(rows)
        return result
    return render(request, "inventory/demo_module.html", {
        "module_title": LABELS[key], "modules": MODULES, "key": key,
        "intro": intro, "columns": columns, "rows": rows, "query": q,
    })
