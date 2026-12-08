# -*- coding: utf-8 -*-

{
    'name': 'Affinity RLCC Extension',
    'author': 'Affinity Business Suite',
    'website': 'https://affinitysuite.net',
    'support': 'info@affinitysuite.net',
    'category': 'Misc',
    'summary': 'Affinity RLCC Extension Module',
    'description': '''Affinity RLCC Extension Module''',
    'version': '18.0',
    'depends': ['affinity_purchase_request', 'hr', 'sale'],
    'data': [
        'views/hr_employee_views.xml',
        'views/product_template_views.xml',
        'views/purchase_request_views.xml',
        'views/res_partner_views.xml',
    ],
    'assets': {},
    'images': [],
    'price': 4000000,
    'currency': 'EUR',
    'license': 'OPL-1',
    'application': False,
    'auto_install': False,
    'installable': True,
}
