"""Process-wide config object.

Tests assign ``mordant._CONFIG``. That name is proxied here so ``get_config``
and every submodule see the same object.
"""
config = None
