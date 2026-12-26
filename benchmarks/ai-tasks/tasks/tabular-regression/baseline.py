"""Dev median: the median dev cycle time for every job."""

NAME = "dev-median"


def make(dev_items, ctx):
    values = sorted(i.reference["cycle_time_s"] for i in dev_items)
    n = len(values)
    median = values[n // 2] if n % 2 else (values[n // 2 - 1] + values[n // 2]) / 2
    return lambda item, out_dir: {"cycle_time_s": median}
