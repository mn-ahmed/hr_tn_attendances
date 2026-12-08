# -*- coding: utf-8 -*-
# Geofencing base for HR attendance modules.
#
# Shared code used by both hr_attendance_mobile_app (Flutter app backend)
# andamcs_hr_face_attendance (face recognition kiosk). Extracted verbatim from
# these two modules so the geofencing logic exists only once.
#
# The geolocation implementation originates from ForgeFlow S.L.
# (AGPL-3.0 or later, OCA hr_attendance_geolocation lineage).
{
    'name': "HR Attendance Base",
    'summary': "Shared geofencing (GPS check-in perimeter) for HR attendance modules",
    'description': """
Per-employee geofencing for attendance:
- "Active location" switch and workplace coordinates on the employee form
- GPS gate refusing check-in/out outside the allowed perimeter
- out_of_range flag on past attendances with Google Maps shortcut buttons
- "Allowed distance" setting under Attendance

Used by hr_attendance_mobile_app and amcs_hr_face_attendance.
""",
    'version': '19.0.1.1.0',
    'license': 'AGPL-3',
    'price': 5,
    'currency': 'USD',
    'author': "Ahmed Mnasri",
    'website': 'https://amcs.tn',
    'category': 'HR',
    'depends': ['base', 'base_geolocalize', 'hr', 'hr_attendance'],
    'data': [
        'data/location_data.xml',
        'views/hr_employee_geolocation.xml',
        'views/hr_attendance_tree.xml',
        'views/res_config_settings.xml',
    ],
    'images': ['static/description/banner.jpeg'],
    'installable': True,
    'auto_install': False,
    'application': False,
}
