import frappe
from frappe.tests.utils import FrappeTestCase

from trident_attendance import telegram_link
from trident_attendance.telegram_link import employee_for_telegram, set_telegram_id
from trident_attendance.tests import helpers

ID = "7000000001"


class TestTelegramLink(FrappeTestCase):
	def setUp(self):
		super().setUp()
		self.addCleanup(helpers.reset)
		frappe.set_user("Administrator")
		telegram_link.ensure_roles()
		self.a = helpers.make_self_service_employee("Tokteleone")[0].name
		self.b = helpers.make_self_service_employee("Tokteletwo")[0].name
		self.linker = helpers.make_user(f"tg-link@{helpers.TEST_DOMAIN}", roles=[telegram_link.LINK_ROLE]).name
		self.bot = helpers.make_user(f"tg-bot@{helpers.TEST_DOMAIN}", roles=[telegram_link.LOOKUP_ROLE]).name
		self.hr = helpers.make_user(f"tg-hr@{helpers.TEST_DOMAIN}", roles=["HR User", "HR Manager"]).name
		frappe.set_user(self.linker)

	def held(self, employee):
		return frappe.db.get_value("Employee", employee, telegram_link.FIELD)

	def test_set_look_up_and_clear(self):
		set_telegram_id(self.a, ID)
		frappe.set_user(self.bot)
		self.assertEqual(employee_for_telegram(ID)["employee"], self.a)
		self.assertIsNone(employee_for_telegram("12345")["employee"])
		frappe.set_user(self.linker)
		set_telegram_id(self.a, "")
		set_telegram_id(self.b, "")  # two employees without one
		self.assertIsNone(self.held(self.a))

	def test_one_employee_per_id_but_a_leaver_gives_it_up(self):
		set_telegram_id(self.a, ID)
		with self.assertRaises(frappe.ValidationError):
			set_telegram_id(self.b, ID)
		frappe.db.set_value("Employee", self.a, "status", "Left")
		self.assertIsNone(employee_for_telegram(ID)["employee"])
		set_telegram_id(self.b, ID)
		self.assertEqual((self.held(self.a), self.held(self.b)), (None, ID))

	def test_who_may_and_what_is_refused(self):
		for value in ("abc", "-100123", "0", "1" * 25):
			with self.assertRaises(frappe.ValidationError):
				set_telegram_id(self.a, value)
		with self.assertRaises(frappe.ValidationError):
			set_telegram_id("NO-SUCH-EMPLOYEE", ID)
		for user in (self.bot, self.hr):
			frappe.set_user(user)
			with self.assertRaises(frappe.PermissionError):
				set_telegram_id(self.a, ID)
		with self.assertRaises(frappe.PermissionError):
			employee_for_telegram(ID)

	def test_the_form_cannot_change_it_and_other_edits_still_save(self):
		set_telegram_id(self.a, ID)
		frappe.set_user("Administrator")
		doc = frappe.get_doc("Employee", self.a)
		doc.custom_telegram_id = "999"
		with self.assertRaises(frappe.ValidationError):
			doc.save()
		doc = frappe.get_doc("Employee", self.a)
		doc.bio = "still saves"
		doc.save()
		self.assertEqual(self.held(self.a), ID)
