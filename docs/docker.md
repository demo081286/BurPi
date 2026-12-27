# BurPi with Docker

For people who already run their Raspberry Pi with Docker, or who want to look at BurPi on a PC.
If BurPi is the only thing on the Pi, use [`deploy/install.sh`](install.md) instead: it also sets up the
touch screen, the **Update** button and WiFi setup, which the container doesn't have.

## Try it (simulator, any computer)

```bash
docker run --rm -p 127.0.0.1:8080:8080 ghcr.io/demo081286/burpi:beta --sim --speed 30
```

Open <http://localhost:8080>. This also works with Docker Desktop on Windows and macOS. Nothing is
saved when it stops; add `-v burpi:/data` to keep recipes and settings.

## Brew with it (Raspberry Pi)

You need a Raspberry Pi 2 or newer (not the first Zero) with Raspberry Pi OS and Docker with the
compose plugin. Podman, rootless Docker and Docker Desktop are not supported for real hardware.

1. If BurPi is already installed with `install.sh`, turn that one off:
   `sudo systemctl disable --now burpi burpi-update.path`. Two controllers can't share the pins.
2. Switch on the interface your temperature sensor needs, then reboot:

   | Sensor | On the Pi | In `compose.yaml` |
   |---|---|---|
   | DS18B20 | `sudo raspi-config nonint do_onewire 0` | nothing |
   | PT100/PT1000 (MAX31865) | `sudo raspi-config nonint do_spi 0` | uncomment `/dev/spidev0.0` |
   | NTC (ADS1115) | `sudo raspi-config nonint do_i2c 0` | uncomment `/dev/i2c-1` |

3. Get the two files, and set your machine (`BURPI_PROFILE`) and time zone in `.env`:

   ```bash
   mkdir burpi && cd burpi
   curl -fLO https://raw.githubusercontent.com/demo081286/BurPi/main/docker/compose.yaml
   curl -fL -o .env https://raw.githubusercontent.com/demo081286/BurPi/main/docker/.env.example
   nano .env
   ```

4. Start it: `docker compose up -d`. Open `http://<pi-address>:8080` from any device on your network.
5. The first start makes `data/config.toml` from the profile. Check the pins and the sensor in it
   (`sudo nano data/config.toml`), then `docker compose restart`. Do the
   [first run with hardware](install.md#1-install-the-service) with the elements disconnected.

Everything BurPi saves is in `data/`: back up that folder.

```bash
docker compose logs -f      # live log
docker compose restart      # after editing data/config.toml
docker compose down         # everything off
```

## Safety

The container does what systemd does on a normal install. If BurPi crashes, hangs for 10 seconds or is
stopped, every output is forced off, and then BurPi starts again without resuming the heating.

- **Never use `docker kill` or `docker rm -f` on it.** They end the whole container at once, so nothing is left to
  switch the outputs off, and an element that was on can stay on. Use `docker compose down` or
  `docker stop`. The same goes for anything that kills containers for you, such as a memory limit.
- **Keep `network_mode: host`.** BurPi only answers the local network. When Docker forwards a published
  port, a caller from the internet can look like a local one. If BurPi has the GPIO pins but not the host's
  network, it refuses the requests that Docker forwards that way.
- Keep the machine's own thermal cut-out in series with the elements, as in the
  [retrofit guide](retrofit.md).

## Updating

When you aren't brewing:

```bash
docker compose pull && docker compose up -d
```

`BURPI_TAG` in `.env` chooses what you get: `latest` (stable releases), `beta` (the newest release) or one
version, such as `0.4.0-beta.12`. To go back to an older version, set that version and run the same command. Don't let
Watchtower or a similar tool update BurPi: it would stop a brew. Unlike the **Update** button, this
doesn't go back to the old version by itself.

## What is different in the container

- **Network and WiFi** settings are off. Set up the network on the Pi itself.
- **Copy to USB** in the brew log finds no sticks. Download the logs to a phone or PC instead.
- **Kiosk mode** isn't included. Any browser in full screen on `http://localhost:8080` does the same job.
- **The phone apps** find BurPi by themselves only if the Pi announces it. Typing the address always
  works. To announce it:

  ```bash
  sudo apt install avahi-daemon
  curl -fL https://raw.githubusercontent.com/demo081286/BurPi/main/deploy/burpi.avahi-service \
    | sed 's/@PORT@/8080/' | sudo tee /etc/avahi/services/burpi.service
  ```

## If it doesn't start

`docker compose logs` says why.

- **"not the Pi's pin header"**: a Pi 5 has several GPIO chips. Run `gpiodetect` (package `gpiod`), find
  `pinctrl-rp1` and set `BURPI_GPIOCHIP` in `.env` to that chip, such as `/dev/gpiochip4`.
- **"error gathering device information"**: that device doesn't exist on the Pi. Switch on SPI or I2C (step 2)
  and reboot.
- **"GPIO busy"**: something else uses the pins, often a BurPi from `install.sh` that still runs (step 1).

## Building the image yourself

```bash
git clone https://github.com/demo081286/BurPi && cd BurPi
docker build -t ghcr.io/demo081286/burpi:local .
```

Then set `BURPI_TAG=local`. Releases are built by `.github/workflows/docker.yml`.
