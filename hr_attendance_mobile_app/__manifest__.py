# Copyright 2019 ForgeFlow S.L.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

{
    "name": "HR Attendance Mobile App",
    "summary": """
        Backend API for Flutter HR Attendance Mobile App""",
    "version": "19.0.1.1.0",
    'license': 'OPL-1',
    "author": "Ahmed Mnasri",
    "website": "https://amcs.tn",
    # Geofencing (employee GPS, work location, allowed distance) comes from
    # hr_attendance_base; hr_holidays backs the leave endpoints.
    "depends": ["amcs_attendance_base", "hr_holidays"],
    "data": [
        "views/hr_emplyee_view.xml",
    ],
    "installable": True,
    "auto_install": False,
    "application": False,
    "price": 68,
    "currency": "USD",
    "live_test_url": '',
    "images": ['static/description/banner.jpeg']
}
