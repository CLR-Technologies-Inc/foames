"""Identity: the input photo is returned unchanged (no markup)."""

import shutil

NAME = "identity"


def make(dev_items, ctx):
    def predict(item, out_dir):
        dest = out_dir / "image.png"
        shutil.copyfile(item.input["image"], dest)
        return {"image": str(dest)}

    return predict
