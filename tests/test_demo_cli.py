import tempfile, unittest
from pathlib import Path
from demo_cli import inventory
class DemoTest(unittest.TestCase):
    def test_nested_names_hash_and_repeat(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); src=root/'src'; (src/'nested').mkdir(parents=True)
            (src/'a.txt').write_text('first'); (src/'nested/a.txt').write_text('second')
            rows=inventory(src,root/'out'); self.assertEqual(len(rows),2)
            self.assertEqual((src/'a.txt').read_text(),'first')
            self.assertEqual((root/'out/txt/nested/a.txt').read_text(),'second')
            self.assertEqual(rows,inventory(src,root/'out'))
            (root/'out/txt/a.txt').write_text('conflict')
            with self.assertRaises(FileExistsError): inventory(src,root/'out')
    def test_reject_nested_destination(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError): inventory(d,Path(d)/'out')
if __name__=='__main__': unittest.main()
