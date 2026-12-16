# Django ERP Management System

An AI-assisted educational ERP project built using Python and Django.

## Features
- Inventory management
- Purchase and sales tracking
- Staff authentication
- Inventory dashboard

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
python manage.py makemigrations
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

## Project Status
Development prototype. Runtime testing pending.

## Public Render demo

The dedicated demo settings create a disposable SQLite database containing
fictional records. Inventory, sales, purchases, stock history, invoices,
customers, suppliers, workforce, employee directory, My work, leave, payroll, finance, analytics, role
examples and the ERP guide are read-only. Search and CSV downloads work
against sample records. The demo does not send OTPs, change permissions,
approve leave, post payments, restore backups, or call a cloud AI service.
The ordinary Django settings keep the existing staff authentication.

Open **Start the shop walkthrough** on the demo dashboard to simulate a sale
and a restock. It previews the stock changes and the reorder threshold before
and after the restock without saving transactions. Use the dashboard language
picker for the Tamil walkthrough.

The public **Workflow Studio** connects receiving, sales, invoicing and
payment in one simulation and includes a separate attendance-to-payroll
preview. Both use fictional records, export their calculated results as CSV,
and support printing to PDF. Neither writes transactions or payroll data.

Inventory and Workflow Studio link to a browser-only **Stock count preview**.
Paste or select a UTF-8 CSV with the headers `sku,counted_stock`, using the
fictional SKUs listed on the page. The browser compares the counts to sample
stock and can generate a CSV difference report. Files and counts are not sent
to the server and the preview never writes stock.

### Install the read-only ERP demo

Open the demo's `/install/` page in Android Chrome. Choose **Install app** if shown, or open Chrome's **⋮ → Add to Home screen / Install app**. The home-screen app opens the same Render demo in its own window. It needs internet, uses fictional data, and does not cache inventory pages or file previews. These install routes exist only in the public demo settings.
