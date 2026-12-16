"""Keep shader identity even when a failing GL context returns SHADER_TYPE=0."""
from hashlib import sha256


def describe_sources(shaders, out=None, prefix=None):
    for slot, shader in enumerate(shaders):
        source = shader.pop("source", None)
        if source is None:
            continue
        code = source.encode("utf-8")
        shader["sha256"] = sha256(code).hexdigest()
        shader["bytes"] = len(code)
        if out is not None:
            # Slot order is not evidence of shader type. Neither a driver-returned
            # type nor a source name is a reliable unique file name.
            name = f"{prefix}-{slot}.glsl"
            with (out / name).open("xb") as dest:
                dest.write(code)
            shader["file"] = name
