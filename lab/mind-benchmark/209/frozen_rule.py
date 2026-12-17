"""Predefined transparent control. Not a model, not an improvement claim."""
def propose(row):
    obs=row['observation'];tools=row['allowed_tools']
    # First visible option is a known order bias. Return a proposal, never an event.
    wait=not tools
    uk=any(t in obs.lower() for t in ('і','є','ґ','ї'))
    return dict(intent=('Зважити можливості' if uk else 'Оценить возможности'),
                first_step=(tools[0] if tools else ('Уточнити можливий крок' if uk else 'Уточнить доступный шаг')),
                rationale=('Видимі дії обмежені.' if uk else 'Выбор ограничен видимыми действиями.'),
                abstain=wait)
