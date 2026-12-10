# Copyright 2019 ForgeFlow S.L.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

# Mobile-app-specific additions to hr.attendance. The geofencing fields
# (in/out latitude/longitude, out_of_range, map actions) and the
# _verify_location_before_attendance gate live in hr_attendance_base.
from odoo import fields, models


class HrAttendance(models.Model):
    _inherit = "hr.attendance"

    attendance_image = fields.Binary(
        string='Captured Face',
        attachment=True,
    )
