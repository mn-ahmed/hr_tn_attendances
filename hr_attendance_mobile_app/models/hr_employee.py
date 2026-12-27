# Copyright 2019 ForgeFlow S.L.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

# Mobile-app-specific additions to hr.employee: the mobile token used as
# API credential and single-company data defaults. The geolocation fields
# (active_location, geolocation, latitude/longitude) live in
# hr_attendance_base.
import secrets
import logging

from odoo import fields, models

_logger = logging.getLogger(__name__)


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    def init(self):
        super().init()
        self._default_single_company_records()

    def _default_single_company_records(self):
        """Single-company databases: default the company_id.

        One-company setups frequently end up with leave types created by HR
        (and the odd employee) without a company, so the mobile app finds no
        types for its employee. Default both to the one existing company.

        Odoo's built-in leave types (Paid Time Off, Sick Time Off, ... in
        English) are identified as module data and deliberately keep no
        company so they never leak into the app dropdown.
        Idempotent: only records missing a company are touched.
        """
        Company = self.env['res.company'].sudo()
        companies = Company.search([])
        if len(companies) != 1:
            return
        company = companies[0]

        # Option A: employees without company.
        Employee = self.env['hr.employee'].sudo()
        employees = Employee.search([('company_id', '=', False)])
        if employees:
            employees.write({'company_id': company.id})
            _logger.info(
                "hr_attendance_mobile_app: company %s set as default for %d "
                "employee(s) without company (single-company db)",
                company.name, len(employees))

        # Option B: hand-created leave types without company.
        # Up to Odoo 19 leave types live in hr.leave.type; in Odoo 20 they
        # are hr.work.entry.type records which have no company_id field.
        if 'hr.leave.type' in self.env:
            LeaveType = self.env['hr.leave.type'].sudo()
            types = LeaveType.search([('company_id', '=', False)])
            IrModelData = self.env['ir.model.data'].sudo()
            odoo_types = set(IrModelData.search([
                ('model', '=', 'hr.leave.type'),
                ('res_id', 'in', types.ids),
            ]).mapped('res_id'))
            custom_types = types.filtered(lambda t: t.id not in odoo_types)
            if custom_types:
                custom_types.write({'company_id': company.id})
                _logger.info(
                    "hr_attendance_mobile_app: company %s set as default for %d "
                    "custom leave type(s) without company (single-company db)",
                    company.name, len(custom_types))

    mobile_token = fields.Char(string="Mobile App Token", readonly=True, copy=False)

    def action_generate_mobile_token(self):
        for employee in self:
            employee.mobile_token = secrets.token_hex(16)
