"""Localization coverage and report safety with invented data only."""
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('report_i18n',ROOT/'preview/photos/report.py')
report=importlib.util.module_from_spec(spec);spec.loader.exec_module(report)

class LocalizationTests(unittest.TestCase):
 def setUp(self):self.catalog=json.loads((ROOT/'macos/Localization/catalog.json').read_text())
 def test_catalog_languages_and_placeholders(self):
  for key,entry in self.catalog.items():
   self.assertTrue(all(entry.get(lang) for lang in ('ca','es','en')),key)
   placeholders=lambda s:sorted(re.findall(r'\{\d+\}',s))
   for lang in ('es','en'):
    self.assertEqual(placeholders(entry['ca']),placeholders(entry[lang]),(key,lang))
   for lang in ('ca','es','en'):
    if lang+'.one' in entry:self.assertEqual(placeholders(entry[lang]),placeholders(entry[lang+'.one']))
 def test_all_literal_lookup_keys_exist(self):
  for path in (ROOT/'macos').glob('*.swift'):
   for raw in re.findall(r'\bL\(("(?:[^"\\]|\\.)*")(?=\s*[,\)])',path.read_text()):
    self.assertIn(json.loads(raw),self.catalog,(path.name,raw))
  html=(ROOT/'preview/photos/report.html').read_text()
  for key in re.findall(r'data-i18n="([^"]+)"',html):self.assertIn(key,self.catalog)
 def test_no_unwrapped_catalan_ui_literals(self):
  # Match non-interpolated source literals; dynamic templates are now explicit
  # L() lookups. Catch newly added prose, while leaving protocols untouched.
  for path in (ROOT/'macos').glob('*.swift'):
   if path.name in ('Localization.swift','LanguageSmoke.swift'):continue
   source=path.read_text()
   for match in re.finditer(r'"(?:[^"\\\n]|\\.)*"',source):
    raw=match.group()
    if not re.search('[àèéíïòóúüç’]',raw):continue
    if source[max(0,match.start()-2):match.start()]=='L(':continue
    if raw in ('"Català"',):continue
    self.fail(f'Unlocalized literal in {path.name}: {raw}')
 def test_three_language_reports_preserve_evidence_and_escape_names(self):
  summary=dict(state='completed',library_change_observed=True,coverage_version=1)
  rows=[dict(relative='invented.png',kind='png',size=123,status='not_confirmed',photos=[dict(filename='</script><script>unsafe()</script>',asset_id='invented',resource_type=1)])]
  before=json.dumps([rows,summary],sort_keys=True)
  for lang in ('ca','es','en'):
   html=report.render_html(rows,summary,'file:///invented/',lang)
   self.assertNotIn('</script><script>unsafe()',html)
   data=json.loads(re.search(r'id="data">(.*?)</script>',html,re.S)[1])
   self.assertEqual(data['rows'],rows);self.assertEqual(data['summary'],summary);self.assertEqual(data['language'],lang)
   self.assertEqual(json.dumps([rows,summary],sort_keys=True),before)
  with self.assertRaisesRegex(ValueError,'INVALID_LANGUAGE'):report.render_html(rows,summary,'file:///invented/','xx')
 def test_report_javascript_translates_visible_controls(self):
  # Execute actual report JS against a tiny DOM double, including its language
  # change handler. No browser, library, network or personal data is involved.
  html=report.render_html([],dict(state='completed'), 'file:///invented/','es')
  script=re.findall(r'<script>(.*?)</script>',html,re.S)[0]
  embedded={name:re.search('id="'+name+'">(.*?)</script>',html,re.S)[1] for name in ('data','translations')}
  harness='''const assert=require('node:assert/strict');
const elements={};function element(){return {textContent:'',value:'',dataset:{},setAttribute(){},replaceChildren(){},append(){}}}
const translated=[{...element(),dataset:{i18n:'report.title'}},{...element(),dataset:{i18n:'report.pending'}}];
global.document={documentElement:{},getElementById(id){return elements[id]||(elements[id]=element())},querySelectorAll(){return translated},createElement(){return element()}};
'''
  for name,value in embedded.items():harness+=f'document.getElementById({json.dumps(name)}).textContent={json.dumps(value)};\n'
  harness+=script+'''
assert.equal(document.documentElement.lang,'es');assert.equal(translated[0].textContent,'Comparación con Fotos · solo lectura');
document.getElementById('language').onchange({target:{value:'en'}});
assert.equal(document.documentElement.lang,'en');assert.equal(translated[0].textContent,'Comparison with Photos · read-only');
assert.ok(document.getElementById('stats').textContent.includes('Status: Completed'));
assert.ok(document.getElementById('search').placeholder.includes('Search'));
'''
  with tempfile.TemporaryDirectory() as tmp:
   path=Path(tmp)/'test.js';path.write_text(harness)
   subprocess.run(['node',str(path)],check=True,capture_output=True)

if __name__=='__main__':unittest.main()
