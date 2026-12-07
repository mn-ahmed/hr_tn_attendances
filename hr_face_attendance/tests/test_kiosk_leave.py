# -*- coding: utf-8 -*-
"""HTTP tests for the session-auth kiosk leave endpoints."""

from odoo.tests import HttpCase, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestKioskLeave(HttpCase):
    """The kiosk logs in with the Odoo session cookie and is an HR Officer."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.other_company = cls.env['res.company'].create({
            'name': 'Kiosk Other Company',
        })

        cls.leave_type = cls.env['hr.leave.type'].create({
            'name': 'Kiosk Paid Leave',
            'company_id': cls.company.id,
            'requires_allocation': False,
            'leave_validation_type': 'hr',
            'request_unit': 'day',
        })

        cls.employee = cls.env['hr.employee'].create({
            'name': 'Kiosk Leave Employee',
            'company_id': cls.company.id,
        })

        # Global (company-less) type, like Odoo's default "Paid Time Off".
        cls.global_leave_type = cls.env['hr.leave.type'].create({
            'name': 'Kiosk Global Leave',
            'company_id': False,
            'requires_allocation': True,
            'leave_validation_type': 'both',
            'request_unit': 'day',
        })
        cls.global_allocation = cls.env['hr.leave.allocation'].create({
            'name': 'Kiosk Global Allocation',
            'holiday_type': 'employee',
            'employee_id': cls.employee.id,
            'holiday_status_id': cls.global_leave_type.id,
            'number_of_days': 10,
            'allocation_type': 'regular',
        })
        cls.global_allocation.action_validate()

        cls.other_employee = cls.env['hr.employee'].create({
            'name': 'Kiosk Other Company Employee',
            'company_id': cls.other_company.id,
        })

        cls.officer = new_test_user(
            cls.env,
            login='kiosk_leave_officer',
            password='kiosk_leave_officer',
            groups=(
                'base.group_user,'
                'hr.group_hr_user,'
                'hr_attendance.group_hr_attendance_officer'
            ),
            company_id=cls.company.id,
        )
        # Plain internal user: no attendance officer group.
        cls.plain_user = new_test_user(
            cls.env,
            login='kiosk_leave_plain',
            password='kiosk_leave_plain',
            groups='base.group_user',
            company_id=cls.company.id,
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _login_officer(self):
        self.authenticate('kiosk_leave_officer', 'kiosk_leave_officer')

    def _get(self, path, **params):
        return self.url_open(path, params=params)

    def _post(self, path, payload):
        return self.url_open(path, json=payload)

    # ------------------------------------------------------------------
    # Security
    # ------------------------------------------------------------------

    def test_non_officer_session_gets_403(self):
        self.authenticate('kiosk_leave_plain', 'kiosk_leave_plain')

        response = self._get('/api/kiosk/leave/employees')

        self.assertEqual(response.status_code, 403)
        payload = response.json()
        self.assertFalse(payload['success'])
        self.assertEqual(payload['code'], 'FORBIDDEN')

    def test_non_officer_cannot_create_leave(self):
        self.authenticate('kiosk_leave_plain', 'kiosk_leave_plain')

        response = self._post('/api/kiosk/leave/request', {
            'employee_id': self.employee.id,
            'leave_type_id': self.leave_type.id,
            'date_from': '2031-06-02',
        })

        self.assertEqual(response.status_code, 403)
        payload = response.json()
        self.assertEqual(payload['code'], 'FORBIDDEN')

    def test_employee_from_other_company_is_rejected(self):
        self._login_officer()

        response = self._get(
            '/api/kiosk/leave/balance',
            employee_id=self.other_employee.id,
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()['code'], 'FORBIDDEN')

    # ------------------------------------------------------------------
    # Employee search
    # ------------------------------------------------------------------

    def test_officer_can_search_employees(self):
        self._login_officer()

        response = self._get(
            '/api/kiosk/leave/employees',
            query='Kiosk Leave Employee',
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['success'])
        ids = [item['id'] for item in payload['data']]
        self.assertIn(self.employee.id, ids)
        found = next(
            item for item in payload['data'] if item['id'] == self.employee.id)
        self.assertEqual(found['name'], 'Kiosk Leave Employee')
        self.assertIn('department', found)

    # ------------------------------------------------------------------
    # Balance
    # ------------------------------------------------------------------

    def test_balance_returns_leave_types_and_numeric_total(self):
        self._login_officer()

        response = self._get(
            '/api/kiosk/leave/balance',
            employee_id=self.employee.id,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['success'])
        data = payload['data']
        self.assertIsInstance(data['total_remaining'], (int, float))
        ids = [leave_type['id'] for leave_type in data['leave_types']]
        self.assertIn(self.leave_type.id, ids)

    def test_balance_excludes_global_types(self):
        """Regression: global (company-less) types are excluded from the
        balance list — the kiosk must show the same types as the backend
        Time Off configuration, without duplicates.
        """
        self._login_officer()

        response = self._get(
            '/api/kiosk/leave/balance',
            employee_id=self.employee.id,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['success'])
        ids = [item['id'] for item in payload['data']['leave_types']]
        self.assertNotIn(self.global_leave_type.id, ids)
        # Les types de la société de l'employé restent listés.
        self.assertIn(self.leave_type.id, ids)

    # ------------------------------------------------------------------
    # Create
    # ------------------------------------------------------------------

    def test_create_leave_with_valid_data(self):
        self._login_officer()

        response = self._post('/api/kiosk/leave/request', {
            'employee_id': self.employee.id,
            'leave_type_id': self.leave_type.id,
            'date_from': '2031-06-02',
            'date_to': '2031-06-03',
            'name': 'Kiosk leave request',
        })

        self.assertEqual(response.status_code, 200)
        result = response.json()['result']
        self.assertTrue(result['success'])
        self.assertIsInstance(result['data']['id'], int)
        self.assertIn(result['data']['state'], (
            'draft', 'confirm', 'validate1', 'validate'))

        self.env.invalidate_all()
        leave = self.env['hr.leave'].browse(result['data']['id'])
        self.assertTrue(leave.exists())
        self.assertEqual(leave.employee_id, self.employee)
        self.assertEqual(leave.request_date_from.isoformat(), '2031-06-02')
        self.assertEqual(leave.request_date_to.isoformat(), '2031-06-03')

    def test_create_leave_with_end_before_start_fails(self):
        self._login_officer()

        response = self._post('/api/kiosk/leave/request', {
            'employee_id': self.employee.id,
            'leave_type_id': self.leave_type.id,
            'date_from': '2031-07-05',
            'date_to': '2031-07-01',
        })

        self.assertEqual(response.status_code, 200)
        result = response.json()['result']
        self.assertFalse(result['success'])
        self.assertTrue(result['message'])

    def test_create_leave_with_unknown_type_fails(self):
        self._login_officer()

        response = self._post('/api/kiosk/leave/request', {
            'employee_id': self.employee.id,
            'leave_type_id': 99999999,
            'date_from': '2031-08-04',
        })

        self.assertEqual(response.status_code, 200)
        result = response.json()['result']
        self.assertFalse(result['success'])
        self.assertTrue(result['message'])

    def test_create_leave_with_global_type_is_allowed(self):
        """Regression: a global (company-less) type is usable by any company."""
        self._login_officer()

        response = self._post('/api/kiosk/leave/request', {
            'employee_id': self.employee.id,
            'leave_type_id': self.global_leave_type.id,
            'date_from': '2031-09-01',
            'date_to': '2031-09-02',
            'name': 'Kiosk global leave request',
        })

        self.assertEqual(response.status_code, 200)
        result = response.json()['result']
        self.assertTrue(result['success'], result)
        self.env.invalidate_all()
        leave = self.env['hr.leave'].browse(result['data']['id'])
        self.assertTrue(leave.exists())
        self.assertEqual(leave.holiday_status_id, self.global_leave_type)

    def test_create_leave_with_other_company_type_fails(self):
        """A type belonging to another company is still refused."""
        self._login_officer()

        other_type = self.env['hr.leave.type'].create({
            'name': 'Kiosk Other Company Leave',
            'company_id': self.other_company.id,
            'requires_allocation': False,
            'leave_validation_type': 'hr',
            'request_unit': 'day',
        })

        response = self._post('/api/kiosk/leave/request', {
            'employee_id': self.employee.id,
            'leave_type_id': other_type.id,
            'date_from': '2031-10-01',
        })

        self.assertEqual(response.status_code, 200)
        result = response.json()['result']
        self.assertFalse(result['success'])

    # ------------------------------------------------------------------
    # Requests list
    # ------------------------------------------------------------------

    def test_requests_returns_200_with_state_label(self):
        """Regression: building ``state_label`` called ``._()`` on a
        *recordset* (``._()`` only exists on ``Environment``) →
        ``AttributeError`` → HTTP 500 as soon as the employee had at
        least one leave.
        """
        self._login_officer()

        created = self._post('/api/kiosk/leave/request', {
            'employee_id': self.employee.id,
            'leave_type_id': self.leave_type.id,
            'date_from': '2032-03-01',
            'date_to': '2032-03-02',
            'name': 'Kiosk requests list leave',
        })
        self.assertEqual(created.status_code, 200)
        self.assertTrue(created.json()['result']['success'])

        response = self._get(
            '/api/kiosk/leave/requests',
            employee_id=self.employee.id,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['success'], payload)
        self.assertTrue(payload['data'])
        for item in payload['data']:
            self.assertTrue(item['state_label'])
            self.assertIn(item['state'], (
                'draft', 'confirm', 'validate1', 'validate', 'refuse',
                'cancel'))

    def test_requests_without_leave_is_empty(self):
        self._login_officer()
        fresh = self.env['hr.employee'].create({
            'name': 'Kiosk No Leave Employee',
            'company_id': self.company.id,
        })

        response = self._get(
            '/api/kiosk/leave/requests',
            employee_id=fresh.id,
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload['success'], payload)
        self.assertEqual(payload['data'], [])
