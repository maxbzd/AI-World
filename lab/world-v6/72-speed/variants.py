"""Isolated four-way build; --probes builds two separate, disposable diagnostics."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

LAB = Path(__file__).resolve().parent
ROOT = LAB.parents[2]
BASE = '78bc06c9cbba4262da5779f2cea009d3ed2d3746'
OLD = ROOT / 'lab/world-v5/53-scale'
sys.path.insert(0, str(OLD))
from build import timers, replace


def source(ref, file):
    return sp.check_output(['git', 'show', f'{ref}:{file}'], cwd=ROOT)


def probes(tree):
    # Reuse only #53's existing save span in a throwaway copy. Never call
    # prepare(): no extra validators or relaxed founder limits, even here.
    timers(tree, False)
    example = tree / 'core/examples/scale_bench.rs'
    replace(example, 'Sim::open(', 'Sim::open_saved(')
    replace(example, 'sim.chunk_days = Some(7);', 'aiworld_core::collect_timings(); sim.chunk_days = Some(1);')
    replace(example, 'day + 7', 'day + 1')
    replace(example, 'if day == stop || peak_bytes > a.budget_mib << 20 {', '{')
    replace(example, '"peak_bytes":peak_bytes,', '"peak_bytes":peak_bytes,"main_bytes":fs::metadata(&a.db)?.len(),')
    replace(example, '"state":state(&sim)?})\n            );',
            '"state":if day == stop { state(&sim)? } else { Value::Null },'
            '"save":aiworld_core::collect_timings()["save"]})\n            );')


def build(folder, variants, instrument):
    folder.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, CARGO_PROFILE_RELEASE_LTO='off', CARGO_PROFILE_RELEASE_CODEGEN_UNITS='16',
               CARGO_PROFILE_RELEASE_DEBUG='0', CARGO_INCREMENTAL='0')
    target = Path(env.get('CARGO_TARGET_DIR', folder / 'target')).resolve()
    env['CARGO_TARGET_DIR'] = str(target)
    with TemporaryDirectory(prefix='build72-') as tmp:
        tree = Path(tmp)
        # Use a pinned tracked tree, not an existing worktree or saved worlds.
        paths = ['Cargo.toml', 'Cargo.lock', 'app', 'core', 'server', 'lab/idea_diversity',
                 'lab/fork_lab', 'lab/study-v1.json', 'lab/initiatives/weights.json', 'lab/fixtures.json',
                 'data/world/kyiv-2019', 'data/world/migration.toml', 'data/world/start_cities.toml',
                 'data/world/cities', 'data/initiative-needs/needs.jsonl', 'data/initiative-needs-atlas/needs.jsonl']
        archive = sp.check_output(['git', 'archive', BASE, *paths], cwd=ROOT)
        sp.run(['tar', '-xf', '-'], cwd=tree, input=archive, check=True)
        for file in ['server/src/run_tests.rs', 'core/tests/nearby.rs']:
            (tree / file).write_bytes(source('HEAD', file))
        if instrument:
            probes(tree)
        else:
            shutil.copyfile(OLD / 'oracle.rs', tree / 'core/examples/oracle53.rs')
        for index, v in enumerate(variants):
            for letter, path in [('B', 'core/src/world.rs'), ('W', 'server/src/lib.rs')]:
                f = tree / path
                new = source('HEAD' if letter in v else BASE, path)
                # git archive preserves historical mtimes. Force revalidation.
                if not index or f.read_bytes() != new:
                    f.write_bytes(new)
            cmd = ['cargo', 'build', '--locked', '--release', '--example', 'scale_bench']
            if not instrument:
                cmd += ['--example', 'oracle53', '--bin', 'AIWorld', '--bin', 'aiworld']
            sp.run(cmd, cwd=tree, env=env, check=True)
            dest = ('probe-' if instrument else 'core-') + v
            shutil.copy2(target / 'release/examples/scale_bench', folder / dest)
            if not instrument:
                shutil.copy2(target / 'release/AIWorld', folder / v)
                if not index:
                    shutil.copy2(target / 'release/aiworld', folder / 'aiworld')
                sp.run([target / 'release/examples/oracle53'], cwd=ROOT, check=True)
            print('built', dest, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', type=Path)
    parser.add_argument('--variants', nargs='+', choices=['A', 'W', 'B', 'BW'], default=['A', 'W', 'BW', 'B'])
    parser.add_argument('--probes', action='store_true')
    a = parser.parse_args()
    build(a.folder.resolve(), ['A', 'B'] if a.probes else a.variants, a.probes)
