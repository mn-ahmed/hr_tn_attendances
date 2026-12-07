# -*- coding: utf-8 -*-
"""Session-authenticated Time Off endpoints for the Flutter kiosk.

The kiosk logs in through the regular Odoo web session
(``web/session/authenticate``) and is operated by an **HR Officer**: the
officer selects the employee, so the subject of a request is never
``request.env.user.employee_id``.

Every route is declared ``auth='public'`` + ``csrf=False`` and checks the
``hr_attendance.group_hr_attendance_officer`` group explicitly.  A JSON
403 is returned instead of the HTML ``/web/login`` redirect that
``auth='user'`` would produce for an expired kiosk session.
"""

import json
import logging

from werkzeug.exceptions import abort

from odoo import fields, http
from odoo.exceptions import AccessError
from odoo.http import Response, request

_logger = logging.getLogger(__name__)

OFFICER_GROUP = 'hr_attendance.group_hr_attendance_officer'

# Same labels as the mobile app / Flutter mapping.  Translated at runtime
# with the employee's language.
_STATE_LABELS = {
    'confirm': "To Approve",
    'validate1': "Second Approval",
    'validate': "Approved",
    'refuse': "Refused",
    'cancel': "Cancelled",
}


class KioskLeaveController(http.Controller):
    """Kiosk leave (time off) endpoints, scoped by employee company."""

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _forbidden_payload():
        return {'success': False, 'error': "Forbidden", 'code': "FORBIDDEN"}

    def _is_officer(self):
        return request.env.user.has_group(OFFICER_GROUP)

    def _json_response(self, payload, status=200):
        return request.make_response(
            json.dumps(payload),
            headers={'Content-Type': 'application/json'},
            status=status,
        )

    def _forbidden_http(self):
        """403 JSON for ``type='http'`` routes."""
        return self._json_response(self._forbidden_payload(), status=403)

    def _forbidden_jsonrpc(self):
        """403 JSON for ``type='jsonrpc'`` routes.

        JSON-RPC responses are always wrapped in a 200 envelope by the
        dispatcher, so the response is raised as an HTTP exception to keep
        the real 403 status code (same technique Odoo uses internally for
        invalid JSON payloads).
        """
        abort(Response(
            json.dumps(self._forbidden_payload()),
            status=403,
            content_type='application/json',
        ))

    def _employee_lang(self, employee=None):
        """Language of the kiosk screen: it is read by the **connected HR
        officer**, so everything displayed (leave type names, state labels,
        error messages) follows the session user's language — same rule as
        the geofencing messages.  The selected employee's language is NOT
        used: the officer, not the employee, is reading the screen.
        """
        return (
            request.env.user.lang
            or request.env.context.get('lang')
            or 'fr_FR'
        )

    def _employee_env(self, model, employee):
        """Kiosk language + employee company, with sudo.

        The kiosk officer group (``group_hr_attendance_officer``) does not
        grant ``hr_holidays`` ACLs/record rules: an officer can read the
        Time Off menu only with ``group_hr_holidays_user``.  Acting on
        behalf of a *selected* employee therefore requires sudo after the
        explicit officer + company checks performed in each route (see
        ``_get_accessible_employee``).
        """
        env = request.env[model].sudo().with_context(
            lang=self._employee_lang(employee))
        company = employee.company_id
        if company:
            env = env.with_context(allowed_company_ids=[company.id])
        return env

    def _translate(self, employee, source, *args):
        """Translate ``source`` in the connected officer's language.

        Two traps avoided here:

        * ``._()`` is defined on ``odoo.api.Environment`` only —
          ``BaseModel`` has neither ``_`` nor ``__getattr__``, so calling
          it on the recordset returned by ``_employee_env()`` raised
          ``AttributeError`` → HTTP 500 on ``/api/kiosk/leave/requests``
          (state labels) and on every validation message of
          ``/api/kiosk/leave/request``;
        * since Odoo 19 ``Environment`` has no ``with_context()`` either
          (the API is ``env(context=…)``), while recordsets still have it —
          hence ``recordset.env``, which already carries the officer's
          language set by ``_employee_env()``.
        """
        env = self._employee_env('hr.leave', employee).env
        return env._(source, *args) if args else env._(source)

    def _leave_state_label(self, employee, state):
        label = _STATE_LABELS.get(state)
        if not label:
            return state
        return self._translate(employee, label)

    def _leave_types_for_employee(self, employee):
        """Leave types of the employee's company only — the same list as
        the backend "Time Off > Configuration > Types de congé".

        Global (company-less) default types are deliberately excluded: the
        Time Off multi-company record rule hides most of them (country
        check), and including them here produced a longer list than the
        backend with duplicates ('Congé maladie' twice, …).
        """
        company = employee.company_id
        if not company:
            return self._employee_env('hr.leave.type', employee).browse([])
        return self._employee_env('hr.leave.type', employee).search(
            [('company_id', '=', company.id)], order='sequence, id',
        )

    def _get_accessible_employee(self, employee_id):
        """Browse ``employee_id`` defensively and enforce company access.

        ``employee_id`` always comes from the kiosk request and is never
        trusted: it is browsed with ``exists()`` and the employee's company
        must be one of the session user's allowed companies.
        """
        try:
            employee_id = int(employee_id)
        except (TypeError, ValueError):
            return None
        if employee_id <= 0:
            return None

        employee = request.env['hr.employee'].browse(employee_id).exists()
        if not employee:
            return None
        try:
            company = employee.company_id
            if company and company not in request.env.companies:
                return None
        except AccessError:
            return None
        return employee

    def _request_payload(self, kwargs):
        """Merge the JSON body (flat or JSON-RPC envelope) and kwargs."""
        payload = {}
        raw = request.httprequest.data
        if raw:
            try:
                parsed = json.loads(raw)
            except (ValueError, TypeError):
                parsed = None
            if isinstance(parsed, dict):
                params = parsed.get('params')
                payload.update(params if isinstance(params, dict) else parsed)
        for key, value in kwargs.items():
            if key not in ('jsonrpc', 'method', 'id'):
                payload[key] = value
        return payload

    # ------------------------------------------------------------------
    # GET /api/kiosk/leave/employees
    # ------------------------------------------------------------------

    @http.route(
        '/api/kiosk/leave/employees',
        type='http', auth='public', methods=['GET'], csrf=False,
    )
    def kiosk_leave_employees(self, query='', **kwargs):
        if not self._is_officer():
            return self._forbidden_http()

        query = (query or '').strip()
        domain = [('active', '=', True)]
        if query:
            domain.append(('name', 'ilike', query))

        try:
            # No sudo here: the employee record rules apply as usual.
            employees = request.env['hr.employee'].search(
                domain, order='name', limit=20)
            data = [{
                'id': employee.id,
                'name': employee.name,
                'department': employee.department_id.name or '',
            } for employee in employees]
        except AccessError:
            _logger.warning(
                "Kiosk leave: employee search denied for user %s",
                request.env.user.login)
            return self._forbidden_http()

        return self._json_response({'success': True, 'data': data})

    # ------------------------------------------------------------------
    # GET /api/kiosk/leave/balance
    # ------------------------------------------------------------------

    @http.route(
        '/api/kiosk/leave/balance',
        type='http', auth='public', methods=['GET'], csrf=False,
    )
    def kiosk_leave_balance(self, employee_id=None, **kwargs):
        if not self._is_officer():
            return self._forbidden_http()

        employee = self._get_accessible_employee(employee_id)
        if not employee:
            return self._forbidden_http()

        types = self._leave_types_for_employee(employee)
        balances = {}
        if types:
            today = fields.Date.context_today(employee)
            try:
                # Read-only computation, mirroring /api/leave/balance in
                # hr_attendance_mobile_app.
                consumed, _extra = employee.sudo()._get_consumed_leaves(
                    types, today)
            except Exception:
                _logger.exception(
                    "Kiosk leave: could not compute balances for employee %s",
                    employee.id)
                consumed = {}

            # _get_consumed_leaves nests values as
            # [employee][leave_type][allocation] -> {max_leaves, ...}
            for leave_type in types:
                allocated = 0.0
                remaining = 0.0
                per_employee = consumed.get(employee) or {}
                per_allocation = per_employee.get(leave_type) or {}
                for allocation, values in per_allocation.items():
                    values = values if isinstance(values, dict) else {}
                    allocated += values.get('max_leaves', 0.0) or 0.0
                    remaining += values.get('remaining_leaves', 0.0) or 0.0
                balances[leave_type.id] = (allocated, remaining)

        leave_types = []
        total_remaining = 0.0
        for leave_type in types:
            allocated, remaining = balances.get(leave_type.id, (0.0, 0.0))
            leave_types.append({
                'id': leave_type.id,
                'name': leave_type.name,
                'allocated': allocated,
                'remaining': remaining,
                'requires_allocation': bool(leave_type.requires_allocation),
                'approval_required': (
                    leave_type.leave_validation_type or 'no_validation'),
                'request_unit': leave_type.request_unit or 'day',
            })
            # Only day-based types contribute to the global balance,
            # otherwise hourly types corrupt the count.
            if leave_type.request_unit == 'day':
                total_remaining += remaining

        return self._json_response({
            'success': True,
            'data': {
                'leave_types': leave_types,
                'total_remaining': float(total_remaining),
            },
        })

    # ------------------------------------------------------------------
    # GET /api/kiosk/leave/requests
    # ------------------------------------------------------------------

    @http.route(
        '/api/kiosk/leave/requests',
        type='http', auth='public', methods=['GET'], csrf=False,
    )
    def kiosk_leave_requests(self, employee_id=None, **kwargs):
        if not self._is_officer():
            return self._forbidden_http()

        employee = self._get_accessible_employee(employee_id)
        if not employee:
            return self._forbidden_http()

        try:
            leaves = self._employee_env('hr.leave', employee).search(
                [('employee_id', '=', employee.id)],
                order='request_date_from desc, id desc',
                limit=20,
            )
            data = [{
                'id': leave.id,
                'type': leave.holiday_status_id.name or '',
                'number_of_days': leave.number_of_days or 0.0,
                'date_from': str(leave.request_date_from or ''),
                'date_to': str(leave.request_date_to or ''),
                'name': leave.name or '',
                'state': leave.state,
                'state_label': self._leave_state_label(employee, leave.state),
            } for leave in leaves]
        except Exception:  # noqa: BLE001 - JSON error contract
            _logger.exception(
                "Kiosk leave: error fetching requests for employee %s",
                employee_id)
            return self._json_response({
                'success': False,
                'message': 'Erreur serveur lors de la récupération '
                           'des demandes.',
            })

        return self._json_response({'success': True, 'data': data})

    # ------------------------------------------------------------------
    # POST /api/kiosk/leave/request
    # ------------------------------------------------------------------

    @http.route(
        '/api/kiosk/leave/request',
        type='jsonrpc', auth='public', methods=['POST'], csrf=False,
    )
    def kiosk_create_leave_request(self, **kwargs):
        if not self._is_officer():
            self._forbidden_jsonrpc()

        payload = self._request_payload(kwargs)

        employee = self._get_accessible_employee(payload.get('employee_id'))
        if not employee:
            self._forbidden_jsonrpc()

        type_id = payload.get('leave_type_id')
        if not type_id:
            return {
                'success': False,
                'message': self._translate(employee, "Missing leave type"),
            }
        try:
            type_id = int(type_id)
        except (TypeError, ValueError):
            return {
                'success': False,
                'message': self._translate(employee, "Invalid leave type"),
            }

        leave_type = self._leave_types_for_employee(employee).browse(
            type_id).exists()
        if not leave_type:
            return {
                'success': False,
                'message': self._translate(employee, "Invalid leave type"),
            }
        company = employee.company_id
        # Global (company-less) types are usable by every company.
        if leave_type.company_id and leave_type.company_id != company:
            return {
                'success': False,
                'message': self._translate(
                    employee, "Leave type not available for your company"),
            }

        date_from_str = payload.get('date_from')
        if not date_from_str:
            return {
                'success': False,
                'message': self._translate(employee, "Missing start date"),
            }
        try:
            date_from = fields.Date.to_date(date_from_str)
            date_to = fields.Date.to_date(
                payload.get('date_to') or date_from_str)
        except (ValueError, TypeError):
            return {
                'success': False,
                'message': self._translate(employee, "Invalid date format"),
            }
        if not date_from or not date_to:
            return {
                'success': False,
                'message': self._translate(employee, "Invalid date format"),
            }
        if date_to < date_from:
            return {
                'success': False,
                'message': self._translate(
                    employee, "End date must be after the start date"),
            }

        name = (payload.get('name') or '').strip()
        notes = (payload.get('notes') or '').strip()
        if not name and notes:
            name = notes

        vals = {
            'employee_id': employee.id,
            'holiday_status_id': leave_type.id,
            'request_date_from': date_from,
            'request_date_to': date_to,
        }
        if name:
            vals['name'] = name

        try:
            # Standard hr.leave workflow (confirm / validate, activities,
            # UserError on insufficient balance or overlap) is left untouched.
            leave = self._employee_env('hr.leave', employee).create(vals)
        except Exception as error:  # noqa: BLE001 - JSON error contract
            _logger.exception(
                "Kiosk leave: creation failed for employee %s (type %s)",
                employee.id, leave_type.id)
            try:
                request.env.cr.rollback()
            except Exception:
                _logger.exception("Kiosk leave: rollback failed")
            return {'success': False, 'message': str(error)}

        return {
            'success': True,
            'data': {
                'id': leave.id,
                'state': leave.state,
            },
        }
