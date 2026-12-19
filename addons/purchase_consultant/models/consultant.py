from datetime import timedelta

from odoo import _, fields, models
from odoo.exceptions import UserError
from markdown import markdown as render_markdown

from ..deep_agent import answer_question


MAX_QUESTION_LENGTH = 2000
MAX_QUESTIONS_PER_MINUTE = 5


class PurchaseConsultant(models.TransientModel):
    _name = 'purchase.consultant'
    _description = 'Consultor de Compras'

    question = fields.Text(string='Consulta', required=True)
    answer = fields.Html(string='Respuesta', readonly=True)

    def _markdown_to_html(self, text):
        return render_markdown(text, extensions=['fenced_code'])

    def _check_rate_limit(self):
        # Each question is a transient record, so the records the user created
        # during the last minute (this one included) are the questions asked.
        since = self.env.cr.now() - timedelta(minutes=1)
        recent = self.search_count([
            ('create_uid', '=', self.env.uid),
            ('create_date', '>=', since),
        ])
        if recent > MAX_QUESTIONS_PER_MINUTE:
            raise UserError(_(
                'Has alcanzado el límite de %s consultas por minuto. Espera un momento e intenta de nuevo.',
                MAX_QUESTIONS_PER_MINUTE,
            ))

    def action_ask(self):
        self.ensure_one()
        question = (self.question or '').strip()
        if not question:
            raise UserError(_('Escribe una consulta antes de continuar.'))
        if len(question) > MAX_QUESTION_LENGTH:
            raise UserError(_(
                'La consulta tiene %(length)s caracteres; el máximo es %(maximum)s.',
                length=len(question),
                maximum=MAX_QUESTION_LENGTH,
            ))
        self._check_rate_limit()
        self.answer = self._markdown_to_html(answer_question(question))
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }
