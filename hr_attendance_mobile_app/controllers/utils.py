# -*- coding: utf-8 -*-
from odoo.http import request
import json

def _json_error(message, code, status=400):
    """Return a standardized JSON error response."""
    response = {
        'success': False,
        'error': message,
        'code': code,
    }
    return request.make_response(
        json.dumps(response),
        headers={'Content-Type': 'application/json'},
        status=status,
    )
