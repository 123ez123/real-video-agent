#!/usr/bin/env python3
"""Offline regression checks. Fixtures are not real download successes."""
import contextlib,importlib.util,io,json,pathlib,subprocess,sys,tempfile,unittest
from unittest.mock import patch
HERE=pathlib.Path(__file__).parent

def load(name):
 s=importlib.util.spec_from_file_location(name,HERE/(name+'.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
class Regression(unittest.TestCase):
 def test_zero_exit_without_file_is_not_success(self):
  m=load('batch')
  with tempfile.TemporaryDirectory() as t:
   p=pathlib.Path(t);manifest=p/'input.json';manifest.write_text(json.dumps([{'url':'https://example.org/video','page':'https://example.org/page','author':'fixture'}]))
   with patch.object(sys,'argv',['batch',str(manifest),'--out',str(p/'out')]),patch.object(m.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'','')),contextlib.redirect_stdout(io.StringIO()):self.assertEqual(m.main(),1)
   self.assertEqual(json.loads((p/'out/summary.json').read_text())[0]['status'],'download_success_not_verifiable')
 def test_interrupt_preserves_previous_summary(self):
  m=load('batch')
  with tempfile.TemporaryDirectory() as t:
   p=pathlib.Path(t);root=p/'out';root.mkdir();items=[{'url':'https://example.org/video','page':'https://example.org/page','author':'fixture'}];manifest=p/'input.json';manifest.write_text(json.dumps(items));(root/'manifest.json').write_text(json.dumps(items,ensure_ascii=False,sort_keys=True));(root/'summary.json').write_text('prior-completed-summary')
   with patch.object(sys,'argv',['batch',str(manifest),'--out',str(root),'--resume']),patch.object(m.subprocess,'run',side_effect=KeyboardInterrupt):
    with self.assertRaises(KeyboardInterrupt):m.main()
   self.assertEqual((root/'summary.json').read_text(),'prior-completed-summary');self.assertEqual(json.loads((root/'running.json').read_text())['status'],'canceled')
 def test_html_media_rejected(self):
  m=load('acquire')
  with tempfile.TemporaryDirectory() as t:
   out=pathlib.Path(t)/'out'
   def run(cmd,**kw):
    if '--simulate' in cmd:return subprocess.CompletedProcess(cmd,0,json.dumps({'id':'fixture','title':'fixture'}),'')
    (out/'source.mp4').write_text('<html>Site Unavailable</html>');return subprocess.CompletedProcess(cmd,0,'','')
   with patch.object(sys,'argv',['acquire','--url','https://example.org/video','--page','https://example.org/page','--author','fixture','--out',str(out)]),patch.object(m.subprocess,'run',side_effect=run),contextlib.redirect_stdout(io.StringIO()):self.assertEqual(m.main(),1)
   self.assertEqual(json.loads((out/'attempt.json').read_text())['failure_category'],'non_video_media_response')
if __name__=='__main__':unittest.main()
