import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, getdate, now_datetime, nowdate

from trident_attendance import shift_expiry, work_day
from trident_attendance.install import after_migrate
from trident_attendance.tests import helpers
from trident_attendance.tests.test_own_shift import NIGHT, assign, make_shift_type


def job_name():
	name = frappe.db.get_value("Scheduled Job Type", {"method": shift_expiry.JOB_METHOD})
	if name:
		return name
	doc = frappe.get_doc({"doctype": "Scheduled Job Type", "method": shift_expiry.JOB_METHOD, "frequency": "Daily"})
	return doc.insert(ignore_permissions=True).name


class TestShiftExpiryKeptOff(FrappeTestCase):
	def setUp(self):
		super().setUp()
		self.addCleanup(helpers.reset)
		frappe.set_user("Administrator")
		work_day.clear_cache()
		self.addCleanup(work_day.clear_cache)
		make_shift_type(NIGHT, "19:00:00", "07:00:00")
		emp, self.user = helpers.make_self_service_employee("Tokexpiry")
		self.employee = emp.name
		self.job = job_name()
		self.night = add_days(getdate(nowdate()), -5)

	def switch_on(self, last_execution=None):
		frappe.db.set_value("Scheduled Job Type", self.job, {"stopped": 0, "last_execution": last_execution})

	def status(self, name):
		return frappe.db.get_value("Shift Assignment", name, "status")

	def test_the_job_is_stopped_and_stays_stopped(self):
		self.switch_on()
		self.assertEqual(shift_expiry.keep_off(), {"stopped": 1, "reactivated": 0})
		self.assertEqual(frappe.db.get_value("Scheduled Job Type", self.job, "stopped"), 1)
		self.assertEqual(shift_expiry.keep_off(), {"stopped": 0, "reactivated": 0})

	def test_a_migrate_stops_it_again(self):
		self.switch_on()
		after_migrate()
		self.assertEqual(frappe.db.get_value("Scheduled Job Type", self.job, "stopped"), 1)

	def test_a_night_the_job_expired_is_a_night_again(self):
		from hrms.hr.doctype.shift_assignment.shift_assignment import mark_expired_shift_assignments_as_inactive

		name = assign(self.employee, NIGHT, self.night, self.night)
		self.assertTrue(work_day.night_on(self.employee, self.night))
		self.switch_on(last_execution=now_datetime())
		mark_expired_shift_assignments_as_inactive()
		work_day.clear_cache()
		self.assertEqual(self.status(name), "Inactive")
		self.assertIsNone(work_day.night_on(self.employee, self.night))

		self.assertEqual(shift_expiry.keep_off()["reactivated"], 1)
		work_day.clear_cache()
		self.assertEqual(self.status(name), "Active")
		self.assertTrue(work_day.night_on(self.employee, self.night))

	def test_one_taken_back_by_hand_stays_inactive(self):
		by_hand = assign(self.employee, NIGHT, self.night, self.night)
		frappe.db.set_value(
			"Shift Assignment", by_hand, {"status": "Inactive", "modified_by": self.user}, update_modified=False
		)
		# Yesterday's is too recent for the job to have touched: whoever set it Inactive meant it.
		recent = assign(self.employee, NIGHT, add_days(getdate(nowdate()), -1), add_days(getdate(nowdate()), -1))
		frappe.db.set_value("Shift Assignment", recent, "status", "Inactive")
		self.switch_on(last_execution=now_datetime())

		self.assertEqual(shift_expiry.keep_off(), {"stopped": 1, "reactivated": 0})
		self.assertEqual((self.status(by_hand), self.status(recent)), ("Inactive", "Inactive"))

	def test_an_earlier_runs_expiries_are_left(self):
		name = assign(self.employee, NIGHT, self.night, self.night)
		frappe.db.set_value("Shift Assignment", name, "status", "Inactive")
		self.switch_on(last_execution=add_days(now_datetime(), 1))

		self.assertEqual(shift_expiry.keep_off(), {"stopped": 1, "reactivated": 0})
		self.assertEqual(self.status(name), "Inactive")
