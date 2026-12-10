"""Acceptance tests for the budgeted sub-pack workstation (task r011).

Run from the repository root:

    python3 -m unittest discover -s tests -v

The HTTP test spins the real loopback server used by the walkthrough and
exercises every scenario from the task prompt, including the 512-key timing.
"""
import base64
import unittest

from lexmortise.decode import decode
from lexmortise.examples import sample
from lexmortise.faults import Rejected
from lexmortise.subpack import build_subpack
from lexmortise.walkthrough import local_workshop, run_subpack


WORKSHOP_PARAMS = dict(required=['status.secure'],
                       optional=['power.ready', 'sensor.wake', 'shortcut.lock'],
                       budget=147)


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.workshop = decode(sample('workshop'))
        self.legacy = decode(sample('legacy'))

    def test_small_chain_budget_order(self):
        plan = build_subpack(self.workshop, **WORKSHOP_PARAMS)
        report = plan.report
        self.assertEqual(report['bytes'], 147)
        self.assertEqual(report['selected'],
                         ['door.lock', 'shortcut.lock', 'status.secure'])
        self.assertEqual([s['key'] for s in report['skipped']],
                         ['power.ready', 'sensor.wake'])
        self.assertEqual(report['skipped'][0]['candidate_bytes'], 191)
        self.assertEqual(report['skipped'][1]['candidate_bytes'], 170)
        shortcut = next(d for d in report['decisions'] if d['key'] == 'shortcut.lock')
        self.assertEqual(shortcut['status'], 'selected')
        self.assertEqual(shortcut['added'], ['shortcut.lock'])
        dependency = report['dependencies'][0]
        self.assertEqual(dependency['key'], 'door.lock')
        self.assertTrue(dependency['shared'])
        self.assertEqual(dependency['brought_by'], ['status.secure', 'shortcut.lock'])
        # The attachment itself is a valid, identity-preserving pack.
        sub = decode(plan.wire)
        self.assertEqual(len(sub.entries), 3)
        self.assertEqual(sub.semantic_id, report['semantic_id'])

    def test_required_closure_overflow_has_reason_and_no_wire(self):
        with self.assertRaises(Rejected) as caught:
            build_subpack(self.workshop, budget=131, **{
                k: v for k, v in WORKSHOP_PARAMS.items() if k != 'budget'})
        error = caught.exception
        self.assertEqual(error.code, 'required_over_budget')
        public = error.public()
        self.assertEqual(public['budget'], 131)
        self.assertEqual(public['bytes'], 132)
        self.assertEqual(public['overflow'], 1)
        self.assertIn('door.lock', public['required_keys'])

    def test_skip_continues_to_later_fitting_item(self):
        # A budget that rejects the first two independent candidates but admits
        # the later shared-chain candidate (same fixed 147-byte demonstration).
        plan = build_subpack(self.workshop, **WORKSHOP_PARAMS)
        statuses = {d['key']: d['status'] for d in plan.report['decisions']}
        self.assertEqual(statuses['power.ready'], 'skipped')
        self.assertEqual(statuses['sensor.wake'], 'skipped')
        self.assertEqual(statuses['shortcut.lock'], 'selected')

    def test_cross_wrapper_same_key_set_and_semantic_identity(self):
        left = build_subpack(self.workshop, **WORKSHOP_PARAMS).report
        right = build_subpack(self.legacy, **WORKSHOP_PARAMS).report
        self.assertEqual(left['selected'], right['selected'])
        self.assertEqual(left['semantic_id'], right['semantic_id'])
        self.assertEqual(base64.b64decode(left['wire']), base64.b64decode(right['wire']))

    def test_invalid_parameters(self):
        with self.assertRaises(Rejected) as caught:
            build_subpack(self.workshop, ['missing.key'], [], 1000)
        self.assertEqual(caught.exception.code, 'key_missing')
        with self.assertRaises(Rejected) as caught:
            build_subpack(self.workshop, ['BAD KEY'], [], 1000)
        self.assertEqual(caught.exception.code, 'key_syntax')
        with self.assertRaises(Rejected) as caught:
            build_subpack(self.workshop, ['door.lock'], [], '8192')
        self.assertEqual(caught.exception.code, 'budget_shape')
        with self.assertRaises(Rejected) as caught:
            build_subpack(self.workshop, [], [], 1000)
        self.assertEqual(caught.exception.code, 'selection_empty')

    def test_unverified_source_cannot_build(self):
        with self.assertRaises(Rejected) as caught:
            decode(sample('prefix'))
        self.assertEqual(caught.exception.code, 'prefix_span')
        with self.assertRaises(Rejected) as caught:
            decode(sample('short'))
        self.assertEqual(caught.exception.code, 'seal_mismatch')


class HttpAcceptanceTests(unittest.TestCase):
    def test_walkthrough_subpack_workflow_over_real_http(self):
        with local_workshop() as desk:
            evidence = run_subpack(desk)
        self.assertEqual(evidence['small_chain']['selected'],
                         ['door.lock', 'shortcut.lock', 'status.secure'])
        self.assertEqual(evidence['required_overflow']['code'], 'required_over_budget')
        self.assertEqual(evidence['invalid_inputs'], ['prefix_span', 'seal_mismatch'])
        cross = evidence['cross_wrapper']
        self.assertTrue(cross['same_key_set'] and cross['same_semantic_id'] and cross['same_wire'])
        timing = evidence['long_512_timing']
        self.assertEqual(timing['optional_keys'], 512)
        self.assertEqual(timing['required'], 'panel.indicator.l0003')
        self.assertLessEqual(timing['median_ms'], 2000)


if __name__ == '__main__':
    unittest.main()
