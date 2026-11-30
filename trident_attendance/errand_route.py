"""The office messenger's positions while he is out on an errand, for the web app's Errands.

The bike's tracker (Trident Attendance Settings > Errand Bike Tracker) is the truth; his phone stands in when the tracker
has nothing for the time asked. Only people with the designation Office Messenger can be asked about, only by HR, an
Attendance Admin or a System Manager (the web app's service user is one), and at most a day at a time. Nothing is kept.
"""

from datetime import timedelta, timezone
from urllib.parse import urlencode

import frappe
from frappe import _

from trident_attendance.locate import _parse_time, _traccar_get, _TraccarError
from trident_attendance.utils import get_settings, is_viewer, require_signed_in

DESIGNATION = "Office Messenger"
MAX_SPAN = timedelta(hours=24)
MAX_POINTS = 5000
LINK_DOCTYPES = ("Sales Invoice", "Payment Entry", "Customer")


def _iso(when) -> str:
	return when.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _points(base, settings, unique_id, start, end) -> list[dict]:
	devices = _traccar_get(base, settings, "/api/devices", {"uniqueId": unique_id}) or []
	device = next((d for d in devices if str(d.get("uniqueId")) == unique_id), None)
	if not device:
		return []
	rows = _traccar_get(base, settings, "/api/positions", {"deviceId": device["id"], "from": _iso(start), "to": _iso(end)}) or []
	out = []
	for p in rows:
		at = _parse_time(p.get("fixTime"))
		if at and start <= at <= end and p.get("valid", True) and (p.get("latitude") or p.get("longitude")):
			out.append({"at": _iso(at), "lat": p.get("latitude"), "lng": p.get("longitude")})
	return sorted(out, key=lambda p: p["at"])[:MAX_POINTS]


@frappe.whitelist(methods=["GET"])
def get_route(employee: str, start: str, end: str) -> dict:
	"""{"source": "bike" | "phone" | "", "points": [{"at", "lat", "lng"}]}, oldest first."""
	require_signed_in()
	if not is_viewer():
		frappe.throw(_("Not permitted."), frappe.PermissionError)
	if frappe.db.get_value("Employee", employee, "designation") != DESIGNATION:
		frappe.throw(_("Only the office messenger's errands have a route."), frappe.PermissionError)
	first, last = _parse_time(start), _parse_time(end)
	if not first or not last or not timedelta(0) <= last - first <= MAX_SPAN:
		frappe.throw(_("Ask for a time of at most one day."))
	settings = get_settings()
	base = (settings.get("traccar_url") or "").strip().rstrip("/")
	if not base:
		return {"source": "", "points": []}
	try:
		for source, unique_id in (("bike", (settings.get("errand_bike_device") or "").strip()), ("phone", employee)):
			points = _points(base, settings, unique_id, first, last) if unique_id else []
			if points:
				return {"source": source, "points": points}
	except _TraccarError as e:
		frappe.throw(str(e))
	return {"source": "", "points": []}


@frappe.whitelist(methods=["GET"])
def get_send_link(doctype: str, name: str) -> str:
	"""Where the Send messenger button goes: the web app's form, filled in from this record. "" when not set up."""
	require_signed_in()
	if doctype not in LINK_DOCTYPES:
		return ""
	url = (get_settings().get("errands_url") or "").strip().rstrip("/")
	if not url.startswith("https://") or not frappe.has_permission(doctype, "read", name):
		return ""
	return f"{url}/errands/send?{urlencode({'doctype': doctype, 'name': name})}"
