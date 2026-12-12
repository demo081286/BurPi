# Contributing to BurPi

Thanks for helping! BurPi is meant for brewers everywhere, so a few simple rules keep it easy to
work on together.

## Language

**Everything in the repository is in English:** code, comments, commit messages, pull request
titles and descriptions, issues, docs and config examples. The UI itself is translated:
Norwegian and English live in `web/i18n.js`, the other languages in `web/lang/<code>.js`.
To add a language, copy one of those files, import it in `web/i18n.js`, and add its code to
`LANGUAGES` in both `web/i18n.js` and `burpi/app.py`. `tests/test_i18n.py` checks that every
language has every string with the same `{placeholders}`. Fixes from native speakers are very
welcome, since most translations started out machine-assisted.

## Adding your machine

The most useful contribution is a working profile for a brewer you own:

1. Follow the [retrofit guide](docs/retrofit.md).
2. Copy the closest file in `config/`, name it after the machine (`brand-model-litres.toml`), and
   fill in the element wattage, pump type and sensor.
3. Open a pull request with the profile, a photo of the rating plate and, if you can, a photo of
   the stock controller's wiring. Add the parts you used to the
   [recommended parts](docs/hardware.md#recommended-parts) table if they worked well.

## Code

- Python 3.11+, standard library only (plus `gpiozero`/`spidev` on the Pi).
- The UI is plain HTML/CSS/JS in `web/`, no build step.
- Run the tests before you open a pull request: `python3 -m pytest`.
- Try your change in the simulator: `python3 -m burpi --sim --speed 30`.
- Anything that can switch a heater needs a test, and safety checks are never relaxed to make a
  test pass.

## Releases

See [docs/install.md](docs/install.md#4-making-a-release-maintainers).
