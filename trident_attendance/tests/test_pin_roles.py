import frappe

from trident_attendance.employee_access import (
	DEFAULT_PIN_SIGN_IN_ROLES,
	SELF_SERVICE_ROLES,
	issue_employee_token,
	pin_sign_in_roles,
	seed_pin_sign_in_roles,
)
from trident_attendance.tests import helpers
from trident_attendance.tests.test_employee_access import HUB, EmployeeAccessCase
from trident_attendance.utils import SETTINGS_DOCTYPE


class TestPinSignInRoles(EmployeeAccessCase):
	"""Which roles may sign in with ID, PIN and code is the site's own list (Trident Attendance
	Settings > Roles That May Sign In With a PIN), changed there with no release of the app."""

	# `issue_employee_token` is the hub's shortest way to a token; it answers only with this on.
	FACE_SIGN_IN = 1

	def give(self, *roles):
		frappe.set_user("Administrator")
		frappe.get_doc("User", self.user).add_roles(*roles)
		frappe.set_user(HUB)

	def own_permission(self):
		return frappe.db.exists(
			"User Permission",
			{"user": self.user, "allow": "Employee", "for_value": self.employee, "apply_to_all_doctypes": 1},
		)

	def test_a_role_put_on_the_list_lets_its_holder_in_and_taken_off_keeps_them_out(self):
		self.give("Projects User")
		self.assertRefused(issue_employee_token(self.employee, "own"), "user_has_other_roles")

		helpers.set_pin_roles({"Projects User": False})
		self.assertTrue(issue_employee_token(self.employee, "own")["ok"])

		helpers.set_pin_roles({})
		self.assertRefused(issue_employee_token(self.employee, "own"), "user_has_other_roles")

	def test_every_role_the_user_holds_must_be_listed(self):
		self.give("Attendance Marking", "Projects User")
		helpers.set_pin_roles({"Attendance Marking": True})
		self.assertRefused(issue_employee_token(self.employee, "own"), "user_has_other_roles")
		helpers.set_pin_roles({"Attendance Marking": True, "Projects User": False})
		self.assertTrue(issue_employee_token(self.employee, "own")["ok"])

	def test_an_empty_list_still_lets_a_plain_employee_in(self):
		helpers.set_pin_roles({})
		self.assertEqual(pin_sign_in_roles(), (SELF_SERVICE_ROLES, frozenset()))
		self.assertTrue(issue_employee_token(self.employee, "own")["ok"])
		self.give("Attendance Marking")
		self.assertRefused(issue_employee_token(self.employee, "own"), "user_has_other_roles")

	def test_the_tick_decides_whether_the_person_is_limited_to_their_own_records(self):
		frappe.db.delete("User Permission", {"user": self.user})
		self.give("Projects User")
		helpers.set_pin_roles({"Projects User": True})
		self.assertTrue(issue_employee_token(self.employee, "own")["ok"])
		self.assertFalse(self.own_permission(), "works with other people's records: left as the office set them up")

		helpers.set_pin_roles({"Projects User": False})
		self.assertTrue(issue_employee_token(self.employee, "own")["ok"])
		self.assertTrue(self.own_permission())

	def test_a_system_manager_is_never_signed_in_this_way_whatever_the_list_says(self):
		# Written past the page's own check, as a row left by an older version would be.
		helpers.set_pin_roles({"System Manager": True, "Attendance Marking": True})
		self.assertNotIn("System Manager", pin_sign_in_roles()[0])
		self.give("System Manager")
		self.assertRefused(issue_employee_token(self.employee, "own"), "user_has_other_roles")

	def test_the_hub_is_never_signed_in_as_an_employee_even_with_its_role_listed(self):
		helpers.set_pin_roles({"Attendance Admin": True})
		frappe.db.set_value("Employee", self.employee, "user_id", HUB)
		self.assertRefused(issue_employee_token(self.employee, "own"), "user_has_other_roles")

	def test_the_page_refuses_system_manager_and_a_role_twice(self):
		frappe.set_user("Administrator")
		for rows in (
			[{"role": "System Manager"}],
			[{"role": "Attendance Marking"}, {"role": "Attendance Marking", "keeps_access": 1}],
		):
			settings = frappe.get_doc(SETTINGS_DOCTYPE)
			settings.set("pin_sign_in_roles", rows)
			self.assertRaises(frappe.ValidationError, settings.save)

	def test_only_a_system_manager_changes_the_list(self):
		frappe.set_user("Administrator")
		hr = helpers.make_user(f"hr-pin@{helpers.TEST_DOMAIN}", roles=["HR Manager", "Attendance Admin"]).name
		frappe.set_user(hr)
		for change in (
			lambda s: s.append("pin_sign_in_roles", {"role": "HR Manager"}),
			lambda s: s.set("pin_sign_in_roles", []),
			lambda s: s.pin_sign_in_roles[0].set("keeps_access", 0 if s.pin_sign_in_roles[0].keeps_access else 1),
		):
			settings = frappe.get_doc(SETTINGS_DOCTYPE)
			change(settings)
			self.assertRaises(frappe.PermissionError, settings.save)
		# The rest of the page is still theirs to save, with the list as it was.
		before = pin_sign_in_roles(frappe.get_doc(SETTINGS_DOCTYPE))
		settings = frappe.get_doc(SETTINGS_DOCTYPE)
		settings.photo_retention_days = 33
		settings.save()
		self.assertEqual(pin_sign_in_roles(frappe.get_doc(SETTINGS_DOCTYPE)), before)

		frappe.set_user("Administrator")
		settings = frappe.get_doc(SETTINGS_DOCTYPE)
		settings.append("pin_sign_in_roles", {"role": "Projects User"})
		settings.save()
		self.assertIn("Projects User", pin_sign_in_roles(frappe.get_doc(SETTINGS_DOCTYPE))[0])

	def test_the_list_is_given_its_starting_rows_once(self):
		frappe.set_user("Administrator")
		helpers.set_pin_roles({})
		helpers.set_settings(pin_roles_seeded=0)
		seed_pin_sign_in_roles()
		frappe.clear_document_cache(SETTINGS_DOCTYPE, SETTINGS_DOCTYPE)
		allowed, keeps = pin_sign_in_roles(frappe.get_doc(SETTINGS_DOCTYPE))
		expected = {r for r in DEFAULT_PIN_SIGN_IN_ROLES if frappe.db.exists("Role", r)}
		self.assertIn("Attendance Marking", expected)
		self.assertEqual(allowed - SELF_SERVICE_ROLES, expected)
		self.assertEqual(keeps, {r for r in expected if DEFAULT_PIN_SIGN_IN_ROLES[r]})

		# Emptied by the site afterwards: it stays empty.
		helpers.set_pin_roles({})
		seed_pin_sign_in_roles()
		frappe.clear_document_cache(SETTINGS_DOCTYPE, SETTINGS_DOCTYPE)
		self.assertEqual(pin_sign_in_roles(frappe.get_doc(SETTINGS_DOCTYPE))[0], SELF_SERVICE_ROLES)

	def test_a_list_already_filled_in_is_not_overwritten_by_the_starting_rows(self):
		frappe.set_user("Administrator")
		helpers.set_pin_roles({"Projects User": False})
		helpers.set_settings(pin_roles_seeded=0)
		seed_pin_sign_in_roles()
		frappe.clear_document_cache(SETTINGS_DOCTYPE, SETTINGS_DOCTYPE)
		self.assertEqual(pin_sign_in_roles(frappe.get_doc(SETTINGS_DOCTYPE))[0] - SELF_SERVICE_ROLES, {"Projects User"})
