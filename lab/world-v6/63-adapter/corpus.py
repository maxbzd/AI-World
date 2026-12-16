"""Frozen, synthetic situation pairs. Rule voter sees only the same utterance as Qwen."""
import csv
import hashlib
import io
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
LABELS = 'ABC'  # staff / own business / noncommercial
DIGEST = {
    'train': '3abcb0720403535f9d4c65d03b3bec78741cf94a38c339569fe5f37c69e2a9e6',
    'holdout': '7358b17c17406f50dda5fb0e86bd4cc77d552f284c30823a56ec0e8be217d4d7',
}


@dataclass(frozen=True)
class Pair:
    family: str
    job: str
    context: str
    want: str
    refuse: str
    plain: str
    contrast: str

    def prompts(self):
        intro = f'Профессия: {self.job}. {self.context} '
        return intro + self.plain, intro + self.contrast


def canonical(text):
    return ' '.join(re.findall('[а-я]+', text.lower().replace('ё', 'е')))


def validate(pairs):
    families = defaultdict(list)
    seen = set()
    for p in pairs:
        if p.want not in set(LABELS) or p.refuse not in set(LABELS) or p.want == p.refuse:
            raise ValueError('invalid positive/negative pair')
        families[p.family].append(p)
        for text, clause in zip(p.prompts(), (p.plain, p.contrast)):
            if not text.isprintable() or '<|' in text or not canonical(clause):
                raise ValueError('unsafe or empty text')
            key = canonical(clause)
            if key in seen:
                raise ValueError('repeated utterance')
            seen.add(key)
    contexts = set()
    for family in families.values():
        if any(sorted(getattr(p, col) for p in family) != list(LABELS)
               for col in ('want', 'refuse')):
            raise ValueError('incomplete counterfactuals')
        if len({(p.job, p.context) for p in family}) != 1:
            raise ValueError('inconsistent family')
        key = canonical(family[0].context)
        if not key or key in contexts:
            raise ValueError('reused context')
        contexts.add(key)


def load(split):
    raw = (HERE / f'{split}.tsv').read_bytes()
    if hashlib.sha256(raw).hexdigest() != DIGEST[split]:
        raise ValueError(f'{split} fingerprint mismatch')
    rows = csv.DictReader(io.StringIO(raw.decode('utf8')), delimiter='\t')
    pairs = [Pair(**row) for row in rows]
    validate(pairs)
    n_jobs, per_job = (6, 6) if split == 'train' else (7, 9)
    jobs = Counter(p.job for p in pairs)
    if len(jobs) != n_jobs or set(jobs.values()) != {per_job}:
        raise ValueError('unbalanced professions')
    return pairs


# Nonlearned comparison, no position, family ID, class prior or job lookup.
CUES = {
    'A': r'\b(?:ставк|полставк|штат|сотрудни|зарплат|оклад|ваканси|должност|трудов|на[её]мн|найм|устрои)',
    'B': r'\b(?:хозя|фирм|совладел|владел|владет|предприним|учреди|собственн|бизнес|основа[тл]|выкуп|наня|сво[йеюя]\s+дел)',
    'C': r'\b(?:хобби|даром|дарит|подар|безвозмезд|без оплат|бесплатн|волонтер|увлечен|досуг|для (?:себя|души|удовольств)|ради удовольств|по дружбе)',
}
NEGATION = re.compile(r'\b(?:не|ни|нет|отказ\w*|отверг\w*)\b')


def vote(text):
    scores = Counter()
    for clause in re.split(r'[.,;:!?—]|\b(?:но|вместо|ради(?! удовольств))\b', text.lower().replace('ё', 'е')):
        for key, pattern in CUES.items():
            if re.search(pattern, clause):
                scores[key] += -1 if NEGATION.search(clause) else 1
    best = max([0, *scores.values()])
    winners = [k for k in LABELS if scores[k] == best and best > 0]
    return winners[0] if len(winners) == 1 else '-'


if __name__ == '__main__':
    train, held = load('train'), load('holdout')
    validate(train + held)
    for name, data in [('train', train), ('holdout', held)]:
        print(name, len(data), 'pairs;', len({p.family for p in data}), 'families;', Counter(p.job for p in data))
