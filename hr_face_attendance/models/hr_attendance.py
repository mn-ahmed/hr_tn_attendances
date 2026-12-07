# -*- coding: utf-8 -*-
# Face recognition fields for hr.employee and the kiosk tolerance setting.
# The geofencing code (hr_attendance_geolocation.py, hr_employee_geolocation.py)
# moved to amcs_attendance_base.
from odoo import _, api, fields, models

import base64
import io
from PIL import Image

import face_recognition
import numpy as np
import json


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    face_encoding = fields.Text(
        string='Face Encoding',
        help="Base64 encoded face encoding data for attendance verification.",
        compute='_compute_face_encoding',
        store=True)

    @api.depends('image_1920')
    def _compute_face_encoding(self):
        for record in self:
            if record.image_1920:
                img_data = record.image_1920
                try:
                    image = Image.open(io.BytesIO(base64.b64decode(img_data))) or None
                    image_np = np.array(image)

                    # Get encoding
                    face_locations = face_recognition.face_locations(image_np)

                    if not face_locations:
                        raise ValueError(_("No face found in the image."))

                    # Encode face from the first detected face
                    face_encoding = face_recognition.face_encodings(
                        image_np,
                        known_face_locations=face_locations)[0]
                    record.face_encoding = json.dumps(face_encoding.tolist())
                except Exception:
                    record.face_encoding = None

    def _get_encoding_vector(self):
        self.ensure_one()
        if not self.face_encoding:
            return np.array([])
        try:
            vec = np.array(json.loads(self.face_encoding))
            return vec
        except Exception:
            return np.array([])


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    # The "Allowed Distance" geofencing setting lives in amcs_attendance_base.
    kiosk_tolerance = fields.Float(
        string='Kiosk Face Tolerance',
        default=0.5,
        config_parameter='hr_attendance.kiosk_tolerance',
    )
