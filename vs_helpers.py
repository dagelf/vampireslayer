"""Cleanup for subprocesses streaming events on stdout."""
import subprocess


def stop_helper(process):
    try:
        process.terminate()
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    finally:
        process.stdout.close()


def lines_from(buffer, data, limit=65536):
    buffer += data
    lines = buffer.split(b'\n')
    buffer = lines.pop()
    if len(buffer) > limit or any(len(line) > limit for line in lines):
        raise ValueError('Oversized event line')
    return buffer, lines
