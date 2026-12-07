# -*- coding: utf-8 -*-
from odoo import models, fields


class HrWorkLocation(models.Model):
    _inherit = 'hr.work.location'

    geolocation = fields.Char('Geolocation', default=False)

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
