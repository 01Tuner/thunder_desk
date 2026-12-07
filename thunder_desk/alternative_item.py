import frappe
from frappe import _


def get_item_alternatives_for_item(item_code):
	"""Return unique alternative item codes for an Item from Item Alternative."""
	if not item_code:
		return []

	forward = frappe.get_all(
		"Item Alternative",
		filters={"item_code": item_code},
		order_by="creation asc",
		pluck="alternative_item_code",
	)
	reverse = frappe.get_all(
		"Item Alternative",
		filters={"alternative_item_code": item_code, "two_way": 1},
		order_by="creation asc",
		pluck="item_code",
	)

	seen = set()
	result = []
	for code in [*forward, *reverse]:
		if code and code != item_code and code not in seen:
			seen.add(code)
			result.append(code)
	return result


def _get_item_names(item_codes):
	if not item_codes:
		return {}

	rows = frappe.get_all(
		"Item",
		filters={"name": ["in", list(set(item_codes))]},
		fields=["name", "item_name"],
	)
	return {row.name: row.item_name or "" for row in rows}


def _merge_ordered_codes(existing_codes, target_codes):
	"""Preserve existing row order for retained items, then append new ones."""
	target_set = set(target_codes)
	ordered = []
	seen = set()

	for code in existing_codes:
		if code in target_set and code not in seen:
			seen.add(code)
			ordered.append(code)

	for code in target_codes:
		if code not in seen:
			seen.add(code)
			ordered.append(code)

	return ordered


def sync_item_child_table(item_code):
	"""Synchronize an Item's Alternative Items child table with Item Alternative records."""
	if not item_code or not frappe.db.exists("Item", item_code):
		return
	if not frappe.db.table_exists("Alternative Item"):
		return
	if not frappe.get_meta("Item").has_field("alternative_items"):
		return

	target_codes = get_item_alternatives_for_item(item_code)
	existing_rows = frappe.get_all(
		"Alternative Item",
		filters={
			"parent": item_code,
			"parenttype": "Item",
			"parentfield": "alternative_items",
		},
		fields=["name", "alternative_item_code", "alternative_item_name"],
		order_by="idx asc",
	)

	existing_codes = [row.alternative_item_code for row in existing_rows if row.alternative_item_code]
	ordered_codes = _merge_ordered_codes(existing_codes, target_codes)
	item_names = _get_item_names(ordered_codes)

	existing_pairs = [
		(row.alternative_item_code, row.alternative_item_name or "") for row in existing_rows
	]
	desired_pairs = [(code, item_names.get(code, "")) for code in ordered_codes]
	if existing_pairs == desired_pairs:
		return

	frappe.db.delete(
		"Alternative Item",
		{
			"parent": item_code,
			"parenttype": "Item",
			"parentfield": "alternative_items",
		},
	)

	for idx, code in enumerate(ordered_codes, start=1):
		child = frappe.get_doc(
			{
				"doctype": "Alternative Item",
				"parent": item_code,
				"parenttype": "Item",
				"parentfield": "alternative_items",
				"idx": idx,
				"alternative_item_code": code,
				"alternative_item_name": item_names.get(code, ""),
			}
		)
		child.set_new_name()
		child.db_insert()

	frappe.clear_document_cache("Item", item_code)


def load_item_alternative_items(doc, method=None):
	"""Populate Item.alternative_items from Item Alternative when loading the form."""
	if doc.is_new() or not doc.name or not doc.meta.has_field("alternative_items"):
		return

	target_codes = get_item_alternatives_for_item(doc.name)
	existing_rows = doc.get("alternative_items") or []
	existing_codes = [row.alternative_item_code for row in existing_rows if row.alternative_item_code]
	item_names = _get_item_names(target_codes)

	if set(existing_codes) == set(target_codes) and len(existing_codes) == len(target_codes):
		for row in existing_rows:
			if row.alternative_item_code and not row.alternative_item_name:
				row.alternative_item_name = item_names.get(row.alternative_item_code, "")
		return

	ordered_codes = _merge_ordered_codes(existing_codes, target_codes)
	doc.set("alternative_items", [])
	for code in ordered_codes:
		doc.append(
			"alternative_items",
			{
				"alternative_item_code": code,
				"alternative_item_name": item_names.get(code, ""),
			},
		)


def validate_item_alternative_items(doc, method=None):
	"""Prevent self-references and duplicates in Item.alternative_items."""
	if not doc.meta.has_field("alternative_items"):
		return

	rows = doc.get("alternative_items") or []
	if not rows:
		return

	codes = [row.alternative_item_code for row in rows if row.alternative_item_code]
	item_names = _get_item_names(codes)
	seen = set()

	for row in rows:
		alt_code = row.alternative_item_code
		if not alt_code:
			continue

		if alt_code == doc.item_code or (doc.name and alt_code == doc.name):
			frappe.throw(
				_("Alternative item cannot be the same as {0}").format(frappe.bold(alt_code)),
				title=_("Invalid Alternative Item"),
			)

		if alt_code in seen:
			frappe.throw(
				_("Item {0} is already added in Alternative Items").format(frappe.bold(alt_code)),
				title=_("Duplicate Entry"),
			)

		seen.add(alt_code)
		if not row.alternative_item_name:
			row.alternative_item_name = item_names.get(alt_code, "")


def sync_item_alternative_items(doc, method=None):
	"""Sync Item.alternative_items with ERPNext Item Alternative in two-way mode."""
	if frappe.flags.get("in_sync_item_alternative"):
		return
	if not doc.meta.has_field("alternative_items"):
		return

	desired_alts = []
	seen = set()
	for row in doc.get("alternative_items") or []:
		code = row.get("alternative_item_code")
		if code and code != doc.name and code not in seen:
			seen.add(code)
			desired_alts.append(code)

	desired_set = set(desired_alts)

	frappe.flags.in_sync_item_alternative = True
	try:
		forward_records = frappe.get_all(
			"Item Alternative",
			filters={"item_code": doc.name},
			fields=["name", "item_code", "alternative_item_code", "two_way"],
		)
		reverse_two_way_records = frappe.get_all(
			"Item Alternative",
			filters={"alternative_item_code": doc.name, "two_way": 1},
			fields=["name", "item_code", "alternative_item_code", "two_way"],
		)

		forward_map = {rec.alternative_item_code: rec for rec in forward_records}
		reverse_two_way_map = {rec.item_code: rec for rec in reverse_two_way_records}

		for rec in forward_records:
			if rec.alternative_item_code not in desired_set:
				frappe.delete_doc("Item Alternative", rec.name, ignore_permissions=True)

		for rec in reverse_two_way_records:
			if rec.item_code not in desired_set:
				frappe.delete_doc("Item Alternative", rec.name, ignore_permissions=True)

		if not doc.allow_alternative_item:
			return

		for alt_code in desired_alts:
			if not frappe.db.get_value("Item", alt_code, "allow_alternative_item"):
				frappe.db.set_value("Item", alt_code, "allow_alternative_item", 1)

			if alt_code in forward_map:
				rec = forward_map[alt_code]
				if not rec.two_way:
					alt_doc = frappe.get_doc("Item Alternative", rec.name)
					alt_doc.two_way = 1
					alt_doc.save(ignore_permissions=True)
			elif alt_code not in reverse_two_way_map:
				rev_one_way = frappe.db.get_value(
					"Item Alternative",
					{"item_code": alt_code, "alternative_item_code": doc.name, "two_way": 0},
					"name",
				)
				if rev_one_way:
					alt_doc = frappe.get_doc("Item Alternative", rev_one_way)
					alt_doc.two_way = 1
					alt_doc.save(ignore_permissions=True)
				else:
					alt_doc = frappe.get_doc(
						{
							"doctype": "Item Alternative",
							"item_code": doc.name,
							"alternative_item_code": alt_code,
							"two_way": 1,
						}
					)
					alt_doc.insert(ignore_permissions=True)

			sync_item_child_table(alt_code)
	finally:
		frappe.flags.in_sync_item_alternative = False


def sync_item_from_item_alternative(doc, method=None):
	"""Sync Item Alternative Items child tables when an Item Alternative record is saved."""
	affected_items = {doc.item_code, doc.alternative_item_code}
	prev = doc.get_doc_before_save()
	if prev:
		affected_items.update([prev.item_code, prev.alternative_item_code])

	for item_code in affected_items:
		if item_code:
			sync_item_child_table(item_code)


def remove_item_from_item_alternative(doc, method=None):
	"""Sync Item Alternative Items child tables after an Item Alternative record is deleted."""
	for item_code in {doc.item_code, doc.alternative_item_code}:
		if item_code:
			sync_item_child_table(item_code)


def sync_all_item_alternatives():
	"""Backfill Item.alternative_items child tables for all existing Item Alternative records."""
	if not frappe.db.table_exists("Alternative Item"):
		return

	records = frappe.get_all(
		"Item Alternative",
		fields=["item_code", "alternative_item_code"],
	)
	item_codes = set()
	for rec in records:
		if rec.item_code:
			item_codes.add(rec.item_code)
		if rec.alternative_item_code:
			item_codes.add(rec.alternative_item_code)

	for item_code in item_codes:
		sync_item_child_table(item_code)
