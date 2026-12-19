import os
from unittest.mock import patch

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

from .. import deep_agent
from ..models import consultant as consultant_module


ANSWER_QUESTION = 'odoo.addons.purchase_consultant.models.consultant.answer_question'


def environment(**values):
    """Isolated environment that keeps the source location of the running setup."""
    return {'ODOO_SOURCE_ROOT': os.environ.get('ODOO_SOURCE_ROOT', ''), **values}


class FakeModel(FakeMessagesListChatModel):
    """Replays scripted messages (cycling through them) and records tool results."""

    observed: list = []

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, *args, **kwargs):
        self.observed.extend(message for message in messages if isinstance(message, ToolMessage))
        return super()._generate(messages, *args, **kwargs)


@tagged('post_install', '-at_install')
class TestPurchaseConsultant(TransactionCase):
    def test_source_tools_are_read_only_and_limited(self):
        calls = [
            {'name': 'read_file', 'args': {'file_path': '/purchase/__manifest__.py'}, 'id': 'read', 'type': 'tool_call'},
            {'name': 'read_file', 'args': {'file_path': '/account/__manifest__.py'}, 'id': 'account', 'type': 'tool_call'},
            {'name': 'grep', 'args': {'pattern': 'po_double_validation', 'path': '/purchase/models'}, 'id': 'grep', 'type': 'tool_call'},
            {'name': 'read_file', 'args': {'file_path': '/sale/__manifest__.py'}, 'id': 'outside', 'type': 'tool_call'},
            {'name': 'write_file', 'args': {'file_path': '/purchase/no-write-test.txt', 'content': 'test'}, 'id': 'write', 'type': 'tool_call'},
        ]
        model = FakeModel(observed=[], responses=[
            AIMessage(content='', tool_calls=calls),
            AIMessage(content='Respuesta de prueba'),
        ])
        with patch.dict(os.environ, environment(OPENAI_API_KEY='test-key', LANGSMITH_TRACING='false'), clear=True), patch.object(  # gitleaks:allow (fake test key)
            deep_agent, 'ChatOpenAI', return_value=model
        ):
            self.assertEqual(deep_agent.answer_question('Consulta'), 'Respuesta de prueba')

        results = {message.tool_call_id: message.content for message in model.observed}
        self.assertIn('Purchase', results['read'])
        self.assertIn('Accounting', results['account'])
        self.assertIn('res_config_settings.py', results['grep'])
        self.assertIn('permission denied', results['outside'].lower())
        self.assertIn('permission denied', results['write'].lower())

    def test_agent_stops_at_recursion_limit(self):
        call = {'name': 'read_file', 'args': {'file_path': '/purchase/__manifest__.py'}, 'id': 'loop', 'type': 'tool_call'}
        # A single scripted message that always asks for another tool call never ends on its own.
        model = FakeModel(observed=[], responses=[AIMessage(content='', tool_calls=[call])])
        with patch.dict(os.environ, environment(OPENAI_API_KEY='test-key'), clear=True), patch.object(
            deep_agent, 'ChatOpenAI', return_value=model
        ), patch.object(deep_agent, 'RECURSION_LIMIT', 10):
            with self.assertRaisesRegex(UserError, 'demasiados pasos'):
                deep_agent.answer_question('Consulta')

    def test_model_comes_from_environment(self):
        with patch.object(deep_agent, 'ChatOpenAI') as chat, patch.object(
            deep_agent, 'create_deep_agent'
        ) as create_agent:
            create_agent.return_value.invoke.return_value = {
                'messages': [AIMessage(content='Respuesta de prueba')],
            }
            cases = (
                ({}, 'gpt-4o-mini'),
                ({'PURCHASE_CONSULTANT_MODEL': 'gpt-4.1-mini'}, 'gpt-4.1-mini'),
            )
            for extra, expected in cases:
                with self.subTest(model=expected), patch.dict(
                    os.environ, environment(OPENAI_API_KEY='test-key', **extra), clear=True
                ):
                    deep_agent.answer_question('Consulta')
                    self.assertEqual(chat.call_args.kwargs['model'], expected)
                    self.assertEqual(
                        create_agent.return_value.invoke.call_args.kwargs['config'],
                        {'recursion_limit': deep_agent.RECURSION_LIMIT},
                    )

    def test_question_and_answer(self):
        consultant = self.env['purchase.consultant'].create({'question': 'Como aprobar una compra?'})
        with patch(
            ANSWER_QUESTION,
            return_value='## Respuesta\n\n**Importante**, *revisar* `estado`.\n\n[Guia](https://odoo.com)\n\n- Primero\n- Segundo',
        ) as answer_question:
            consultant.action_ask()

        answer_question.assert_called_once_with('Como aprobar una compra?')
        self.assertIn('<h2>Respuesta</h2>', consultant.answer)
        self.assertIn('<strong>Importante</strong>', consultant.answer)
        self.assertIn('<em>revisar</em>', consultant.answer)
        self.assertIn('<code>estado</code>', consultant.answer)
        self.assertIn('<a href="https://odoo.com">Guia</a>', consultant.answer)
        self.assertIn('<li>Primero</li>', consultant.answer)

    def test_question_length_is_limited(self):
        maximum = consultant_module.MAX_QUESTION_LENGTH
        Consultant = self.env['purchase.consultant']
        with patch(ANSWER_QUESTION, return_value='ok') as answer_question:
            Consultant.create({'question': 'x' * maximum}).action_ask()
            answer_question.assert_called_once()

            with self.assertRaisesRegex(UserError, str(maximum)):
                Consultant.create({'question': 'x' * (maximum + 1)}).action_ask()
            answer_question.assert_called_once()

    def test_questions_per_minute_are_limited(self):
        maximum = consultant_module.MAX_QUESTIONS_PER_MINUTE
        Consultant = self.env['purchase.consultant']
        with patch(ANSWER_QUESTION, return_value='ok') as answer_question:
            for index in range(maximum):
                Consultant.create({'question': f'Consulta {index}'}).action_ask()
            self.assertEqual(answer_question.call_count, maximum)

            with self.assertRaisesRegex(UserError, 'límite'):
                Consultant.create({'question': 'Una más'}).action_ask()
            self.assertEqual(answer_question.call_count, maximum)

    def test_markdown_to_html_supports_common_formatting(self):
        consultant = self.env['purchase.consultant']
        html = consultant._markdown_to_html(
            '# Titulo\n\n```python\nprint("ok")\n```\n\n1. Uno\n2. Dos'
        )

        self.assertIn('<h1>Titulo</h1>', html)
        self.assertIn('<pre><code', html)
        self.assertIn('print(', html)
        self.assertIn('</code></pre>', html)
        self.assertIn('<ol>', html)
        self.assertIn('<li>Dos</li>', html)

    def test_tracing_requires_complete_configuration(self):
        variables = environment(
            OPENAI_API_KEY='test-openai-key',
            LANGSMITH_TRACING='true',
            LANGSMITH_API_KEY='test-langsmith-key',
            LANGSMITH_AGENT_ID='purchase-consultant',
            LANGSMITH_AGENT_ENVIRONMENT='local',
        )
        with patch.object(deep_agent, 'ChatOpenAI') as model, patch.object(
            deep_agent, 'create_deep_agent'
        ) as create_agent:
            create_agent.return_value.invoke.return_value = {
                'messages': [AIMessage(content='Respuesta de prueba')],
            }
            for missing in ('LANGSMITH_API_KEY', 'LANGSMITH_AGENT_ID', 'LANGSMITH_AGENT_ENVIRONMENT'):
                with self.subTest(missing=missing), patch.dict(
                    os.environ, {**variables, missing: ''}, clear=True
                ):
                    with self.assertRaisesRegex(UserError, missing):
                        deep_agent.answer_question('Consulta')
            model.assert_not_called()
            create_agent.assert_not_called()

    def test_answer_with_optional_tracing(self):
        variables = environment(
            OPENAI_API_KEY='test-openai-key',
            LANGSMITH_API_KEY='test-langsmith-key',
            LANGSMITH_AGENT_ID='purchase-consultant',
            LANGSMITH_AGENT_ENVIRONMENT='local',
        )
        with patch.object(deep_agent, 'ChatOpenAI'), patch.object(
            deep_agent, 'create_deep_agent'
        ) as create_agent:
            create_agent.return_value.invoke.return_value = {
                'messages': [AIMessage(content='Respuesta de prueba')],
            }
            settings = (
                environment(OPENAI_API_KEY='test-openai-key', LANGSMITH_TRACING='false'),
                {**variables, 'LANGSMITH_TRACING': 'true'},
            )
            for env in settings:
                with self.subTest(enabled=env['LANGSMITH_TRACING']), patch.dict(
                    os.environ, env, clear=True
                ):
                    self.assertEqual(deep_agent.answer_question('Consulta'), 'Respuesta de prueba')
