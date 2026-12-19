{
    'name': 'Consultor de Compras',
    'version': '19.0.1.0.0',
    'summary': 'AI agent that answers Purchase and Accounting questions from the Odoo source code',
    'category': 'Inventory/Purchase',
    'author': 'dalbertt',
    'depends': ['purchase'],
    'data': [
        'security/ir.model.access.csv',
        'views/consultant_views.xml',
    ],
    'license': 'LGPL-3',
}
