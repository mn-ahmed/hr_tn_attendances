# -*- coding: utf-8 -*-
{
    'name': "Hr Face Attendance",

    'summary': "Check In and Check Out using Face Recognition",

    'description': "Check In and Check Out using Face Recognition for Any Devices.",
    'installable': True,
    'application': True,
    'license': 'AGPL-3',
    "price": 68,
    "currency": 'USD',
    'author': "Ahmed Mnasri",
    'website': "amcs.tn",

    # Categories can be used to filter modules in modules listing
    # for the full list
    'category': 'HR',
    'version': '19.0.1.3.0',

    # any module necessary for this one to work correctly
    # geofencing (employee GPS, allowed distance) comes from amcs_attendance_base
    # hr_holidays backs the session-auth kiosk time off endpoints
    'depends': ['amcs_attendance_base', 'hr_holidays', 'web'],
    'external_dependencies': {
        'python': ['numpy', 'face_recognition'],
    },
    'images': ['static/description/banner.jpeg'],
    # always loaded
    'data': [
        'views/hr_attendance.xml',
    ],
    # only loaded in demonstration mode
    'demo': [
        'demo/demo.xml',
    ],
}
