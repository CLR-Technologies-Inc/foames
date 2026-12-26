"""Identity: the noisy input is returned unchanged (0 dB improvement)."""

import shutil

NAME = "identity"


def make(dev_items, ctx):
    def predict(item, out_dir):
        dest = out_dir / "audio.wav"
        shutil.copyfile(item.input["audio"], dest)
        return {"audio": str(dest)}

    return predict
