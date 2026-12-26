"""Identity: the shaky clip is returned unchanged."""

import shutil

NAME = "identity"


def make(dev_items, ctx):
    def predict(item, out_dir):
        dest = out_dir / "video"
        shutil.copytree(item.input["video"], dest, dirs_exist_ok=True)
        return {"video": str(dest)}

    return predict
