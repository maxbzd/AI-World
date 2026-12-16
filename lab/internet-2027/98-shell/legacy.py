"""Create an isolated old profile, stop the old binary, then test only a copy."""
import argparse
import os
import shutil
import tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright
from check import api, desktop
from journey import resume, snapshot


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--binary',type=Path,default=Path(os.environ.get('AIWORLD_BINARY','target/release/AIWorld')))
    ap.add_argument('--old-binary',type=Path,required=True)
    ap.add_argument('--old-home',type=Path,required=True)
    ap.add_argument('--seed',type=int,default=98008)
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        original = Path(tmp)/'synthetic'
        copied = Path(tmp)/'copy'
        with desktop(original,args.old_binary,home=args.old_home) as base:
            request = pw.request.new_context()
            call = api(request,base)
            old = call('/app/api/worlds',name='Старый мир',residents=60,seed=args.seed)
            assert old['opened']
            call('/api/run',days=1)
            before = snapshot(call)
            who = call('/api/world')['residents'][0]['id']
            request.dispose()
        shutil.copytree(original,copied)
        with desktop(copied,args.binary) as base:
            browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM'),headless=True,
                                         args=['--disable-dev-shm-usage'])
            for width in [390,768,1440]:
                resume(browser,base,dict(clone=old['id'],resident=who,after=before,width=width))
            print('legacy',before)
            browser.close()


if __name__ == '__main__':
    main()
