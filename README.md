# Django ERP Management System

An AI-assisted educational ERP project built using Python and Django.

## Features
- Inventory management
- Purchase and sales tracking
- Staff authentication
- Inventory dashboard
- Search products and transactions by SKU or product name in the staff admin.
- Filter transactions by type and date, and sort products by available stock.

## Dashboard languages

Use the language picker on the inventory dashboard to switch between English
and 25 translations. The selected language is saved in a browser cookie.
Django also uses its available translations for the built-in admin screens.

The dashboard catalogs are in `inventory/locale`. After editing a `.po`
catalog, run `python manage.py compilemessages` with GNU gettext installed and
commit the updated `.mo` catalog so the new text is available at runtime.

## Technologies
- Python
- Django
- SQL

## Installation
```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Existing installations that created the same tables before migrations were
committed should verify that their schema matches the initial migration, then
run `python manage.py migrate --fake-initial`.

Run the Django test suite with `python manage.py test`.

## Stock movements and export

The staff dashboard supports searching by SKU or product name, stock status
filters, and a CSV download of all matching products. The page shows 25
products at a time. The CSV includes opening stock, purchases, sales, and
available stock.

Give a staff user or group **Can view transaction** to review purchase and
sales history. Also grant **Can add transaction** to record movements from the
dashboard. The history can be searched by product and filtered by movement
type. New sales submitted through this screen or Django admin are rejected
when they exceed available stock. Historical admin edits and deletions retain
their existing behavior.

## Replenishment planning

Set each product's reorder point and optional target stock in Django admin.
The default reorder point is 10 units. The target must be higher than the
reorder point. Open **Products to reorder** on the dashboard to see products
at or below their thresholds, ordered by available stock. Suggested quantity
is target stock minus available stock. Products without targets are listed
with a blank suggestion. Download the full list as CSV for purchasing.

## Stock ledger reconciliation

Staff with **Can view transaction** can open a SKU's ledger and set a
**From date**, a **Through date**, or both. Both dates include the full local
calendar day. Select **Today** or **This month** to fill in the local date range
and open that statement. The period's opening stock includes all earlier movements.
The ledger shows all units purchased and sold in the selected period, across
every page. Closing stock equals opening stock plus units purchased minus units sold. Later corrections to those records
can change a historical balance. Clear the dates to return to the current ledger.

Select **Oldest first** to follow the running balance from the start of the
period across all pages. The CSV always uses this chronological order.

Use **Download CSV** to save a single SKU's statement for the selected dates.
The file starts with opening stock, lists every movement in chronological
order with its transaction ID and resulting balance, and ends with closing stock.
