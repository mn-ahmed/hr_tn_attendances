# -*- coding: utf-8 -*-
from odoo import models, fields

class HrAttendanceOfflineSync(models.Model):
    _name = 'hr.attendance.offline_sync'
    _description = 'Offline Sync Queue'

    offline_uuid = fields.Char(required=True, index=True)
    attendance_id = fields.Many2one('hr.attendance')
    state = fields.Selection([
        ('pending', 'Pending'),
        ('done', 'Done'),
        ('error', 'Error')
    ], default='pending')
    error_message = fields.Text()
    captured_at = fields.Datetime()
    sync_time = fields.Datetime()
    
    _offline_uuid_unique = models.Constraint(
        'UNIQUE (offline_uuid)', 'Offline UUID must be unique')
