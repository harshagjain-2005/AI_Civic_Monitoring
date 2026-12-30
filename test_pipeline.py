"""Compatibility launcher for the isolated pipeline regression suite."""
if __name__ == "__main__":
    from runpy import run_module

    run_module("tests.pipeline", run_name="__main__")
