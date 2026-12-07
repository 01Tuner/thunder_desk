# Copyright (c) 2026, Thunder Desk and Contributors
# See license.txt

import frappe
from frappe.tests.utils import FrappeTestCase

from erpnext.stock.doctype.item.test_item import make_item
from erpnext.stock.doctype.item_alternative.item_alternative import get_alternative_items


class TestAlternativeItem(FrappeTestCase):
	def setUp(self):
		super().setUp()
		self.item_a = self._ensure_item("_TD_ALT_ITEM_A", allow_alternative_item=0, is_stock_item=1)
		self.item_b = self._ensure_item("_TD_ALT_ITEM_B", allow_alternative_item=0, is_stock_item=1)
		self.item_c = self._ensure_item("_TD_ALT_ITEM_C", allow_alternative_item=0, is_stock_item=1)
		self.non_stock = self._ensure_item("_TD_ALT_ITEM_NS", allow_alternative_item=0, is_stock_item=0)

	def tearDown(self):
		for code in (self.item_a, self.item_b, self.item_c, self.non_stock):
			for name in frappe.get_all(
				"Item Alternative",
				or_filters=[{"item_code": code}, {"alternative_item_code": code}],
				pluck="name",
			):
				frappe.delete_doc("Item Alternative", name, ignore_permissions=True, force=True)
			frappe.db.delete(
				"Alternative Item",
				{"parent": code, "parenttype": "Item", "parentfield": "alternative_items"},
			)
			if frappe.db.exists("Item", code):
				frappe.db.set_value("Item", code, "allow_alternative_item", 0)
		super().tearDown()

	def _ensure_item(self, item_code, **kwargs):
		if not frappe.db.exists("Item", item_code):
			item = make_item(item_code, {"is_stock_item": kwargs.get("is_stock_item", 1)})
		else:
			item = frappe.get_doc("Item", item_code)
		for key, value in kwargs.items():
			frappe.db.set_value("Item", item.name, key, value)
		frappe.clear_document_cache("Item", item.name)
		return item.name

	def test_save_enables_two_way_and_target_checkbox(self):
		doc_a = frappe.get_doc("Item", self.item_a)
		doc_a.allow_alternative_item = 1
		doc_a.append("alternative_items", {"alternative_item_code": self.item_b})
		doc_a.save()

		# Target item B must have allow_alternative_item enabled
		self.assertEqual(frappe.db.get_value("Item", self.item_b, "allow_alternative_item"), 1)

		# ERPNext Item Alternative must exist in two-way mode
		alt_rec = frappe.db.get_value(
			"Item Alternative",
			{"item_code": self.item_a, "alternative_item_code": self.item_b},
			["name", "two_way"],
			as_dict=True,
		)
		self.assertIsNotNone(alt_rec)
		self.assertEqual(alt_rec.two_way, 1)

		# Both directions should appear in ERPNext get_alternative_items
		alts_for_a = [r[0] for r in get_alternative_items("Item", "", "name", 0, 20, {"item_code": self.item_a})]
		alts_for_b = [r[0] for r in get_alternative_items("Item", "", "name", 0, 20, {"item_code": self.item_b})]
		self.assertIn(self.item_b, alts_for_a)
		self.assertIn(self.item_a, alts_for_b)

		# Item B's child table must also reflect Item A
		doc_b = frappe.get_doc("Item", self.item_b)
		self.assertEqual([r.alternative_item_code for r in doc_b.alternative_items], [self.item_a])

	def test_remove_from_reverse_item_deletes_item_alternative(self):
		doc_a = frappe.get_doc("Item", self.item_a)
		doc_a.allow_alternative_item = 1
		doc_a.append("alternative_items", {"alternative_item_code": self.item_b})
		doc_a.save()

		# Remove from Item B and save
		doc_b = frappe.get_doc("Item", self.item_b)
		doc_b.set("alternative_items", [])
		doc_b.save()

		self.assertFalse(
			frappe.db.exists(
				"Item Alternative",
				{"item_code": self.item_a, "alternative_item_code": self.item_b},
			)
		)

		doc_a_reloaded = frappe.get_doc("Item", self.item_a)
		doc_a_reloaded.run_method("onload")
		self.assertEqual(doc_a_reloaded.alternative_items, [])

	def test_direct_item_alternative_syncs_and_upgrades_one_way(self):
		frappe.db.set_value("Item", self.item_a, "allow_alternative_item", 1)
		frappe.db.set_value("Item", self.item_c, "allow_alternative_item", 1)

		alt = frappe.get_doc(
			{
				"doctype": "Item Alternative",
				"item_code": self.item_a,
				"alternative_item_code": self.item_c,
				"two_way": 0,
			}
		).insert()

		doc_a = frappe.get_doc("Item", self.item_a)
		doc_a.run_method("onload")
		self.assertEqual([r.alternative_item_code for r in doc_a.alternative_items], [self.item_c])

		doc_c = frappe.get_doc("Item", self.item_c)
		doc_c.run_method("onload")
		self.assertEqual(doc_c.alternative_items, [])

		# Adding Item A on Item C upgrades the existing one-way record to two_way=1
		doc_c.append("alternative_items", {"alternative_item_code": self.item_a})
		doc_c.save()

		self.assertEqual(frappe.db.get_value("Item Alternative", alt.name, "two_way"), 1)
		self.assertEqual(
			len(
				frappe.get_all(
					"Item Alternative",
					or_filters=[
						{"item_code": self.item_a, "alternative_item_code": self.item_c},
						{"item_code": self.item_c, "alternative_item_code": self.item_a},
					],
					pluck="name",
				)
			),
			1,
		)

		# Deleting Item Alternative directly removes it from both items
		frappe.delete_doc("Item Alternative", alt.name)
		doc_a = frappe.get_doc("Item", self.item_a)
		doc_c = frappe.get_doc("Item", self.item_c)
		self.assertEqual(doc_a.alternative_items, [])
		self.assertEqual(doc_c.alternative_items, [])

	def test_validation_rejects_self_and_duplicates(self):
		doc_a = frappe.get_doc("Item", self.item_a)
		doc_a.allow_alternative_item = 1
		doc_a.append("alternative_items", {"alternative_item_code": self.item_a})
		with self.assertRaises(frappe.ValidationError):
			doc_a.save()

		doc_a = frappe.get_doc("Item", self.item_a)
		doc_a.allow_alternative_item = 1
		doc_a.append("alternative_items", {"alternative_item_code": self.item_b})
		doc_a.append("alternative_items", {"alternative_item_code": self.item_b})
		with self.assertRaises(frappe.ValidationError):
			doc_a.save()

	def test_mismatched_stock_item_throws(self):
		doc_a = frappe.get_doc("Item", self.item_a)
		doc_a.allow_alternative_item = 1
		doc_a.append("alternative_items", {"alternative_item_code": self.non_stock})
		with self.assertRaises(frappe.ValidationError):
			doc_a.save()

	def test_custom_fields_and_uncheck_behavior(self):
		meta = frappe.get_meta("Item")
		tab_df = meta.get_field("alternative_items_tab")
		table_df = meta.get_field("alternative_items")
		self.assertIsNotNone(tab_df)
		self.assertEqual(tab_df.fieldtype, "Tab Break")
		self.assertEqual(tab_df.label, "Alternative Items")
		self.assertEqual(tab_df.depends_on, "eval:doc.allow_alternative_item")
		self.assertIsNotNone(table_df)
		self.assertEqual(table_df.fieldtype, "Table")
		self.assertEqual(table_df.options, "Alternative Item")

		doc_a = frappe.get_doc("Item", self.item_a)
		doc_a.allow_alternative_item = 1
		doc_a.append("alternative_items", {"alternative_item_code": self.item_b})
		doc_a.save()

		# Unchecking allow_alternative_item without removing row preserves Item Alternative
		doc_a = frappe.get_doc("Item", self.item_a)
		doc_a.allow_alternative_item = 0
		doc_a.save()
		self.assertTrue(
			frappe.db.exists(
				"Item Alternative",
				{"item_code": self.item_a, "alternative_item_code": self.item_b},
			)
		)

		# Removing the row while unchecked deletes the Item Alternative
		doc_a = frappe.get_doc("Item", self.item_a)
		doc_a.set("alternative_items", [])
		doc_a.save()
		self.assertFalse(
			frappe.db.exists(
				"Item Alternative",
				{"item_code": self.item_a, "alternative_item_code": self.item_b},
			)
		)
