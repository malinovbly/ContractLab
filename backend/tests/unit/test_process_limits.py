import os
import subprocess
import sys

import pytest

from contractlab.adapters.process_limits import generation_job


@pytest.mark.skipif(os.name != "nt", reason="Windows Job Object enforcement")
def test_native_job_rejects_allocation_over_512_mib():
    code = (
        "import sys; sys.stdin.read(1)\ntry:\n value=bytearray(600*1024*1024)\n"
        " print('unbounded')\nexcept MemoryError:\n print('limited')\n"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", code],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        with generation_job(process.pid):
            output, _ = process.communicate("x", timeout=10)
        assert output.strip() == "limited"
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
