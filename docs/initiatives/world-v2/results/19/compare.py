"""Counterfactual arithmetic only; no pretend simulated demand."""


def compare(agreed, variant):
    seats = 3
    price = 40000  # tutor_hour_university, 2019 base district
    direct = price * 40 * seats // 100
    net = price - sum((price * rate + 50) // 100 for rate in (2, 5))
    launch = variant == 'batch' or (variant == 'preorder' and agreed >= 2)
    sold = min(seats, agreed) if launch else 0
    return sold, sold * net - (direct if launch else 0)

if __name__ == '__main__':
    for variant in ('unchanged', 'preorder', 'batch'):
        counts = [compare(n, variant) for n in (0, 1, 2, 4)]
        print(variant, counts, 'served:', sum(n for n, _ in counts))
