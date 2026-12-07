# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    attendance_location = fields.Integer(
        string='Allowed Distance',
        help='Allowed distance from the employee work location in meters '
             '(geofencing for the mobile app and the face kiosk).',
        default=100,
        config_parameter='hr_attendance_map_geolocation.attendance_location',
    )
