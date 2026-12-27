# -*- coding: utf-8 -*-
# Geofencing and distance computation on hr.attendance.
# Shared by hr_attendance_mobile_app and amcs_hr_face_attendance: both controllers
# call _verify_location_before_attendance() BEFORE any attendance record is
# written when the employee has geofencing enabled, and _check_company_range()
# flags out_of_range attendances afterwards.
from math import radians, sin, cos, sqrt, atan2

from odoo import api, fields, models, _
from odoo.exceptions import UserError

LOCATION_PARAM = 'hr_attendance_map_geolocation.attendance_location'


class HrAttendance(models.Model):
    _inherit = 'hr.attendance'

    @api.model_create_multi
    def create(self, vals_list):
        attendances = super().create(vals_list)
        attendances._check_company_range()
        return attendances

    def write(self, values):
        res = super().write(values)
        # Prevent recursion: if we are only updating the flag, do not re-check
        if not (len(values) == 1 and 'out_of_range' in values):
            self._check_company_range()
        return res

    def _get_allowed_distance_meters(self):
        """Read the allowed perimeter in meters.

        Odoo 20 removed ``ir.config_parameter.get_param`` and exposes typed
        getters (``get_int``); older versions (18/19) only provide
        ``get_param``. Support both so the module stays version-agnostic.
        """
        params = self.env['ir.config_parameter'].sudo()
        if hasattr(params, 'get_int'):
            return params.get_int(LOCATION_PARAM, default=100)
        try:
            return int(params.get_param(LOCATION_PARAM, default=100))
        except (TypeError, ValueError):
            return 100

    def _compute_distance(self, lat1, lon1, lat2, lon2):
        # Radius of the earth in kilometers
        R = 6371.0

        # Convert latitude and longitude from degrees to radians
        lat1, lon1, lat2, lon2 = map(radians, [lat1, lon1, lat2, lon2])

        # Calculate the change in coordinates
        dlon = lon2 - lon1
        dlat = lat2 - lat1

        # Apply Haversine formula
        a = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
        c = 2 * atan2(sqrt(a), sqrt(1 - a))
        distance = R * c
        return distance

    def _get_work_coordinates(self, employee):
        """Resolve the (lat, lng) reference point of the employee's workplace.

        Does not rely on the form-only onchange/computed fields so it also
        works for records configured through the API or syncs.
        """
        lat = lng = False
        geol = employee.geolocation
        if geol and ',' in geol:
            try:
                parts = geol.split(',', 1)
                lat, lng = float(parts[0]), float(parts[1])
            except (TypeError, ValueError):
                lat = lng = False
        if not lat and not lng:
            address = employee.work_location_id.address_id
            if not address:
                address = employee.company_id.partner_id
            if address:
                lat = address.partner_latitude
                lng = address.partner_longitude
        return lat, lng

    @api.model
    def _verify_location_before_attendance(self, employee, latitude,
                                           longitude, phase):
        """Geofencing gate used by the mobile app and the face kiosk.

        When the employee has 'Active location' enabled, refuse the punch
        (raise UserError) BEFORE any attendance data is registered if the
        device position is missing, invalid, or outside the allowed perimeter.
        phase: 'in' or 'out' (only used in the error message).
        """
        if not employee.active_location:
            return

        verb = _('check-in') if phase == 'in' else _('check-out')
        if latitude is None or longitude is None:
            raise UserError(_(
                "Your position is required to punch in/out. "
                "Please enable location access and try again."))
        try:
            latitude = float(latitude)
            longitude = float(longitude)
        except (TypeError, ValueError):
            raise UserError(
                _("Invalid GPS coordinates received, %s refused.") % verb)

        location_latitude, location_longitude = self._get_work_coordinates(
            employee)
        if not location_latitude and not location_longitude:
            raise UserError(_(
                "Your work location has no coordinates registered. "
                "Please contact your HR manager."))

        allowed_distance_meters = self._get_allowed_distance_meters()
        distance_meters = self._compute_distance(
            location_latitude, location_longitude,
            latitude, longitude) * 1000  # Convert kilometers to meters
        if distance_meters > allowed_distance_meters:
            raise UserError(_(
                "%s refused: you are %.0f m away from your work location "
                "(%d m allowed).") % (verb.capitalize(), distance_meters,
                                      allowed_distance_meters))

    def _check_company_range(self):
        allowed_distance_meters = self._get_allowed_distance_meters()
        for attendance in self:
            employee = attendance.employee_id
            if not employee.active_location:
                continue
            if not (attendance.in_latitude and attendance.in_longitude):
                continue
            location_latitude, location_longitude = self._get_work_coordinates(
                employee)
            if not (location_latitude and location_longitude):
                continue
            distance_meters = self._compute_distance(
                location_latitude, location_longitude,
                attendance.in_latitude, attendance.in_longitude
            ) * 1000  # Convert kilometers to meters
            attendance.out_of_range = distance_meters > allowed_distance_meters

    in_latitude = fields.Float("Check-in Latitude", digits="Location",
                               readonly=True)
    in_longitude = fields.Float("Check-in Longitude", digits="Location",
                                readonly=True)

    out_latitude = fields.Float("Check-out Latitude", digits="Location",
                                readonly=True)
    out_longitude = fields.Float("Check-out Longitude", digits="Location",
                                 readonly=True)
    out_of_range = fields.Boolean("Out of Range", readonly=True)

    def action_in_attendance_maps(self):
        self.ensure_one()
        lat, lng = self.in_latitude, self.in_longitude
        if not (lat and lng):
            return
        return {
            'type': 'ir.actions.act_url',
            'url': 'http://maps.google.com/maps?q=%s,%s' % (lat, lng),
            'target': '_new',
        }

    def action_out_attendance_maps(self):
        self.ensure_one()
        lat, lng = self.out_latitude, self.out_longitude
        if not (lat and lng):
            return
        return {
            'type': 'ir.actions.act_url',
            'url': 'http://maps.google.com/maps?q=%s,%s' % (lat, lng),
            'target': '_new',
        }
