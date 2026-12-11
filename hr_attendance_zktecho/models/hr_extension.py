# -*- coding: utf-8 -*-

import logging
# pyrefly: ignore [missing-import]
from odoo import api, fields, models,_
# pyrefly: ignore [missing-import]
from odoo.exceptions import ValidationError, UserError

_logger = logging.getLogger('hr_draft_attendance')


class hrDraftAttendance(models.Model):
    _name = 'hr.draft.attendance'
    _description = 'Draft Attendance'
    _inherit = ['mail.thread']
    _order = 'name desc'
    
    name = fields.Datetime('Datetime', required=False, tracking=True)
    date = fields.Date('Date', required=False,tracking=True)
    day_name = fields.Char('Day',tracking=True)
    attendance_status = fields.Selection([('sign_in', 'Sign In'), ('sign_out', 'Sign Out'), ('sign_none', 'None')], 'Attendance State', required=True,tracking=True)
    employee_id = fields.Many2one(comodel_name='hr.employee', string='Employee',tracking=True)
    lock_attendance = fields.Boolean('Lock Attendance',tracking=True)
    biometric_attendance_id = fields.Integer(string='Biometric Attendance ID',tracking=True)
    is_missing = fields.Boolean('Missing', default=False,tracking=True)
    moved = fields.Boolean(default=False)
    moved_to = fields.Many2one(comodel_name='hr.attendance', string='Moved to HR Attendance')
    conflict_status = fields.Selection([
        ('no_conflict', 'No Conflict'),
        ('conflict', 'Conflict'),
        ('resolved', 'Resolved'),
    ], string='Conflict Status', default='no_conflict', tracking=True)
    conflict_type = fields.Selection([
        ('consecutive_sign_in', 'Consecutive Sign In'),
        ('consecutive_sign_out', 'Consecutive Sign Out'),
        ('missing_sign_out', 'Missing Sign Out'),
        ('missing_sign_in', 'Missing Sign In'),
        ('time_overlap', 'Time Overlap'),
        ('invalid_sequence', 'Invalid Sequence'),
        ('single_punch', 'Single Punch (No Pair)'),
        ('cross_day_gap', 'Cross Day Gap'),
        ('unable_to_auto_sign_out', 'Unable to Auto Sign Out'),
    ], string='Conflict Type', tracking=True)
    conflict_reason = fields.Text('Conflict Reason', tracking=True)
    conflict_suggestion = fields.Text('Resolution Suggestion', tracking=True)
    auto_processed = fields.Boolean('Auto Processed', default=False, tracking=True)
    processed_at = fields.Datetime('Processed At', tracking=True)
    auto_sign_out = fields.Boolean('Auto Sign Out', default=False, tracking=True,
        help="Marked True if this sign_out was automatically generated due to missing actual sign_out")
    
    def unlink(self):
        for rec in self:
            if rec.moved == True:
                raise UserError(_("You can`t delete Moved Attendance"))
        return super(hrDraftAttendance, self).unlink()

    @api.model
    def _detect_conflicts(self):
        """
        Detect conflicts in draft attendances for each employee.
        """
        _logger.info('Starting conflict detection for draft attendances')

        for employee in self.env['hr.employee'].search([]):
            # Get unprocessed draft attendances
            draft_atts = self.search([
                ('employee_id', '=', employee.id),
                ('moved', '=', False),
                ('conflict_status', '!=', 'resolved'),
            ], order='name asc')

            if not draft_atts:
                continue

            # Reset conflicts for re-detection
            draft_atts.write({
                'conflict_status': 'no_conflict',
                'conflict_type': False,
                'conflict_reason': False,
                'conflict_suggestion': False,
            })

            # Check consecutive same actions
            prev_att = None
            for att in draft_atts:
                if prev_att:
                    if prev_att.attendance_status == 'sign_in' and att.attendance_status == 'sign_in':
                        reason = f"Consecutive Sign In: Two sign_in punches at {prev_att.name} and {att.name} without a sign_out in between."
                        suggestion = "Option 1: Delete the second sign_in\nOption 2: Convert the second sign_in to sign_out if it was a mistake."
                        att.write({
                            'conflict_status': 'conflict',
                            'conflict_type': 'consecutive_sign_in',
                            'conflict_reason': reason,
                            'conflict_suggestion': suggestion,
                        })
                        prev_att.write({
                            'conflict_status': 'conflict',
                            'conflict_type': 'consecutive_sign_in',
                            'conflict_reason': reason,
                            'conflict_suggestion': suggestion,
                        })

                    elif prev_att.attendance_status == 'sign_out' and att.attendance_status == 'sign_out':
                        reason = f"Consecutive Sign Out: Two sign_out punches at {prev_att.name} and {att.name} without a sign_in in between."
                        suggestion = "Option 1: Delete the second sign_out\nOption 2: Convert the second sign_out to sign_in if it was a mistake."
                        att.write({
                            'conflict_status': 'conflict',
                            'conflict_type': 'consecutive_sign_out',
                            'conflict_reason': reason,
                            'conflict_suggestion': suggestion,
                        })
                        prev_att.write({
                            'conflict_status': 'conflict',
                            'conflict_type': 'consecutive_sign_out',
                            'conflict_reason': reason,
                            'conflict_suggestion': suggestion,
                        })

                prev_att = att

            # Check for single punches (no pair)
            for att in draft_atts:
                if att.conflict_status == 'no_conflict':
                    next_att = draft_atts.filtered(lambda a: a.name > att.name)[:1]
                    prev_att = draft_atts.filtered(lambda a: a.name < att.name)[-1:] if draft_atts.filtered(lambda a: a.name < att.name) else None

                    has_pair = False
                    if att.attendance_status == 'sign_in':
                        if next_att and next_att.attendance_status == 'sign_out':
                            has_pair = True
                    elif att.attendance_status == 'sign_out':
                        if prev_att and prev_att.attendance_status == 'sign_in':
                            has_pair = True

                    if not has_pair:
                        reason = f"Single Punch: {att.attendance_status} at {att.name} has no corresponding {'sign_out' if att.attendance_status == 'sign_in' else 'sign_in'}."
                        suggestion = f"Option 1: Manually add the missing {'sign_out' if att.attendance_status == 'sign_in' else 'sign_in'}\nOption 2: Delete this punch if it's an error."
                        att.write({
                            'conflict_status': 'conflict',
                            'conflict_type': 'single_punch',
                            'conflict_reason': reason,
                            'conflict_suggestion': suggestion,
                        })

            # Check for time overlaps with existing hr.attendance
            for att in draft_atts:
                if att.conflict_status == 'no_conflict':
                    existing = self.env['hr.attendance'].search([
                        ('employee_id', '=', employee.id),
                        ('check_in', '<=', att.name),
                        ('check_out', '>=', att.name),
                    ], limit=1)
                    if existing:
                        reason = f"Time Overlap: This punch at {att.name} overlaps with existing attendance from {existing.check_in} to {existing.check_out}."
                        suggestion = "Option 1: Delete this duplicate punch\nOption 2: Modify the existing attendance if it's incorrect."
                        att.write({
                            'conflict_status': 'conflict',
                            'conflict_type': 'time_overlap',
                            'conflict_reason': reason,
                            'conflict_suggestion': suggestion,
                        })

        _logger.info('Conflict detection completed')

    @api.model
    def _auto_process_attendances(self):
        """
        Automatically process non-conflicting draft attendances.
        This is called via scheduled action.
        """
        _logger.info('Starting auto-processing of draft attendances')

        # Detect conflicts first
        self._detect_conflicts()

        # Get non-conflicting, unprocessed attendances
        non_conflicting = self.search([
            ('moved', '=', False),
            ('conflict_status', '=', 'no_conflict'),
            ('attendance_status', '!=', 'sign_none'),
        ], order='name asc')

        if not non_conflicting:
            _logger.info('No non-conflicting attendances to process')
            return

        _logger.info(f'Found {len(non_conflicting)} non-conflicting attendances to process')

        # Group by employee
        employees = {}
        for att in non_conflicting:
            if att.employee_id.id not in employees:
                employees[att.employee_id.id] = []
            employees[att.employee_id.id].append(att)

        # Process each employee's attendances
        for emp_id, attendances in employees.items():
            employee = self.env['hr.employee'].browse(emp_id)
            _logger.info(f'Processing employee: {employee.name} with {len(attendances)} attendances')
            
            try:
                # Use savepoint to isolate this employee's transaction
                with self.env.cr.savepoint():
                    # Check for open attendance in hr.attendance
                    open_att = self.env['hr.attendance'].search([
                        ('employee_id', '=', emp_id),
                        ('check_out', '=', False),
                    ], limit=1)
                    
                    if open_att:
                        local_check_in = fields.Datetime.context_timestamp(self, open_att.check_in)
                        _logger.warning(f'Employee {employee.name} has open attendance since {local_check_in} (UTC: {open_att.check_in})')
                        # Mark all as conflict
                        for att in attendances:
                            att.write({
                                'conflict_status': 'conflict',
                                'conflict_type': 'existing_open_attendance',
                                'conflict_reason': f'Employee has open attendance since {local_check_in} (UTC: {open_att.check_in}). Cannot process new attendances.',
                                'conflict_suggestion': 'Option 1: Close the existing attendance manually\nOption 2: Delete the open attendance if it was a mistake\nOption 3: Re-click Reprocess after fixing',
                            })
                        # Commit the conflict marking
                        self.env.cr.commit()
                        break  # Skip this employee
                    
                    attendances.sort(key=lambda a: a.name)
                    last_created_rec = None

                    for att in attendances:
                        if att.attendance_status == 'sign_in':
                            vals = {
                                'employee_id': att.employee_id.id,
                                'check_in': att.name,
                            }
                            existing = self.env['hr.attendance'].search([
                                ('check_in', '=', att.name),
                                ('employee_id', '=', att.employee_id.id),
                            ], limit=1)

                            if not existing:
                                last_created_rec = self.env['hr.attendance'].create(vals)
                                att.write({
                                    'moved': True,
                                    'moved_to': last_created_rec.id,
                                    'auto_processed': True,
                                    'processed_at': fields.Datetime.now(),
                                })
                                _logger.info(f'Created attendance for {att.employee_id.name} at {att.name}')
                            else:
                                att.write({
                                    'moved': True,
                                    'moved_to': existing.id,
                                    'auto_processed': True,
                                    'processed_at': fields.Datetime.now(),
                                })
                                _logger.info(f'Linked to existing attendance for {att.employee_id.name} at {att.name}')
                                last_created_rec = existing

                        elif att.attendance_status == 'sign_out':
                            if last_created_rec and last_created_rec.employee_id.id == att.employee_id.id:
                                last_created_rec.write({
                                    'check_out': att.name,
                                    'auto_sign_out': att.auto_sign_out,
                                })
                                att.write({
                                    'moved': True,
                                    'moved_to': last_created_rec.id,
                                    'auto_processed': True,
                                    'processed_at': fields.Datetime.now(),
                                })
                                _logger.info(f'Updated attendance for {att.employee_id.name} with check_out at {att.name}')
                                last_created_rec = None
                            else:
                                # If no matching sign_in, mark as conflict
                                reason = f"Sign Out without Sign In: Punch at {att.name} has no preceding sign_in."
                                suggestion = "Option 1: Manually add the missing sign_in\nOption 2: Delete this sign_out if it's an error."
                                att.write({
                                    'conflict_status': 'conflict',
                                    'conflict_type': 'missing_sign_in',
                                    'conflict_reason': reason,
                                    'conflict_suggestion': suggestion,
                                })
                                _logger.warning(f'Sign_out without matching sign_in for {att.employee_id.name} at {att.name}')
                    # Commit this employee's successful processing
                    self.env.cr.commit()
                    
            except Exception as e:
                _logger.error(f'Employee {employee.name} processing failed, rolling back: {e}')
                # This employee's records are rolled back due to savepoint
                # But other employees continue processing
                continue

        _logger.info('Auto-processing completed')

    @api.model
    def _auto_sign_out_missing(self):
        """
        Automatically create sign_out for employees who signed in but didn't sign out.
        Priority order:
        1. Use employee's shift end time (if available)
        2. If shift not available and sign_in before 18:00, auto sign-out at 18:00
        3. Otherwise, mark as conflict for manual review
        This is called via scheduled action at 23:59 daily.
        """
        # Check if auto sign-out is enabled
        enable_auto_sign_out = self.env['ir.config_parameter'].sudo().get_param(
            'hr_attendance_zktecho.enable_auto_sign_out', default='True'
        )
        if enable_auto_sign_out != 'True':
            _logger.info('Auto sign-out is disabled in settings')
            return

        _logger.info('Starting auto sign-out for missing checkouts')

        # Get today's date in server timezone
        today = fields.Date.context_today(self)
        today_end = fields.Datetime.from_string(today).replace(hour=23, minute=59, second=59)
        today_end_str = fields.Datetime.to_string(today_end)

        # Default fallback time (18:00) - configurable
        default_fallback_hour = int(self.env['ir.config_parameter'].sudo().get_param(
            'hr_attendance_zktecho.auto_sign_out_fallback_hour', default='18'
        ))
        default_fallback_time = fields.Datetime.from_string(today).replace(
            hour=default_fallback_hour, minute=0, second=0
        )
        default_fallback_str = fields.Datetime.to_string(default_fallback_time)

        # Find all unprocessed sign_in attendances without corresponding sign_out for today
        sign_ins = self.search([
            ('attendance_status', '=', 'sign_in'),
            ('moved', '=', False),
            ('date', '=', today),
            ('auto_sign_out', '=', False),
        ], order='name asc')

        if not sign_ins:
            _logger.info('No sign_in records needing auto sign-out')
            return

        _logger.info(f'Found {len(sign_ins)} sign_in records needing auto sign-out')

        # Group by employee
        employees = {}
        for att in sign_ins:
            if att.employee_id.id not in employees:
                employees[att.employee_id.id] = []
            employees[att.employee_id.id].append(att)

        # Process each employee
        for emp_id, attendances in employees.items():
            # Sort by time
            attendances.sort(key=lambda a: a.name)

            for att in attendances:
                # Check if there's a sign_out after this sign_in
                has_sign_out = self.search([
                    ('employee_id', '=', emp_id),
                    ('attendance_status', '=', 'sign_out'),
                    ('name', '>', att.name),
                    ('date', '=', today),
                ], limit=1)

                if not has_sign_out:
                    # Try to get employee's shift end time
                    shift_end_time = None
                    employee = att.employee_id

                    # Check if employee has a contract with resource.calendar
                    if employee.resource_calendar_id:
                        # Get today's calendar attendance (shift) for this day
                        calendar_attendance = self.env['resource.calendar.attendance'].search([
                            ('calendar_id', '=', employee.resource_calendar_id.id),
                            ('dayofweek', '=', str(att.name.weekday())),  # Monday=0, Sunday=6
                        ], limit=1)

                        if calendar_attendance:
                            # Calculate shift end time for today
                            sign_in_dt = fields.Datetime.from_string(att.name)
                            hour_to = calendar_attendance.hour_to
                            shift_end_dt = sign_in_dt.replace(
                                hour=int(hour_to),
                                minute=int((hour_to - int(hour_to)) * 60),
                                second=0
                            )
                            shift_end_time = fields.Datetime.to_string(shift_end_dt)
                            _logger.info(f'Found shift end time {shift_end_time} for {employee.name}')

                    # Determine auto sign-out time
                    auto_sign_out_time = None
                    auto_sign_out_reason = None

                    if shift_end_time:
                        # Use shift end time
                        auto_sign_out_time = shift_end_time
                        auto_sign_out_reason = f"Auto sign-out at shift end time ({shift_end_time})"
                    else:
                        # Shift not available, check if sign_in before fallback time
                        sign_in_dt = fields.Datetime.from_string(att.name)
                        if sign_in_dt.hour < default_fallback_hour:
                            # Sign in before fallback time, use fallback
                            auto_sign_out_time = default_fallback_str
                            auto_sign_out_reason = f"Auto sign-out at fallback time {default_fallback_hour}:00 (shift not defined)"
                        else:
                            # Sign in after fallback time, mark as conflict
                            att.write({
                                'conflict_status': 'conflict',
                                'conflict_type': 'unable_to_auto_sign_out',
                                'conflict_reason': f"Unable to determine auto sign-out time: Employee signed in at {att.name} (after {default_fallback_hour}:00) and no shift end time is defined.",
                                'conflict_suggestion': "Option 1: Manually add the correct sign_out time\nOption 2: Define shift schedule for this employee\nOption 3: Delete this sign_in if it's an error",
                            })
                            _logger.warning(f'Cannot auto sign-out for {employee.name} - signed in after fallback time with no shift defined')
                            continue

                    # Create auto sign_out
                    if auto_sign_out_time:
                        auto_sign_out = self.create({
                            'name': auto_sign_out_time,
                            'date': today,
                            'day_name': att.day_name,
                            'attendance_status': 'sign_out',
                            'employee_id': att.employee_id.id,
                            'auto_sign_out': True,
                            'conflict_status': 'no_conflict',
                            'auto_processed': True,
                            'processed_at': fields.Datetime.now(),
                        })
                        _logger.info(f'Auto-created sign_out at {auto_sign_out_time} for {att.employee_id.name} (sign_in was at {att.name}) - {auto_sign_out_reason}')

        _logger.info('Auto sign-out completed')

    def action_mark_resolved(self):
        """Mark conflict as resolved"""
        self.write({
            'conflict_status': 'resolved',
            'conflict_type': False,
            'conflict_reason': False,
            'conflict_suggestion': False,
        })

    def action_delete(self):
        """Delete this draft attendance"""
        for rec in self:
            if rec.moved:
                raise UserError(_("Cannot delete moved attendance"))
        self.unlink()

    def action_convert_to_sign_in(self):
        """Convert attendance to sign_in"""
        self.write({
            'attendance_status': 'sign_in',
            'conflict_status': 'no_conflict',
            'conflict_type': False,
            'conflict_reason': False,
            'conflict_suggestion': False,
        })

    def action_convert_to_sign_out(self):
        """Convert attendance to sign_out"""
        self.write({
            'attendance_status': 'sign_out',
            'conflict_status': 'no_conflict',
            'conflict_type': False,
            'conflict_reason': False,
            'conflict_suggestion': False,
        })

    def action_reprocess_conflicts(self):
        """Re-run conflict detection for this record"""
        self._detect_conflicts()

class HrEmployeeBase(models.AbstractModel):
    _inherit = "hr.employee.base"
    
    last_draft_attendance_id = fields.Many2one('hr.draft.attendance', compute='_compute_last_draft_attendance_id', search='_search_last_draft_attendance_id')
    attendance_devices = fields.One2many('employee.attendance.devices', 'name', string='Attendance Devices')
    
    def _search_last_draft_attendance_id(self, operator, value):
        records = self.search([])
        if operator == 'in':
            records = records.filtered(lambda r: r.last_draft_attendance_id.id in value)
        elif operator == '=':
            records = records.filtered(lambda r: r.last_draft_attendance_id.id == value)
        else:
            raise NotImplementedError()
        return [('id', 'in', records.ids)]

    def _compute_last_draft_attendance_id(self):
        for employee in self:
            draft_atts = self.env['hr.draft.attendance'].search([('employee_id','=',employee.id)], order='name desc')
            employee.last_draft_attendance_id = draft_atts.ids

    @api.depends('last_draft_attendance_id.attendance_status', 'last_draft_attendance_id', 'last_attendance_id.check_in', 'last_attendance_id.check_out', 'last_attendance_id')
    def _compute_attendance_state(self):
        for employee in self:
            if employee.last_attendance_id and not self.env['hr.draft.attendance'].search([('moved_to','=',employee.last_attendance_id.id),
                                                                                           ('employee_id','=',employee.id)]):
                att = employee.last_attendance_id.sudo()
                employee.attendance_state = att and not att.check_out and 'checked_in' or 'checked_out'
            else:
                attendance_state = 'checked_out'
                if employee.last_draft_attendance_id and employee.last_draft_attendance_id.attendance_status == 'sign_in':
                    attendance_state = 'checked_in'
                employee.attendance_state = attendance_state
            
class EmployeeAttendanceDevices(models.Model):
    _name = 'employee.attendance.devices'
    _description = 'Employee Attendance Devices'
    
    name = fields.Many2one(comodel_name='hr.employee', string='Employee', readonly=True)
    attendance_id = fields.Char("Attendance ID", required=True)
    device_id = fields.Many2one(comodel_name='biomteric.device.info', string='Biometric Device', required=True, ondelete='restrict')
    
    @api.constrains('attendance_id', 'device_id', 'name')
    def _check_unique_constraint(self):
        for rec in self:
            record = self.search([('attendance_id', '=', rec.attendance_id), ('device_id', '=', rec.device_id.id)])
            if len(record) > 1:
                raise ValidationError('Employee with Id ('+ str(rec.attendance_id)+') exists on Device ('+ str(rec.device_id.name)+') !')
            record = self.search([('name', '=', rec.name.id), ('device_id', '=', rec.device_id.id)])
            if len(record) > 1:
                raise ValidationError('Configuration for Device ('+ str(rec.device_id.name)+') of Employee  ('+ str(rec.name.name)+') already exists!')
