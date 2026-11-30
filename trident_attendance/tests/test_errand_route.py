from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from trident_attendance import errand_route
from trident_attendance.errand_route import get_route, get_send_link
from trident_attendance.tests import helpers

START, END = "2026-11-30T06:00:00Z", "2026-11-30T07:00:00Z"


def fix(minute, lat=-1.3):
	return {"fixTime": f"2026-11-30T06:{minute:02d}:00.000+00:00", "latitude": lat, "longitude": 36.8, "valid": True}


class TestErrandRoute(FrappeTestCase):
	def setUp(self):
		super().setUp()
		self.addCleanup(helpers.reset)
		frappe.set_user("Administrator")
		if not frappe.db.exists("Designation", errand_route.DESIGNATION):
			frappe.get_doc({"doctype": "Designation", "designation_name": errand_route.DESIGNATION}).insert()
		emp, self.user = helpers.make_self_service_employee("Tokmess")
		self.employee = emp.name
		frappe.db.set_value("Employee", self.employee, "designation", errand_route.DESIGNATION)
		self.hr = helpers.make_user(f"hr-route@{helpers.TEST_DOMAIN}", roles=["HR User"]).name
		helpers.set_settings(traccar_url="https://traccar.example", errand_bike_device="", errands_url="https://app.example")
		self.positions = {self.employee: [fix(20), fix(10)]}

		def fake(base, settings, path, params):
			if path == "/api/devices":
				unique = params["uniqueId"]
				return [{"id": unique, "uniqueId": unique}] if unique in self.positions else []
			return self.positions[params["deviceId"]]

		patcher = patch.object(errand_route, "_traccar_get", fake)
		patcher.start()
		self.addCleanup(patcher.stop)
		frappe.set_user(self.hr)

	def test_the_phone_oldest_first(self):
		got = get_route(self.employee, START, END)
		self.assertEqual(got["source"], "phone")
		self.assertEqual([p["at"][14:16] for p in got["points"]], ["10", "20"])

	def test_the_bike_is_the_truth_and_the_phone_stands_in(self):
		helpers.set_settings(errand_bike_device="860000000000001")
		self.positions["860000000000001"] = [fix(5, -1.4)]
		self.assertEqual(get_route(self.employee, START, END)["source"], "bike")
		self.positions["860000000000001"] = []
		self.assertEqual(get_route(self.employee, START, END)["source"], "phone")

	def test_only_the_time_asked_and_real_positions(self):
		self.positions[self.employee] = [
			{**fix(10), "fixTime": "2026-11-30T08:10:00Z"}, {**fix(11), "valid": False}, {**fix(12), "latitude": 0, "longitude": 0},
		]
		self.assertEqual(get_route(self.employee, START, END), {"source": "", "points": []})

	def test_only_hr_and_only_about_the_messenger(self):
		frappe.set_user(self.user)
		self.assertRaises(frappe.PermissionError, get_route, self.employee, START, END)
		frappe.set_user("Guest")
		self.assertRaises(frappe.PermissionError, get_route, self.employee, START, END)
		frappe.set_user(self.hr)
		frappe.db.set_value("Employee", self.employee, "designation", None)
		self.assertRaises(frappe.PermissionError, get_route, self.employee, START, END)

	def test_at_most_a_day(self):
		for start, end in ((START, "2026-12-02T06:00:00Z"), (END, START), ("x", END)):
			self.assertRaises(frappe.ValidationError, get_route, self.employee, start, end)

	def test_no_traccar_no_route(self):
		helpers.set_settings(traccar_url="")
		self.assertEqual(get_route(self.employee, START, END)["points"], [])

	def test_the_button_link(self):
		frappe.set_user("Administrator")
		with patch.object(frappe, "has_permission", return_value=True):
			self.assertEqual(get_send_link("Sales Invoice", "SI 1&2"),
				"https://app.example/errands/send?doctype=Sales+Invoice&name=SI+1%262")
			self.assertEqual(get_send_link("User", "x"), "")
			for url in ("", "http://app.example", "javascript:alert(1)"):
				helpers.set_settings(errands_url=url)
				self.assertEqual(get_send_link("Customer", "C"), "")
		helpers.set_settings(errands_url="https://app.example")
		with patch.object(frappe, "has_permission", return_value=False):
			self.assertEqual(get_send_link("Customer", "C"), "")
