"""Validation and cache checks; no external CLI mocks."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from ccc_server import blocked_reading as reading


class BlockedReadingTests(unittest.TestCase):
    def test_rejects_invalid_generated_shape(self):
        for data in ([], {}, {'question': 'Hi'}, {'question': 4}):
            with self.assertRaises(ValueError):
                reading.validate(data)

    def test_exact_source_cache_works_without_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            source = 'Waiting on another task.'
            value = dict(question='Work is waiting', proposal='Finish the other task.',
                         consequence='No choice is requested.', context='A dependency is unfinished.', alternatives=[])
            key = hashlib.sha256((reading._PROMPT + source).encode()).hexdigest()
            Path(directory, key + '.json').write_text(json.dumps(value))
            result = reading.explain(source, claude_bin=None, cache_dir=directory, scratch_dir=directory)
            self.assertTrue(result['cached'])
            self.assertEqual(value, result['reading'])
            changed = reading.explain(source + ' Changed.', claude_bin=None, cache_dir=directory, scratch_dir=directory)
            self.assertFalse(changed['ok'])

    def test_brief_cache_uses_question_and_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            args = dict(text='Proceed?', ticket_context='Earlier answer', claude_bin=None,
                        cache_dir=directory, scratch_dir=directory, cached_only=True)
            self.assertEqual(reading.explain(**args), {'ok': True, 'cached': False})
            evidence = json.dumps(dict(blocked_message=args['text'], ticket_excerpts=args['ticket_context']))
            key = hashlib.sha256((reading._BRIEF_PROMPT + evidence).encode()).hexdigest()
            value = dict.fromkeys(reading._BRIEF_FIELDS, 'Unknown')
            Path(directory, key + '.json').write_text(json.dumps(value))
            self.assertEqual(reading.explain(**args)['reading'], value)
            for changed in ({'text': 'Changed?'}, {'ticket_context': 'New answer'}):
                self.assertFalse(reading.explain(**{**args, **changed})['cached'])
            with self.assertRaises(ValueError):
                reading.validate({'story': 'Only a story'}, brief=True)

    def test_invalid_input_never_starts_cli(self):
        for source in (None, [], '', 'x' * 16001):
            result = reading.explain(source, claude_bin=None, cache_dir='', scratch_dir='')
            self.assertFalse(result['ok'])


if __name__ == '__main__':
    unittest.main()
