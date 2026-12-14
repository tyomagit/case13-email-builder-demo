import json
import tempfile
import unittest
from pathlib import Path

import app

MARKETER = {'login': 'marketer', 'role': 'marketer'}
FIXTURE = Path(app.ROOT) / 'data/sample/clients.csv'
HEADER = 'client_id,email,segment,consent_flag\n'


class ImportProtocolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = app.Store(Path(self.tmp.name) / 'import.sqlite')
        self.store.seed()

    def tearDown(self):
        self.tmp.cleanup()

    def csv(self, content):
        return self.store.import_clients(MARKETER, 'csv', content)

    def client(self, client_id):
        return next(c for c in self.store.state()['clients'] if c['client_id'] == client_id)

    def test_missing_required_headers_reject_whole_file(self):
        with self.assertRaises(app.Problem) as ctx:
            self.csv('client_id,email\nX1,x@example.test\n')
        self.assertEqual(ctx.exception.status, 400)
        self.assertIn('segment', str(ctx.exception))
        self.assertIn('consent_flag', str(ctx.exception))
        self.assertFalse(any(c['client_id'] == 'X1' for c in self.store.state()['clients']))

    def test_wrong_header_names_are_reported_as_missing(self):
        with self.assertRaises(app.Problem) as ctx:
            self.csv('id,mail,seg,consent\nX2,x@example.test,demo,true\n')
        self.assertIn('нет обязательных колонок', str(ctx.exception))

    def test_duplicate_header_is_rejected(self):
        with self.assertRaises(app.Problem) as ctx:
            self.csv('client_id,email,email,segment,consent_flag\nX3,x@example.test,y@example.test,demo,true\n')
        self.assertIn('повторяющиеся заголовки', str(ctx.exception))

    def test_empty_file_is_rejected(self):
        with self.assertRaises(app.Problem) as ctx:
            self.csv('')
        self.assertIn('файл пуст', str(ctx.exception))

    def test_extra_columns_are_allowed_and_ignored(self):
        result = self.csv('client_id,email,segment,consent_flag,заметка\nX4,x@example.test,demo,true,комментарий\n')
        self.assertEqual(result['created'], 1)
        self.assertEqual(self.client('X4')['segment'], 'demo')

    def test_row_with_too_many_values_is_rejected(self):
        with self.assertRaises(app.Problem) as ctx:
            self.csv(HEADER + 'X5,x@example.test,demo,true,лишнее\n')
        self.assertIn('колонок больше', str(ctx.exception))

    def test_bom_and_blank_lines_are_tolerated(self):
        content = '\ufeff' + HEADER + '\nX6,x@example.test,demo,true\n\n'
        self.assertEqual(self.csv(content)['created'], 1)
        self.assertEqual(self.client('X6')['consent_flag'], 1)

    def test_counters_for_new_updated_unchanged(self):
        result = self.csv(HEADER + 'N1,n1@example.test,demo,true\nN2,n2@example.test,demo,false\n')
        self.assertEqual((result['created'], result['updated'], result['unchanged']), (2, 0, 0))
        self.assertEqual(result['accepted'], 2)
        second = self.csv(HEADER + 'N1,n1@example.test,demo,true\nN2,changed@example.test,demo,false\n')
        self.assertEqual((second['created'], second['updated'], second['unchanged']), (0, 1, 1))
        self.assertEqual(second['accepted'], 2)

    def test_accepted_is_sum_of_counters(self):
        result = self.csv(HEADER + 'S1,s1@example.test,demo,true\nS1,s1@example.test,demo,true\nBAD,not-email,demo,true\n')
        self.assertEqual(result['accepted'], result['created'] + result['updated'] + result['unchanged'])
        self.assertEqual(result['accepted'], 0)
        self.assertEqual(len(result['errors']), 3)

    def test_unchanged_row_does_not_touch_updated_at(self):
        self.client('C001')
        before = self.client('C001')['updated_at']
        result = self.csv(FIXTURE.read_text(encoding='utf-8-sig'))
        self.assertEqual((result['created'], result['updated'], result['unchanged']), (0, 0, 101))
        self.assertEqual(self.client('C001')['updated_at'], before)

    def test_seed_fixture_reimport_is_idempotent(self):
        self.csv(FIXTURE.read_text(encoding='utf-8-sig'))
        self.csv(FIXTURE.read_text(encoding='utf-8-sig'))
        state = self.store.state()
        self.assertEqual(len(state['clients']), 101)
        self.assertEqual(sum(c['consent_flag'] for c in state['clients']), 100)

    def test_json_import_returns_same_counters(self):
        rows = [dict(client_id='J1', email='j1@example.test', segment='demo', consent_flag=True)]
        first = self.store.import_clients(MARKETER, 'json', json.dumps(rows))
        second = self.store.import_clients(MARKETER, 'json', json.dumps(rows))
        self.assertEqual((first['created'], second['unchanged']), (1, 1))

    def test_import_audit_details_contain_counters(self):
        self.csv(HEADER + 'A1,a1@example.test,demo,true\n')
        details = json.loads(self.store.state()['audit_log'][-1]['details'])
        self.assertEqual(set(details), {'accepted', 'created', 'updated', 'unchanged', 'errors'})


if __name__ == '__main__':
    unittest.main()
