// "Send messenger" on a Sales Invoice, a cheque being paid out, and a Customer. It opens the web app's errand form with
// the record filled in. Not shown until Trident Attendance Settings > Errands Web App is set.

frappe.provide("trident_attendance");

trident_attendance.send_messenger = function (frm) {
	if (frm.is_new()) return;
	const doctype = frm.doctype;
	if (doctype === "Sales Invoice" && frm.doc.docstatus !== 1) return;
	if (doctype === "Payment Entry" && (frm.doc.payment_type !== "Pay" || frm.doc.docstatus === 2)) return;
	const name = frm.doc.name;
	frappe.call({
		method: "trident_attendance.errand_route.get_send_link",
		type: "GET",
		args: { doctype, name },
		callback(r) {
			if (!r.message || frm.doc.name !== name) return;
			frm.add_custom_button(__("Send messenger"), () => window.open(r.message, "_blank", "noopener"));
		},
	});
};

// This file is loaded once per form type: each form is given its handler once.
trident_attendance.send_messenger_on = trident_attendance.send_messenger_on || {};
["Sales Invoice", "Payment Entry", "Customer"].forEach((doctype) => {
	if (trident_attendance.send_messenger_on[doctype]) return;
	trident_attendance.send_messenger_on[doctype] = true;
	frappe.ui.form.on(doctype, { refresh: trident_attendance.send_messenger });
});
