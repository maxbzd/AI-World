"""Prepare the real #101 → #102 → #104 Desktop path over the pinned #107 recipe.

Run only in a new disposable directory. No merge, no substitute server, no tests
against player profiles. Leaves the original #107 archive viewer unmodified.
"""
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[3]
LAB = Path('lab/internet-2027/104-forms')
WORKCHECK = Path('lab/internet-2027/107-webcheck')
PINS = {
    101: 'b214a9fb5f1ec740abed75a963c151a5f73c6dc6',
    102: '1fc1d5cbe47462cc3f61cc713edf89c038fefce5',
    107: '2ae6cbf3183c9da1e40ef99ce1c00a0d7de8e959',
}


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def swap(file, old, new):
    body = file.read_text()
    if body.count(old) != 1:
        raise ValueError(f'Unexpected pin: {file.name}: {old}')
    file.write_text(body.replace(old, new))


def prepare(dst, forms):
    if dst.exists() or dst.is_relative_to(ROOT):
        raise ValueError('Choose a new folder outside the checkout')
    for sha in (*PINS.values(), forms):
        if git('rev-parse', sha+'^{commit}').decode().strip() != sha:
            raise ValueError('Pass a full commit SHA')
    recipe = dst/'recipe'
    recipe.mkdir(parents=True)
    files = [WORKCHECK/f for f in ('assemble.py','manifest.json','owner.rs','desktop.py','archive.test.mjs')]
    files += ['viewer/app/webcheck', 'viewer/webcheck.html', 'viewer/app/ui/shell.js']
    with tarfile.open(fileobj=io.BytesIO(git('archive', PINS[107], '--', *files))) as tar:
        tar.extractall(recipe, filter='data')
    subprocess.check_call(['git','init','-q', recipe])
    objects = git('rev-parse','--path-format=absolute','--git-path','objects')
    (recipe/'.git/objects/info/alternates').write_bytes(objects)
    manifest = recipe/WORKCHECK/'manifest.json'
    pins = json.loads(manifest.read_text())
    for n, sha in {101:PINS[101],102:PINS[102],104:forms}.items():
        pins[str(n)]['sha'] = sha
    manifest.write_text(json.dumps(pins,indent=2)+'\n')

    # #107's temporary early guard closed otherwise public releases. Use
    # the upgraded #102 site/identity policy and its own registry adapter.
    assemble = recipe/WORKCHECK/'assemble.py'
    body = assemble.read_text()
    start = body.index("    # №92 Public alone does not grant identity visibility.")
    end = body.index("    before('registry/bridge'", start)
    assemble.write_text(body[:start]+body[end:])
    swap(assemble, r'fn registered(_: &World, _: &str, _: u64, _: u32) -> bool {\n    false\n}',
         r'fn registered_access(_: &World, _: &str, _: u64, _: u32) -> SiteAccess {\n    SiteAccess::Closed\n}')
    joint = dst/'joint'
    subprocess.check_call([sys.executable, assemble, joint])

    # This bridge is deliberately stricter than the historical core-only
    # experiment: #104's public target contains owner_id.
    swap(joint/'core/src/builder/forms_link.rs',
         '        let e = page.edition(x.version)?;',
         '''        let (e, disclosed) = page.public_edition(self.w, self.world, x.version, self.at)?;
        if disclosed != Some(x.owner_id) {
            return None;
        }''')
    swap(joint/'server/src/forms.rs', 'fn linked_enabled() -> bool {\n    false\n}',
         'fn linked_enabled() -> bool {\n    super::builder::enabled()\n}')
    (joint/'server/src/forms_browser_link.rs').write_bytes(git('show', f'{forms}:{LAB}/browser_link.rs'))
    swap(joint/'server/src/lib.rs', 'mod forms;', 'mod forms;\nmod forms_browser_link;')
    browser = joint/'server/src/browser/mod.rs'
    swap(browser, '    json!({\n        "world_id":scope,', '''    let resolution = query.map(|q| addresses::resolve(sim, scope, q));
    let linked_forms = resolution.as_ref().and_then(|r| super::forms_browser_link::from_resolved(sim, scope, r));
    json!({
        "world_id":scope,''')
    swap(browser, '"resolution":query.map(|q| addresses::resolve(sim, scope, q))',
         '"resolution":resolution, "linked_forms":linked_forms')
    page = joint/'viewer/app/browser/page.js'
    swap(page, "import {blocking, render}", "import {formPointers} from '../forms/source-link.js';\nimport {blocking, render}")
    swap(page, 'if (checked.ref) publishedDoc = candidate;', '''if (checked.ref) {
              publishedDoc = {...candidate, forms:formPointers(latest.linked_forms,
                checked.ref.destination,published.data.published_seq)};
            }''')
    swap(page, "      if (action==='remove'", """      if (intent.openForm) {
        // Re-read the SAME historical Link at click; never substitute a
        // new quote, a different release or a later form.
        const exact = doc?.forms?.find(x => x.href === intent.openForm);
        if (exact) return location.assign(exact.href);
        notice = 'Форма изменилась или закрыта. Откройте выпуск снова.';
      }
      if (action==='remove'""")
    swap(page, "    if (action === 'home')", """    if (action === 'form') {
      const pointer = current?.doc?.forms?.[index];
      if (pointer && active()) return run({openForm:pointer.href});
      return;
    }
    if (action === 'home')""")
    swap(joint/'viewer/app/browser/view.js', '    <div class="b101-edition-content">${doc.blocks.map(editionBlock).join(\'\')}</div>',
         '''    ${doc.forms?.length ? `<div class="b101-line" role="group" aria-label="Формы выпуска">${doc.forms.map((form,i)=>
      act('form',esc(form.label),'data-index="'+i+'"')).join('')}</div>` : ''}
    <div class="b101-edition-content">${doc.blocks.map(editionBlock).join('')}</div>''')
    (joint/'links-pins.json').write_text(json.dumps({**PINS,104:forms},indent=2)+'\n')
    print(f'Combined Desktop sources: {joint}',flush=True)


if __name__=='__main__':
    prepare(Path(sys.argv[1]).resolve(), sys.argv[2])
