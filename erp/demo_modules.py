"""Sample workflows for the public demo. No production services are called."""
import csv
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_safe

from inventory.models import Transaction
from inventory.views import inventory_rows

D = Decimal
MODULES = (
    ("sales", "Sales"), ("purchases", "Purchases"), ("invoices", "Invoices"),
    ("customers", "Customers"), ("suppliers", "Suppliers"),
    ("workforce", "Workforce"), ("leave", "Leave"), ("payroll", "Payroll"),
    ("finance", "Finance"), ("analytics", "Analytics"), ("activity", "Stock history"),
    ("access", "Role explorer"), ("guide", "ERP guide"),
    ("employees", "Employees"), ("my-work", "My work"),
    ("assistant", "ERP assistant demo"),
)
LABELS = dict(MODULES)
DEMO_GROUPS = tuple(
    (title, tuple((key, LABELS[key]) for key in keys))
    for title, keys in (
        (_("Commerce"), ("sales", "purchases", "invoices", "customers", "suppliers")),
        (_("People"), ("workforce", "employees", "leave", "payroll", "my-work")),
        (_("Reports"), ("finance", "analytics", "activity")),
        (_("Tools"), ("access", "guide", "assistant")),
    )
)
INVOICES = (
    ("INV-DEMO-101", "Harbor Stationery", "2027-01-15", D("119"), D("60")),
    ("INV-DEMO-102", "Cedar Office Supplies", "2027-01-18", D("84"), D("84")),
)
EMPLOYEES = (("EMP-DEMO-01", "Asha Demo", "Inventory", D("18000")),
             ("EMP-DEMO-02", "Ravi Demo", "Sales", D("19500")))


REORDER_LEVELS = {"DEMO-001": 12, "DEMO-002": 5, "DEMO-003": 3, "DEMO-004": 20}


def money(value):
    return f"{value:,.2f}"


def data(key, period=""):
    if key in {"sales", "purchases", "activity", "finance", "analytics"}:
        records = list(Transaction.objects.filter(product__sku__startswith="DEMO-")
                       .select_related("product").order_by("-created_at", "-pk"))
        if key == "analytics":
            if period:
                first_day = timezone.localdate() - timedelta(days=int(period) - 1)
                records = [r for r in records if timezone.localtime(r.created_at).date() >= first_day]
            buckets = {}
            for entry in records:
                day = timezone.localtime(entry.created_at).date().isoformat()
                totals = buckets.setdefault(day, {"sale": D("0"), "purchase": D("0"), "units": 0})
                totals[entry.kind] += entry.quantity * entry.unit_price
                totals["units"] += entry.quantity
            return "Daily sample sales and purchasing trends in INR.", (
                "Date", "Sales", "Purchases", "Units moved"), [
                (date, money(t["sale"]), money(t["purchase"]), t["units"])
                for date, t in sorted(buckets.items(), reverse=True)]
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
    if key == "employees":
        return "Fictional staff directory with no contact or payroll account details.", (
            "Staff ID", "Staff", "Department"), [(code, name, dept) for code, name, dept, _ in EMPLOYEES]
    if key == "my-work":
        return "Sample employee view for Asha Demo. This page does not save punches or requests.", (
            "Item", "Sample status"), [("Current work mode", "Onsite"), ("Punch in", "09:00"),
            ("Punch out", "17:00"), ("Leave request", "Approved · 2027-01-12"),
            ("Net pay (INR)", money(EMPLOYEES[0][3]))]
    if key == "leave":
        return "Sample leave requests and approval states.", ("Staff", "Type", "Date", "Status"), [
            ("Asha Demo", "Annual leave", "2027-01-12", "Approved"),
            ("Ravi Demo", "Annual leave", "2027-01-16", "Pending")]
    if key == "payroll":
        return "Fictional payroll records. No employee or payment account information.", (
            "Staff ID", "Staff", "Department", "Net pay (INR)"), [
            (code, name, dept, money(net)) for code, name, dept, net in EMPLOYEES]
    if key == "access":
        return "An illustration of possible permissions, not live account access.", (
            "Example role", "Example responsibility", "Scope"), [
            ("Founder", "Review company-wide reports and oversee admins", "All departments"),
            ("Administrator", "Manage delegated modules and review leave", "Assigned country and modules"),
            ("Manager", "Review team activity and stock", "Assigned teams"),
            ("Employee", "Punch in, request leave, and view own salary", "Own records")]
    if key == "assistant":
        raise Http404  # The assistant has a dedicated read-only view.
    if key == "guide":
        return "Search the built-in ERP guide. No external AI, login or chat memory.", (
            "Topic", "Where to go", "What you can learn"), [
            ("Low stock", "Inventory → Low stock", "Find products to reorder"),
            ("History", "Stock history", "Review recorded purchases and sales"),
            ("Invoices", "Invoices", "Check due dates and outstanding balances"),
            ("Payroll", "Payroll", "Review sample net pay by employee"),
            ("Attendance", "Workforce", "Compare onsite and remote shifts"),
            ("Permissions", "Role explorer", "Compare example access by role")]
    raise Http404


@require_safe
def module(request, key):
    period = request.GET.get("period", "") if key == "analytics" else ""
    if period not in {"30", "90", "365"}:
        period = ""
    intro, columns, rows = data(key, period)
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
        "module_title": LABELS[key], "demo_groups": DEMO_GROUPS, "key": key,
        "intro": intro, "columns": columns,
        "display_rows": [list(zip(columns, row)) for row in rows], "query": q, "period": period,
    })


@require_safe
def invoice(request, number):
    record = next((i for i in INVOICES if i[0] == number), None)
    if not record:
        raise Http404
    _, customer, due, total, paid = record
    balance = total - paid
    proposed, remaining, error = "", None, ""
    if "amount" in request.GET:
        from re import fullmatch
        proposed = request.GET["amount"][:24]
        # Bound the input before Decimal conversion and reject exponents/NaN.
        if not fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1,2})?", proposed):
            error = "Enter a positive amount with up to two decimal places."
        else:
            amount = D(proposed)
            if not D("0") < amount <= balance:
                error = "The amount must be above zero and no higher than the balance."
            else:
                remaining = money(balance - amount)
    return render(request, "inventory/demo_invoice.html", {
        "number": number, "customer": customer, "due": due, "total": money(total),
        "paid": money(paid), "balance": money(balance), "proposed": proposed,
        "remaining": remaining, "error": error,
    })


@require_safe
def assistant_demo(request):
    reports = (
        ("stock", "What needs reordering?"),
        ("invoices", "How much is outstanding on invoices?"),
        ("payroll", "What is the total net payroll?"),
    )
    report = request.GET.get("report", "")
    result = ""
    if report == "stock":
        items = [f"{p.name}: {count} on hand (reorder at {REORDER_LEVELS[p.sku]})"
                 for p, count in inventory_rows()
                 if p.sku in REORDER_LEVELS and count <= REORDER_LEVELS[p.sku]]
        result = "; ".join(items) if items else "No sample products need reordering."
    elif report == "invoices":
        result = f"Outstanding sample invoices: ₹{money(sum(i[3] - i[4] for i in INVOICES))}."
    elif report == "payroll":
        result = f"Total sample net payroll: ₹{money(sum(e[3] for e in EMPLOYEES))}."
    return render(request, "inventory/demo_assistant.html", {
        "reports": reports, "active_report": report, "result": result,
    })
