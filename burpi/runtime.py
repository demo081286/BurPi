"""Owns the running Brewery and swaps it when the brewer chooses another machine in the UI."""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from .app import Brewery, CommandError
from .brewers import SITE, BrewerError, BrewerStore, merge, read_selection, resolve, write_selection
from .config import load_config

log = logging.getLogger(__name__)


class Runtime:
    def __init__(self, site_path: str | Path, data_dir: str | Path | None = None,
                 cli_simulate: bool = False, speed: float = 1.0):
        self.site_path = Path(site_path)
        site = load_config(self.site_path)
        self.data_dir = Path(data_dir or site["burpi"].get("data_dir", "data")).resolve()
        self.cli_simulate = cli_simulate
        self.speed = speed
        self.store = BrewerStore(self.site_path, self.data_dir)
        self.error: str | None = None
        self._switch = threading.Lock()
        self.brewery: Brewery = self._build_initial()

    def _default_simulate(self, cfg: dict) -> bool:
        return self.cli_simulate or bool(cfg.get("simulator", {}).get("enabled", False))

    def _build_initial(self) -> Brewery:
        bid, cfg, selection = resolve(self.site_path, self.data_dir)
        simulate = self.cli_simulate or bool(selection.get("simulate", self._default_simulate(cfg)))
        if selection.get("brewer", SITE) != bid:
            self.error = f"Brewer '{selection.get('brewer')}' could not be loaded"
        try:
            return Brewery(cfg, simulate=simulate, speed=self.speed, data_dir=self.data_dir, brewer_id=bid)
        except Exception as exc:
            if bid == SITE and simulate == self._default_simulate(cfg):
                raise
            # The chosen brewer doesn't start (e.g. hardware that isn't wired up yet): fall back to
            # the site profile so the UI is still there to choose again.
            log.exception("Brewer '%s' did not start; falling back to the site profile", bid)
            self.error = f"{cfg['burpi'].get('name', bid)} did not start: {exc}"
            site = load_config(self.site_path)
            write_selection(self.data_dir, SITE, self._default_simulate(site))
            return Brewery(site, simulate=self._default_simulate(site), speed=self.speed,
                           data_dir=self.data_dir, brewer_id=SITE)

    def start(self) -> None:
        self.brewery.start()

    def close(self) -> None:
        self.brewery.close()

    # --- API --------------------------------------------------------------
    def info(self) -> dict:
        b = self.brewery
        return {"active": b.brewer_id, "simulate": b.simulate, "simulate_forced": self.cli_simulate,
                "error": self.error, "brewers": self.store.list()}

    def _check_idle(self) -> None:
        b = self.brewery
        with b.lock:
            if b.session and b.session.active:
                raise CommandError("Finish or stop the brew before changing the brewer")
            if any(k.mode != "off" or k.output > 0 for k in b.kettles.values()):
                raise CommandError("Switch the kettle off before changing the brewer")

    def activate(self, brewer_id: str, simulate: bool) -> dict:
        simulate = bool(simulate) or self.cli_simulate
        with self._switch:
            old = self.brewery
            self._check_idle()
            cfg = load_config(self.site_path) if brewer_id == SITE else merge(
                load_config(self.site_path), self.store.load_profile(brewer_id))
            old_selection = read_selection(self.data_dir)
            old_id, old_sim, old_cfg = old.brewer_id, old.simulate, old.config
            # Saved first, so burpi.safeoff knows the new pins if anything below dies hard.
            write_selection(self.data_dir, brewer_id, simulate)
            old.close()
            try:
                new = Brewery(cfg, simulate=simulate, speed=self.speed, data_dir=self.data_dir, brewer_id=brewer_id)
            except Exception as exc:
                log.exception("Brewer '%s' did not start; going back to '%s'", brewer_id, old_id)
                write_selection(self.data_dir, old_selection.get("brewer", old_id), old_sim)
                self.brewery = Brewery(old_cfg, simulate=old_sim, speed=self.speed,
                                       data_dir=self.data_dir, brewer_id=old_id)
                self.brewery.start()
                raise BrewerError(f"{cfg['burpi'].get('name', brewer_id)} did not start: {exc}") from None
            new.start()
            self.brewery = new
            self.error = None
            log.info("Switched to brewer %s (%s)", brewer_id, "simulator" if simulate else "hardware")
        return self.info()

    def save(self, spec: dict, brewer_id: str | None = None) -> dict:
        running = bool(brewer_id) and brewer_id == self.brewery.brewer_id
        if running:
            self._check_idle()  # the change is applied right away
        bid = self.store.save(spec, brewer_id)
        if running:
            self.activate(bid, self.brewery.simulate)
        return {"id": bid, **self.info()}

    def delete(self, brewer_id: str) -> dict:
        if brewer_id == self.brewery.brewer_id:
            raise CommandError("Choose another brewer before deleting this one")
        self.store.delete(brewer_id)
        return self.info()


class FixedRuntime:
    """A single Brewery that can't be switched (tests and embedding)."""

    def __init__(self, brewery: Brewery):
        self.brewery = brewery

    def info(self) -> dict:
        b = self.brewery
        return {"active": b.brewer_id, "simulate": b.simulate, "simulate_forced": True, "error": None,
                "brewers": [{"id": b.brewer_id, "kind": "site", "name": b.name}]}

    def _fixed(self, *_args, **_kwargs):
        raise CommandError("The brewer can't be changed here")

    activate = save = delete = _fixed
