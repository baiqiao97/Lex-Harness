"""在独立子进程提取用户资料。"""

import json
import sys
from pathlib import Path


def _limit():
    try:
        import resource
    except ImportError:
        return
    memory = 384 * 1024 * 1024
    if hasattr(resource, "RLIMIT_AS"):
        current, hard = resource.getrlimit(resource.RLIMIT_AS)
        cap = min(memory, hard) if hard != resource.RLIM_INFINITY else memory
        if current == resource.RLIM_INFINITY or current > cap:
            resource.setrlimit(resource.RLIMIT_AS, (cap, hard))
    current, hard = resource.getrlimit(resource.RLIMIT_CPU)
    cap = min(12, hard) if hard != resource.RLIM_INFINITY else 12
    if current == resource.RLIM_INFINITY or current > cap:
        resource.setrlimit(resource.RLIMIT_CPU, (cap, hard))


def main():
    _limit()
    from .documents import MAX_BYTES, import_text

    filename, category = sys.argv[1:3]
    data = sys.stdin.buffer.read(MAX_BYTES + 1)
    try:
        passages = import_text(Path(filename).name, data, category)
        response = {"passages": passages}
    except ValueError as error:
        response = {"error": str(error)}
    except (MemoryError, RuntimeError):
        response = {"error": "资料提取超过资源上限。"}
    sys.stdout.buffer.write(json.dumps(response, ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    main()
