import copy
import json
from pathlib import Path
import tempfile
import subprocess
import sys
import unittest
from demo import build, calculate, render_report, validate

DATA = json.loads((Path(__file__).parent / 'data/synthetic.json').read_text(encoding='utf-8'))


class DemoTests(unittest.TestCase):
    def test_known_arithmetic(self):
        r = calculate(DATA['cases'][0])
        self.assertEqual(r['average_balance'], '100000000')
        self.assertEqual(r['proxy_rate'], '0.02')
        self.assertEqual(r['estimated_interest'], 2000000)
        self.assertEqual(r['difference'], 300000)

    def test_zero_difference_is_not_approval(self):
        r = calculate(DATA['cases'][1])
        self.assertEqual(r['difference'], 0)
        self.assertEqual(r['review_status'], '会計士による確認前')

    def test_missing_is_not_zero(self):
        for key in ('prior_balance', 'current_balance', 'prior_interest'):
            c = dict(DATA['cases'][0], **{key: None})
            self.assertIsNone(calculate(c)['estimated_interest'])
        c = dict(DATA['cases'][0], current_interest=None)
        self.assertEqual(calculate(c)['calculation_status'], '比較不能')
        self.assertEqual(calculate(c)['estimated_interest'], 2000000)

    def test_zero_denominator(self):
        self.assertIsNone(calculate(DATA['cases'][3])['estimated_interest'])

    def test_round_once_half_up(self):
        c = dict(DATA['cases'][0], prior_balance=2, current_balance=3, prior_interest=2, current_interest=3)
        self.assertEqual(calculate(c)['estimated_interest'], 3)

    def test_input_rejections(self):
        for bad in (True, -1, 1.5, '100', float('nan'), float('inf'), 10**15 + 1):
            data = copy.deepcopy(DATA)
            data['cases'][0]['prior_balance'] = bad
            with self.assertRaises(ValueError):
                validate(data)
        data = copy.deepcopy(DATA)
        data['synthetic'] = False
        with self.assertRaises(ValueError): validate(data)

    def test_large_valid_values(self):
        c = dict(DATA['cases'][0], prior_balance=1, current_balance=10**15, prior_interest=10**15, current_interest=0)
        validate({'synthetic': True, 'cases': [c]})
        self.assertEqual(calculate(c)['estimated_interest'], 500000000000000500000000000000)

    def test_csv_formula_id(self):
        with tempfile.TemporaryDirectory() as d:
            source = Path(d) / 'input.json'
            data = copy.deepcopy(DATA)
            data['cases'][0]['id'] = '=1+1'
            source.write_text(json.dumps(data), encoding='utf-8')
            out = Path(d) / 'out'
            build(source, out)
            self.assertIn("'=1+1", (out / 'results.csv').read_text(encoding='utf-8-sig'))
        data = copy.deepcopy(DATA)
        data['cases'][1]['id'] = 'A'
        with self.assertRaises(ValueError): validate(data)

    def test_escape_and_no_external_scripts(self):
        c = dict(DATA['cases'][0], title='<script>alert(1)</script>')
        page = render_report([calculate(c)], 'abc')
        self.assertNotIn('<script>', page)
        self.assertIn('&lt;script&gt;', page)

    def test_outputs_repeat_identically(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            source = Path(__file__).parent / 'data/synthetic.json'
            build(source, out)
            first = {p.name: p.read_bytes() for p in out.iterdir()}
            build(source, out)
            self.assertEqual(first, {p.name: p.read_bytes() for p in out.iterdir()})

    def test_expected_output(self):
        expected = json.loads((Path(__file__).parent / 'data/expected.json').read_text(encoding='utf-8'))
        actual = [{key: calculate(c)[key] for key in ('id', 'estimated_interest', 'difference')} for c in DATA['cases']]
        self.assertEqual(actual, expected)


class DuplicateJsonTests(unittest.TestCase):
    def build_text(self, text):
        with tempfile.TemporaryDirectory(prefix='synthetic-audit-json-') as temp:
            source = Path(temp) / 'input.json'
            source.write_text(text, encoding='utf-8')
            return build(source, Path(temp) / 'out')

    def text_with_duplicate_amount(self, second_value):
        text = json.dumps(DATA)
        marker = '"prior_balance": ' + str(DATA['cases'][0]['prior_balance'])
        self.assertIn(marker, text)
        return text.replace(marker, marker + ', "prior_balance": ' + str(second_value), 1)

    def test_duplicate_amount_does_not_silently_select_a_value(self):
        for second in [DATA['cases'][0]['prior_balance'], 200000000]:
            with self.subTest(second=second), self.assertRaisesRegex(ValueError, 'prior_balance.*重複'):
                self.build_text(self.text_with_duplicate_amount(second))

    def test_duplicate_synthetic_flag_or_case_array_is_rejected(self):
        for text in ['{"synthetic":false,"synthetic":true,"cases":' + json.dumps(DATA['cases']) + '}',
                     '{"synthetic":true,"cases":[],"cases":' + json.dumps(DATA['cases']) + '}']:
            with self.subTest(text=text[:45]), self.assertRaisesRegex(ValueError, '重複'):
                self.build_text(text)

    def test_escaped_duplicate_field_name_is_rejected(self):
        text = self.text_with_duplicate_amount(200000000)
        text = text.replace('"prior_balance": 200000000', '"prior\\u005fbalance": 200000000', 1)
        with self.assertRaisesRegex(ValueError, 'prior_balance.*重複'):
            self.build_text(text)

    def test_duplicate_nested_metadata_is_rejected(self):
        text = json.dumps(DATA).replace('"synthetic": true', '"synthetic": true, "metadata": {"説明":"架空", "説明":"別の架空"}', 1)
        with self.assertRaisesRegex(ValueError, '説明.*重複'):
            self.build_text(text)

    def test_duplicate_cli_preserves_existing_reports_and_creates_no_output(self):
        with tempfile.TemporaryDirectory(prefix='synthetic-audit-cli-') as temp:
            source = Path(temp) / 'input.json'
            source.write_text(self.text_with_duplicate_amount(200000000), encoding='utf-8')
            out = Path(temp) / 'existing'
            out.mkdir()
            before = {name: ('synthetic previous ' + name).encode() for name in ['index.html', 'results.json', 'results.csv']}
            for name, data in before.items():
                (out / name).write_bytes(data)
            for destination in [out, Path(temp) / 'new']:
                result = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(Path(__file__).parent / 'demo.py'), '--input', str(source), '--out', str(destination)], capture_output=True, text=True, encoding='utf-8')
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, '')
                self.assertIn('prior_balance', result.stderr)
                self.assertIn('重複', result.stderr)
                self.assertNotIn('Traceback', result.stderr)
            self.assertEqual({name: (out / name).read_bytes() for name in before}, before)
            self.assertFalse((Path(temp) / 'new').exists())

    def test_shared_field_names_in_separate_cases_and_bom_remain_valid(self):
        results = self.build_text('\ufeff' + json.dumps(DATA, ensure_ascii=False))
        self.assertEqual(len(results), 4)
        self.assertEqual(results[0]['estimated_interest'], 2000000)
        self.assertEqual(results[0]['difference'], 300000)


if __name__ == '__main__':
    unittest.main()
