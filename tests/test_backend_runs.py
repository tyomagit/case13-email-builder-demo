import tempfile
import unittest
from pathlib import Path

import app

MARKETER = {'login': 'marketer', 'role': 'marketer'}


class CampaignStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = app.Store(Path(self.tmp.name) / 'runs.sqlite')
        self.store.seed()

    def tearDown(self):
        self.tmp.cleanup()

    def campaign(self, segment='demo'):
        return self.store.campaign(MARKETER, 'T1', segment)['camp_id']

    def status(self, camp_id):
        return next(c for c in self.store.state()['campaigns'] if c['camp_id'] == camp_id)

    def test_new_attempt_on_draft_is_rejected(self):
        cid = self.campaign()
        with self.assertRaises(app.Problem) as ctx:
            self.store.send(MARKETER, cid, 'C001', 'draft-key')
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(self.store.state()['delivery_log'], [])

    def test_new_attempt_after_finished_is_rejected(self):
        cid = self.campaign()
        self.store.run(MARKETER, cid, 'run-1')
        with self.assertRaises(app.Problem) as ctx:
            self.store.send(MARKETER, cid, 'C001', 'late-key')
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(len(self.store.state()['delivery_log']), 100)

    def test_saved_request_id_is_replayed_after_finished(self):
        cid = self.campaign()
        self.store.run(MARKETER, cid, 'run-1')
        replay = self.store.send(MARKETER, cid, 'C001', 'run-1:C001')
        self.assertEqual(replay['request_id'], 'run-1:C001')
        self.assertEqual(replay['status'], 'sent')
        self.assertEqual(len(self.store.state()['delivery_log']), 100)

    def test_run_sets_processing_then_finished(self):
        cid = self.campaign()
        with self.store.connect() as db:
            db.execute("UPDATE campaigns SET status='draft' WHERE camp_id=?", (cid,))
        self.store.run(MARKETER, cid, 'run-1')
        campaign = self.status(cid)
        self.assertEqual(campaign['status'], 'finished')
        self.assertEqual(campaign['run_id'], 'run-1')

    def test_second_run_with_new_key_is_rejected(self):
        cid = self.campaign()
        self.store.run(MARKETER, cid, 'run-1')
        with self.assertRaises(app.Problem) as ctx:
            self.store.run(MARKETER, cid, 'run-2')
        self.assertEqual(ctx.exception.status, 409)

    def test_run_replay_returns_replayed_flag(self):
        cid = self.campaign()
        self.store.run(MARKETER, cid, 'run-1')
        self.assertTrue(self.store.run(MARKETER, cid, 'run-1')['replayed'])
        self.assertEqual(len(self.store.state()['delivery_log']), 100)

    def test_recipient_failure_is_not_campaign_failure(self):
        cid = self.campaign()
        self.store.run(MARKETER, cid, 'run-1')
        campaign = self.status(cid)
        self.assertEqual(campaign['status'], 'finished')
        self.assertEqual((campaign['sent'], campaign['failed']), (99, 1))

    def test_terminal_status_cannot_be_transitioned_back(self):
        cid = self.campaign()
        self.store.run(MARKETER, cid, 'run-1')
        with self.store.connect() as db:
            with self.assertRaises(app.Problem) as ctx:
                self.store.transition(db, cid, 'processing')
        self.assertEqual(ctx.exception.status, 409)

    def test_unknown_status_blocks_run(self):
        cid = self.campaign()
        with self.store.connect() as db:
            db.execute("UPDATE campaigns SET status='failed' WHERE camp_id=?", (cid,))
        with self.assertRaises(app.Problem) as ctx:
            self.store.run(MARKETER, cid, 'run-1')
        self.assertEqual(ctx.exception.status, 409)

    def test_replay_of_send_before_finish_still_returns_record(self):
        cid = self.campaign()
        with self.store.connect() as db:
            db.execute("UPDATE campaigns SET status='processing' WHERE camp_id=?", (cid,))
        first = self.store.send(MARKETER, cid, 'C001', 'k1')
        replay = self.store.send(MARKETER, cid, 'C001', 'k1')
        self.assertEqual(first['log_id'], replay['log_id'])
        with self.assertRaises(app.Problem) as ctx:
            self.store.send(MARKETER, cid, 'C002', 'k1')
        self.assertEqual(ctx.exception.status, 409)


if __name__ == '__main__':
    unittest.main()
