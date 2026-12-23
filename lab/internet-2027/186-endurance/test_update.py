import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import endurance as e
import update_probe as u

class UpdateManifest(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.pack=self.root/'pack';self.pack.mkdir();self.controls=self.root/'controls';self.controls.mkdir()
        self.out=self.root/'output'
        self.bins=[self.root/'old',self.root/'new']
        for b in self.bins:b.write_text(b.name)
        (self.pack/'world.toml').write_text('old')
        (self.root/'migration.toml').write_text('original migration')
        self.cfg=dict(seed=42,founders=5,parts=[7,7],primary_native_sha256=e.hfile(self.bins[0]),update_native_sha256=[e.hfile(self.bins[1])],pack_files=e.pack_manifest(self.pack))
        self.record()
    def record(self):(self.controls/'inputs.json').write_text(json.dumps(self.cfg))
    def reject(self):
        with patch.object(e,'native') as n,self.assertRaisesRegex(ValueError,'pack manifest'):
            u.review(self.controls,self.out,self.bins,self.pack,42,5,[7,7])
        self.assertFalse(self.out.exists());n.assert_not_called()
    def test_changed_pack_file(self):
        (self.pack/'world.toml').write_text('different');self.reject()
    def test_changed_shared_input(self):
        (self.root/'migration.toml').write_text('different');self.reject()
    def test_added_input(self):
        (self.pack/'new.toml').write_text('different');self.reject()
    def test_missing_manifest(self):
        self.cfg.pop('pack_files');self.record();self.reject()
    def test_missing_original_input(self):
        (self.pack/'world.toml').unlink();self.reject()
    def test_same_content_at_new_location(self):
        # Manifest is content-relative, not path-dependent.
        other=self.root/'other';other.mkdir()
        (other/'world.toml').write_text('old')
        self.assertEqual(e.pack_manifest(other),self.cfg['pack_files'])
if __name__=='__main__':unittest.main()
