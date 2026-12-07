import io
import json
import base64
import numpy as np
import face_recognition
from odoo import _, http, fields
from odoo.http import request
from odoo.exceptions import UserError

class FaceAttendance(http.Controller):

    # @http.route('/face_attendance', type='http', auth='public', csrf=False)
    # def face_attendance(self, **kwargs):
    #     return """<!DOCTYPE html>
    #             <html>
    #             <head><title>Face Upload</title></head>
    #             <body>
    #                 <h1>Upload Face for Attendance</h1>
    #                 <form action="/submit_face" method="post" enctype="multipart/form-data">
    #                     <input type="file" name="face_image" accept="image/*" required />
    #                     <br><br>
    #                     <input type="submit" value="Submit">
    #                 </form>
    #             </body>
    #             </html>"""
    
    @http.route('/face_attendance', type='http', auth='public', csrf=False)
    def face_attendance(self, **kwargs):
        title = _("Face Attendance")
        heading = _("Take a Photo for Attendance")
        capture = _("Capture")
        submit_photo = _("Submit Photo")
        camera_denied = _("Camera access denied: ")
        return """<!DOCTYPE html>
    <html>
    <head>
        <title>%(title)s</title>
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <style>
            body {
                font-family: Arial, sans-serif;
                margin: 0;
                padding: 0;
                text-align: center;
                background-color: #f2f2f2;
            }
            h1 {
                margin-top: 20px;
            }
            .container {
                max-width: 600px;
                margin: 0 auto;
                margin-top: 7%%;
                padding: 20px;
                border: 1px solid #ccc;
                border-radius: 8px;
                background-color: #fff;
                box-shadow: 0 2px 4px rgba(0, 0, 0, 0.1);
                
            }
            video, canvas {
                width: 100%%;
                height: auto;
                border: 1px solid #ccc;
                border-radius: 8px;
            }
            button, input[type="submit"] {
                margin-top: 15px;
                padding: 10px 20px;
                font-size: 16px;
                border: none;
                background-color: #71639e;
                color: white;
                border-radius: 5px;
                cursor: pointer;
            }
            button:hover, input[type="submit"]:hover {
                background-color: #71639e;
            }
            #submit_photo {
                display: none;
            }
        </style>
    </head>
    <body>
        <div class="container">
            <h1>%(heading)s</h1>
            <video id="video" autoplay playsinline></video>
            <br>
            <button id="snap">%(capture)s</button>
            <canvas id="canvas" style="display: none;"></canvas>
            <form id="uploadForm" action="/submit_face" method="post">
                <input type="hidden" name="face_image" id="face_image">
                <input type="submit" id="submit_photo" value="%(submit_photo)s">
            </form>
        </div>

        <script>
            const video = document.getElementById('video');
            const canvas = document.getElementById('canvas');
            const snap = document.getElementById('snap');
            const faceImageInput = document.getElementById('face_image');
            const context = canvas.getContext('2d');

            navigator.mediaDevices.getUserMedia({ video: true })
                .then(stream => {
                    video.srcObject = stream;
                })
                .catch(err => {
                    alert("%(camera_denied)s" + err);
                });

            snap.addEventListener('click', () => {
                canvas.style.display = 'block';
                canvas.width = video.videoWidth;
                canvas.height = video.videoHeight;
                context.drawImage(video, 0, 0, canvas.width, canvas.height);
                document.querySelector('video').style.display = 'none';
                document.getElementById('submit_photo').style.display = 'block';
                snap.style.display = 'none';
                const imageData = canvas.toDataURL('image/jpeg');
                faceImageInput.value = imageData;
            });
        </script>
    </body>
    </html>""" % {
        'title': title,
        'heading': heading,
        'capture': capture,
        'submit_photo': submit_photo,
        'camera_denied': camera_denied,
    }



    @http.route('/submit_face', type='http', auth='public', csrf=False, methods=['POST'])
    def submit_face(self, **kwargs):
        data_url = kwargs.get('face_image')

        if not data_url or not data_url.startswith('data:image'):
            return self._render_result(_("No image data received."))

        # --- Restriction : seuls les users Having the Officer group ---
        if not request.env.user.has_group('hr_attendance.group_hr_attendance_officer'):
            return self._render_result(
                _("❌ Access restricted to HR Officers: Manage All Attendances.")
            )

        try:
            header, encoded = data_url.split(",", 1)
            image_bytes = base64.b64decode(encoded)
            image_stream = io.BytesIO(image_bytes)
            image = face_recognition.load_image_file(image_stream)
            encodings = face_recognition.face_encodings(image)

            if not encodings:
                return self._render_result(_("⚠️ No face detected."))

            input_encoding = encodings[0]
            employees = request.env['hr.employee'].sudo().search([('face_encoding', '!=', False)])

            if not employees:
                return self._render_result(_("⚠️ No registered faces."))

            # Get tolerance from config parameter
            tolerance = float(request.env['ir.config_parameter'].sudo().get_param(
                'hr_attendance.kiosk_tolerance', default='0.5'
            ))

            # Vectorised matching — build aligned (employee, vector) pairs so a
            # malformed encoding in one employee's image does not desynchronise
            # matrices and recordset positions (Odoo recordsets cannot be
            # indexed with boolean masks: True == id 1).
            vectors = [(emp, emp._get_encoding_vector()) for emp in employees]
            vectors = [(emp, vec) for emp, vec in vectors if len(vec) > 0]
            if not vectors:
                return self._render_result(_("⚠️ No valid face encodings."))

            employees_valid = employees.browse([emp.id for emp, _ in vectors])
            known_encodings_valid = np.array([vec for _, vec in vectors])
            distances = face_recognition.face_distance(known_encodings_valid, input_encoding)
            best_idx = int(np.argmin(distances))
            if distances[best_idx] <= tolerance:
                emp = employees_valid[best_idx]
                Attendance = request.env['hr.attendance'].sudo()
                last_att = Attendance.search([('employee_id', '=', emp.id)], order='check_in desc', limit=1)
                now = fields.Datetime.now()

                # Optional GPS position sent by the kiosk (Flutter kiosk app
                # or the HTML form). Used by the geofencing gate ported from
                # hr_attendance_mobile_app BEFORE any record is written.
                latitude = kwargs.get('latitude') or None
                longitude = kwargs.get('longitude') or None

                if last_att and not last_att.check_out:
                    check_phase = 'out'
                    Attendance._verify_location_before_attendance(
                        emp, latitude, longitude, check_phase)
                    vals = {'check_out': now}
                    if latitude and longitude:
                        vals['out_latitude'] = latitude
                        vals['out_longitude'] = longitude
                    last_att.write(vals)
                    status = _("Checked out")
                else:
                    check_phase = 'in'
                    Attendance._verify_location_before_attendance(
                        emp, latitude, longitude, check_phase)
                    vals = {'employee_id': emp.id, 'check_in': now}
                    if latitude and longitude:
                        vals['in_latitude'] = latitude
                        vals['in_longitude'] = longitude
                    Attendance.create(vals)
                    status = _("Checked in")

                return self._render_result(_("✅ Success: %s - %s") % (emp.name, status))

            return self._render_result(_("⚠️ No matching face found."))

        except UserError as e:
            # Geofencing gate refusals are shown as a ⚠️ result, not a crash
            return self._render_result(_("⚠️ %s") % e)
        except Exception as e:
            return self._render_result(_("❌ Error: %s") % str(e))

    

    @http.route('/auth/check_officer', type='http', auth='public', methods=['GET'])
    def check_officer(self, **kwargs):
        """Endpont light para que o app Flutter verify se o usuario tem
        o grupo de Officer antes de permitir o acesso ao hub."""
        has_group = request.env.user.has_group(
            'hr_attendance.group_hr_attendance_officer')
        return 'ok' if has_group else 'denied'

    def _render_result(self, message):
        title = _("Attendance Result")
        return f"""
        <!DOCTYPE html>
        <html>
        <head>
            <title>{title}</title>
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <style>
                body {{
                    font-family: Arial, sans-serif;
                    background-color: #f9f9f9;
                    margin: 0;
                    padding: 0;
                    display: flex;
                    align-items: center;
                    justify-content: center;
                    height: 100vh;
                    text-align: center;
                }}
                .message-box {{
                    background-color: white;
                    padding: 30px;
                    border-radius: 12px;
                    box-shadow: 0 4px 8px rgba(0,0,0,0.1);
                    max-width: 90%;
                    width: 400px;
                }}
                .message {{
                    font-size: 1.5em;
                    margin: 0;
                    word-wrap: break-word;
                }}
            </style>
        </head>
        <body>
            <div class="message-box">
                <p class="message">{message}</p>
            </div>
        </body>
        </html>
        """
