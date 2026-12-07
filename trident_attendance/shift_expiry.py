"""Past Shift Assignments stay Active: HRMS's nightly expiry job is kept switched off.

HRMS has a daily job, `mark_expired_shift_assignments_as_inactive`, that sets every submitted
Shift Assignment whose end date is more than a day past to Inactive. Everything here reads a
day's shift from the Active assignment covering it (work_day.assignment_on, own_shift.shifts,
the hub's night booking), for past days as much as for today: a night's morning clock-out belongs
to the night only while its assignment is Active. With the job running, a night shift already
marked was read again as a calendar day once its assignment expired, and its Attendance was
cancelled (Astral, November 2026: every night worker lost the day about a week later).

Inactive also has to keep its one meaning, "taken back": the hub sets an assignment Inactive when
HRMS will not let it cancel one, and HR does the same by hand. So the job cannot run beside this
app, and the app keeps it stopped:

- after every migrate (an update must not switch it back on), and
- every hour, in case someone starts it again in the Desk.

When the job is found running, the assignments its last run expired are made Active again. Those
are told apart from ones taken back by hand: the job stamps them itself, as Administrator, in the
minutes after its own start, and only touches ones that ended before the day before. Assignments
expired by earlier runs are left as they are: days already marked from them are history.
"""

import frappe
from frappe.utils import add_days, add_to_date, get_datetime, getdate

JOB_METHOD = "hrms.hr.doctype.shift_assignment.shift_assignment.mark_expired_shift_assignments_as_inactive"
RUN_MINUTES = 30  # the job's own writes fall within this long after its start


def keep_off() -> dict:
	"""Stop HRMS's expiry job if it is on, and undo what its last run expired. Returns counts."""
	out = {"stopped": 0, "reactivated": 0}
	jobs = frappe.get_all(
		"Scheduled Job Type",
		filters={"method": JOB_METHOD, "stopped": 0},
		fields=["name", "last_execution"],
	)
	for job in jobs:
		frappe.db.set_value("Scheduled Job Type", job.name, "stopped", 1)
		out["stopped"] += 1
		if job.last_execution:
			out["reactivated"] += _undo_run(job.last_execution)
	if out["stopped"]:
		frappe.logger("trident_attendance").info(f"shift expiry job stopped: {out}")
	return out


def _undo_run(started) -> int:
	"""Make Active again the assignments the run that began at `started` set Inactive."""
	started = get_datetime(started)
	names = frappe.get_all(
		"Shift Assignment",
		filters={
			"docstatus": 1,
			"status": "Inactive",
			"modified_by": "Administrator",
			"modified": ["between", [add_to_date(started, minutes=-1), add_to_date(started, minutes=RUN_MINUTES)]],
			"end_date": ["<", add_days(getdate(started), -1)],
		},
		pluck="name",
	)
	for name in names:
		frappe.db.set_value("Shift Assignment", name, "status", "Active")
	return len(names)
