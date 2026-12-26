"""Event list: the open issues and downtime events as plain lines, in record order."""

NAME = "event-list"


def make(dev_items, ctx):
    def predict(item, out_dir):
        lines = [f"{i['kind']} {i['id']} {i['machine']}: {i['detail']}" for i in item.input["open_issues"]]
        lines += [f"{e['start']} {e['machine']} {e['reason']} {e['minutes']} min" for e in item.input["downtime"]]
        return {"handover": "\n".join(lines)}

    return predict
