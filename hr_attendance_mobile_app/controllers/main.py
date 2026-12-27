from odoo import _, http, fields
from odoo.http import request
import json
import logging

import base64
import time

_logger = logging.getLogger(__name__)

# Simple in-memory rate limiting for login attempts
_login_attempts = {}
RATE_LIMIT_MAX = 10
RATE_LIMIT_WINDOW = 600  # 10 minutes

class MobileAppController(http.Controller):

    def _get_employee(self, token):
        if not token:
            return None
        return request.env['hr.employee'].sudo().search([('mobile_token', '=', token)], limit=1)

    def _employee_lang(self, employee):
        """Language for server-side messages and translatable fields.

        Employees not linked to a user have no ``user_id.lang``; in that
        case use the ``hr.employee.lang`` field (visible on the employee
        form for HR users).
        """
        employee = employee.sudo()
        return (employee.user_id.lang
                or employee.lang
                or request.env.user.lang
                or 'fr_FR')

    def _lang_env(self, model, employee):
        """sudo(model) in the employee's language, for translatable
        names and user-facing error messages."""
        return request.env[model].sudo().with_context(
            lang=self._employee_lang(employee))

    def _leave_state_label(self, state):
        """Translated state labels, matching the Flutter app's mapping."""
        return {
            'confirm': _("To Approve"),
            'validate1': _("Second Approval"),
            'validate': _("Approved"),
            'refuse': _("Refused"),
            'cancel': _("Cancelled"),
        }.get(state, state)

    @http.route('/api/employee/image', type='http', auth='public', methods=['GET'], csrf=False)
    def get_employee_image(self, token=None, **kwargs):
        employee = self._get_employee(token)
        if not employee:
             return request.make_response(_("Unauthorized"), status=401)
        
        if not employee.image_1920:
             return request.not_found()

        image_data = base64.b64decode(employee.image_1920)

        # Odoo's default placeholder is an SVG, which HTTP NetworkImage
        # cannot decode; report "no image" so the app falls back to
        # initials.
        if image_data.lstrip()[:1] == b'<' or not image_data.startswith((b'\x89PNG', b'\xff\xd8')):
             return request.not_found()

        content_type = 'image/png' if image_data.startswith(b'\x89PNG') else 'image/jpeg'
        headers = [
            ('Content-Type', content_type),
            ('Content-Length', len(image_data))
        ]
        return request.make_response(image_data, headers)

    @http.route('/api/auth/login', type='json2', auth='public', methods=['POST'], csrf=False)
    def login(self, **kwargs):
        # Rate limiting
        ip = request.httprequest.remote_addr or 'unknown'
        now = time.time()
        attempts = _login_attempts.get(ip, [])
        # Clean old attempts
        attempts = [t for t in attempts if now - t < RATE_LIMIT_WINDOW]
        if len(attempts) >= RATE_LIMIT_MAX:
            return {'success': False, 'error': _("Too many attempts"), 'code': 'RATE_LIMITED'}
        attempts.append(now)
        _login_attempts[ip] = attempts

        token = kwargs.get('token')
        
        employee = self._get_employee(token)
        if not employee:
            return {'success': False, 'message': _("Invalid token")}
        
        return {
            'success': True,
            'lang': self._employee_lang(employee),
            'user': {
                'name': employee.name,
                'email': employee.work_email,
                'image_url': f'/api/employee/image?token={token}',
            }
        }

    @http.route('/api/employee/info', type='http', auth='public', methods=['GET'], csrf=False)
    def employee_info(self, **kwargs):
        token = request.httprequest.headers.get('Authorization')
        employee = self._get_employee(token)
        
        if not employee:
            return request.make_response(json.dumps({'error': _("Unauthorized")}), headers={'Content-Type': 'application/json'}, status=401)
            
        data = {
            'success': True,
            'lang': self._employee_lang(employee),
            'data': {
                'id': employee.id,
                'name': employee.name,
                'job_position': (employee.job_id.name if employee.job_id else '') or '',
                'department': (employee.department_id.name if employee.department_id else '') or '',
                'work_email': employee.work_email or '',
                'work_phone': employee.mobile_phone or '',
                'image_url': f'/api/employee/image?token={token}',
            }
        }
        return request.make_response(json.dumps(data), headers={'Content-Type': 'application/json'})

    @http.route('/api/attendance/status', type='http', auth='public', methods=['GET'], csrf=False)
    def attendance_status(self, **kwargs):
        token = request.httprequest.headers.get('Authorization')
        employee = self._get_employee(token)
        
        if not employee:
            return request.make_response(json.dumps({'error': _("Unauthorized")}), headers={'Content-Type': 'application/json'}, status=401)
        
        # Check last attendance
        last_attendance = request.env['hr.attendance'].sudo().search([
            ('employee_id', '=', employee.id),
        ], order='create_date desc', limit=1)
        
        is_checked_in = False
        if last_attendance and not last_attendance.check_out:
            is_checked_in = True
            
        return request.make_response(json.dumps({
            'checked_in': is_checked_in,
            'last_check_in': last_attendance.check_in.isoformat() if last_attendance else None,
        }), headers={'Content-Type': 'application/json'})

    @http.route('/api/attendance/check_in', type='jsonrpc', auth='public', methods=['POST'], csrf=False)
    def check_in(self, **kwargs):
        token = request.httprequest.headers.get('Authorization')
        employee = self._get_employee(token)
        
        if not employee:
            return {'success': False, 'message': _("Unauthorized")}
            
        try:
            # Check if already checked in
            last_attendance = request.env['hr.attendance'].sudo().search([
                ('employee_id', '=', employee.id),
                ('check_out', '=', False)
            ], limit=1)

            if last_attendance:
                 return {'success': False, 'message': _("Already checked in")}

            data = json.loads(request.httprequest.data)
            latitude = data.get('latitude')
            longitude = data.get('longitude')

            # Geofencing: verify the device position BEFORE registering
            # any attendance. Raises UserError when 'active_location' is
            # enabled and the position is missing or out of range.
            self._lang_env('hr.attendance', employee)._verify_location_before_attendance(
                employee, latitude, longitude, 'in')

            vals = {
                'employee_id': employee.id,
                'check_in': fields.Datetime.now(),
            }
            if latitude and longitude:
                vals['in_latitude'] = latitude
                vals['in_longitude'] = longitude

            # Savepoint: a failure after the INSERT must not leave a
            # phantom open attendance that blocks future check-ins.
            with request.env.cr.savepoint():
                request.env['hr.attendance'].sudo().create(vals)
            return {'success': True}
        except Exception as e:
            _logger.error(f"Check-in error: {e}")
            _logger.exception("Full traceback for check-in error:")
            return {'success': False, 'message': str(e)}

    @http.route('/api/attendance/check_out', type='jsonrpc', auth='public', methods=['POST'], csrf=False)
    def check_out(self, **kwargs):
        token = request.httprequest.headers.get('Authorization')
        employee = self._get_employee(token)
        
        if not employee:
            return {'success': False, 'message': _("Unauthorized")}
            
        try:
            last_attendance = request.env['hr.attendance'].sudo().search([
                ('employee_id', '=', employee.id),
                ('check_out', '=', False)
            ], limit=1)
            
            if not last_attendance:
                 return {'success': False, 'message': _("Not checked in")}

            data = json.loads(request.httprequest.data)
            latitude = data.get('latitude')
            longitude = data.get('longitude')

            # Geofencing: verify the device position BEFORE closing the
            # attendance. Raises UserError when 'active_location' is
            # enabled and the position is missing or out of range.
            self._lang_env('hr.attendance', employee)._verify_location_before_attendance(
                employee, latitude, longitude, 'out')

            vals = {
                'check_out': fields.Datetime.now(),
            }
            if latitude and longitude:
                vals['out_latitude'] = latitude
                vals['out_longitude'] = longitude

            with request.env.cr.savepoint():
                last_attendance.write(vals)
            return {'success': True}
        except Exception as e:
             _logger.error(f"Check-out error: {e}")
             return {'success': False, 'message': str(e)}

    # ------------------------------------------------------------------
    # Time off (leave) endpoints for the mobile app
    # ------------------------------------------------------------------

    def _json_response(self, payload, status=200):
        return request.make_response(
            json.dumps(payload),
            headers={'Content-Type': 'application/json'},
            status=status,
        )

    def _leave_type_model(self):
        """Model holding leave types: ``hr.leave.type`` up to Odoo 19,
        ``hr.work.entry.type`` from Odoo 20 (``hr.leave.type`` was merged
        into work entry types)."""
        if 'hr.leave.type' in request.env:
            return 'hr.leave.type'
        return 'hr.work.entry.type'

    def _leave_link_field(self):
        """Field on ``hr.leave`` pointing to the leave type."""
        if 'work_entry_type_id' in request.env['hr.leave']._fields:
            return 'work_entry_type_id'
        return 'holiday_status_id'

    def _leave_types_for_employee(self, employee):
        """Leave types available to the employee, matching the backend
        Time Off list view.

        Up to Odoo 19: leave types of the employee's company only (generic
        company-less types such as the default English ones are excluded).
        Odoo 20: work entry types have no company; reproduce Odoo's own
        allowed-types logic (selectable in Time Off + company country
        filter, falling back to country-less types)."""
        model = self._leave_type_model()
        LeaveType = self._lang_env(model, employee)
        if model == 'hr.leave.type':
            return LeaveType.search(
                [('company_id', '=', employee.company_id.id)],
                order='sequence, id',
            )
        # Odoo 20: work entry types are shared by all countries/companies.
        # Show the types the employee actually has a validated allocation
        # for (the cards of the backend Time Off dashboard). Fall back to
        # the country-based selectable types when there is no allocation.
        allocated_types = request.env['hr.leave.allocation'].sudo().search([
            ('employee_id', '=', employee.id),
            ('state', '=', 'validate'),
        ]).mapped('work_entry_type_id').ids
        domain = [('id', 'in', allocated_types)]
        if not allocated_types:
            if 'time_off_selectable' in LeaveType._fields:
                domain.append(('time_off_selectable', '=', True))
            if 'country_id' in LeaveType._fields:
                country = employee.company_id.country_id
                if country and LeaveType.search_count(
                        [('country_id', '=', country.id)], limit=1):
                    domain.append(('country_id', '=', country.id))
                else:
                    domain.append(('country_id', '=', False))
        return LeaveType.search(domain, order='sequence, id')

    @http.route('/api/leave/balance', type='http', auth='public', methods=['GET'], csrf=False)
    def leave_balance(self, **kwargs):
        token = request.httprequest.headers.get('Authorization')
        employee = self._get_employee(token)
        if not employee:
            return self._json_response({'success': False, 'message': _("Unauthorized")}, status=401)

        types = self._leave_types_for_employee(employee)
        balances = {}
        if types:
            today = fields.Date.context_today(employee)
            try:
                consumed, _extra = employee.sudo()._get_consumed_leaves(types, today)
            except Exception:
                _logger.exception(
                    "Could not compute leave balances for employee %s", employee.id)
                consumed = {}

            # _get_consumed_leaves nests values as
            # [employee][leave_type][allocation] -> {max_leaves, remaining_leaves, ...}
            # Odoo 20 prefixes those keys with the primary unit
            # (days_/hours_); older versions do not.
            for lt in types:
                allocated = 0.0
                remaining = 0.0
                unit = getattr(lt, 'unit_of_measure', None) or (
                    'hour' if getattr(lt, 'request_unit', 'day') == 'hour'
                    else 'day')
                prefix = 'hours' if unit == 'hour' else 'days'
                per_employee = consumed.get(employee) or {}
                per_alloc = per_employee.get(lt) or {}
                for allocation, vals in per_alloc.items():
                    vals = vals if isinstance(vals, dict) else {}
                    allocated += (vals.get(f'{prefix}_max_leaves',
                                           vals.get('max_leaves', 0.0)) or 0.0)
                    remaining += (vals.get(f'{prefix}_remaining_leaves',
                                           vals.get('remaining_leaves', 0.0)) or 0.0)
                balances[lt.id] = (allocated, remaining)

        leave_types = []
        total_remaining = 0.0
        for lt in types:
            allocated, remaining = balances.get(lt.id, (0.0, 0.0))
            leave_types.append({
                'id': lt.id,
                'name': lt.name,
                'allocated': allocated,
                'remaining': remaining,
                'requires_allocation': bool(lt.requires_allocation),
                'approval_required': lt.leave_validation_type or 'no_validation',
                'request_unit': lt.request_unit or 'day',
            })
            # Only day-based types contribute to the global "days" balance,
            # otherwise hourly types would corrupt the count. Odoo 20
            # exposes the unit explicitly and uses "half_day" as duration
            # type for day-based leaves too.
            if 'unit_of_measure' in lt._fields:
                if lt.unit_of_measure == 'day':
                    total_remaining += remaining
            elif lt.request_unit == 'day':
                total_remaining += remaining

        return self._json_response({
            'success': True,
            'data': {
                'leave_types': leave_types,
                'total_remaining': total_remaining,
            },
        })

    @http.route('/api/leave/requests', type='http', auth='public', methods=['GET'], csrf=False)
    def leave_requests(self, **kwargs):
        token = request.httprequest.headers.get('Authorization')
        employee = self._get_employee(token)
        if not employee:
            return self._json_response({'success': False, 'message': _("Unauthorized")}, status=401)

        link_field = self._leave_link_field()
        leaves = self._lang_env('hr.leave', employee).search(
            [('employee_id', '=', employee.id)],
            order='request_date_from desc, id desc',
            limit=20,
        )
        data = [{
            'id': leave.id,
            'type': getattr(leave, link_field).name or '',
            'number_of_days': leave.number_of_days or 0.0,
            'date_from': str(leave.request_date_from or ''),
            'date_to': str(leave.request_date_to or ''),
            'name': leave.name or '',
            'state': leave.state,
            'state_label': self._leave_state_label(leave.state),
        } for leave in leaves]

        return self._json_response({'success': True, 'data': data})

    @http.route('/api/leave/request', type='jsonrpc', auth='public', methods=['POST'], csrf=False)
    def create_leave_request(self, **kwargs):
        token = request.httprequest.headers.get('Authorization')
        employee = self._get_employee(token)
        if not employee:
            return {'success': False, 'message': _("Unauthorized")}

        try:
            payload = json.loads(request.httprequest.data or b'{}')
        except (ValueError, TypeError):
            return {'success': False, 'message': _("Invalid request body")}

        type_id = payload.get('leave_type_id')
        date_from_str = payload.get('date_from')
        if not type_id:
            return {'success': False, 'message': _("Missing leave type")}
        if not date_from_str:
            return {'success': False, 'message': _("Missing start date")}

        leave_type_model = self._leave_type_model()
        leave_type = self._lang_env(leave_type_model, employee).browse(int(type_id))
        if not leave_type.exists():
            return {'success': False, 'message': _("Invalid leave type")}
        if leave_type not in self._leave_types_for_employee(employee):
            return {'success': False, 'message': _("Leave type not available for your company")}

        try:
            date_from = fields.Date.to_date(date_from_str)
            date_to_str = payload.get('date_to') or date_from_str
            date_to = fields.Date.to_date(date_to_str)
        except (ValueError, TypeError):
            return {'success': False, 'message': _("Invalid date format")}
        if date_to < date_from:
            return {'success': False, 'message': _("End date must be after the start date")}

        name = (payload.get('name') or '').strip()
        notes = (payload.get('notes') or '').strip()
        if not name and notes:
            name = notes

        vals = {
            'employee_id': employee.id,
            self._leave_link_field(): leave_type.id,
            'request_date_from': date_from,
            'request_date_to': date_to,
        }
        if name:
            vals['name'] = name

        leave = None
        try:
            leave = self._lang_env('hr.leave', employee).create(vals)
        except Exception as e:
            _logger.exception("Leave request creation failed for employee %s", employee.id)
            try:
                request.env.cr.rollback()
            except Exception:
                pass
            return {'success': False, 'message': str(e)}

        return {
            'success': True,
            'data': {
                'id': leave.id,
                'state': leave.state,
            },
        }

    # ------------------------------------------------------------------
    # Kiosk Face Attendance endpoints
    # ------------------------------------------------------------------
    
    @http.route('/api/kiosk/face_check', type='jsonrpc', auth='user', methods=['POST'], csrf=False)
    def kiosk_face_check(self, **kwargs):
        # Check group
        if not request.env.user.has_group('hr_attendance.group_hr_attendance_manager'):
            return request.make_response(
                json.dumps({'success': False, 'error': _("Forbidden"), 'code': 'FORBIDDEN'}),
                headers={'Content-Type': 'application/json'},
                status=403,
            )
        
        image_base64 = kwargs.get('image_base64')
        latitude = kwargs.get('latitude')
        longitude = kwargs.get('longitude')
        offline_uuid = kwargs.get('offline_uuid')
        
        # Idempotence check
        if offline_uuid:
            sync_rec = request.env['hr.attendance.offline_sync'].sudo().search([
                ('offline_uuid', '=', offline_uuid)
            ], limit=1)
            if sync_rec:
                # Return stored result
                return {
                    'success': True,
                    'employee_id': sync_rec.attendance_id.employee_id.id if sync_rec.attendance_id else None,
                    'employee_name': sync_rec.attendance_id.employee_id.name if sync_rec.attendance_id else None,
                    'action': 'check_in' if sync_rec.attendance_id and not sync_rec.attendance_id.check_out else 'check_out',
                    'message': _("Replay from offline sync"),
                }
        
        if not image_base64:
            return {'success': False, 'error': _("Missing image"), 'code': 'MISSING_IMAGE'}
        
        # Decode image and delegate to face recognition service
        # Placeholder: actual face recognition will be handled by hr_attendance_mobile_face
        # For now return a stub
        return {
            'success': False,
            'error': _("Face recognition service not implemented yet"),
            'code': 'SERVICE_NOT_READY'
        }

    @http.route('/api/kiosk/status', type='jsonrpc', auth='user', methods=['GET'], csrf=False)
    def kiosk_status(self, **kwargs):
        return {
            'authenticated': True,
            'user': request.env.user.name,
            'pending_sync': request.env['hr.attendance.offline_sync'].sudo().search_count([
                ('state', '=', 'pending')
            ]),
        }
