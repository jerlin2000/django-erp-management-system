"""Hands-on calculations using fictional inventory and employee records."""
import csv
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import urlencode

from django import forms
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.utils.translation import gettext_lazy as tr
from django.views.decorators.http import require_safe

from inventory.views import inventory_rows

from .demo_modules import DEMO_GROUPS, EMPLOYEES, REORDER_LEVELS

TRADE = "order-to-payment"
PAYROLL = "payroll"
PENNY = Decimal("0.01")
ZERO = Decimal("0")


def currency(label, minimum="0"):
    return forms.DecimalField(label=label, min_value=Decimal(minimum), max_digits=8, decimal_places=2,
                              widget=forms.NumberInput(attrs={"inputmode": "decimal"}))


class TradeForm(forms.Form):
    product = forms.ChoiceField(label=tr("Sample product"))
    received = forms.IntegerField(label=tr("Units received"), min_value=0, max_value=9999)
    sold = forms.IntegerField(label=tr("Units sold"), min_value=1, max_value=9999)
    price = currency(tr("Sale price per unit (INR)"), "0.01")
    paid = currency(tr("Customer payment (INR)"))

    def __init__(self, products, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.products = products
        self.fields["product"].choices = [(sku, p.name) for sku, (p, _) in products.items()]

    def clean(self):
        data = super().clean()
        if data.keys() >= {"product", "received", "sold"}:
            _, opening = self.products[data["product"]]
            if data["sold"] > opening + data["received"]:
                self.add_error("sold", tr("Units sold cannot exceed available stock."))
        if data.keys() >= {"sold", "price", "paid"} and data["paid"] > data["sold"] * data["price"]:
            self.add_error("paid", tr("Payment cannot exceed the sample invoice total."))
        return data


class PayrollForm(forms.Form):
    employee = forms.ChoiceField(label=tr("Sample employee"), choices=[(key, name) for key, name, _, _ in EMPLOYEES])
    workdays = forms.IntegerField(label=tr("Scheduled workdays"), min_value=1, max_value=31)
    unpaid = forms.IntegerField(label=tr("Unpaid days"), min_value=0, max_value=31)
    allowance = currency(tr("Allowance (INR)"))
    deduction = currency(tr("Other deduction (INR)"))

    def clean(self):
        data = super().clean()
        if data.keys() >= {"workdays", "unpaid"} and data["unpaid"] > data["workdays"]:
            self.add_error("unpaid", tr("Unpaid days cannot exceed scheduled workdays."))
        if data.keys() >= {"employee", "workdays", "unpaid", "allowance", "deduction"}:
            _, base = next((name, salary) for key, name, _, salary in EMPLOYEES if key == data["employee"])
            if data["deduction"] > base - unpaid_amount(base, data) + data["allowance"]:
                self.add_error("deduction", tr("The deduction cannot exceed the calculated pay."))
        return data


def unpaid_amount(base, data):
    return (base * data["unpaid"] / data["workdays"]).quantize(PENNY, rounding=ROUND_HALF_UP)


def money(value):
    return format(value, ".2f")


def summarize_trade(data, products):
    product, opening = products[data["product"]]
    available = opening + data["received"]
    left = available - data["sold"]
    total = data["sold"] * data["price"]
    balance = total - data["paid"]
    return product.name, [
        (tr("Receiving"), [
            (tr("Starting stock"), opening), (tr("Units received"), data["received"]),
            (tr("Available to sell"), available),
        ]),
        (tr("Stock after sale"), [
            (tr("Units sold"), data["sold"]), (tr("Units remaining"), left),
            (tr("Reorder level"), REORDER_LEVELS[product.sku]),
            (tr("Stock status"), tr("Reorder needed") if left <= REORDER_LEVELS[product.sku] else tr("Above reorder level")),
        ]),
        (tr("Invoice and payment"), [
            (tr("Invoice total (INR)"), money(total)), (tr("Payment received (INR)"), money(data["paid"])),
            (tr("Balance due (INR)"), money(balance)),
            (tr("Invoice status"), tr("Paid in full") if balance == ZERO else tr("Balance outstanding")),
        ]),
    ]


def summarize_payroll(data):
    name, base = next((name, salary) for key, name, _, salary in EMPLOYEES if key == data["employee"])
    reduction = unpaid_amount(base, data)
    gross = base - reduction + data["allowance"]
    return name, [
        (tr("Attendance"), [
            (tr("Scheduled workdays"), data["workdays"]), (tr("Unpaid days"), data["unpaid"]),
            (tr("Paid days"), data["workdays"] - data["unpaid"]),
        ]),
        (tr("Earnings and deductions"), [
            (tr("Base salary (INR)"), money(base)), (tr("Unpaid leave deduction (INR)"), money(reduction)),
            (tr("Allowance (INR)"), money(data["allowance"])), (tr("Other deduction (INR)"), money(data["deduction"])),
        ]),
        (tr("Pay summary"), [
            (tr("Gross sample pay (INR)"), money(gross)),
            (tr("Net sample pay (INR)"), money(gross - data["deduction"])),
        ]),
    ]


@require_safe
def hub(request):
    return render(request, "inventory/demo_workflow_hub.html", {"demo_groups": DEMO_GROUPS})


@require_safe
def workflow(request, kind):
    if kind == TRADE:
        products = {p.sku: (p, n) for p, n in inventory_rows() if p.sku in REORDER_LEVELS}
        form = TradeForm(products, request.GET or None, initial={
            "product": "DEMO-002", "received": 10, "sold": 8, "price": "15.00", "paid": "85.00",
        })
        title = tr("Order to payment")
        intro = tr("Receive stock, sell items, preview an invoice, and see what the customer still owes.")
        related = (("purchases", "Purchases"), ("sales", "Sales"), ("invoices", "Invoices"), ("activity", "Stock history"))
    elif kind == PAYROLL:
        form = PayrollForm(request.GET or None, initial={
            "employee": EMPLOYEES[0][0], "workdays": 20, "unpaid": 2, "allowance": "500.00", "deduction": "200.00",
        })
        title = tr("Attendance to payroll")
        intro = tr("See how unpaid days, an allowance, and a deduction change sample take-home pay.")
        related = (("employees", "Employees"), ("leave", "Leave"), ("payroll", "Payroll"))
    else:
        raise Http404
    result, name, export = [], "", ""
    if form.is_valid():
        data = form.cleaned_data
        name, result = summarize_trade(data, products) if kind == TRADE else summarize_payroll(data)
        if request.GET.get("format") == "csv":
            response = HttpResponse(content_type="text/csv; charset=utf-8")
            response["Content-Disposition"] = f'attachment; filename="bizorvia-sample-{kind}.csv"'
            writer = csv.writer(response)
            writer.writerow(("BIZORVIA SAMPLE ONLY", str(title), name))
            writer.writerow(("Section", "Item", "Value"))
            for section, rows in result:
                for field, value in rows:
                    writer.writerow((section, field, value))
            return response
        export = "?" + urlencode({**data, "format": "csv"})
    return render(request, "inventory/demo_workflow.html", {
        "form": form, "kind": kind, "workflow_title": title, "intro": intro,
        "sections": result, "name": name, "export": export, "related": related,
    })
