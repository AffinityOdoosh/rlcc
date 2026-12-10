# -*- coding: utf-8 -*-

import datetime
from pytz import timezone, all_timezones
# pyrefly: ignore [missing-import]
from odoo.tools import DEFAULT_SERVER_DATETIME_FORMAT
import logging
try:
    # pyrefly: ignore [missing-import]
    from pyzk.zk import ZK
    # pyrefly: ignore [missing-import]
    from pyzk.zk.exception import ZKErrorResponse, ZKNetworkError
except ImportError:
    try:
        # pyrefly: ignore [missing-import]
        from zk import ZK
        # pyrefly: ignore [missing-import]
        from zk.exception import ZKErrorResponse, ZKNetworkError
    except ImportError:
        ZK = None
# pyrefly: ignore [missing-import]
from odoo import api, fields, models, _
# pyrefly: ignore [missing-import]
from odoo.exceptions import ValidationError, UserError
from socket import timeout
_logger = logging.getLogger('biometric_device')

class BiomtericDeviceInfo(models.Model):
    _name = 'biomteric.device.info'
    _description = 'Biomteric Device Info'
    _inherit = ['mail.thread']

    @api.model
    def fetch_attendance(self):
        'Scheduled action function'
        machines = self.search([])
        for machine in machines:
            machine.download_attendance_sched()
            
    def test_connection_device(self):
        force_udp = False
        if self.protocol == 'udp':
            force_udp = True
            
        password = self.password or 0
        zk = ZK(self.ipaddress, port=self.portnumber, timeout=self.time_out, password=password, force_udp=force_udp, ommit_ping=self.ommit_ping)
        
        res = None
        try:
            res = zk.connect()
            if not res:
                raise UserError('Connection Failed to Device '+str(self.name))
            else:
                raise UserError('Connection Successful '+str(self.name))
        except ZKNetworkError as e:
            if e.args[0] == "can't reach device (ping %s)" % self.ipaddress:
                raise UserError("can't reach device (ping %s), make sure the device is powered on and connected to the network" % self.ipaddress)
            else:
                raise UserError(e)
        except ZKErrorResponse as e:
            if e.args[0] == 'Unauthenticated':
                raise UserError("Unable to connect (Authentication Failure), Kindly supply correct password for the device.")
            else:
                raise UserError(e)
        except timeout:
            raise UserError("Connection timed out, make sure the device is turned on and not blocked by the Firewall")
        except Exception as e:
            raise UserError(e)
        finally:
            if res:
                res.disconnect()
                
    def download_attendance_sched(self):
        hr_attendance =  self.env['hr.draft.attendance']
        bunch_seconds = self.env['ir.config_parameter'].sudo().get_param('hr_attendance_zktecho.duplicate_punches_seconds')
        
        _logger.info('Fetching attendance')
        if self.fetch_days >= 0:
            now_datetime = datetime.datetime.strptime(datetime.datetime.now().strftime('%Y-%m-%d'), '%Y-%m-%d')
            prev_datetime = now_datetime - datetime.timedelta(days=self.fetch_days)
            curr_date = prev_datetime.date() 
        else:
            curr_date = datetime.datetime.strptime('1950-01-01','%Y-%m-%d').date()
        
        conn = None
        password = self.password or 0
        force_udp = False
        if self.protocol == 'udp':
            force_udp = True
        zk = ZK(self.ipaddress, port=self.portnumber, timeout=self.time_out, password=password, force_udp=force_udp, ommit_ping=self.ommit_ping)
        
        try:
            conn = zk.connect()
            conn.disable_device()
            attendance = conn.get_attendance()
            conn.enable_device()
            if (attendance):
                if self.fetch_days > 0:
                    now_datetime = conn.get_time()
                    prev_datetime = now_datetime - datetime.timedelta(days=self.fetch_days)
                    curr_date = prev_datetime.date()
                
                for lattendance in attendance:
                    if curr_date <= lattendance.timestamp.date():
                        
                        local_timezone = timezone(self.time_zone)
                        local_date = local_timezone.localize(lattendance.timestamp).astimezone(timezone('UTC'))
                        atten_time = datetime.datetime.strftime(local_date, DEFAULT_SERVER_DATETIME_FORMAT)
                        att_id = lattendance.user_id or ''
                        employees = self.env['employee.attendance.devices'].search([('attendance_id', '=', att_id), ('device_id', '=', self.id)])
                        try:
                            punch_flag = lattendance.punch
                            if self.api_type == 'legacy':
                                punch_flag = lattendance.status
                            
                            if self.action == 'both':
                                if str(punch_flag) in list(self.sign_in):
                                    action = 'sign_in'
                                elif str(punch_flag) in list(self.sign_out):
                                     action = 'sign_out'
                                else:
                                    action = 'sign_none'
                            else:
                                action = self.action
                            if action != False:
                                if not employees.name.id:
                                    _logger.info('No Employee record found to be associated with User ID: ' + str(att_id)+ ' on Finger Print Mahcine')
                                    continue
                                atten_ids = hr_attendance.search([('employee_id','=',employees.name.id), ('name','=',atten_time)])
                                atten_time = now_datetime = datetime.datetime.strptime(atten_time, DEFAULT_SERVER_DATETIME_FORMAT)
                                
                                time_with_seconds = atten_time - datetime.timedelta(seconds=float(bunch_seconds))
                                duplicated_recs = hr_attendance.search([('employee_id','=',employees.name.id),
                                                                        ('name','>',time_with_seconds),
                                                                        ('name','<=',atten_time)])
                                if duplicated_recs:
                                    continue
                                if atten_ids:
                                    _logger.info('Attendance For Employee' + str(employees.name.name)+ 'on Same time Exist')
                                    atten_ids.write({'name':atten_time,
                                                     'employee_id':employees.name.id,
                                                     'date':lattendance.timestamp.date(),
                                                     'attendance_status': action,
                                                     'day_name': lattendance.timestamp.strftime('%A'),
                                                     'conflict_status': 'no_conflict'})
                                else:
                                    atten_id = hr_attendance.create({'name':atten_time,
                                                                     'employee_id':employees.name.id,
                                                                     'date':lattendance.timestamp.date(),
                                                                     'attendance_status': action,
                                                                     'day_name': lattendance.timestamp.strftime('%A'),
                                                                     'conflict_status': 'no_conflict'})
                                    _logger.info('Creating Draft Attendance Record: ' + str(atten_id) + 'For '+ str(employees.name.name))                                
                        except Exception as e:
                            _logger.error('Exception' + str(e))
                    else:
                        _logger.warn('Skip attendance because its before the threshold ' + str(curr_date))
            else:
                _logger.warn('No attendance Data to Fetch')
        except ZKNetworkError as e:
            if e.args[0] == "can't reach device (ping %s)" % self.ipaddress:
                _logger.warn("can't reach device (ping %s), make sure the device is powered on and connected to the network" % self.ipaddress)
            else:
                _logger.warn(e)
        except ZKErrorResponse as e:
            if e.args[0] == 'Unauthenticated':
                _logger.warn("Unable to connect (Authentication Failure), Kindly supply correct password for the device.")
            else:
                _logger.warn(e)
        except timeout:
            _logger.warn("Connection timed out, make sure the device is turned on and not blocked by the Firewall")
        except Exception as e:
            _logger.warn(e)
        finally:
            if conn:
                conn.disconnect()

            # Auto-process after fetch (can be controlled by config)
            auto_process = self.env['ir.config_parameter'].sudo().get_param('hr_attendance_zktecho.auto_process_after_fetch', default='True')
            if auto_process == 'True':
                hr_attendance._auto_process_attendances()
        return True

    def download_attendance_oldapi(self):
        hr_attendance =  self.env['hr.draft.attendance']
        bunch_seconds = self.env['ir.config_parameter'].sudo().get_param('hr_attendance_zktecho.duplicate_punches_seconds')
        
        _logger.info('Fetching attendance')
        if self.fetch_days >= 0:
            now_datetime = datetime.datetime.strptime(datetime.datetime.now().strftime('%Y-%m-%d'), '%Y-%m-%d')
            prev_datetime = now_datetime - datetime.timedelta(days=self.fetch_days)
            curr_date = prev_datetime.date() 
        else:
            curr_date = datetime.datetime.strptime('1950-01-01','%Y-%m-%d').date()
        
        conn = None
        password = self.password or 0
        force_udp = False
        if self.protocol == 'udp':
            force_udp = True
        zk = ZK(self.ipaddress, port=self.portnumber, timeout=self.time_out, password=password, force_udp=force_udp, ommit_ping=self.ommit_ping)
        
        try:
            conn = zk.connect()
            conn.disable_device()
            attendance = conn.get_attendance()
            conn.enable_device()
            if (attendance):
                if self.fetch_days > 0:
                    now_datetime = conn.get_time()
                    prev_datetime = now_datetime - datetime.timedelta(days=self.fetch_days)
                    curr_date = prev_datetime.date()
                
                for lattendance in attendance:
                    if curr_date <= lattendance.timestamp.date():
                        
                        local_timezone = timezone(self.time_zone)
                        local_date = local_timezone.localize(lattendance.timestamp).astimezone(timezone('UTC'))
                        atten_time = datetime.datetime.strftime(local_date, DEFAULT_SERVER_DATETIME_FORMAT)
                        att_id = lattendance.user_id or ''
                        employees = self.env['employee.attendance.devices'].search([('attendance_id', '=', att_id), ('device_id', '=', self.id)])
                        try:
                            punch_flag = lattendance.punch
                            if self.api_type == 'legacy':
                                punch_flag = lattendance.status
                            
                            if self.action == 'both':
                                if str(punch_flag) in list(self.sign_in):
                                    action = 'sign_in'
                                elif str(punch_flag) in list(self.sign_out):
                                     action = 'sign_out'
                                else:
                                    action = 'sign_none'
                            else:
                                action = self.action
                            if action != False:
                                if not employees.name.id:
                                    _logger.info('No Employee record found to be associated with User ID: ' + str(att_id)+ ' on Finger Print Mahcine')
                                    continue
                                atten_ids = hr_attendance.search([('employee_id','=',employees.name.id), ('name','=',atten_time)])
                                atten_time = now_datetime = datetime.datetime.strptime(atten_time, DEFAULT_SERVER_DATETIME_FORMAT)
                                
                                time_with_seconds = atten_time - datetime.timedelta(seconds=float(bunch_seconds))
                                duplicated_recs = hr_attendance.search([('employee_id','=',employees.name.id),
                                                                        ('name','>',time_with_seconds),
                                                                        ('name','<=',atten_time)])
                                if duplicated_recs:
                                    continue
                                if atten_ids:
                                    _logger.info('Attendance For Employee' + str(employees.name.name)+ 'on Same time Exist')
                                    atten_ids.write({'name':atten_time,
                                                     'employee_id':employees.name.id,
                                                     'date':lattendance.timestamp.date(),
                                                     'attendance_status': action,
                                                     'day_name': lattendance.timestamp.strftime('%A'),
                                                     'conflict_status': 'no_conflict'})
                                else:
                                    atten_id = hr_attendance.create({'name':atten_time,
                                                                     'employee_id':employees.name.id,
                                                                     'date':lattendance.timestamp.date(),
                                                                     'attendance_status': action,
                                                                     'day_name': lattendance.timestamp.strftime('%A'),
                                                                     'conflict_status': 'no_conflict'})
                                    _logger.info('Creating Draft Attendance Record: ' + str(atten_id) + 'For '+ str(employees.name.name))                                
                        except Exception as e:
                            _logger.error('Exception' + str(e))
                    else:
                        _logger.warn('Skip attendance because its before the threshold ' + str(curr_date))
            else:
                _logger.warn('No attendance Data to Fetch')
        except ZKNetworkError as e:
            print(e.args[0])
            if e.args[0] == "can't reach device (ping %s)" % self.ipaddress:
                raise UserError("can't reach device (ping %s), make sure the device is powered on and connected to the network" % self.ipaddress)
            else:
                raise UserError(e)
        except ZKErrorResponse as e:
            if e.args[0] == 'Unauthenticated':
                raise UserError("Unable to connect (Authentication Failure), Kindly supply correct password for the device.")
            else:
                raise UserError(e)
        except timeout:
            raise UserError("Connection timed out, make sure the device is turned on and not blocked by the Firewall")
        except Exception as e:
            raise UserError(e)
        finally:
            if conn:
                conn.disconnect()

            # Auto-process after fetch (can be controlled by config)
            auto_process = self.env['ir.config_parameter'].sudo().get_param('hr_attendance_zktecho.auto_process_after_fetch', default='True')
            if auto_process == 'True':
                hr_attendance._auto_process_attendances()
        return True

    name = fields.Char(string='Device', required=True)
    ipaddress = fields.Char(string='IP Address', required=True)
    portnumber = fields.Integer(string='Port', required=True)
    fetch_days = fields.Integer('Attendance Fetching Limit (days)', default=-1)
    action = fields.Selection(selection=[('sign_in','Sign In'),('sign_out','Sign Out'),('both','All')], string='Action', default='sign_in', required=True)
    time_zone = fields.Selection('_tz_get', string='Timezone', required=True, default=lambda self: self.env.user.tz or 'UTC')
    password = fields.Char('Device Password')
    protocol = fields.Selection(selection=[('tcp', 'TCP'), ('udp', 'UDP')], string='Connection Protocol', required=True, default='tcp')
    ommit_ping = fields.Boolean(string='Ommit Ping', default=False)
    api_type = fields.Selection(selection=[('legacy', 'Legacy API'), ('new', 'New API')], string='API Type', default='new')
    sign_in = fields.Char('Sign In Parameters', required=True, default='0,2,4')
    sign_out = fields.Char('Sign Out Parameters', required=True, default='1,3,5')
    time_out = fields.Integer('Connection Time Out', default=60)
    
    @api.model
    def _tz_get(self):
        return [(x, x) for x in all_timezones]
    
    @api.constrains('ipaddress', 'portnumber')
    def _check_unique_constraint(self):
        self.ensure_one()
        record = self.search([('ipaddress', '=', self.ipaddress), ('portnumber', '=', self.portnumber)])
        if len(record) > 1:
            raise ValidationError('Device already exists with IP ('+str(self.ipaddress)+') and port ('+str(self.portnumber)+')!')

    @api.returns('self', lambda value: value.id)
    def copy(self, default=None):
        default = dict(default or {})
        default['name'] = _("%s (copy)") % (self.name or '')
        default['ipaddress'] = _("%s (copy)") % (self.ipaddress or '')
        default['portnumber'] = self.portnumber
        return super(BiomtericDeviceInfo, self).copy(default)
    