from odoo import fields, models


class HrEmployeeInherit(models.Model):
    _inherit = 'hr.employee'

    identification_id = fields.Char(string='CNIC')
    employee_id_no = fields.Char(string='Employee ID', tracking=True)
    identification_id_no = fields.Char(
        string='Identification ID',
        groups='hr.group_hr_user',
        tracking=True,
    )
