# -*- coding: utf-8 -*-

from odoo import api, fields, models, _


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    duplicate_punches_seconds = fields.Integer('Duplicate Punches Seconds', config_parameter='hr_attendance_zktecho.duplicate_punches_seconds', default=0.0)
    auto_process_after_fetch = fields.Boolean(
        'Auto Process After Fetch',
        config_parameter='hr_attendance_zktecho.auto_process_after_fetch',
        default=True,
        help='Automatically process attendances after fetching from device'
    )
    auto_process_interval = fields.Integer(
        'Auto Process Interval (minutes)',
        config_parameter='hr_attendance_zktecho.auto_process_interval',
        default=5,
        help='Interval in minutes for auto-processing scheduled action'
    )
    enable_conflict_detection = fields.Boolean(
        'Enable Conflict Detection',
        config_parameter='hr_attendance_zktecho.enable_conflict_detection',
        default=True,
        help='Enable automatic conflict detection'
    )
    enable_auto_sign_out = fields.Boolean(
        'Enable Auto Sign Out',
        config_parameter='hr_attendance_zktecho.enable_auto_sign_out',
        default=True,
        help='Automatically create sign_out for employees who forgot to sign out'
    )
    auto_sign_out_fallback_hour = fields.Integer(
        'Auto Sign Out Fallback Hour',
        config_parameter='hr_attendance_zktecho.auto_sign_out_fallback_hour',
        default=18,
        help='Fallback hour (0-23) for auto sign-out when shift end time is not available. Employees who sign in before this time will be auto-signed-out at this hour.'
    )

