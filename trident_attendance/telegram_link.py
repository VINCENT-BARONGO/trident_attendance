"""Employee.custom_telegram_id: the Telegram account an employee proved is theirs, for the company's bots.

Only the web app writes it (My HR > IT Help > Link Telegram), through set_telegram_id with the role "Telegram Link".
A bot asks employee_for_telegram with the role "Telegram Lookup" and needs no access to Employee. Nobody types it on
the form: a bot trusts this id, so a change made any other way is refused.
"""

import re

import frappe
from frappe import _

FIELD = "custom_telegram_id"
LINK_ROLE = "Telegram Link"
LOOKUP_ROLE = "Telegram Lookup"
_ID = re.compile(r"[1-9][0-9]{0,18}")


def _only(*roles):
	if not (set(roles) | {"System Manager"}) & set(frappe.get_roles()):
		frappe.throw(_("Not permitted."), frappe.PermissionError)


def _clean(telegram_id) -> str:
	value = str(telegram_id or "").strip()
	if value and not _ID.fullmatch(value):
		frappe.throw(_("That is not a Telegram id."))
	return value


@frappe.whitelist(methods=["POST"])
def set_telegram_id(employee: str, telegram_id: str = "") -> dict:
	"""Sets the id, or clears it when empty. An id another employee holds is refused, unless they left."""
	_only(LINK_ROLE)
	value = _clean(telegram_id)
	status = frappe.db.get_value("Employee", employee, "status")
	if not status:
		frappe.throw(_("No such employee."))
	if value:
		if status != "Active":
			frappe.throw(_("The employee is not active."))
		other = frappe.db.get_value("Employee", {FIELD: value, "name": ["!=", employee]}, ["name", "status"], as_dict=True)
		if other and other.status == "Active":
			frappe.throw(_("Another employee holds this Telegram id."))
		if other:
			_write(other.name, "")
	_write(employee, value)
	return {"employee": employee, "telegram_id": value}


def _write(employee, value):
	old = frappe.db.get_value("Employee", employee, FIELD) or ""
	if old == value:
		return
	# Empty is NULL: the field is unique.
	frappe.db.set_value("Employee", employee, FIELD, value or None)
	frappe.get_doc("Employee", employee).add_comment(
		"Info", _("Telegram account linked") if value else _("Telegram account unlinked")
	)


@frappe.whitelist(methods=["GET"])
def employee_for_telegram(telegram_id: str) -> dict:
	"""{"employee": None} unless an Active employee linked this account."""
	_only(LOOKUP_ROLE, LINK_ROLE)
	value = _clean(telegram_id)
	row = value and frappe.db.get_value(
		"Employee",
		{FIELD: value, "status": "Active"},
		["name as employee", "employee_name", "company", "designation", "department"],
		as_dict=True,
	)
	return row or {"employee": None}


def validate_employee(doc, method=None):
	"""Doc event: the id is never set or changed on the form or through the API."""
	before = None if doc.is_new() else frappe.db.get_value("Employee", doc.name, FIELD)
	if (doc.get(FIELD) or "") != (before or ""):
		frappe.throw(_("The Telegram id is set from My HR > IT Help > Link Telegram only."))


def ensure_roles():
	for role in (LINK_ROLE, LOOKUP_ROLE):
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 0}).insert(ignore_permissions=True)
