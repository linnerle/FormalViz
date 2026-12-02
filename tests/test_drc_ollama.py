import io
import json
import os
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch, MagicMock
from urllib.error import HTTPError, URLError

from DRC.Ollama import (
    OllamaGenerationError, _request, generate_drc_candidate, get_ollama_status,
)
from DRC.SQLite3 import SQLite3


def candidate(query, **fields):
    return {'done': True, 'message': {'content': json.dumps({'query': query})}, **fields}


class OllamaDRCTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = str(Path(directory.name) / 'model.db')
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                CREATE TABLE actors(name TEXT);
                INSERT INTO actors VALUES ('DO_NOT_SEND_THIS_ROW');
                CREATE TABLE numbers(n INTEGER);
            """)
        self.environment = patch.dict(os.environ, {'OLLAMA_MODEL': 'test-local:small'})
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def test_valid_candidate_uses_schema_only_and_never_executes(self):
        statements = []
        original_open = SQLite3.open

        def trace_open(db, path):
            original_open(db, path)
            db.conn.set_trace_callback(statements.append)

        with patch('DRC.Ollama._request', side_effect=[
            {'capabilities': ['completion']}, candidate('{A | actors(A)}'),
        ]) as request, patch.object(SQLite3, 'open', trace_open):
            self.assertEqual(generate_drc_candidate('Find actors.', self.path), '{A | actors(A)}')
        self.assertEqual(statements, [])
        payload = request.call_args_list[1].args[1]
        supplied = json.loads(payload['messages'][1]['content'])
        self.assertEqual(supplied, {
            'request': 'Find actors.',
            'schema': [
                {'relation': 'actors', 'columns': [{'name': 'NAME', 'type': 'VARCHAR'}]},
                {'relation': 'numbers', 'columns': [{'name': 'N', 'type': 'INTEGER'}]},
            ],
        })
        self.assertNotIn('DO_NOT_SEND_THIS_ROW', json.dumps(payload))

    def test_syntax_and_safety_errors_are_repaired_with_backend_feedback(self):
        with patch('DRC.Ollama._request', side_effect=[
            {}, candidate('SELECT * FROM actors'),
            candidate('{A | not actors(A)}'), candidate('{A | actors(A)}'),
        ]) as request:
            query = generate_drc_candidate('Find actors.', self.path)
        self.assertEqual(query, '{A | actors(A)}')
        self.assertEqual(request.call_count, 4)
        feedback = request.call_args.args[1]['messages']
        self.assertIn('Syntax error', feedback[3]['content'])
        self.assertIn('Safety error', feedback[5]['content'])

    def test_accidental_question_whitespace_produces_the_same_model_request(self):
        question = 'Find actors who act only in movies directed by Kurosawa'
        variations = [
            question,
            'Find actors who act only in movies directed\nby Kurosawa',
            '\n Find  actors\twho act only in movies directed\r\n\r\nby   Kurosawa \t',
            'Find actors who act only in movies directed\u00a0by\u2003Kurosawa',
        ]
        generated = "{A |\n actors(A) and A <> 'Two  Spaces'\n}"
        payloads = []
        for variation in variations:
            with self.subTest(question=variation), patch('DRC.Ollama._request', side_effect=[
                {}, candidate(generated),
            ]) as request:
                self.assertEqual(generate_drc_candidate(variation, self.path), generated)
                self.assertEqual(request.call_count, 2)
                payloads.append(request.call_args.args[1])
        for payload in payloads:
            self.assertEqual(json.loads(payload['messages'][1]['content'])['request'], question)
            self.assertEqual(payload, payloads[0])

    def test_whitespace_only_question_is_rejected_without_calling_ollama(self):
        with patch('DRC.Ollama._request') as request:
            with self.assertRaisesRegex(ValueError, 'enter a natural-language question'):
                generate_drc_candidate('\r\n \t\u00a0\u2003', self.path)
        request.assert_not_called()

    def test_invalid_schema_arity_and_types_exhaust_attempts(self):
        with patch('DRC.Ollama._request', side_effect=[
            {}, candidate('{A | missing(A)}'), candidate('{A | actors(A,A)}'),
            candidate('{A | actors(A) and A = 3}'),
        ]) as request:
            with self.assertRaisesRegex(OllamaGenerationError, 'after 3 attempts.*Type mismatch'):
                generate_drc_candidate('Find actors.', self.path)
        feedback = request.call_args.args[1]['messages']
        self.assertIn('does not exist', feedback[3]['content'])
        self.assertIn('Arity mismatch', feedback[5]['content'])

    def test_malformed_and_truncated_candidates_are_not_accepted(self):
        with patch('DRC.Ollama._request', side_effect=[
            {}, {'done': True, 'message': {'content': 'not JSON'}},
            candidate('{A | actors(A)}', done_reason='length'), candidate('{A | actors(A)}'),
        ]) as request:
            self.assertEqual(generate_drc_candidate('Find actors.', self.path), '{A | actors(A)}')
        self.assertIn('incomplete', request.call_args.args[1]['messages'][5]['content'])
        with patch('DRC.Ollama._request', side_effect=[{}, {'done': True}]):
            with self.assertRaisesRegex(OllamaGenerationError, 'no candidate message'):
                generate_drc_candidate('Find actors.', self.path)

    def test_cloud_and_non_text_models_are_unavailable(self):
        for metadata in ({'remote_host': 'https://ollama.com'},
                         {'remote_model': 'remote'}, {'capabilities': ['embedding']}):
            with self.subTest(metadata=metadata), patch('DRC.Ollama._request', return_value=metadata):
                self.assertFalse(get_ollama_status()['available'])
                with self.assertRaises(OllamaGenerationError):
                    generate_drc_candidate('Find actors.', self.path)
        with patch.dict(os.environ, {'OLLAMA_MODEL': 'model:cloud'}), \
                patch('DRC.Ollama._request') as request:
            self.assertFalse(get_ollama_status()['available'])
        request.assert_not_called()

    def test_availability_check_is_fast_and_can_recover(self):
        with patch('DRC.Ollama._request', side_effect=OllamaGenerationError('Service is offline')) as request:
            status = get_ollama_status()
        self.assertFalse(status['available'])
        self.assertIn('offline', status['message'])
        self.assertEqual(request.call_args.kwargs['timeout'], 2)
        with patch('DRC.Ollama._request', return_value={'capabilities': ['completion']}):
            self.assertTrue(get_ollama_status()['available'])

    def test_transport_failures_are_explicit(self):
        failures = [
            (URLError('connection refused'), 'Cannot reach local Ollama'),
            (TimeoutError(), 'timed out'),
            (HTTPError('http://127.0.0.1:11434', 404, 'Not Found', {}, io.BytesIO()), 'ollama pull'),
            (HTTPError('http://127.0.0.1:11434', 500, 'Server Error', {}, io.BytesIO()), 'HTTP 500'),
        ]
        for error, message in failures:
            with self.subTest(error=error), patch('DRC.Ollama.build_opener') as opener:
                opener.return_value.open.side_effect = error
                with self.assertRaisesRegex(OllamaGenerationError, message):
                    _request('/api/show', {'model': 'test'})
        with patch('DRC.Ollama.build_opener') as opener:
            response = MagicMock()
            response.read.return_value = b'not JSON'
            opener.return_value.open.return_value.__enter__.return_value = response
            with self.assertRaisesRegex(OllamaGenerationError, 'invalid JSON'):
                _request('/api/chat', {})


if __name__ == '__main__':
    unittest.main()
