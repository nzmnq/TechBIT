"""Ensure linker -Map uses a relative path so GCC ld.exe works under non-ASCII Windows paths."""
import os

Import("env")  # noqa: F821

proj_dir = env.subst("$PROJECT_DIR")  # noqa: F821
new_flags = []
for f in env.get("LINKFLAGS", []):  # noqa: F821
    s = str(f)
    if s.startswith("-Wl,-Map="):
        raw_path = s[len("-Wl,-Map="):].strip('"')
        resolved = env.subst(raw_path)  # noqa: F821
        try:
            rel = os.path.relpath(resolved, proj_dir).replace("\\", "/")
            new_flags.append(f"-Wl,-Map={rel}")
            continue
        except ValueError:
            pass
    new_flags.append(f)

env.Replace(LINKFLAGS=new_flags)  # noqa: F821
