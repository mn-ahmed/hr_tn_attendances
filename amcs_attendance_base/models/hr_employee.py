# -*- coding: utf-8 -*-
# Employee geolocation fields shared by hr_attendance_mobile_app and
# amcs_hr_face_attendance. Mobile-app-specific extras (mobile_token) and
# face-specific extras (face_encoding) live in their own modules.
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class HrEmployeePublic(models.Model):
    _inherit = 'hr.employee.public'

    active_location = fields.Boolean(related='employee_id.active_location')
    geolocation = fields.Char(related='employee_id.geolocation')
    latitude = fields.Float(related='employee_id.latitude')
    longitude = fields.Float(related='employee_id.longitude')


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    active_location = fields.Boolean('Active location', default=False)
    geolocation = fields.Char('Geolocation')
    latitude = fields.Float(
        'Latitude', digits='Location', compute='_compute_geolocation')
    longitude = fields.Float(
        'Longitude', digits='Location', compute='_compute_geolocation')

    @api.onchange(
        'active_location',
        'work_location_id',
        'work_location_id.address_id.partner_latitude',
        'work_location_id.address_id.partner_longitude',
        'company_id.partner_id.partner_latitude',
        'company_id.partner_id.partner_longitude',
    )
    def default_location(self):
        """Prefill the workplace coordinates: work address first, company
        partner as fallback."""
        company_partner = self.env.company.partner_id
        if self.active_location:
            if self.work_location_id and self.work_location_id.address_id:
                address = self.work_location_id.address_id
                if address.partner_latitude and address.partner_longitude:
                    self.geolocation = (
                        f"{address.partner_latitude},{address.partner_longitude}")
                else:
                    self.geolocation = False
            elif (company_partner.partner_latitude
                    and company_partner.partner_longitude):
                self.geolocation = (
                    f"{company_partner.partner_latitude},"
                    f"{company_partner.partner_longitude}")
            else:
                self.geolocation = False
        else:
            self.geolocation = False

    @api.depends('geolocation')
    def _compute_geolocation(self):
        for rec in self:
            if rec.active_location:
                if not rec.geolocation:
                    raise ValidationError(
                        _('Please enable the geolocation of work address!!'))
                if ',' not in rec.geolocation:
                    raise ValidationError(_('Invalid latitude and longitude'))
                geol = rec.geolocation.split(',')
                rec.latitude = geol[0]
                rec.longitude = geol[1]
            else:
                rec.latitude = False
                rec.longitude = False

    def check_workplace(self):
        lat = str(self.address_id.partner_latitude)
        lng = str(self.address_id.partner_longitude)
        if self.geolocation:
            workplace = str(self.geolocation)
        else:
            workplace = lat + ',' + lng
        return {
            'type': 'ir.actions.act_url',
            'url': 'http://maps.google.com/maps?q=' + workplace,
            'target': '_new',
        }
