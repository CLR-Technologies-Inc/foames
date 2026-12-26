"""Lead-3: the first three log entries written out as sentences."""

NAME = "lead-3"


def make(dev_items, ctx):
    def predict(item, out_dir):
        parts = [f"At {e['start']} {e['machine']} stopped for {e['minutes']} minutes ({e['reason']})." for e in item.input["events"][:3]]
        return {"summary": " ".join(parts)}

    return predict
