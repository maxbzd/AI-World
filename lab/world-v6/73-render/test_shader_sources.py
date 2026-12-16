"""Regression for the two type=0 entries seen at context loss on #59."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from shader_sources import describe_sources


class SourceTest(unittest.TestCase):
    def test_colliding_types_and_unavailable_source(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            inputs = [dict(type=0, source=s) for s in ('vertex', 'fragment', None)]
            describe_sources(inputs, root, 'program-0')
            self.assertNotEqual(inputs[0]['file'], inputs[1]['file'])
            for shader, expected in zip(inputs, [b'vertex', b'fragment']):
                self.assertEqual((root / shader['file']).read_bytes(), expected)
                self.assertNotIn('source', shader)
            self.assertEqual(inputs[2], dict(type=0))
            self.assertNotEqual(inputs[0]['sha256'], inputs[1]['sha256'])
            with self.assertRaises(FileExistsError):
                describe_sources([dict(source='other')], root, 'program-0')

    def test_digest_only_matches_saved_bytes(self):
        items = [dict(source='// тест\r\n')]
        copy = [items[0].copy()]
        describe_sources(items)
        with TemporaryDirectory() as folder:
            describe_sources(copy, Path(folder), 'program-0')
            self.assertEqual(copy[0].pop('file'), 'program-0-0.glsl')
            self.assertEqual(items, copy)
            self.assertEqual(items[0]['bytes'], len('// тест\r\n'.encode()))


if __name__ == '__main__':
    unittest.main()
