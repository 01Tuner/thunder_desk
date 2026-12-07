import frappe
from frappe.model.utils.rename_field import rename_field


def execute():
    doctype = "Letter Head Designer"
    if frappe.db.table_exists(doctype) and frappe.db.has_column(doctype, "letter_head"):
        # The original field name inherited Frappe's system-wide Letter Head default.
        rename_field(doctype, "letter_head", "selected_letter_head")
