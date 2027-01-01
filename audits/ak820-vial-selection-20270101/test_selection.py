"""Fast checks of candidate construction, legal placement and selection policy."""
from copy import deepcopy
import unittest

import choices
import relax
import select_actions as experiment


class Choices(unittest.TestCase):
    def test_product_and_reference(self):
        variants = dict(choices.variants())
        self.assertEqual(len(variants), 12)
        outputs = {tuple(pair[choices.OUTPUT]) for pair in variants.values()}
        overrides = {tuple(pair[choices.OVERRIDE]) for pair in variants.values()}
        self.assertEqual((len(outputs), len(overrides)), (4, 3))
        self.assertEqual(len({tuple(choices.standalone(v)) for v in variants.values()}), 12)
        self.assertEqual(''.join(choices.standalone(variants['stock-stock'])),
                         (choices.PARENT / choices.UNIT).read_text())

    def test_unrecognized_preimage(self):
        for old in (['mov r5,a'], ['ret', 'ret']):
            with self.assertRaisesRegex(ValueError, 'Unrecognized'):
                choices.replace_once(old, ['ret'], ['clr c', 'ret'])

    def test_reversed_bands(self):
        accepted = {n for n in range(256) if n in range(112, 116) or n in range(121, 124)}
        for low in range(256):
            value = (123-low) & 255
            self.assertEqual((value & 247) < 3 + ((value >> 3) & 1), low in accepted)

    def test_order_preserves_fixed_objects(self):
        source = list('abcdef')
        order = list('afdceb')
        plan = relax.moves(source, list('bdf'), order)
        for move in plan:
            source.remove(move['module'])
            source.insert(source.index(move['after']) + 1, move['module'])
        self.assertEqual(source, order)
        for bad in ('bacdef', 'abedcf', 'abadcf'):
            with self.assertRaisesRegex(ValueError, 'fixed object'):
                relax.moves('abcdef', 'bdf', list(bad))

    def test_case_loss_hidden_by_total(self):
        result = experiment.delta({'p': [11, 12, 12]}, {'p': [8, 12, 13]})
        self.assertEqual(result['slower'], [['p', 2, 1]])
        with self.assertRaises(ValueError):
            experiment.delta({'p': [1, 2, 3]}, {'p': [1]})

    def test_final_size_gates_and_ties(self):
        control = dict(code=120, stack_bound=50)
        safe = dict(code=110, stack_bound=50, page_measurements={'x': dict(slower=0)},
                    probes=dict(slower=[]), reads=dict(slower=[]), read_cycles=10, sweep_cycles=20)
        faster = dict(safe, code=111, read_cycles=8)
        self.assertEqual(experiment.select(dict(fast=faster, small=safe), control), 'small')
        self.assertEqual(experiment.select(dict(a=safe, b=dict(safe, read_cycles=9)), control), 'b')
        self.assertEqual(experiment.select(dict(a=safe, b=dict(safe, sweep_cycles=15)), control), 'b')
        self.assertEqual(experiment.select(dict(a=safe, b=safe), control), 'a')
        self.assertEqual(experiment.select(dict(a=dict(safe, code=120)), control), 'unit')
        for guard in ('reads', 'probes', 'stack', 'pages'):
            blocked = deepcopy(safe)
            if guard == 'stack':
                blocked['stack_bound'] += 1
            elif guard == 'pages':
                blocked['page_measurements']['x']['slower'] = 1
            else:
                blocked[guard]['slower'] = [['p', 1, 1]]
            self.assertEqual(experiment.select(dict(small=blocked, other=faster), control), 'other')


if __name__ == '__main__':
    unittest.main()
