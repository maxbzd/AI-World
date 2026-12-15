"""Run the exact old synthetic voice smoke adapting only R6 labels and explicit navigation."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

PIN = "45c86f80c78704d9a897b64914618e33cf8981e6b14a640a429990e8de724c6d"
OLD = 'expect(el(".st-bar [role=status]")).to_contain_text("на устройстве")'
NEW = '''expect(el(".st-bar [role=status]")).to_have_text("Черновик сохранён")
    expect(el(".st-bar [role=status]")).to_have_attribute("data-tone", "saved")
    expect(el(".st-bar [role=status]")).to_have_attribute("title", "На этом устройстве. Можно вернуться к списку миров.")'''


def run(root, exe):
    source = root / "scripts" / "smoke_studio_voice.py"
    content = source.read_text(encoding="utf-8")
    if hashlib.sha256(content.encode()).hexdigest() != PIN or content.count(OLD) != 2:
        raise ValueError("Версия smoke изменилась, сверьте исходник до повторения")
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "r6_voice_check.py"
        patched = content.replace(OLD, NEW)
        pick = 'el("#deepgram summary").click()'
        patched = patched.replace(pick, '''el('[role="tab"][data-section="#deepgram"]').click()
    expect(el("#deepgram")).to_be_visible()
    ''' + pick)
        clear = 'el("[data-do=scope-clear]").click()'
        patched = patched.replace(clear, '''expect(chat).to_be_hidden()
    el("[data-do=chat]").click()
    expect(chat).to_be_visible()
    ''' + clear)
        script.write_text(patched, encoding="utf-8")
        subprocess.run([sys.executable, "-B", str(script), str(exe)], cwd=root,
                       env=dict(os.environ, PYTHONPATH=str(source.parent)), check=True)


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
