# Auto Attendance Processing System - Implementation Plan

## Overview
This plan describes the implementation of an automated attendance processing system that:
- Automatically moves non-conflicting attendances from draft to hr.attendance
- Detects and highlights conflicting attendances with reasons and suggestions
- Minimizes manual intervention for HR team
- Auto-generates sign_out based on shift schedule or fallback time for employees who forget to sign out
- Tracks auto-generated sign_outs in both draft and final attendance records

## Prerequisites
- Employee shift schedules should be defined in Odoo (resource.calendar) for optimal auto sign-out accuracy
- If shifts are not defined, the system will use a configurable fallback time (default 18:00)

---

## Phase 1: Database Changes (hr_extension.py)

### 1.1 Add Fields to hr.draft.attendance Model

**File:** `/home/hp/Documents/all_odoo/odoo18/custom_addons/rlcc/hr_attendance_zktecho/models/hr_extension.py`

**New Fields:**
```python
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
    help="Marked True if this sign_out was automatically generated at 23:59 due to missing actual sign_out")
```

**Purpose:**
- Track conflict status of each draft attendance
- Store specific conflict type for easy filtering
- Provide human-readable reason in Urdu/English
- Give actionable suggestions to resolve conflicts
- Track auto-processing status
- Track if sign_out was auto-generated at 23:59

### 1.2 Add Field to hr.attendance Model

**File:** `/home/hp/Documents/all_odoo/odoo18/custom_addons/rlcc/hr_attendance_zktecho/models/hr_attendance.py`

**New Field:**
```python
auto_sign_out = fields.Boolean('Auto Sign Out', default=False, tracking=True,
    help="Marked True if check_out was automatically generated at 23:59 due to missing actual check_out")
```

**Purpose:**
- Track which check_outs were auto-generated in final attendance records
- HR can filter and review auto-signed-out records
- Helps identify employees who forget to sign out

---

## Phase 2: Conflict Detection Logic (hr_extension.py)

### 2.1 Add Conflict Detection Method to hr.draft.attendance

**Method:** `_detect_conflicts()`

**Location:** `hrDraftAttendance` class in hr_extension.py

**Logic:**
```python
def _detect_conflicts(self):
    """
    Detect conflicts in draft attendances for each employee.
    Returns: dict with conflict details
    """
    for employee in self.env['hr.employee'].search([]):
        # Get unprocessed draft attendances
        draft_atts = self.env['hr.draft.attendance'].search([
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
                    att.write({
                        'conflict_status': 'conflict',
                        'conflict_type': 'consecutive_sign_in',
                        'conflict_reason': f"Consecutive Sign In: Two sign_in punches at {prev_att.name} and {att.name} without a sign_out in between.",
                        'conflict_suggestion': "Option 1: Delete the second sign_in at {att.name}\nOption 2: Convert the second sign_in to sign_out if it was a mistake.",
                    })
                    prev_att.write({
                        'conflict_status': 'conflict',
                        'conflict_type': 'consecutive_sign_in',
                        'conflict_reason': f"Consecutive Sign In: Two sign_in punches at {prev_att.name} and {att.name} without a sign_out in between.",
                        'conflict_suggestion': "Option 1: Delete the second sign_in at {att.name}\nOption 2: Convert the second sign_in to sign_out if it was a mistake.",
                    })

                elif prev_att.attendance_status == 'sign_out' and att.attendance_status == 'sign_out':
                    att.write({
                        'conflict_status': 'conflict',
                        'conflict_type': 'consecutive_sign_out',
                        'conflict_reason': f"Consecutive Sign Out: Two sign_out punches at {prev_att.name} and {att.name} without a sign_in in between.",
                        'conflict_suggestion': "Option 1: Delete the second sign_out at {att.name}\nOption 2: Convert the second sign_out to sign_in if it was a mistake.",
                    })
                    prev_att.write({
                        'conflict_status': 'conflict',
                        'conflict_type': 'consecutive_sign_out',
                        'conflict_reason': f"Consecutive Sign Out: Two sign_out punches at {prev_att.name} and {att.name} without a sign_in in between.",
                        'conflict_suggestion': "Option 1: Delete the second sign_out at {att.name}\nOption 2: Convert the second sign_out to sign_in if it was a mistake.",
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
                    att.write({
                        'conflict_status': 'conflict',
                        'conflict_type': 'single_punch',
                        'conflict_reason': f"Single Punch: {att.attendance_status} at {att.name} has no corresponding {'sign_out' if att.attendance_status == 'sign_in' else 'sign_in'}.",
                        'conflict_suggestion': f"Option 1: Manually add the missing {'sign_out' if att.attendance_status == 'sign_in' else 'sign_in'}\nOption 2: Delete this punch if it's an error.",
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
                    att.write({
                        'conflict_status': 'conflict',
                        'conflict_type': 'time_overlap',
                        'conflict_reason': f"Time Overlap: This punch at {att.name} overlaps with existing attendance from {existing.check_in} to {existing.check_out}.",
                        'conflict_suggestion': "Option 1: Delete this duplicate punch\nOption 2: Modify the existing attendance if it's incorrect.",
                    })
```

---

## Phase 3: Auto-Move Logic (hr_extension.py)

### 3.1 Add Auto-Process Method to hr.draft.attendance

**Method:** `_auto_process_attendances()`

**Location:** `hrDraftAttendance` class in hr_extension.py

**Logic:**
```python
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
                    _logger.info(f'Auto-created attendance for {att.employee_id.name} at {att.name}')
                else:
                    att.write({
                        'moved': True,
                        'moved_to': existing.id,
                        'auto_processed': True,
                        'processed_at': fields.Datetime.now(),
                    })
                    _logger.info(f'Linked to existing attendance for {att.employee_id.name} at {att.name}')

            elif att.attendance_status == 'sign_out':
                if last_created_rec and last_created_rec.employee_id.id == att.employee_id.id:
                    last_created_rec.write({'check_out': att.name})
                    att.write({
                        'moved': True,
                        'moved_to': last_created_rec.id,
                        'auto_processed': True,
                        'processed_at': fields.Datetime.now(),
                    })
                    _logger.info(f'Auto-updated attendance for {att.employee_id.name} with check_out at {att.name}')
                    last_created_rec = None
                else:
                    # If no matching sign_in, mark as conflict
                    att.write({
                        'conflict_status': 'conflict',
                        'conflict_type': 'missing_sign_in',
                        'conflict_reason': f"Sign Out without Sign In: Punch at {att.name} has no preceding sign_in.",
                        'conflict_suggestion': "Option 1: Manually add the missing sign_in\nOption 2: Delete this sign_out if it's an error.",
                    })
                    _logger.warning(f'Sign_out without matching sign_in for {att.employee_id.name} at {att.name}')

    _logger.info('Auto-processing completed')
```

---

## Phase 4: Modify Fetch Logic (biometric_device.py)

### 4.1 Update download_attendance_sched() Method

**File:** `/home/hp/Documents/all_odoo/odoo18/custom_addons/rlcc/hr_attendance_zktecho/models/biometric_device.py`

**Changes:**
- After creating draft attendance, set conflict_status to 'no_conflict'
- Call auto-process after fetch (optional - depends on config)

**Add after line 150 (after create):**
```python
# Set initial conflict status
atten_id.write({
    'conflict_status': 'no_conflict',
    'auto_processed': False,
})
```

**Add at end of download_attendance_sched() (after except block):**
```python
finally:
    if conn:
        conn.disconnect()

    # Auto-process after fetch (can be controlled by config)
    auto_process = self.env['ir.config_parameter'].sudo().get_param('hr_attendance_zktecho.auto_process_after_fetch', default='True')
    if auto_process == 'True':
        hr_attendance._auto_process_attendances()
```

---

## Phase 5: Configuration Settings (res_config_settings.py)

### 5.1 Add Configuration Fields

**File:** `/home/hp/Documents/all_odoo/odoo18/custom_addons/rlcc/hr_attendance_zktecho/models/res_config_settings.py`

**New Fields:**
```python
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
```

---

## Phase 6: Scheduled Actions (XML)

### 6.1 Create XML File for Scheduled Actions

**New File:** `/home/hp/Documents/all_odoo/odoo18/custom_addons/rlcc/hr_attendance_zktecho/data/ir_cron_data.xml`

**Content:**
```xml
<?xml version="1.0" encoding="utf-8"?>
<odoo>
    <data noupdate="1">

        <!-- Auto-Process Draft Attendances -->
        <record id="ir_cron_auto_process_attendances" model="ir.cron">
            <field name="name">Auto Process Draft Attendances</field>
            <field name="model_id" ref="model_hr_draft_attendance"/>
            <field name="state">code</field>
            <field name="code">model._auto_process_attendances()</field>
            <field name="interval_number">5</field>
            <field name="interval_type">minutes</field>
            <field name="numbercall">-1</field>
            <field name="active" eval="True"/>
            <field name="doall">False</field>
        </record>

    </data>
</odoo>
```

**Update __manifest__.py:**
Add this file to data list:
```python
'data': [
    'data/zk_techo_data.xml',
    'data/ir_cron_data.xml',  # Add this line
    'security/biometricdevice_security.xml',
    ...
],
```

---

## Phase 7: Auto Sign-Out Logic (hr_extension.py)

### 7.1 Add Auto Sign-Out Method to hr.draft.attendance

**Method:** `_auto_sign_out_missing()`

**Location:** `hrDraftAttendance` class in hr_extension.py

**Logic:**
```python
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
```

### 7.2 Update Auto-Process Method to Preserve auto_sign_out

**Update in `_auto_process_attendances()` method:**

When creating hr.attendance from draft, preserve the auto_sign_out flag:

```python
# In sign_in creation section
last_created_rec = self.env['hr.attendance'].create(vals)
att.write({
    'moved': True,
    'moved_to': last_created_rec.id,
    'auto_processed': True,
    'processed_at': fields.Datetime.now(),
})
# Preserve auto_sign_out flag when moving sign_out
if att.auto_sign_out:
    last_created_rec.write({'auto_sign_out': True})

# In sign_out update section
last_created_rec.write({
    'check_out': att.name,
    'auto_sign_out': att.auto_sign_out,  # Preserve the flag
})
att.write({
    'moved': True,
    'moved_to': last_created_rec.id,
    'auto_processed': True,
    'processed_at': fields.Datetime.now(),
})
```

---

## Phase 8: Scheduled Actions (XML)

### 8.1 Create XML File for Scheduled Actions

**New File:** `/home/hp/Documents/all_odoo/odoo18/custom_addons/rlcc/hr_attendance_zktecho/data/ir_cron_data.xml`

**Content:**
```xml
<?xml version="1.0" encoding="utf-8"?>
<odoo>
    <data noupdate="1">

        <!-- Auto-Process Draft Attendances -->
        <record id="ir_cron_auto_process_attendances" model="ir.cron">
            <field name="name">Auto Process Draft Attendances</field>
            <field name="model_id" ref="model_hr_draft_attendance"/>
            <field name="state">code</field>
            <field name="code">model._auto_process_attendances()</field>
            <field name="interval_number">5</field>
            <field name="interval_type">minutes</field>
            <field name="numbercall">-1</field>
            <field name="active" eval="True"/>
            <field name="doall">False</field>
        </record>

        <!-- Auto Sign-Out at 23:59 Daily -->
        <record id="ir_cron_auto_sign_out" model="ir.cron">
            <field name="name">Auto Sign Out Missing Checkouts</field>
            <field name="model_id" ref="model_hr_draft_attendance"/>
            <field name="state">code</field>
            <field name="code">model._auto_sign_out_missing()</field>
            <field name="interval_number">1</field>
            <field name="interval_type">days</field>
            <field name="numbercall">-1</field>
            <field name="active" eval="True"/>
            <field name="doall">False</field>
            <field name="nextcall" eval="(datetime.datetime.now() + datetime.timedelta(days=1)).replace(hour=23, minute=59, second=0, microsecond=0)"/>
        </record>

    </data>
</odoo>
```

**Update __manifest__.py:**
Add this file to data list:
```python
'data': [
    'data/zk_techo_data.xml',
    'data/ir_cron_data.xml',  # Add this line
    'security/biometricdevice_security.xml',
    ...
],
```

---

## Phase 9: UI Updates (XML Views)

### 9.1 Update hr.draft.attendance Tree View

**File:** `/home/hp/Documents/all_odoo/odoo18/custom_addons/rlcc/hr_attendance_zktecho/views/hr_extensionview.xml`

**Add to tree view:**
```xml
<field name="conflict_status" widget="badge" decoration-danger="conflict_status == 'conflict'" decoration-success="conflict_status == 'no_conflict' and moved == True" decoration-info="conflict_status == 'no_conflict' and moved == False"/>
<field name="conflict_type" optional="show"/>
<field name="auto_processed" optional="hide"/>
<field name="auto_sign_out" widget="boolean_toggle" optional="show"/>
```

### 9.2 Update hr.draft.attendance Form View

**Add conflict section:**
```xml
<notebook>
    <page string="Conflict Details" attrs="{'invisible': [('conflict_status', '!=', 'conflict')]}">
        <group>
            <group>
                <field name="conflict_type"/>
                <field name="conflict_status"/>
            </group>
            <group>
                <field name="auto_processed"/>
                <field name="processed_at"/>
                <field name="auto_sign_out"/>
            </group>
        </group>
        <group>
            <field name="conflict_reason" nolabel="1" colspan="2"/>
            <field name="conflict_suggestion" nolabel="1" colspan="2"/>
        </group>
        <group string="Quick Actions">
            <button name="action_mark_resolved" string="Mark as Resolved" type="object" class="btn-primary"/>
            <button name="action_delete" string="Delete This Record" type="object" class="btn-danger"/>
            <button name="action_convert_to_sign_in" string="Convert to Sign In" type="object" attrs="{'invisible': [('attendance_status', '=', 'sign_in')]}"/>
            <button name="action_convert_to_sign_out" string="Convert to Sign Out" type="object" attrs="{'invisible': [('attendance_status', '=', 'sign_out')]}"/>
        </group>
    </page>
</notebook>
```

### 9.3 Add Search Filters

**Add to search view:**
```xml
<filter string="Conflicts" name="conflicts" domain="[('conflict_status', '=', 'conflict')]"/>
<filter string="No Conflicts" name="no_conflicts" domain="[('conflict_status', '=', 'no_conflict')]"/>
<filter string="Auto Processed" name="auto_processed" domain="[('auto_processed', '=', True)]"/>
<filter string="Auto Sign Out" name="auto_sign_out" domain="[('auto_sign_out', '=', True)]"/>
<filter string="Manual Required" name="manual_required" domain="[('conflict_status', '=', 'conflict'), ('moved', '=', False)]"/>
<separator/>
<filter string="Consecutive Sign In" name="consecutive_sign_in" domain="[('conflict_type', '=', 'consecutive_sign_in')]"/>
<filter string="Consecutive Sign Out" name="consecutive_sign_out" domain="[('conflict_type', '=', 'consecutive_sign_out')]"/>
<filter string="Single Punch" name="single_punch" domain="[('conflict_type', '=', 'single_punch')]"/>
```

---

## Phase 10: Update hr.attendance Views

### 10.1 Add auto_sign_out to hr.attendance Tree View

**File:** You may need to extend the existing hr.attendance views through XML

**Add to tree view:**
```xml
<field name="auto_sign_out" widget="boolean_toggle" optional="show"/>
```

### 10.2 Add auto_sign_out to hr.attendance Form View

**Add to form view:**
```xml
<field name="auto_sign_out" readonly="1"/>
```

**Purpose:**
- HR can see which check_outs were auto-generated
- Helps identify employees who frequently forget to sign out
- Can be used for reporting and analysis

---

## Phase 11: Quick Action Methods (hr_extension.py)

### 11.1 Add Helper Methods for Conflict Resolution

**Methods to add in hrDraftAttendance class:**

```python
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
```

---

## Phase 12: Config Settings View

### 12.1 Update res_config_settings_view.xml

**File:** `/home/hp/Documents/all_odoo/odoo18/custom_addons/rlcc/hr_attendance_zktecho/views/res_config_settings_view.xml`

**Add settings group:**
```xml
<group string="Auto Processing Settings">
    <field name="auto_process_after_fetch"/>
    <field name="auto_process_interval"/>
    <field name="enable_conflict_detection"/>
    <field name="enable_auto_sign_out"/>
    <field name="auto_sign_out_fallback_hour"/>
</group>
```

---

## Phase 13: Dashboard/Menu Updates

### 13.1 Add Conflict Dashboard

**Optional:** Create a dashboard view showing:
- Total draft attendances
- Conflicting attendances count
- Auto-processed count
- Manual review required count

**Menu item:** Human Resources > Attendance > Conflicts to Review

---

## Testing Checklist

### 1. Unit Tests
- [ ] Conflict detection for consecutive sign_in
- [ ] Conflict detection for consecutive sign_out
- [ ] Conflict detection for single punches
- [ ] Conflict detection for time overlaps
- [ ] Auto-move for valid pairs
- [ ] Auto-move respects duplicate_punches_seconds
- [ ] Auto sign-out at shift end time (when shift defined)
- [ ] Auto sign-out at fallback time (when no shift, sign_in before fallback)
- [ ] Auto sign-out conflict (when no shift, sign_in after fallback)
- [ ] Auto sign-out flag preserved when moving to hr.attendance

### 2. Integration Tests
- [ ] Fetch from device → conflict detection → auto-move
- [ ] Manual conflict resolution → reprocess
- [ ] Scheduled action execution
- [ ] Configuration changes effect
- [ ] Auto sign-out with shift end time
- [ ] Auto sign-out with fallback time
- [ ] Auto sign-out conflict for late sign_in
- [ ] Auto sign-out scheduled action at 23:59
- [ ] Auto sign-out with config enable/disable

### 3. UI Tests
- [ ] Conflict records show in red
- [ ] Conflict reason and suggestion display
- [ ] Quick action buttons work
- [ ] Search filters work
- [ ] Auto sign-out checkbox visible in draft
- [ ] Auto sign-out checkbox visible in hr.attendance
- [ ] Auto sign-out filter works

---

## Deployment Steps

1. **Backup database**
2. **Deploy code changes**
3. **Update module** (odoo-bin -u hr_attendance_zktecho -d database)
4. **Configure settings**:
   - Set duplicate_punches_seconds to 1800 (30 min)
   - Enable auto_process_after_fetch
   - Set auto_process_interval to 5 minutes
   - Enable enable_auto_sign_out
   - Set auto_sign_out_fallback_hour (default: 18 for 6 PM)
5. **Test with small employee group**
6. **Monitor logs for conflicts**
7. **Roll out to all employees**

---

## Rollback Plan

If issues occur:
1. Disable scheduled action (ir.cron.active = False)
2. Disable auto_process_after_fetch in settings
3. Continue using manual move wizard
4. Fix issues, re-enable

---

## Future Enhancements

1. **Machine Learning**: Learn conflict patterns and auto-resolve
2. **Employee Schedule Integration**: Check against work schedule
3. **Multi-device support**: Handle attendances from multiple devices
4. **Notification System**: Email/Slack alerts for conflicts and auto sign-outs
5. **Bulk Actions**: Bulk resolve similar conflicts
6. **Analytics Dashboard**: Attendance quality metrics including auto sign-out rate
7. **Customizable Auto Sign-out Time**: Allow setting different auto sign-out times per employee/department

---

## Summary of Auto Sign-Out Feature

### What it does:
- At 23:59 daily, checks for all employees who signed in but didn't sign out
- Creates auto sign_out based on intelligent priority:
  1. **Priority 1**: Employee's shift end time (if shift schedule is defined)
  2. **Priority 2**: Fallback time (default 18:00) if sign_in before fallback hour
  3. **Priority 3**: Mark as conflict if sign_in after fallback hour with no shift defined
- Marks the record with `auto_sign_out = True` flag

### Where it's tracked:
1. **hr.draft.attendance** - Field `auto_sign_out` (Boolean)
2. **hr.attendance** - Field `auto_sign_out` (Boolean)

### Benefits:
- Employees who forget to sign out still get proper attendance records
- Shift-aware auto sign-out is more accurate than fixed time
- HR can identify which check_outs were auto-generated
- Helps track which employees frequently forget to sign out
- Configurable - can be enabled/disabled via settings
- Fallback time customizable per company needs

### Configuration:
- Setting: `enable_auto_sign_out` (default: True)
- Setting: `auto_sign_out_fallback_hour` (default: 18, i.e., 6 PM)
- Scheduled action runs daily at 23:59
- Can be disabled if not needed

### Example Scenarios:

**Scenario 1: Shift defined**
```
Employee: Ahmed
Shift: 09:00 - 17:00
09:00 AM - Sign In (from device)
17:00 PM - Auto Sign Out (based on shift end time)
Result: auto_sign_out = True, no conflict
```

**Scenario 2: No shift, sign_in before fallback**
```
Employee: Bilal
Shift: Not defined
09:00 AM - Sign In (from device)
18:00 PM - Auto Sign Out (fallback time)
Result: auto_sign_out = True, no conflict
```

**Scenario 3: No shift, sign_in after fallback**
```
Employee: Chaudhry
Shift: Not defined
19:00 PM - Sign In (from device)
Result: Marked as conflict - needs manual review
Conflict Type: unable_to_auto_sign_out
Reason: "Unable to determine auto sign-out time: Employee signed in at 19:00 (after 18:00) and no shift end time is defined."
Suggestion: "Option 1: Manually add the correct sign_out time\nOption 2: Define shift schedule for this employee\nOption 3: Delete this sign_in if it's an error"
```
