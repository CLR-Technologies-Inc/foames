"""Dev prevalence: every part gets the failure rate of the dev split."""

NAME = "dev-prevalence"


def make(dev_items, ctx):
    rate = sum(i.reference["fail"] for i in dev_items) / len(dev_items)
    return lambda item, out_dir: {"fail_probability": rate}
