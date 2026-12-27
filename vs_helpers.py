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
