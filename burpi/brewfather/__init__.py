"""Brewfather integration: recipes, batches, inventory and live temperature logging.

* ``client``  - a small, dependency-free client for the Brewfather API v2.
* ``convert`` - turns a Brewfather recipe (or batch) into a BurPi step program.
* ``service`` - what the brewery uses: settings, caching, sync, batch updates and the
  Custom Stream logger, all off the control loop.
"""
