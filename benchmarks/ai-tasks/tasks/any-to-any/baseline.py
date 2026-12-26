"""Copy log: the typed downtime log returned as the report, and the photo returned unmarked.
The spoken note is ignored."""

import shutil

NAME = "copy-log"


def make(dev_items, ctx):
    def predict(item, out_dir):
        dest = out_dir / "marked.png"
        shutil.copyfile(item.input["photo"], dest)
        return {"report": item.input["downtime_log"], "marked_image": str(dest)}

    return predict
